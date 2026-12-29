# Stage 5: finds mistakes in the tree before anything is written
import keyword
import re

from naga.builtins import BUILTINS, JS_GLOBALS, PLACES, SPARE, START
from naga.errors import NagaError
from naga.parser import KEY_HELP, Node

PACKAGE = re.compile(r"(@[\w.-]+/)?[\w][\w.-]*(@[\w.^~-]+)?(/[\w.-]+)*", re.ASCII)
# Words from Python and JavaScript, and what to write instead
HABITS = {
    "True": "true", "False": "false", "None": "null", "undefined": "null",
    "throw": "fail(message)", "raise": "fail(message)", "console": "show(x) or print(x)", "alert": "show(x)", "append": "push(list, x)",
    "this": "self", "new": "the class's name on its own, like Dog(...)",
}  # fmt: skip
BIGGEST_NUMBER = 9_007_199_254_740_991


def count(number, thing):
    return f"{number} {thing}" if number == 1 else f"{number} {thing}s"


def amounts(least, most, thing="argument"):
    return count(least, thing) if least == most else f"{least} to {most} {thing}s"


def least(item):
    """How many values a func or method can't do without."""
    return len(item[4]) - sum(part[0] == "default" for part in item[5])


def fits(item, amount):
    return least(item) <= amount <= len(item[4])


def needs(item, thing="argument"):
    return amounts(least(item), len(item[4]), thing)


# Names that would break an object in Python or JavaScript
RESERVED = ("then", "prototype", "self", "super")

# The shared variables that every page can see
LIVE = ("live", "saved", "private live")
# The ones that every visitor has their own of
PRIVATE = ("private", "private live")


def yields(body):
    """Does this function give its values one at a time?"""
    return any(item[0] == "yield" or any(type(part) is list and yields(part) for part in item[2:]) for item in body if type(item) is tuple)


def home(item):
    """The only side that something at the top belongs to, or None."""
    if item[0] in ("import_python", "import_js"):
        return "server" if item[0] == "import_python" else "client"
    return item[2] if item[0] in ("fn", "shared") and item[2] in ("client", "server") else None


def is_backend_func(item):
    return item[0] == "fn" and item[2] == "server"


def hidden(item, side):
    """Can't code on this side use this at all? Then its name is free there. The frontend sees the backend's funcs."""
    return home(item) is not None and home(item) != side and not (is_backend_func(item) and side != "server")


def names_in(item, found):
    if isinstance(item, (tuple, list)):
        if len(item) == 3 and item[0] == "name":
            found.add(item[2])
        for part in item:
            names_in(part, found)
    return found


def unnamed(word, arguments):
    """For calls where nobody knows what the values are called."""
    for part in arguments:
        if part[0] == "named":
            what = f"'{word}' doesn't have names for its values" if word else "only a func's own name knows what its values are called"
            raise NagaError(part[1], f"'{part[2]}=' can't be used here, because {what}. Give the values in order instead.")


def arrange(word, names, needed, arguments):
    """Puts the values with a name in their place, so nothing after this has to know about the names."""
    names = [name.rstrip(".") for name in names]  # see step_aside in link.py
    needed = [name.rstrip(".") for name in needed]
    given = {part[2]: part for part in arguments if part[0] == "named"}
    if not given:
        return
    plain = [part for part in arguments if part[0] != "named"]
    for name, part in given.items():
        if name not in names:
            raise NagaError(part[1], f"'{word}' doesn't have '{name}'. It has {', '.join(names) or 'no values'}.")
        if names.index(name) < len(plain):
            raise NagaError(part[1], f"'{name}' already has a value, because the values without a name are used first.")
    last = max(names.index(name) for name in given)
    for name in names[len(plain) : last + 1]:
        if name in given:
            plain.append(given[name][3])
        elif name in needed:
            raise NagaError(next(iter(given.values()))[1], f"'{word}' needs a value for '{name}' too.")
        else:
            plain.append(Node(("missing", arguments[0][1])))
    arguments[:] = plain


def check(tree, needs_main=True):
    return Checker(tree, needs_main).check()


class Checker:
    def __init__(self, tree, needs_main=True):
        self.needs_main = needs_main
        self.tree = tree
        self.views = {"client": {}, "server": {}}  # what each side sees: name -> import, function or shared variable
        self.scopes = []
        self.side = None
        self.loops = 0
        self.last = False  # inside a finally block?
        self.live = False  # inside a live block?
        self.at_top = False  # in a variable outside a function?
        self.yields = False  # in a function with yield?
        self.streams = {}  # name -> is it a function with yield?
        self.inside = None  # the class that this code is in
        self.drawing = False  # in the draw of a client class?

    @property
    def top(self):
        return self.views["server" if self.side == "server" else "client"]

    @top.setter
    def top(self, names):
        self.views = {"client": names, "server": names}

    def check(self):
        _, _, imports, functions, shared, classes = self.tree
        for item in imports:
            self.import_(item)
        for item in functions:
            self.add_top(item[3], item)
        for item in classes:
            self.add_top(item[3], item)
        for item in classes:
            self.shape(item)
        for item in shared:
            # Checked in order, so each one can only use the ones above it
            _, line, side, name, value = item
            self.side = "client" if side == "client" else "server"
            self.scopes = [{}]
            self.at_top = True
            self.expr(value)
            self.at_top = False
            if side not in PRIVATE:
                self.nobody_visits(value)
            elif self.needs_main and not any(item[3] == "frontend" for item in functions):
                raise NagaError(line, "this program has no page, so it has no visitors. Write let instead of private let.")
            if self.side == "client" and self.calls_server(value):
                raise NagaError(line, "a client let can't call the backend. Set it to null, and load it in func frontend().")
            self.add_top(name, item)
        for item in functions:
            self.function(item)
        for item in classes:
            self.class_(item)
        if not self.needs_main:
            return self.tree
        if not any(item[3] in START for item in functions):
            raise NagaError(1, "this program never starts anything. Write func frontend() { } for a page, or func backend() { } for the terminal.")
        return self.tree

    def calls_server(self, item):
        if not isinstance(item, (tuple, list)):
            return False
        if item[:1] == ("small",):  # this runs later
            return False
        if item[:1] == ("call",) and item[2][0] == "name" and self.top.get(item[2][2], " ")[0] == "fn":
            return True
        return any(self.calls_server(part) for part in item)

    def import_(self, item):
        kind, line, package, alias = item
        if kind == "private":
            if alias in self.top:
                raise NagaError(line, f"'private' is already on line {self.top[alias][1]}. Once is enough.")
            self.top[alias] = item
            return
        if kind == "import_python":
            for part in package.split("."):
                if keyword.iskeyword(part):
                    raise NagaError(line, f"'{part}' is a python word, so it can't be a package.")
        elif package != JS_GLOBALS and not PACKAGE.fullmatch(package):
            raise NagaError(line, f'"{package}" is not an npm package name.')
        self.add_top(alias, item)

    def add_top(self, name, item):
        if name in BUILTINS:
            raise NagaError(item[1], f"'{name}' is a built-in function. Pick another name.")
        side = home(item)
        for view in self.views.values():
            older = view.get(name)
            # The two parts can use the same name, when neither of them sees the other one
            if older and not (side and home(older) and side != home(older) and not is_backend_func(item) and not is_backend_func(older)):
                raise NagaError(item[1], f"'{name}' was already created on line {older[1]}. Pick another name.")
        for where, view in self.views.items():
            if where == side or name not in view:
                view[name] = item

    def function(self, item):
        _, line, self.side, _, parameters, body = item
        self.scopes = [{}]
        self.parameters(parameters, body, line)
        self.yields = yields(body)
        if self.yields and self.side == "server" and (item[3] in START or item[3].startswith(("every.", "test."))):
            raise NagaError(line, "nothing is waiting for the values here, so it can't use yield.")
        self.block(body)
        self.yields = False
        if item[3] in START or item[3].startswith("every."):
            self.nobody_visits(body)

    def nobody_visits(self, item):
        """func backend() and every run by themselves, so there are no variables of a visitor there."""
        if isinstance(item, (tuple, list)):
            if item[:1] == ("name",) and len(item) == 3:
                self.no_visitor(item[2], item[1])
            for part in item:
                self.nobody_visits(part)

    def no_visitor(self, name, line):
        found = self.top.get(name, " ")
        if self.side == "server" and found[0] == "shared" and found[2] in PRIVATE:
            raise NagaError(line, f"every visitor has their own '{name}', and nobody is visiting here. Use it in a func that the page calls.")

    def parameters(self, names, body, line):
        """Creates them in order, so the value after a = can only use the ones before it."""
        first = {item[2]: item[3] for item in body if item[0] == "default"}
        for name in names:
            if name in first:
                self.expr(first[name])
            self.create(name, line)

    # Classes

    def chain(self, item):
        """The class, the one it extends, and so on."""
        while item is not None:
            yield item
            item = self.top[item[4][2]] if item[4] is not None else None

    def member(self, item, name):
        for one in self.chain(item):
            for part in [*one[5], *one[6]]:
                if (part[2] if part[0] == "field" else part[3]) == name:
                    return part
        return None

    def shape(self, item):
        """Checks a class from the outside: what it extends, and its names."""
        _, line, side, name, base, fields, methods = item
        if base is not None:
            seen, above = {name}, item
            while above[4] is not None:
                kind, _, wanted, *more = above[4]
                if kind == "attr":  # a library that isn't imported
                    wanted = f"{wanted[2]}.{more[0]}"
                above = self.top.get(wanted)
                if above is None or above[0] != "class":
                    raise NagaError(base[1], f"'{wanted}' isn't a class, so '{name}' can't extend it.")
                if wanted in seen:
                    raise NagaError(line, f"'{name}' ends up extending itself.")
                seen.add(wanted)
            above = self.top[base[2]]
            if above[2] not in ("both", side):
                raise NagaError(base[1], f"'{base[2]}' belongs to {PLACES[above[2]]}, so '{name}' has to be in {PLACES[above[2]]} too.")
        seen = {}
        for part in [*fields, *methods]:
            word = part[2] if part[0] == "field" else part[3]
            if word in ("constructor", "__init__"):
                raise NagaError(part[1], f"use 'init' instead of '{word}'.")
            if word in RESERVED or word.startswith("__") or keyword.iskeyword(word):
                raise NagaError(part[1], f"'{word}' means something else in Python or JavaScript. Pick another name.")
            if word in seen:
                raise NagaError(part[1], f"'{word}' was already created on line {seen[word]}. Pick another name.")
            seen[word] = part[1]
        if base is None:
            return
        for part in [*fields, *methods]:
            word = part[2] if part[0] == "field" else part[3]
            older = self.member(above, word)
            if older is None:
                continue
            if part[0] == "field" or older[0] == "field":
                raise NagaError(part[1], f"'{base[2]}' already has '{word}', and '{name}' gets everything it has. Pick another name.")
            if word != "init" and not (least(part) <= least(older) and len(part[4]) >= len(older[4])):
                raise NagaError(part[1], f"'{word}' needs {needs(older)}, like the one in '{base[2]}'.")

    def class_(self, item):
        _, _, self.side, _, _, fields, methods = item
        self.inside = item
        for _, _, _, value in fields:
            self.scopes = [{}]
            if value is not None:
                self.expr(value)
        for _, line, _, name, parameters, body in methods:
            self.scopes = [{"self": line}]
            self.parameters(parameters, body, line)
            self.drawing = name == "draw" and self.side == "client"
            self.block(body)
            self.drawing = False
        self.inside = None

    def new(self, item, line, arguments):
        """Checks how many values an object is made with."""
        names, needed = self.fields(item)
        arrange(item[3], names, needed, arguments)
        amount = len(arguments)
        fewest = names.index(needed[-1]) + 1 if needed else 0
        if not fewest <= amount <= len(names):
            wanted = amounts(fewest, len(names))
            has = f" ({', '.join(names)})" if names else ""
            raise NagaError(line, f"'{item[3]}' needs {wanted}{has}, but got {amount}.")

    def fields(self, item):
        """The values that an object is made with, and which of them it can't do without."""
        first = self.member(item, "init")
        if first is not None:
            names = [name.rstrip(".") for name in first[4]]  # see step_aside in link.py
            return names, names[:least(first)]
        fields = [field for one in [*self.chain(item)][::-1] for field in one[5]]
        return [field[2] for field in fields], [field[2] for field in fields if field[3] is None]

    def own_method(self, function, line, arguments, thing="argument"):
        """Checks self.name(...) and super.name(...)."""
        item, name = self.inside, function[3]
        if function[2][2] == "super":
            item = self.top[item[4][2]] if item[4] is not None else None
            found = self.member(item, name)
            if found is None or found[0] != "fn":
                raise NagaError(line, f"'{self.inside[3]}' doesn't extend a class with a func called '{name}'.")
        else:
            found = self.member(item, name)
        if found is not None and found[0] == "fn":
            arrange(name, found[4], found[4][:least(found)], arguments)
            if not fits(found, len(arguments)):
                raise NagaError(line, f"'{name}' needs {needs(found, thing)}, but got {len(arguments)}.")
        else:
            unnamed(name, arguments)

    def is_self(self, item, *names):
        return self.inside is not None and item[0] == "attr" and item[2][0] == "name" and item[2][2] in names

    def cannot_share(self, name, line):
        raise NagaError(line, f"a class for both sides can't use '{name}', because it can only use its own values and other classes "
                              "for both sides. Pass the value in, or move the class into func frontend() or func backend().")

    def is_stream(self, name):
        item = self.top.get(name)
        if item is None or item[0] != "fn":
            return False
        if name not in self.streams or self.streams[name][0] is not item:
            self.streams[name] = item, yields(item[5])
        return self.streams[name][1]

    # Scope

    def create(self, name, line):
        if name in BUILTINS:
            raise NagaError(line, f"'{name}' is a built-in function. Pick another name.")
        if self.inside is not None and name in ("self", "super"):
            raise NagaError(line, f"'{name}' means something else in a class. Pick another name.")
        older = self.top[name][1] if name in self.top and not hidden(self.top[name], self.side) else self.find(name)
        if older is not None:
            raise NagaError(line, f"'{name}' was already created on line {older}. Pick another name, or drop the 'let'.")
        self.scopes[-1][name] = line

    def find(self, name):
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return None

    def block(self, body, name=None, line=None):
        self.scopes.append({})
        if name is not None:
            self.create(name, line)
        for statement in body:
            self.statement(statement)
        self.scopes.pop()

    def loop(self, *args):
        self.loops += 1
        self.block(*args)
        self.loops -= 1

    # Statements

    def statement(self, item):
        kind, line = item[:2]
        if kind == "let":
            self.expr(item[3])
            self.create(item[2], line)
        elif kind == "live":
            if self.side != "client":
                raise NagaError(line, "a live block only works in the frontend.")
            if self.live:
                raise NagaError(line, "a live block can't be inside another one.")
            if self.drawing:
                raise NagaError(line, "draw doesn't need a live block, because it already runs again when something changes.")
            loops, self.loops, self.live = self.loops, 0, True
            self.block(item[2])
            self.loops, self.live = loops, False
        elif kind == "return":
            if self.live:
                raise NagaError(line, "return can't be used inside a live block.")
            if self.last:
                raise NagaError(line, "'return' can't be used in finally, because it would hide a mistake.")
            if item[2] is not None:
                if self.yields:
                    raise NagaError(line, "a function with yield can't return a value. Use yield, or return on its own.")
                self.expr(item[2])
        elif kind == "yield":
            if self.inside is not None:
                raise NagaError(line, "yield doesn't work in a class. Use a func in the backend.")
            if self.side != "server":
                raise NagaError(line, "yield only works in the backend. Use show(x) here.")
            if self.last:
                raise NagaError(line, "'yield' can't be used in finally, because nobody could be waiting anymore.")
            self.expr(item[2])
        elif kind == "if":
            self.expr(item[2])
            self.block(item[3])
            if item[4] is not None:
                self.block(item[4])
        elif kind == "while":
            self.expr(item[2])
            self.loop(item[3])
        elif kind == "for":
            if item[3][0] == "call":
                self.call(item[3], in_for=True)
            else:
                self.expr(item[3])
            self.loop(item[4], item[2], line)
        elif kind == "try":
            self.block(item[2])
            if item[4] is not None:
                self.block(item[4], item[3], line)
            if item[5] is not None:
                loops, last, self.loops, self.last = self.loops, self.last, 0, True
                self.block(item[5])
                self.loops, self.last = loops, last
        elif kind == "assign":
            target = box = item[2]
            while box[0] in ("index", "attr"):
                box = box[2]
            if box[0] == "name" and self.side == "client" and self.find(box[2]) is None:
                if box[2] in self.top and self.top[box[2]][2] in LIVE:
                    raise NagaError(line, f"'{box[2]}' is a {self.top[box[2]][2]} let, so only the backend can change it.")
            if target[0] == "name" and self.find(target[2]) is None:
                name = target[2]
                if name in self.top and self.top[name][0] == "shared":
                    self.expr(target)
                    self.expr(item[3])
                    return
                if name in self.top or name in BUILTINS:
                    raise NagaError(line, f"'{name}' is a function or an import, so it can't be changed.")
                raise NagaError(line, f"'{name}' doesn't exist here. Create it first: let {name} = ...")
            if self.is_self(target, "self"):
                if self.drawing:
                    raise NagaError(line, "draw can't change the object, because every change draws it again. Do it in another func.")
                found = self.member(self.inside, target[3])
                if found is not None and found[0] == "fn":
                    raise NagaError(line, f"'{target[3]}' is a func, so it can't be changed.")
            self.expr(target)
            self.expr(item[3])
        elif kind == "expr":
            self.expr(item[2])
        elif kind in ("break", "continue") and self.last and not self.loops:
            raise NagaError(line, f"'{kind}' can't leave a finally block.")
        elif kind not in ("type", "every", "default") and not self.loops:
            raise NagaError(line, f"'{kind}' only works inside a loop.")

    # Expressions

    def expr(self, item):
        kind, line = item[:2]
        if kind == "name":
            self.name(item[2], line)
        elif kind == "num":
            if float(item[2]) > BIGGEST_NUMBER:
                raise NagaError(line, f"numbers above {BIGGEST_NUMBER} lose accuracy in JavaScript.")
        elif kind == "bin":
            self.expr(item[3])
            self.expr(item[4])
        elif kind == "named":
            self.expr(item[3])
        elif kind == "small":
            self.small(item)
        elif kind == "pick":
            for part in item[2:]:
                self.expr(part)
        elif kind == "comp":
            _, _, value, names, over, test = item
            self.expr(over)
            self.scopes.append({})
            for name in names.split(" "):
                self.create(name, line)
            if test is not None:
                self.expr(test)
            self.expr(value)
            self.scopes.pop()
        elif kind in ("not", "neg", "attr", "mine"):
            box = item[2][2] if item[2][0] == "mine" else item[2]
            if kind == "attr" and self.is_self(("attr", line, box, item[3]), "self") and self.member(self.inside, item[3]) is None:
                raise NagaError(line, f"'{self.inside[3]}' doesn't have '{item[3]}'. Add it at the top of the class: let {item[3]} = null")
            self.expr(item[2])
        elif kind == "slice":
            for part in item[2:]:
                if part is not None:
                    self.expr(part)
        elif kind == "index":
            self.expr(item[2])
            self.expr(item[3])
        elif kind == "list":
            for value in item[2]:
                self.expr(value)
        elif kind == "dict":
            seen = set()
            for key, value in item[2]:
                if type(key) is str:
                    if key in seen:
                        raise NagaError(line, f'the key "{key}" is in this dictionary twice.')
                    seen.add(key)
                else:
                    self.key(key, value)
                self.expr(value)
        elif kind == "call":
            self.call(item)
        elif kind == "tag":
            self.tag(item)

    def key(self, key, value):
        """A key without quotes is a variable. If there is none, the quotes were forgotten."""
        if key[0] == "name":
            name = key[2]
            if self.find(name) is None and (name in BUILTINS or name not in self.top or hidden(self.top[name], self.side)):
                raise NagaError(key[1], KEY_HELP.format(f"'{name}'"))
            if value[0] == "name" and value[2] == name:
                raise NagaError(key[1], f"""this uses what's in '{name}' as the key. For a key called "{name}", write "{name}": {name}.""")
        self.expr(key)

    def small(self, item):
        """x => x * 2. It runs later, so it can do what draw and live can't."""
        _, line, names, around, body = item
        used = names_in(body, set())
        around[:] = sorted(name for name in used if self.find(name) is not None and name != "self" and name not in names)
        drawing, live, self.drawing, self.live = self.drawing, self.live, False, False
        self.scopes.append({})
        for name in names:
            self.create(name, line)
        self.expr(body)
        self.scopes.pop()
        self.drawing, self.live = drawing, live

    def tag(self, item):
        _, line, what, attributes, children = item
        if self.side != "client":
            raise NagaError(line, "a tag makes a part of the page, so it only works in the frontend.")
        seen = set()
        for _, at, name, value in attributes:
            if name in seen:
                raise NagaError(at, f"{name} is in this tag twice.")
            seen.add(name)
            if type(what) is str and name.lower() == "srcdoc":
                raise NagaError(at, "srcdoc could run code from someone's text. Put the tags in the page itself.")
        if type(what) is not str:
            self.object_tag(what, line, seen, children)
        for _, at, name, value in attributes:
            if value[0] == "handler":
                self.handler(value[2], at, name)
            else:
                self.expr(value)
        for child in children:
            self.expr(child)

    def object_tag(self, what, line, given, children):
        """<Card title="Hi"> makes an object, and gives everything inside it to its add."""
        name = f"{what[2][2]}.{what[3]}" if what[0] == "attr" else what[2]
        item = self.top.get(name)
        if item is None or item[0] != "class":
            raise NagaError(line, f"'{name}' isn't a class. Tags that aren't objects start with a small letter.")
        self.name(name, line, making=True)
        names, needed = self.fields(item)
        for word in given:
            if word not in names:
                raise NagaError(line, f"'{name}' doesn't have '{word}'. It has: {', '.join(names) or 'nothing'}.")
        for word in needed:
            if word not in given:
                raise NagaError(line, f"'{name}' needs {word}, like this: <{name} {word}={{...}}>")
        if children:
            add = self.member(item, "add")
            if add is None or add[0] != "fn" or not fits(add, 1):
                raise NagaError(line, f"'{name}' can't have anything inside it, because it has no func add(thing).")

    def handler(self, item, line, name):
        # This code runs later, when someone clicks. So it can do what draw and live can't
        drawing, live, self.drawing, self.live = self.drawing, self.live, False, False
        self.expr(item)
        self.drawing, self.live = drawing, live
        wanted = None
        if item[0] == "name" and self.find(item[2]) is None and self.top[item[2]][0] == "fn":
            wanted = item[2], self.top[item[2]]
        elif self.is_self(self.bare(item), "self"):
            found = self.member(self.inside, item[3])
            wanted = ("self." + item[3], found) if found[0] == "fn" else None
        elif item[0] == "small" and item[2]:
            raise NagaError(line, f"nothing gives this func a value, so write {name}={{() => ...}}.")
        if wanted and least(wanted[1]):
            names = ", ".join(wanted[1][4][:least(wanted[1])])
            raise NagaError(line, f"'{wanted[0]}' needs {needs(wanted[1], 'value')}, so write {name}={{{wanted[0]}({names})}}.")

    def call(self, item, in_for=False):
        _, line, function, arguments = item
        named = [part for part in arguments if part[0] == "named"]
        for i, (_, at, word, _) in enumerate(named):
            if keyword.iskeyword(word) or word in [older[2] for older in named[:i]]:
                raise NagaError(at, f"'{word}=' can't be used here, because it's " + ("a Python word." if keyword.iskeyword(word) else "there twice."))
        name = function[2] if function[0] == "name" and self.find(function[2]) is None else None
        if name in BUILTINS or name not in self.top or self.top[name][0] not in ("fn", "class"):
            if function[0] != "attr":
                unnamed(name.lstrip(".") if name in BUILTINS else None, arguments)
        if name in BUILTINS and name not in self.top:
            sides, fewest, most = BUILTINS[name]
            shown = name.lstrip(".")
            if self.side == "both" and len(sides) == 1:
                raise NagaError(line, f"'{name}' doesn't work in a class for both sides. Move the class into {PLACES[sides[0]]} to use it.")
            if self.side != "both" and self.side not in sides:
                other = {"show": "print(x)", "print": "show(x)"}.get(name)
                fix = f"Use {other} here." if other else f"Only {PLACES[sides[0]]} can use it."
                raise NagaError(line, f"'{name}' doesn't work in {PLACES[self.side]}. {fix}")
            if name == "input" and self.side != "client" and "frontend" in self.top:
                raise NagaError(line, "'input' makes a box on the page, so only the frontend can use it in a program with a page.")
            if not fewest <= len(arguments) <= most:
                amount = "at least " + count(fewest, "argument") if most == 99 else amounts(fewest, most)
                raise NagaError(line, f"'{shown}' needs {amount}, but got {len(arguments)}.")
        elif name in self.top and self.top[name][0] == "fn":
            target = self.top[name]
            if name in START:
                raise NagaError(line, f"{name} runs by itself when the program starts, so nothing can call it.")
            if self.side == "both":
                self.cannot_share(name, line)
            if self.drawing and target[2] == "server":
                raise NagaError(line, "draw can't call the backend, because it runs again and again. "
                                      "Call it in another func, and keep the answer in a variable of the class.")
            if self.side == "server" and target[2] == "client":
                raise NagaError(
                    line, f"'{name}' is in the frontend, so the backend can't call it. Return a value to the frontend instead."
                )
            if self.live and target[2] == "server":
                raise NagaError(line, "a live block can't call the backend, because it runs again and again. Use a live let instead.")
            arrange(name, target[4], target[4][:least(target)], arguments)
            if not fits(target, len(arguments)):
                raise NagaError(line, f"'{name}' needs {needs(target)}, but got {len(arguments)}.")
            if not in_for and self.is_stream(name):
                raise NagaError(line, f"'{name}' gives its values one at a time, so use it in a loop: for x in {name}(...)")
        elif name in self.top and self.top[name][0] == "class":
            self.name(name, line, making=True)
            self.new(self.top[name], line, arguments)
        elif self.is_self(self.bare(function), "self", "super"):
            self.own_method(self.bare(function), line, arguments)
            if function[2][2] != "super":
                self.expr(function)
        else:
            self.expr(function)
        for value in arguments:
            self.expr(value)
        if name == "button" and arguments[1][0] == "name" and self.find(arguments[1][2]) is None:
            # The values after the function are given to it when the button is clicked
            target, given = self.top[arguments[1][2]], len(arguments) - 2
            if target[0] == "fn" and not fits(target, given):
                raise NagaError(line, f"'{target[3]}' needs {needs(target, 'value')}, but this button gives it {given}. "
                                      f'Write it like this: button("Go", {", ".join([target[3], *target[4]])})')
        elif name == "button" and arguments[1][0] == "small" and len(arguments[1][2]) != len(arguments) - 2:
            raise NagaError(line, f"this func needs {count(len(arguments[1][2]), 'value')}, but this button gives it {len(arguments) - 2}.")
        elif name == "button" and self.is_self(self.bare(arguments[1]), "self"):
            self.own_method(self.bare(arguments[1]), line, arguments[2:], "value")

    def bare(self, item):
        # The same without the check that private programs add
        return ("attr", item[1], item[2][2], item[3]) if item[0] == "attr" and item[2][0] == "mine" else item

    def name(self, name, line, making=False):
        if self.find(name) is not None:
            return
        if self.inside is not None and name == "super":
            raise NagaError(line, "super only works like this: super.init(...)")
        if name in BUILTINS:
            raise NagaError(line, f"'{name}' is a built-in function, so it can only be called: {name}(...)")
        item = self.top.get(name)
        if item is None:
            if name in SPARE:
                raise NagaError(line, f"'{name}' is a built-in function, so it can only be called: {name}(...)")
            if name in HABITS:
                raise NagaError(line, f"'{name}' doesn't exist in Naga. Use {HABITS[name]}.")
            raise NagaError(line, f"'{name}' doesn't exist here. Check the spelling, or create it with let.")
        if name in START:
            raise NagaError(line, f"{name} runs by itself when the program starts, so nothing can call it.")
        if item[0] == "class":
            if not making:
                raise NagaError(line, f"'{name}' is a class, so make an object with it: {name}(...)")
            if item[2] not in ("both", self.side):
                if self.side == "both":
                    self.cannot_share(name, line)
                raise NagaError(line, f"'{name}' belongs to {PLACES[item[2]]}, so {PLACES[self.side]} can't use it. "
                                      "A class outside func frontend() and func backend() works on both sides.")
            return
        if self.side == "both":
            self.cannot_share(name, line)
        if item[0] == "shared" and item[2] in LIVE:
            if self.at_top and self.side == "client":
                raise NagaError(line, f"a client let can't use '{name}', because the page doesn't have it yet. Use it in func frontend().")
            return
        if item[0] == "shared" and item[2] != self.side:
            if item[2] == "private" and self.side == "server":
                return
            if item[2] == "private":
                raise NagaError(line, f"'{name}' is only for the backend. To show it on the page, write: private live let {name}")
            fix = "Return it from a func in the backend instead." if self.side == "client" else "Pass the value in instead."
            raise NagaError(line, f"'{name}' belongs to {PLACES[item[2]]}, so {PLACES[self.side]} can't use it. {fix}")
        if item[0] == "fn" and item[2] == "client" and self.side == "server":
            raise NagaError(line, f"'{name}' is in the frontend, so the backend can't pass it around. Return a value to the frontend instead.")
        if item[0] == "import_python" and self.side == "client":
            raise NagaError(
                line,
                f"'{name}' is a python import, so the frontend can't use it.\n"
                "Put that code in a func in the backend, and call it from here.",
            )
        if item[0] == "import_js" and self.side == "server":
            raise NagaError(
                line,
                f"'{name}' is a js import, so the backend can't use it.\n"
                "Put that code in a func in the frontend, and give it the values it needs.",
            )
        if self.is_stream(name):
            raise NagaError(line, f"'{name}' gives its values one at a time, so use it in a loop: for x in {name}(...)")
