# Joins a program and the libraries it imports into one tree
#
# import naga ai                     one of Naga's own libraries, or one in naga_env/libraries
# import "shapes.naga" as shapes     a file of yours. The path starts at the file that this is written in
#
# Everything in a library gets the library's name in front: ask becomes ai.ask. A dot can't be typed in a
# name, so these never clash with the program's own names.
import os
import posixpath
import re

from naga.checker import check, names_in
from naga.errors import NagaError
from naga.lexer import lex
from naga.parser import Node, Tree, node, parse

OWN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "library")
PACKAGES = "naga_env/libraries"
# A page can't call these directly. Otherwise a visitor could pick any file or address
SERVER_ONLY = {"data", "database", "files", "internet", "search", "system", "time"}
# What a private program can use from something on the page. Anything else could reach the whole browser
PRIVATE_TAGS = {"meta", "link", "base", "iframe", "object", "embed", "animate", "set"}
PRIVATE_ATTRIBUTES = {"href", "xlink:href", "action", "formaction", "ping"}
HARMLESS = set(
    "append capitalize center checked clear copy count endswith extend find get index insert isalnum isalpha isdigit islower "
    "isspace isupper items join keys ljust lower lstrip partition pop push remove removeprefix removesuffix replace reverse rfind "
    "rindex rjust rpartition rsplit rstrip setdefault sort split splitlines startswith strip textContent title update upper value values zfill".split()
)


def read(path):
    with open(path, "rb") as file:
        data = file.read()
    try:
        return data, data.decode("utf-8-sig").replace("\r\n", "\n")
    except UnicodeDecodeError:
        raise NagaError(1, f"{os.path.basename(path)} isn't saved as UTF-8 text.") from None


def own_names():
    return sorted(file[:-5] for file in os.listdir(OWN) if file.endswith(".naga"))


class Linker:
    def __init__(self, folder, program=None):
        self.folder = folder
        self.sources = []  # (path, contents) for every library file used
        self.libraries = {}  # key -> (name, tree)
        self.loading = [program]
        self.names = {name: "own:" + name for name in own_names()}  # what everything in a library starts with -> its key
        self.private = False  # can't the program send anything out?

    def find(self, package, line, folder):
        """Gives back the key of a library: own:math, or the path of its file from the program's folder."""
        if package.endswith(".naga"):
            return self.find_file(package, line, folder)
        if "__" in package:
            raise NagaError(line, "a library name can't have two _ in a row.")
        if "own:" + package in self.names.values():
            return "own:" + package
        file = package + ".naga"
        if self.exists(f"{PACKAGES}/{file}"):
            return f"{PACKAGES}/{file}"
        mine = posixpath.join(folder, file)
        if mine != self.loading[0] and self.exists(mine):
            raise NagaError(line, f"'{package}' is a file of yours, not a library. Write it like this: import \"{file}\" as {package}")
        known = ", ".join(own_names())
        raise NagaError(line, f"there is no library called '{package}'. Naga has {known}. For a file of yours, write import \"{file}\" as {package}.")

    def find_file(self, package, line, folder):
        if "\\" in package:
            raise NagaError(line, f"write / between folders, on Windows too: \"{package.replace(chr(92), '/')}\".")
        key = posixpath.normpath(posixpath.join(folder, package))
        if key.startswith(("/", "..")) or ":" in key:
            raise NagaError(line, f"can't import '{package}', because it isn't in the program's folder. Copy it there, or into a folder inside it.")
        if not self.exists(key):
            raise NagaError(line, f"can't find '{package}'. The path starts at the folder of the file that this import is in.")
        return key

    def exists(self, key):
        # Capital letters have to be right, so a program from Windows works on Linux too
        place = self.folder
        for part in key.split("/"):
            try:
                if part not in os.listdir(place):
                    return False
            except OSError:
                return False
            place = os.path.join(place, part)
        return os.path.isfile(place)

    def name_of(self, key):
        """A short name for everything in this library. It's in the output, so it can only have letters, digits and _."""
        name = re.sub("[^A-Za-z0-9]+", "_", key.split("/")[-1].removesuffix(".naga")).strip("_") or "file"
        found, number = name, 2
        while self.names.get(found, key) != key:
            found, number = f"{name}{number}", number + 1
        self.names[found] = key
        return found

    def library(self, package, line, folder):
        key = self.find(package, line, folder)
        if key in self.libraries:
            return self.libraries[key]
        if key in self.loading:
            raise NagaError(line, f"'{package}' ends up importing itself.")
        self.loading.append(key)
        own = key.startswith("own:")
        path = os.path.join(OWN, package + ".naga") if own else os.path.join(self.folder, *key.split("/"))
        name = package if own else self.name_of(key)
        try:
            data, text = read(path)
            parsed = parse(lex(text), library=True)
            if self.private and not own:
                self.keep_private(parsed)
            tree = self.link(parsed, name, "" if own else posixpath.dirname(key))
            check(self.combine(tree), needs_main=False)
        except NagaError as problem:
            raise NagaError(line, f"in {key}, {problem}") from None
        self.loading.pop()
        self.sources.append((path, data))
        self.libraries[key] = name, tree
        return name, tree

    def link(self, tree, prefix=None, folder=""):
        """Gives back the tree with every library name written in full."""
        _, line, imports, functions, shared, classes = tree
        found = next((item for item in imports if item[0] == "private"), None)
        if found:
            if prefix:
                raise NagaError(found[1], "'private' belongs in the program, not in a library.")
            self.private = True
            self.keep_private(tree)
        for item in functions if prefix else []:
            if item[3].startswith("every."):
                raise NagaError(item[1], "a library can't use 'every'. Put it in the program.")
        names = {}  # what a library import is called here -> (library name, what's in it)
        kept = []
        for item in imports:
            if item[0] == "import_naga":
                library, inside = self.library(item[2], item[1], folder)
                sides = {x[3]: x for x in [*inside[3], *inside[4], *inside[5]]}
                names[item[3]] = library, sides
            else:
                kept.append(item)
        if self.private and (found or not self.is_own(prefix)):
            tree = self.keep_page(tree, names)
            _, line, _, functions, shared, classes = tree
        if not names and not prefix:
            return tree
        own = {item[3] for item in [*imports, *functions, *shared, *classes] if item[3] not in names} if prefix else set()
        own -= {"self", "super"}  # these mean something else in a class
        rename = Renamer(prefix, own, names)
        for item in [*kept, *functions, *shared, *classes]:
            rename.check_new(item[3], item[1], names)
        rename.built_in = {name for key, (name, _) in self.libraries.items() if key.startswith("own:")}
        for item in [*functions, *(method for item in classes for method in item[6])]:
            for parameter in item[4]:
                rename.check_new(parameter, item[1], [*names, *own])
        return (
            "program", line,
            [(*item[:3], rename.full(item[3])) for item in kept],
            [(*item[:3], rename.full(item[3]), item[4], rename.body(item[5], item[2])) for item in functions],
            [(*item[:3], rename.full(item[3]), rename.expr(item[4], item[2])) for item in shared],
            [
                (
                    *item[:3], rename.full(item[3]), rename.expr(item[4], item[2]), rename.expr(item[5], item[2]),
                    [(*method[:5], rename.body(method[5], item[2])) for method in item[6]],
                )
                for item in classes
            ],
        )  # fmt: skip

    def keep_private(self, tree):
        """Refuses everything that could send something to another computer."""
        for kind, line, package, _ in tree[2]:
            if kind == "import_python":
                raise NagaError(line, f"a private program can't use Python packages, because '{package}' could go online by itself.")
            if kind == "import_js":
                raise NagaError(line, "a private program can't use js imports, because they could go online by themselves.")
            if kind == "import_naga" and package == "internet":
                raise NagaError(line, "a private program can't use the internet.")

    def is_own(self, name):
        return name and self.names[name].startswith("own:")

    def keep_page(self, tree, names):
        """Only lets the page's code use harmless names after a dot, and what the program's own objects have."""
        members = {
            part[2] if part[0] == "field" else part[3]
            for inside in [tree, *(library for _, library in self.libraries.values())]
            for item in inside[5]
            for part in [*item[5], *item[6]]
        }

        def look(item):
            if type(item) is list:
                return [look(part) for part in item]
            if not isinstance(item, tuple):
                return item
            if len(item) == 5 and item[0] == "tag" and type(item[1]) is int:
                for what, refused in [(item[2], PRIVATE_TAGS), *((part[2], PRIVATE_ATTRIBUTES) for part in item[3])]:
                    if type(what) is str and type(item[2]) is str and what.lower() in refused:
                        raise NagaError(item[1], f"a private program can't use {what} in a tag, because it could open another address.")
            if len(item) == 4 and item[0] == "attr" and type(item[1]) is int and item[3] not in HARMLESS:
                box = item[2]
                if not (box[0] == "name" and (box[2] in names or box[2] == "super")):
                    if item[3] not in members:
                        raise NagaError(item[1], f"a private program can't use .{item[3]} on the page, because it could reach the whole browser.")
                    # Checked again when it runs, because something from the browser could have the same name
                    item = Node(("attr", item[1], Node(("mine", box[1], look(box))), item[3]))
                    item.depth = item[2].depth = box.depth
                    return item
            result = type(item)(map(look, item))
            if type(item) is Node:
                result.depth = item.depth
            return result

        return (*tree[:3], *([look(item) if item[2] in ("client", "both") else item for item in part] for part in tree[3:]))

    def program(self, text):
        """Every page is a program of its own with the same backend. That's how two pages can use the same names."""
        whole = parse(lex(text))
        tree = Tree(self.combine(self.link(whole)))
        tree.pages = {address: self.combine(self.link(page)) for address, page in whole.pages.items()}
        if whole.tests:
            # What it takes to check the tests. They never become part of the program
            _, line, imports, functions, *rest = whole.pages.get("/", whole)
            tree.tests = self.combine(self.link(("program", line, imports, [*functions, *whole.tests], *rest)))
        return tree

    def combine(self, tree):
        """Adds the parts of the libraries that this tree uses, and nothing else.

        That keeps the program small. It also keeps server fns it never asked for off the network.
        """
        if not self.libraries:
            return tree
        everything = {item[3]: item for _, inside in self.libraries.values() for part in inside[2:] for item in part}
        wanted, waiting = set(), [tree]
        while waiting:
            for name in names_in(waiting.pop(), set()) - wanted:
                if name in everything:
                    wanted.add(name)
                    waiting.append(everything[name])
        parts = [[], [], [], []]
        for _, inside in self.libraries.values():
            for whole, more in zip(parts, inside[2:]):
                whole += [item for item in more if item[3] in wanted]
        # A library's own variables can't get in the way of the program's names
        taken = {item[3] for part in tree[2:] for item in part}
        parts = [[step_aside(item, taken) for item in part] for part in parts]
        for whole, more in zip(parts, tree[2:]):
            whole += more
        return ("program", 1, *parts)


def step_aside(item, taken):
    """Adds a . to the end of every variable with a taken name. No program can write that, so it's always free."""
    if type(item) is list:
        return [part + "." if type(part) is str and part in taken else step_aside(part, taken) for part in item]
    if not isinstance(item, tuple):
        return item
    place = {"name": 2, "let": 2, "for": 2, "type": 2, "default": 2, "try": 3}.get(item[0]) if type(item[1]) is int else None
    if item[0] == "comp" and type(item[1]) is int:
        item = Node((*item[:3], " ".join(name + "." if name in taken else name for name in item[3].split(" ")), *item[4:]))
        item.depth = 1
    result = [
        part + "." if i == place and type(part) is str and part in taken else step_aside(part, taken) for i, part in enumerate(item)
    ]
    result = type(item)(result)
    if hasattr(item, "depth"):
        result.depth = item.depth
    return result


def in_order(classes):
    """The classes, with each one after the class that it extends."""
    by_name, result = {item[3]: item for item in classes}, []

    def add(item):
        if item not in result:
            if item[4] is not None and item[4][2] in by_name:
                add(by_name[item[4][2]])
            result.append(item)

    for item in classes:
        add(item)
    return result


class Renamer:
    def __init__(self, prefix, own, names):
        self.prefix = prefix
        self.own = own
        self.names = names
        self.side = None
        self.built_in = ()

    def check_new(self, name, line, taken):
        if name in taken:
            raise NagaError(line, f"'{name}' was already created or imported in this file. Pick another name.")

    def full(self, name):
        return f"{self.prefix}.{name}" if name in self.own else name

    def body(self, body, side):
        self.side = side
        return [self.visit(item) for item in body]

    def expr(self, item, side):
        self.side = side
        return self.visit(item)

    def visit(self, item):
        if type(item) is list:
            return [self.visit(part) for part in item]
        if not isinstance(item, tuple):
            return item
        kind = item[0]
        if type(item[1]) is not int:
            return (self.visit(item[0]), self.visit(item[1]))  # a dictionary's key and value
        if kind == "name":
            if item[2] in self.names:
                raise NagaError(item[1], f"'{item[2]}' is a library. Use something from it, like {item[2]}.{self.example(item[2])}")
            return node(kind, item[1], self.full(item[2])) if item[2] in self.own else item
        if kind == "attr" and item[2][0] == "name" and item[2][2] in self.names:
            return self.member(item)
        if kind in ("let", "for", "try"):
            self.check_new(item[3] if kind == "try" else item[2], item[1], [*self.names, *self.own])
        if kind == "comp":
            for name in item[3].split(" "):
                self.check_new(name, item[1], [*self.names, *self.own])
        if kind == "small":
            for name in item[2]:
                self.check_new(name, item[1], [*self.names, *self.own])
        rebuilt = [self.visit(part) for part in item[2:]]
        if hasattr(item, "depth"):
            result = type(item)((kind, item[1], *rebuilt))
            result.depth = item.depth
            return result
        return (kind, item[1], *rebuilt)

    def example(self, alias):
        return next((name for name in self.names[alias][1] if not name.split(".")[-1].startswith("_")), "name").split(".")[-1]

    def member(self, item):
        _, line, box, key = item
        library, inside = self.names[box[2]]
        found = inside.get(f"{library}.{key}")
        if found is None or key.startswith("_"):
            has = ", ".join(sorted(x.split(".")[-1] for x in inside if not x.split(".")[-1].startswith("_")))
            raise NagaError(line, f"'{box[2]}' doesn't have '{key}'. It has {has}.")
        if library in SERVER_ONLY and library in self.built_in and self.side == "client":
            raise NagaError(
                line,
                f"{box[2]}.{key} can't be used from the page, because a visitor could change what it's given.\n"
                "Put it in a func in the backend, and call that.",
            )
        return node("name", line, f"{library}.{key}")
