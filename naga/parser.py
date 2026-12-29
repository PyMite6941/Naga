# Stage 2: tokens -> tree
# One function per grammar rule in COMPILER.md. Every node is (kind, line, ...)
import re

from naga.builtins import PLACES, SPARE, START
from naga.errors import NagaError
from naga.lexer import CLOSES, KEYWORDS, OPENS

# Python refuses very deeply nested brackets, so Naga stops well before that
MAX_DEPTH = 80
MAX_NESTING = 40
MAX_BLOCKS = 18

COMPARE = ("==", "!=", "<", ">", "<=", ">=")
CHANGE = ("+=", "-=", "*=", "/=")
TYPES = ("num", "str", "bool", "list", "dict", "set")
# Higher numbers are done first. "not" is 3
LEVELS = {"or": 1, "and": 2, "in": 4, "+": 5, "-": 5, "*": 6, "/": 6, "//": 6, "%": 6} | dict.fromkeys(COMPARE, 4)

# Words from Python and JavaScript, and what to write instead
HABITS = {
    "def": "'func'",
    "function": "'func'",
    "except": "'catch'",
    "async": "'func'. Naga waits for you",
    "const": "'let'",
    "var": "'let'",
    "from": "'import python package' and then package.name",
    "switch": "'match'",
    "enum": "a class or a dictionary",
    "struct": "'class'",
    "interface": "'class'",
    "lambda": "x => x * 2",
}
KEY_HELP = 'dictionary keys need quotes, like "name". Found {}.'
# What can come after the : in f"{x:.2f}": a character to fill with, < > or ^, + for a plus sign, 0, the width, a comma, digits, and f d or %
FORMAT = re.compile(r"(?:(?P<fill>[^{}])?(?P<align>[<>^]))?(?P<plus>\+)?(?P<zero>0)?(?P<width>[1-9][0-9]{0,2})?(?P<comma>,)?(?:\.(?P<digits>[0-9]{1,2}))?(?P<kind>[fd%])?")


def format_problem(text):
    """What's wrong with a format, or None."""
    found = FORMAT.fullmatch(text)
    if found is None or text == "":
        return f"':{text}' isn't a format. Some that work: {{x:.2f}} for 2 digits, {{x:,}} for 1,000 and {{x:>10}} for a width of 10."
    if found["digits"] and found["kind"] not in ("f", "%"):
        return f"put an f at the end of ':{text}', like this: {{x:.{found['digits']}f}}."
    if found["digits"] and int(found["digits"]) > 15:
        return "a format can have 15 digits at most."
    if found["zero"] and (found["comma"] or found["align"] or not found["width"]):
        return f"the 0 in ':{text}' fills up a number to a width, like this: {{x:05}}. It can't be used with a comma or < > ^."
    return None


def has_call(item):
    if isinstance(item, (tuple, list)):
        return item[:1] == ("call",) or any(has_call(part) for part in item)
    return False


class Node(tuple):
    # A tuple that remembers how deep it is
    depth = 1


def node(kind, line, *parts):
    result = Node((kind, line, *parts))
    deepest = 0
    for part in parts:
        if type(part) is Node:
            deepest = max(deepest, part.depth)
        elif type(part) is list:
            for item in part:
                if type(item) is not Node:  # a dictionary's key and value
                    deepest = max(deepest, getattr(item[0], "depth", 1))
                    item = item[1]
                deepest = max(deepest, item.depth)
    result.depth = deepest + 1
    if deepest >= MAX_DEPTH:
        raise NagaError(line, "this expression is too long. Split it up using let.")
    return result


class Tree(tuple):
    # The tree of a program. With more pages, it has everything in it, and pages has a tree for each one
    pages = {}
    tests = ()  # like functions, but they're only checked here. naga test runs them


def parse(tokens, library=False):
    return Parser(tokens).program(library)


def names_at_top(tokens):
    """What the file creates outside its functions. Known before parsing, because a func can use one that comes later."""
    found, depth, part = set(), 0, ""
    for i, token in enumerate(tokens):
        if token.kind == "symbol" and token.text in "{}":
            # What's directly in func frontend() or func backend() counts too
            if depth == 0 and part == ("starts" if token.text == "{" else "open"):
                part = "open" if token.text == "{" else ""
            else:
                depth += 1 if token.text == "{" else -1
        elif token.kind == "name" and depth == 0 and token.text in START and i > 0 and tokens[i - 1].text in FUNC:
            part = "starts"
        elif token.kind == "name" and depth == 0 and i > 0:
            last, older = tokens[i - 1].text, tokens[i - 2].text if i > 1 else ""
            if last in (*FUNC, "class", "as") or last == "let" and older in ("server", "client", "live", "saved", "private"):
                found.add(token.text)
            elif older == "import" and last in ("naga", "python"):
                found.add(token.text)
    return found


TAKEN = ("call", "live", "packages", "watch")  # what the server already uses
NO_START = "a file that's imported can't start anything. It only has funcs, classes and variables."
FUNC = ("func", "fn")  # two ways to write the same word
# Using one of these means that the program has a page
PAGE_ONLY = ("show", "button", "value", "clear")


def uses_page(item, names):
    if not isinstance(item, (tuple, list)):
        return False
    if len(item) > 2 and (item[0] in ("tag", "live") or item[0] == "name" and item[2] in names):
        return True
    return any(uses_page(part, names) for part in item)


class Parser:
    def __init__(self, tokens, known=()):
        self.top = names_at_top(tokens) | set(known)
        self.scopes = [set()]  # the variables that exist here
        self.free = []  # every name that was used, but isn't one of those
        self.hidden = 0
        self.tokens = tokens
        self.position = 0
        self.now = tokens[0]
        self.last_line = 0
        self.inside = 0  # how many ( [ or dictionary { are open
        self.nesting = 0
        self.blocks = 0

    # Helpers

    def next(self):
        token = self.now
        if token.kind != "end":
            self.position += 1
            self.last_line = token.line
            self.now = self.tokens[self.position]
        return token

    def is_at(self, *texts):
        return self.now.kind in ("keyword", "symbol") and self.now.text in texts

    def continues(self, *texts):
        # The new line rule: a symbol only continues an expression on the same line, or inside brackets
        if not self.is_at(*texts):
            return False
        return self.inside > 0 or self.now.line == self.last_line

    def take(self, text):
        if self.now.text == text and self.now.kind in ("keyword", "symbol"):
            self.next()
            return True
        return False

    def need(self, text, where):
        if not self.is_at(text):
            raise NagaError(self.now.line, f"expected '{text}' {where}, but found {self.found()}.")
        return self.next()

    def need_name(self, where):
        if self.now.kind == "keyword":
            raise NagaError(self.now.line, f"'{self.now.text}' is a Naga word, so it can't be {where}.")
        if self.now.kind != "name":
            raise NagaError(self.now.line, f"expected {where}, but found {self.found()}.")
        return self.next().text

    def found(self):
        if self.now.kind == "end":
            return "the end of the file"
        return f'"{self.now.text}"' if self.now.kind == "str" else f"'{self.now.text}'"

    def is_word(self, word, after):
        # live and every only mean something special in one place, so they still work as names
        following = self.tokens[min(self.position + 1, len(self.tokens) - 1)]
        return self.now.kind == "name" and self.now.text == word and following.kind in ("keyword", "symbol") and following.text == after

    def check_habit(self):
        # Only a mistake when another word follows: "def add", but not "def = 1"
        after = self.tokens[min(self.position + 1, len(self.tokens) - 1)]
        if self.now.kind == "name" and self.now.text in HABITS and after.kind in ("name", "keyword"):
            raise NagaError(self.now.line, f"use {HABITS[self.now.text]} instead of '{self.now.text}'.")
        if self.starts_match("switch"):
            raise NagaError(self.now.line, "use 'match' instead of 'switch'.")

    def starts_match(self, word):
        """match is only special in front of a value and a {, so it still works as a name."""
        if self.now.kind != "name" or self.now.text != word:
            return False
        depth, line = 0, self.now.line
        for i in range(self.position + 1, len(self.tokens)):
            token = self.tokens[i]
            first = i == self.position + 1
            if token.line != line and not depth or token.kind == "end":
                return False
            if token.kind == "symbol":
                if token.text == "{" and not depth and not first:
                    return True
                if first and token.text not in ("(", "[", "{", "-") or not depth and token.text in ("=", *CHANGE):
                    return False
                depth += (token.text in OPENS) - (token.text in CLOSES)
                if depth < 0:
                    return False
        return False

    # Programs

    def program(self, library=False):
        self.imports, self.functions, self.shared, self.classes = [], [], [], []
        self.library = library
        self.seen, self.importers = [0, 0, 0, 0], {}
        self.tests, self.tested = [], []  # and the names that they use
        self.parts = []  # what's in each func frontend() and func backend()
        self.owners = {}  # (one of the lists, its place in there) -> the address of the only page that has it
        loose, outside = [], set()  # the code outside functions, and its variables
        while self.now.kind != "end":
            self.scopes = [set()]
            after = self.tokens[self.position + 1]
            if self.is_at(*FUNC) and after.kind == "name" and after.text in START:
                self.part()
            elif not self.item(None):
                used, self.free = self.free, []
                self.scopes = [outside]
                loose += self.statement()
                self.free = used
        self.join(library, loose)
        lists = self.imports, self.functions, self.shared, self.classes
        tree = Tree(("program", 1, *lists))
        tree.tests = self.tests
        addresses = [part["address"] for part in self.parts if part["address"]]
        if len(addresses) > 1:
            tree.pages = {address: ("program", 1, *(self.for_page(i, items, address) for i, items in enumerate(lists))) for address in addresses}
        return tree

    def for_page(self, i, items, address):
        return [item for place, item in enumerate(items) if self.owners.get((i, place), address) == address]

    def owned(self, address):
        """Everything that was added since the last time belongs to this page. An import naga works everywhere."""
        for i, items in enumerate((self.imports, self.functions, self.shared, self.classes)):
            for place in range(self.seen[i], len(items)):
                if address and items[place][0] != "import_naga":
                    self.owners[i, place] = address
            self.seen[i] = len(items)

    def item(self, side):
        """Reads one thing that isn't a statement, if there is one. side is where it runs, or None outside a part."""
        line = self.now.line
        if self.is_at("import"):
            item = self.import_()
            if item[0] == "import_python" and side == "client":
                raise NagaError(line, "Python packages only work in the backend. Move this import into func backend(), or to the top of the file.")
            if item[0] == "import_js" and side == "server":
                raise NagaError(line, "npm packages only work in the frontend. Move this import into func frontend(), or to the top of the file.")
            # Two parts can import the same library, because it's for the whole program
            part = len(self.parts) if side else 0
            if item[0] != "import_naga" or self.importers.setdefault(item[2:], part) == part:
                self.imports.append(item)
        elif self.is_private_let():
            self.private_let(side)
        elif self.is_word("live", "let") or self.is_word("saved", "let"):
            word = self.next().text
            if side == "client":
                raise NagaError(line, f"a {word} let belongs to the backend. Move it into func backend().")
            self.next()
            self.shared_let(line, word)
        elif self.is_class():
            self.classes.append(self.class_(side or "both", line))
        elif side is None and self.now.kind == "name" and self.now.text == "private":
            self.imports.append(("private", self.next().line, "", " private"))
        elif self.is_at(*FUNC):
            self.functions.append(self.function(line, side))
        elif self.now.kind == "name" and self.now.text == "every" and self.tokens[self.position + 1].kind == "num":
            self.functions.append(self.every(line, side, "every"))
        elif self.now.kind == "name" and self.now.text == "test" and self.tokens[self.position + 1].kind == "str":
            self.test(line, side)
        elif self.is_at("server", "client"):
            word = self.next().text
            if side:
                raise NagaError(line, f"everything in here already runs in {PLACES[side]}, so leave out '{word}'.")
            if self.now.kind == "name" and self.now.text == "every":
                self.functions.append(self.every(line, word, f"{word} every"))
            elif self.is_class():
                self.classes.append(self.class_(word, line))
            elif self.take("let"):
                self.shared_let(line, word)
            else:
                self.functions.append(self.function(line, word))
        else:
            return False
        return True

    def is_private_let(self):
        """private let and private live let. A private on its own line is about the whole program."""
        after = self.tokens[self.position + 1 : self.position + 2]
        return self.now.kind == "name" and self.now.text == "private" and after[0].line == self.now.line and after[0].text in ("let", "live", "saved")

    def private_let(self, side):
        line = self.next().line
        if self.now.text == "saved":
            raise NagaError(line, "a private variable is forgotten when its visitor stays away, so it can't be saved too.")
        word = "private live" if self.now.text == "live" else "private"
        if side == "client":
            raise NagaError(line, f"a {word} let belongs to the backend. Move it into func backend().")
        if word == "private live":
            self.next()
        self.need("let", f"after '{word}'")
        self.shared_let(line, word)

    def shared_let(self, line, side):
        name = self.need_name("a variable name")
        self.need("=", f"after '{side} let {name}'")
        self.shared.append(("shared", line, side, name, self.expr()))

    def part(self):
        """func frontend() { ... } or func backend() { ... }. Its functions and variables belong to that side."""
        line = self.next().line
        name = self.next().text
        side = START[name]
        self.need("(", "after the function name")
        address = self.address() if side == "client" and self.now.kind == "str" else "/" if side == "client" else ""
        for older in self.parts:
            if older["side"] == side and older["address"] == address:
                if address in ("", "/"):
                    raise NagaError(line, f"this program already has a func {name}() on line {older['line']}. Put everything in that one.")
                raise NagaError(line, f'the page "{address}" is already on line {older["line"]}. One address is one page, so put everything in that one.')
        if not self.is_at(")"):
            if side == "client":
                raise NagaError(self.now.line, 'frontend can\'t have parameters, because nothing calls it with values. Only the address of a page can go here: func frontend("/about").')
            raise NagaError(self.now.line, f"{name} can't have parameters, because nothing calls it with values.")
        self.next()
        if self.is_at(":"):
            raise NagaError(self.now.line, "blocks go inside { } instead of after a ':'.")
        opening = self.need("{", "to start a block")
        self.owned(None)
        body, made = [], set()
        part = {"side": side, "address": address, "line": line, "name": name, "body": body, "made": made}
        self.parts.append(part)
        whole, inside, used = self.free, [], []  # the names used by its functions, and by its own code
        while not self.is_at("}"):
            if self.now.kind == "end":
                raise NagaError(opening.line, "this '{' is never closed. Add a '}'.")
            self.free, self.scopes = [], [set()]
            if self.item(side):
                inside += self.free
            else:
                self.scopes = [made]
                body += self.statement()
                used += self.free
        self.next()
        self.free = whole
        self.owned(address)
        part.update(inside=inside, used=used)

    def address(self):
        """The address of a page, like "/about". There's only one way to write it, so one page never gets two."""
        token = self.next()
        line, text = token.line, token.text
        if self.library:
            raise NagaError(line, "a page with its own address belongs in the program, not in a file that's imported.")
        if not text.startswith("/"):
            raise NagaError(line, f'the address of a page starts with a /, like "/{text or "about"}".')
        if text != "/" and text.endswith("/"):
            raise NagaError(line, f'leave out the / at the end of an address: "{text.rstrip("/") or "/"}".')
        if text != text.lower():
            raise NagaError(line, f'write an address in small letters: "{text.lower()}".')
        if text != "/" and not re.fullmatch(r"(/[a-z0-9_-]+)+", text):
            raise NagaError(line, 'an address can only have letters, digits, - and _, with a / between its parts, like "/shop/new-books".')
        if text.split("/")[1] in TAKEN:
            raise NagaError(line, f"Naga uses /{text.split('/')[1]} itself. Pick another address.")
        return text

    def join(self, library, loose):
        """Turns the code outside functions into frontend or backend, and works out where everything runs."""
        plain = [item for item in self.functions if item[2] is None]
        if library:
            if loose or plain:
                first = loose[0][1] if loose else plain[0][1]
                raise NagaError(first, NO_START if loose else "in a file that's imported, say where this runs: put it in func frontend() or func backend().")
            for part in self.parts:
                side = part["side"]
                for item in part["body"]:
                    if item[0] != "let":
                        raise NagaError(item[1], NO_START)
                    self.shared.append(("shared", item[1], side, item[2], item[3]))
            return
        if self.parts:
            for item in loose:
                raise NagaError(item[1], f"this program has a func {self.parts[0]['name']}(), so other code goes inside it too.")
            if plain and len({part["side"] for part in self.parts}) > 1:
                what = f"'{plain[0][3]}'" if "." not in plain[0][3] else "this 'every'"
                raise NagaError(plain[0][1], f"Naga can't tell where {what} runs. Move it into func frontend() or func backend().")
        side = self.parts[0]["side"] if self.parts else None
        if side is None:
            names = {*PAGE_ONLY, *(item[3] for item in self.imports if item[0] == "import_js" or item[0] == "import_naga" and item[2] in ("ui", "window"))}
            page = any(item[2] == "client" for part in (self.functions, self.shared, self.classes) for item in part)
            side = "client" if page or uses_page([loose, *(item[5] for item in plain)], names) else "server"
        self.functions = [item if item[2] else (*item[:2], side, *item[3:]) for item in self.functions]
        if loose:
            address = "/" if side == "client" else ""
            self.parts.append({"side": side, "address": address, "line": loose[0][1], "name": None, "body": loose, "made": set(), "inside": [], "used": []})
        elif not self.parts:
            for item in self.functions:
                if item[3] == "main":
                    start = "frontend" if item[2] == "client" else "backend"
                    raise NagaError(item[1], f"a program doesn't start in main. Call it {start}: func {start}() {{ ... }}")
        self.need_both()
        pages = [part for part in self.parts if part["address"]]
        if pages and all(part["address"] != "/" for part in pages):
            raise NagaError(pages[0]["line"], 'this program has no first page. Add func frontend() { }, which is the page at "/".')
        self.owned(None)
        for part in self.parts:
            side = part["side"]
            used = {*self.free, *part["inside"], *(self.tested if side == "server" else [])}
            for other in self.parts:
                if other["side"] == side:
                    continue
                used |= {*other["inside"], *other["used"]} - other["made"]
            body, made = part["body"], set()
            for i, item in enumerate(body):
                # A func uses this variable, so it has to be a shared one. It still gets its value here
                if item[0] == "let" and item[2] in used and item[2] not in made:
                    made.add(item[2])
                    self.shared.append(("shared", item[1], side, item[2], node("null", item[1])))
                    body[i] = ("assign", item[1], Node(("name", item[1], item[2])), item[3])
            self.functions.append(("fn", part["line"], side, "frontend" if side == "client" else "backend", [], body))
            self.owned(part["address"])

    def need_both(self):
        """A program with a page and a server part says what runs where, with func frontend() and func backend()."""
        lines = {"client": 0, "server": 0}
        for item in (*self.functions, *self.shared, *self.classes):
            if item[2] != "both":
                side = "client" if item[2] == "client" else "server"
                lines[side] = min(lines[side] or item[1], item[1])
        for part in self.parts:
            lines[part["side"]] = lines[part["side"]] or part["line"]
        if not lines["client"] or not lines["server"]:
            return
        for name, side in START.items():
            if not any(part["side"] == side and part["name"] for part in self.parts):
                what = "the page's" if side == "client" else "the server's"
                raise NagaError(lines[side], f"this program has a page and a server part, so it needs func {name}() {{ }}. Put {what} code in it.")

    def import_(self):
        line = self.next().line
        if self.take("python"):
            path = [self.need_name("a python package name")]
            while self.take("."):
                # http.client is fine, because only the last name is ever written in the program
                if self.now.kind == "keyword":
                    path.append(self.next().text)
                else:
                    path.append(self.need_name("a python package name"))
            if self.take("as"):
                alias = self.need_name("a name for the import")
            elif len(path) > 1:
                raise NagaError(line, f"add a short name: import python {'.'.join(path)} as {path[-1]}")
            else:
                alias = path[0]
            return ("import_python", line, ".".join(path), alias)
        if self.now.kind == "str":
            return self.import_file(line)
        if self.now.kind == "name" and self.now.text == "naga":
            self.next()
            if self.now.kind == "str" and self.now.text.endswith(".naga"):
                raise NagaError(line, f"a file of yours is imported without 'naga': import \"{self.now.text}\".")
            library = self.need_name("a library name")
            alias = self.need_name("a name for the import") if self.take("as") else library
            return ("import_naga", line, library, alias)
        if self.take("js"):
            if self.now.kind != "str":
                raise NagaError(line, f"expected a package in quotes, but found {self.found()}.")
            package = self.next().text
            self.need("as", "after the package")
            return ("import_js", line, package, self.need_name("a name for the import"))
        if self.now.kind == "name":
            name = self.next().text
            after = self.tokens[self.position + 1] if self.now.kind == "name" and self.now.text == "from" else None
            if after and after.kind == "str" and after.text.endswith(".naga"):
                raise NagaError(line, f'write it like this: import "{after.text}" as {name}.')
            if after and after.kind == "str":
                raise NagaError(line, f'write it like this: import js "{after.text}" as {name}.')
            raise NagaError(line, f"say where '{name}' comes from: import python {name}, import naga {name}, or import js \"{name}\" as {name}.")
        raise NagaError(line, "expected 'python', 'js', 'naga' or a file in quotes after import.")

    def import_file(self, line):
        """import "shapes.naga" as shapes is a file of yours."""
        path = self.next().text
        file = path.replace("\\", "/").split("/")[-1]
        name = file.removesuffix(".naga")
        if name == file or not name:
            what = f"import python {name[:-3]}" if name.endswith(".py") else f'import js "{path}" as name'
            raise NagaError(line, f"only .naga files are imported like this. For other things, say where they come from: {what}.")
        if self.take("as"):
            name = self.need_name("a name for the import")
        elif not name.isidentifier() or not name.isascii() or name in KEYWORDS:
            short = re.sub("[^A-Za-z0-9]+", "_", name).strip("_").lower()
            short = short if short[:1].isalpha() and short not in KEYWORDS else "mine"
            raise NagaError(line, f'add a short name: import "{path}" as {short}')
        return ("import_naga", line, path, name)

    def function(self, line, side):
        if not self.is_at(*FUNC):
            raise NagaError(self.now.line, f"expected 'func' after '{side}', but found {self.found()}.")
        self.next()
        name = self.need_name("a function name")
        if name in START:
            raise NagaError(line, f"{name} is where a program starts, so it's always outside everything else, like this: func {name}() {{ ... }}")
        return ("fn", line, side, name, *self.inputs())

    def inputs(self):
        # The parameters, and then the body with their types in front
        self.need("(", "after the function name")
        parameters, types, optional = [], [], False
        self.scopes = [set()]
        self.inside += 1
        while not self.is_at(")"):
            line = self.now.line
            parameters.append(self.need_name("a parameter name"))
            kind = None
            if self.take(":"):
                kind = self.now.text
                if kind not in TYPES:
                    raise NagaError(self.now.line, f"'{kind}' isn't a type. Use {', '.join(TYPES)}.")
                self.next()
            if self.take("="):
                # Worked out at each call, so a list isn't shared between them
                types.append(("default", line, parameters[-1], self.expr()))
                optional = True
            elif optional:
                raise NagaError(line, f"'{parameters[-1]}' needs a value after = too, because the one before it has one.")
            self.scopes[0].add(parameters[-1])
            if kind:
                types.append(("type", line, parameters[-1], kind))
            if not self.take(","):
                break
        self.need(")", "after the parameters")
        self.inside -= 1
        return parameters, types + self.block()

    def is_class(self):
        # class only means something special in front of a name, so it still works as a name itself
        following = self.tokens[min(self.position + 1, len(self.tokens) - 1)]
        return self.now.kind == "name" and self.now.text == "class" and following.kind in ("name", "keyword")

    def class_(self, side, line):
        self.next()
        name, base = self.need_name("a class name"), None
        if self.now.kind == "name" and self.now.text == "extends":
            self.next()
            base = Node(("name", self.now.line, self.need_name("a class name")))
            if self.take("."):
                base = node("attr", base[1], base, self.need_name("a class name"))
        opening = self.need("{", "to start the class")
        fields, methods = [], []
        while not self.take("}"):
            start = self.now.line
            if self.now.kind == "end":
                raise NagaError(opening.line, "this '{' is never closed. Add a '}'.")
            if self.take("let"):
                field = self.need_name("a variable name")
                self.scopes = [set()]
                fields.append(("field", start, field, self.expr() if self.take("=") else None))
            elif self.is_at(*FUNC):
                self.next()
                methods.append(("fn", start, side, self.need_name("a function name"), *self.inputs()))
            else:
                raise NagaError(start, f"a class only has 'let' and 'func' in it, but found {self.found()}.")
        return ("class", line, side, name, base, fields, methods)

    def every(self, line, side, word):
        # Becomes a function that nothing can call by name, because of the dot
        self.next()
        seconds = self.now.text
        if self.now.kind != "num" or not 0.1 <= float(seconds) <= 1_000_000:
            raise NagaError(self.now.line, f"say how many seconds, like: {word} 5 {{ ... }}. The least is 0.1.")
        self.next()
        return ("fn", line, side, f"every.{len(self.functions) + 1}", [], [("every", line, seconds), *self.block()])

    def test(self, line, side):
        """test "adds numbers" { ... } is a func in the backend that only naga test runs."""
        self.next()
        if side == "client":
            raise NagaError(line, "a test runs without a page, so it can only test the backend. Move it out of func frontend().")
        if not self.next().text.strip():
            raise NagaError(line, "say what this tests, like this: test \"adds numbers\" { ... }")
        used, self.free = self.free, []
        self.tests.append(("fn", line, "server", f"test.{len(self.tests) + 1}", [], self.block()))
        self.tested += self.free
        self.free = used

    # Statements

    def block(self, *names):
        if self.is_at(":"):
            raise NagaError(self.now.line, "blocks go inside { } instead of after a ':'.")
        opening = self.need("{", "to start a block")
        self.blocks += 1
        if self.blocks > MAX_BLOCKS:
            raise NagaError(opening.line, "too many blocks inside each other. Move some code into a function.")
        statements = []
        self.scopes.append(set(names))
        while not self.is_at("}"):
            if self.now.kind == "end":
                raise NagaError(opening.line, "this '{' is never closed. Add a '}'.")
            statements += self.statement()
        self.next()
        self.scopes.pop()
        self.blocks -= 1
        return statements

    def names(self, where):
        """One name, or more with a comma between them."""
        names = [self.need_name(where)]
        while self.take(","):
            names.append(self.need_name(where))
        return names

    def hide(self, word):
        # A variable for the compiler. No program can write its name, because of the dot
        self.hidden += 1
        return f"{word}.{self.hidden}"

    def take_apart(self, line, value, amount):
        """Puts the parts of a value in a hidden variable. Gives back that statement, and code for each part."""
        parts = Node(("name", line, self.hide("parts")))
        call = node("call", line, Node(("name", line, ".parts")), [value, Node(("num", line, str(amount)))])
        return ("let", line, parts[2], call), [node("index", line, parts, Node(("num", line, str(i)))) for i in range(amount)]

    def listed(self):
        """A value, or more with a comma between them. Those become a list, like a tuple in Python."""
        line, value = self.now.line, self.expr()
        if not self.continues(","):
            return value
        values = [value]
        while self.continues(","):
            self.next()
            values.append(self.expr())
        return node("list", line, values)

    def statement(self):
        """Gives back a list, because a, b = b, a becomes more than one."""
        line = self.now.line
        if self.is_at("let"):
            self.next()
            names = self.names("a variable name")
            self.need("=", f"after 'let {', '.join(names)}'")
            value = self.expr() if len(names) == 1 else self.listed()
            self.scopes[-1].update(names)
            if len(names) == 1:
                return [("let", line, names[0], value)]
            first, parts = self.take_apart(line, value, len(names))
            return [first, *(("let", line, name, part) for name, part in zip(names, parts))]
        if self.is_at(*FUNC):
            raise NagaError(line, "a func can't be in here. Put it directly in func frontend() or func backend().")
        if self.is_at("import"):
            raise NagaError(line, "an import can't be in here. Put it at the top of the file, or directly in func frontend() or func backend().")
        found = self.one_statement()
        return found if type(found) is list else [found]

    def one_statement(self):
        line = self.now.line
        self.check_habit()
        if self.is_word("live", "{"):
            self.next()
            return ("live", line, self.block())
        if self.take("return"):
            has_value = self.now.line == line and self.now.kind != "end" and not self.is_at("}")
            return ("return", line, self.listed() if has_value else None)
        if self.take("yield"):
            return ("yield", line, self.expr())
        if self.is_at("if"):
            return self.if_()
        if self.take("while"):
            return ("while", line, self.expr(), self.block())
        if self.take("for"):
            names = self.names("a variable name")
            self.need("in", f"after 'for {', '.join(names)}'")
            over = self.expr()
            if len(names) == 1:
                return ("for", line, names[0], over, self.block(*names))
            item = self.hide("item")
            first, parts = self.take_apart(line, Node(("name", line, item)), len(names))
            return ("for", line, item, over, [first, *(("let", line, name, part) for name, part in zip(names, parts)), *self.block(*names)])
        if self.take("try"):
            body = self.block()
            name = after = last = None
            if not self.is_word("finally", "{"):
                self.need("catch", "after the try block")
                name = None if self.is_at("{") else self.need_name("a name for the error")
                after = self.block(name) if name else self.block()
            if self.is_word("finally", "{"):
                self.next()
                last = self.block()
            return ("try", line, body, name, after, last)
        if self.starts_match("match"):
            return self.match()
        if self.is_assert():
            return self.assert_()
        if self.take("break"):
            return ("break", line)
        if self.take("continue"):
            return ("continue", line)

        value = self.expr()
        if self.continues(","):
            targets = [value]
            while self.take(","):
                targets.append(self.expr())
            self.need("=", "after these names")
            if any(target[0] not in ("name", "index", "attr") for target in targets):
                raise NagaError(line, "only variables or things like list[0] can go before '='.")
            first, parts = self.take_apart(line, self.listed(), len(targets))
            return [first, *(("assign", line, target, part) for target, part in zip(targets, parts))]
        if self.continues("="):
            if value[0] not in ("name", "index", "attr"):
                raise NagaError(line, "only a variable or something like list[0] can go before '='.")
            self.next()
            return ("assign", line, value, self.expr())
        if self.continues(*CHANGE):
            if value[0] not in ("name", "index", "attr"):
                raise NagaError(line, f"only a variable or something like list[0] can go before '{self.now.text}'.")
            if has_call(value):
                raise NagaError(line, "put the function call in a variable first, so it only runs once.")
            # += keeps its own name, because adding to a list changes that list, like in Python
            symbol = self.next().text
            symbol = symbol if symbol == "+=" else symbol[0]
            return ("assign", line, value, node("bin", line, symbol, value, self.expr()))
        if value[0] == "tag":  # a tag on its own is shown
            value = ("call", line, ("name", line, "show"), [value])
        return ("expr", line, value)

    def match(self):
        """match x { case 1, 2 { } else { } } becomes a hidden variable, and an if for each case."""
        line = self.next().line
        value = self.expr()
        hidden = self.hide("match")
        opening = self.need("{", "to start the cases")
        cases, other = [], None
        while not self.is_at("}"):
            at = self.now.line
            if self.now.kind == "end":
                raise NagaError(opening.line, "this '{' is never closed. Add a '}'.")
            if other is not None:
                raise NagaError(at, "else is for everything that's left, so it has to be the last one in a match.")
            if self.take("else") or self.is_word("default", "{") and self.next():
                other = self.block()
                continue
            if self.now.kind != "name" or self.now.text != "case":
                raise NagaError(at, f"a match only has 'case' and 'else' in it, but found {self.found()}.")
            self.next()
            if self.is_word("_", "{"):
                raise NagaError(at, "write 'else' instead of 'case _'.")
            test = None
            while True:
                same = node("bin", at, "==", Node(("name", at, hidden)), self.expr())
                test = same if test is None else node("bin", at, "or", test, same)
                if not self.take(","):
                    break
            cases.append((at, test, self.block()))
        self.next()
        if not cases:
            raise NagaError(line, "a match needs at least one case, like this: match x { case 1 { } else { } }")
        for at, test, body in reversed(cases):
            other = [("if", at, test, body, other)]
        return [("let", line, hidden, value), *other]

    def is_assert(self):
        """assert is only special in front of a value, and when nothing has that name."""
        after = self.tokens[min(self.position + 1, len(self.tokens) - 1)]
        if self.now.kind != "name" or self.now.text != "assert" or after.line != self.now.line:
            return False
        if "assert" in self.top or any("assert" in scope for scope in self.scopes):
            return False
        return after.kind in ("name", "num", "str", "format") or after.text in ("not", "true", "false", "null", "(", "[", "{", "-")

    def assert_(self):
        """assert a == b becomes an if with a fail in it, that says what the two sides are."""
        line = self.next().line
        test, before = self.expr(), []
        name = lambda text: Node(("name", line, text))  # noqa: E731
        if self.take(","):
            message = self.expr()
        elif test[0] == "bin" and test[2] in COMPARE:
            message = Node(("str", line, "this should be true, but the left side is "))
            sides = []
            for word, side in zip(("left", "right"), test[3:]):
                hidden = self.hide(word)
                before.append(("let", line, hidden, side))
                sides.append(name(hidden))
                # A text in a list has quotes around it, so "5" and 5 look different
                shown = node("call", line, name("str"), [node("list", line, [name(hidden)])])
                shown = node("slice", line, shown, Node(("num", line, "1")), node("neg", line, Node(("num", line, "1"))))
                message = node("bin", line, "+", message, shown)
                if word == "left":
                    message = node("bin", line, "+", message, Node(("str", line, " and the right side is ")))
            test = node("bin", line, test[2], *sides)
        else:
            message = Node(("str", line, "this should be true, but it isn't"))
        fail = ("expr", line, node("call", line, name("fail"), [message]))
        return [*before, ("if", line, node("not", line, test), [fail], None)]

    def if_(self):
        line = self.next().line
        condition = self.expr()
        yes, no = self.block(), None
        if self.is_at("elif"):
            no = [self.if_()]
        elif self.take("else"):
            no = [self.if_()] if self.is_at("if") else self.block()
        return ("if", line, condition, yes, no)

    # Expressions, from the loosest to the tightest

    def expr(self):
        self.nesting += 1
        if self.nesting > MAX_NESTING:
            raise NagaError(self.now.line, "too many brackets inside each other. Split it up using let.")
        if self.is_small():
            result = self.small()
            self.nesting -= 1
            return result
        result = self.binary(1)
        if self.continues("if"):
            before = self.position, self.now, self.last_line, len(self.free)
            line = self.next().line
            condition = self.binary(1)
            if self.inside == 0 and self.is_at("{"):
                # It was the next statement: n += 1 if n > 5 { break }
                self.position, self.now, self.last_line, used = before
                del self.free[used:]
            else:
                self.need("else", "after the condition, like this: 1 if ready else 2")
                result = node("pick", line, condition, result, self.expr())
        self.nesting -= 1
        return result

    def is_small(self):
        """Is this the start of x => ..., or (a, b) => ...?"""
        tokens, i = self.tokens, self.position
        if self.now.kind == "name":
            return tokens[i + 1].text == "=>" and tokens[i + 1].kind == "symbol"
        if not self.is_at("("):
            return False
        i += 1
        while tokens[i].kind == "name" and tokens[i + 1].text == ",":
            i += 2
        i += tokens[i].kind == "name"
        return tokens[i].text == ")" and tokens[i].kind == "symbol" and tokens[i + 1].text == "=>" and tokens[i + 1].kind == "symbol"

    def small(self):
        """x => x * 2 is a func with one value and no name. The checker fills in which variables around it it uses."""
        line, names = self.now.line, []
        if self.take("("):
            while not self.take(")"):
                names.append(self.need_name("a parameter name"))
                self.take(",")
        else:
            names.append(self.need_name("a parameter name"))
        self.need("=>", "after the names")
        if self.is_at("{"):
            raise NagaError(self.now.line, "only one value fits after =>. For more lines, make a func. For a dictionary, put ( ) around it.")
        self.scopes.append(set(names))
        body = self.expr()
        self.scopes.pop()
        result = Node(("small", line, names, [], body))
        result.depth = node("not", line, body).depth
        return result

    def binary(self, lowest):
        """Reads values joined by symbols, as long as their level is at least lowest."""
        is_not = False
        if lowest <= 3 and self.is_at("not"):
            lines = []
            while self.is_at("not"):
                lines.append(self.next().line)
            left = self.binary(4)
            for line in reversed(lines):
                left = node("not", line, left)
            is_not = True
        else:
            left = self.minus()
        while True:
            token = self.now
            symbol = token.text
            level = LEVELS.get(symbol)
            opposite = symbol == "not" and token.kind == "keyword" and token.line == self.last_line
            if opposite:
                level = 4
            if level is None or level < lowest or is_not and level > 2:
                return left
            if token.kind != "keyword" and (token.kind != "symbol" or token.line != self.last_line and not self.inside):
                return left
            self.next()
            if opposite:
                symbol = self.need("in", "after 'not'").text
            left = node("bin", token.line, symbol, left, self.binary(level + 1))
            if level == 4:
                if self.now.kind == "symbol" and LEVELS.get(self.now.text) == 4 and self.now.line == self.last_line:
                    raise NagaError(self.now.line, "comparisons can't be chained. Use 'and': a < b and b < c.")
                if opposite:
                    left = node("not", token.line, left)
                    is_not = True

    def minus(self):
        lines = []
        while self.is_at("-"):
            lines.append(self.next().line)
        value = self.power()
        for line in reversed(lines):
            value = node("neg", line, value)
        return value

    def power(self):
        # -2 ** 2 is -(2 ** 2), and 2 ** 3 ** 2 is 2 ** (3 ** 2), like in Python and in maths
        value = self.postfix()
        if not self.continues("**"):
            return value
        line = self.next().line
        self.nesting += 1
        if self.nesting > MAX_NESTING:
            raise NagaError(line, "too many brackets inside each other. Split it up using let.")
        value = node("bin", line, "**", value, self.minus())
        self.nesting -= 1
        return value

    def postfix(self):
        value = self.atom()
        while self.continues("(", "[", "."):
            symbol = self.next()
            if symbol.text == "(":
                value = self.with_key(symbol.line, value, self.values(")", True))
            elif symbol.text == "[":
                self.inside += 1
                start = None if self.is_at(":") else self.expr()
                if self.take(":"):
                    stop = None if self.is_at("]") else self.expr()
                    value = node("slice", symbol.line, value, start, stop)
                else:
                    value = node("index", symbol.line, value, start)
                self.need("]", "after the index")
                self.inside -= 1
            else:
                # Any word is fine after a dot, even a Naga word
                if self.now.kind not in ("name", "keyword"):
                    raise NagaError(symbol.line, f"expected a name after '.', but found {self.found()}.")
                value = node("attr", symbol.line, value, self.next().text)
        return value

    def with_key(self, line, function, given):
        """sorted(people, key=age, reverse=true) becomes a hidden built-in. Any other call stays as it is."""
        word = function[2][1:] if function[0] == "name" and function[2][0] == "." else ""
        named = {part[2]: part[3] for part in given if part[0] == "named"}
        if word not in ("sorted", "max", "min") or not named:
            return node("call", line, function, given)
        allowed = ("key", "reverse") if word == "sorted" else ("key",)
        for part in given:
            if part[0] == "named" and part[2] not in allowed:
                raise NagaError(part[1], f"'{word}' doesn't have '{part[2]}'. It has {' and '.join(allowed)}.")
        if len(given) != len(named) + 1:
            twice = len([part for part in given if part[0] == "named"]) > len(named)
            raise NagaError(line, "key= or reverse= is there twice." if twice else f"'{word}' with key= needs one list, like this: {word}(people, key=age)")
        values = [given[0], named.get("key", node("null", line))]
        if word == "sorted":
            values.append(named.get("reverse", node("bool", line, False)))
        return node("call", line, Node(("name", function[1], f".{word}_by")), values)

    def values(self, closing, in_call=False):
        self.inside += 1
        items = []
        named = False
        while not self.is_at(closing):
            after = self.tokens[min(self.position + 1, len(self.tokens) - 1)]
            if in_call and self.now.kind == "name" and after.kind == "symbol" and after.text == "=":
                # The checker puts these in their place
                name = self.next()
                self.next()
                items.append(node("named", name.line, name.text, self.expr()))
                named = True
            elif named:
                raise NagaError(self.now.line, "values without a name have to come before the ones with a name.")
            else:
                items.append(self.expr())
            if not self.take(","):
                break
        self.need(closing, "at the end of the list")
        self.inside -= 1
        return items

    def atom(self):
        token = self.now
        if token.kind in ("num", "str", "name"):
            self.next()
            text = token.text
            if token.kind == "name" and not any(text in scope for scope in self.scopes):
                self.free.append(text)
                if text in SPARE and text not in self.top and self.continues("("):
                    text = "." + text
            return Node((token.kind, token.line, text))
        if token.kind == "open":
            return self.text()
        if self.take("true") or self.take("false"):
            return node("bool", token.line, token.text == "true")
        if self.take("null"):
            return node("null", token.line)
        if self.take("("):
            self.inside += 1
            value = self.expr()
            self.need(")", "to close the '('")
            self.inside -= 1
            return value
        if token.kind == "tag":
            return self.tag()
        if self.take("["):
            return self.list(token.line)
        if self.take("{"):
            return self.dictionary(token.line)
        if self.is_at("//"):
            raise NagaError(token.line, "comments start with #. In Naga // divides and rounds down, like in Python.")
        raise NagaError(token.line, f"expected a value, but found {self.found()}.")

    def text(self):
        """f"hi {name}" is "hi " + str(name)."""
        line = self.next().line
        result = None
        while self.now.kind != "shut":
            if self.now.kind == "str":
                part = self.atom()
                if part[2] == "":
                    continue
            else:
                at = self.next().line
                self.inside += 1
                value = self.expr()
                if self.now.kind == "format":
                    text = self.next()
                    if problem := format_problem(text.text):
                        raise NagaError(text.line, problem)
                    part = node("call", at, Node(("name", at, ".format")), [value, Node(("str", at, text.text))])
                else:
                    part = node("call", at, Node(("name", at, "str")), [value])
                self.need("}", "after the value")
                self.inside -= 1
            result = part if result is None else node("bin", line, "+", result, part)
        self.next()
        return result or Node(("str", line, ""))

    def list(self, line):
        """[1, 2], or [x * 2 for x in numbers if x > 1]."""
        used = len(self.free)
        self.inside += 1
        items = [] if self.is_at("]") else [self.expr()]
        if items and self.is_at("for"):
            result = self.each(line, items[0], used)
            self.need("]", "at the end of the list")
            self.inside -= 1
            return result
        self.inside -= 1
        if items and self.is_at(","):
            self.next()
            items += self.values("]")
        else:
            self.inside += 1
            self.need("]", "at the end of the list")
            self.inside -= 1
        return node("list", line, items)

    def tag(self):
        """<name attribute="text" other={value}>text, {value} and other tags</name>. The lexer made sure that they're closed."""
        token = self.next()
        what = token.text
        if is_class := "A" <= what[0] <= "Z" or "." in what:
            box, _, name = what.rpartition(".")
            what = node("attr", token.line, node("name", token.line, box), name) if box else node("name", token.line, name)
        attributes, children = [], []
        while self.now.kind == "attr":
            word = self.next()
            if self.now.kind == "str":
                value = node("str", word.line, self.next().text)
            else:
                value = self.value_in_tag() if self.is_at("{") else node("bool", word.line, True)
            if not is_class and word.text.lower().startswith("on"):
                if value[0] in ("str", "bool"):
                    raise NagaError(word.line, f"{word.text} needs a func: {word.text}={{save}}, or {word.text}={{save(1)}}.")
                value = node("handler", word.line, value)
            attributes.append(node("named", word.line, word.text, value))
        if self.next().text == ">":
            while self.now.kind != "close":
                if self.now.kind == "words":
                    children.append(node("str", self.now.line, self.next().text))
                else:
                    children.append(self.tag() if self.now.kind == "tag" else self.value_in_tag())
            self.next()
        return node("tag", token.line, what, attributes, children)

    def value_in_tag(self):
        self.next()
        self.inside += 1
        value = self.expr()
        self.need("}", "after the value")
        self.inside -= 1
        return value

    def each(self, line, value, used):
        """The part after the value: for x in numbers if x > 1. used is how many free names there were before the value."""
        self.next()
        names = self.names("a variable name")
        self.need("in", f"after 'for {', '.join(names)}'")
        self.free[used:] = [name for name in self.free[used:] if name not in names]
        over, test = self.binary(1), None
        self.scopes.append(set(names))
        if self.take("if"):
            test = self.binary(1)
        self.scopes.pop()
        if self.is_at("for"):
            raise NagaError(self.now.line, "a list can only have one 'for' in it. Use a normal loop with push.")
        return node("comp", line, value, " ".join(names), over, test)

    def dictionary(self, line):
        """{"name": 1}, {key: value}, {word: 1 for word in words}, or a set: {1, 2}."""
        used = len(self.free)
        self.inside += 1
        pairs, items = [], []
        while not self.is_at("}"):
            at, after = self.now, self.tokens[min(self.position + 1, len(self.tokens) - 1)]
            if at.kind == "str" and after.kind == "symbol" and after.text == ":":
                key = self.next().text
            elif at.kind == "keyword" and after.text == ":":
                raise NagaError(at.line, KEY_HELP.format(self.found()))
            else:
                key = self.expr()
                if not pairs and not self.is_at(":"):
                    if self.is_at("for"):
                        raise NagaError(self.now.line, "for a set, make a list and turn it into one: set([x * 2 for x in numbers])")
                    items.append(key)
                    if not self.take(","):
                        break
                    continue
                if items:
                    raise NagaError(self.now.line, "this has a ':', but the ones before it don't. A dictionary has one for every key, and a set has none.")
                if key[0] == "num":
                    raise NagaError(at.line, f'dictionary keys are always text, so put quotes around it: "{at.text}".')
            self.need(":", "after the key")
            value = self.expr()
            if self.is_at("for") and not pairs:
                pair = node("list", line, [node("str", line, key) if type(key) is str else key, value])
                result = node("call", line, Node(("name", line, ".dict_of")), [self.each(line, pair, used)])
                self.need("}", "to close the dictionary")
                self.inside -= 1
                return result
            pairs.append((key, value))
            if not self.take(","):
                break
        self.need("}", "to close the dictionary")
        self.inside -= 1
        if items:
            return node("call", line, Node(("name", line, ".set")), [node("list", line, items)])
        return node("dict", line, pairs)
