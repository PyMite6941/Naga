# Stage 5: finds mistakes in the tree before anything is written
import keyword
import re

from naga.builtins import BUILTINS, JS_GLOBALS
from naga.errors import NagaError

PACKAGE = re.compile(r"(@[\w.-]+/)?[\w][\w.-]*(@[\w.^~-]+)?(/[\w.-]+)*", re.ASCII)
# Words from Python and JavaScript, and what to write instead
HABITS = {
    "True": "true", "False": "false", "None": "null", "undefined": "null",
    "throw": "fail(message)", "raise": "fail(message)", "console": "show(x) or print(x)", "alert": "show(x)", "append": "push(list, x)", "int": "import python builtins",
}  # fmt: skip
BIGGEST_NUMBER = 9_007_199_254_740_991


def count(number, thing):
    return f"{number} {thing}" if number == 1 else f"{number} {thing}s"


# The shared variables that every page can see
LIVE = ("live", "saved")


def yields(body):
    """Does this function give its values one at a time?"""
    return any(item[0] == "yield" or any(type(part) is list and yields(part) for part in item[2:]) for item in body if type(item) is tuple)


def check(tree, needs_main=True):
    return Checker(tree, needs_main).check()


class Checker:
    def __init__(self, tree, needs_main=True):
        self.needs_main = needs_main
        self.tree = tree
        self.top = {}  # name -> import, function or shared variable
        self.scopes = []
        self.side = None
        self.loops = 0
        self.live = False  # inside a live block?
        self.at_top = False  # in a variable outside a function?
        self.yields = False  # in a function with yield?
        self.streams = {}  # name -> is it a function with yield?

    def check(self):
        _, _, imports, functions, shared = self.tree
        for item in imports:
            self.import_(item)
        for item in functions:
            self.add_top(item[3], item)
        for item in shared:
            # Checked in order, so each one can only use the ones above it
            _, line, side, name, value = item
            self.side = "client" if side == "client" else "server"
            self.scopes = [{}]
            self.at_top = True
            self.expr(value)
            self.at_top = False
            if self.side == "client" and self.calls_server(value):
                raise NagaError(line, "a client let can't call a server fn. Set it to null, and load it in main.")
            self.add_top(name, item)
        for item in functions:
            self.function(item)
        if not self.needs_main:
            return self.tree
        main = self.top.get("main")
        if main is None or main[0] != "fn":
            raise NagaError(1, "every program needs a 'client fn main()' for a page, or a 'server fn main()' for the terminal.")
        if main[4]:
            raise NagaError(main[1], "main can't have parameters, because nothing calls it with values.")
        return self.tree

    def calls_server(self, item):
        if not isinstance(item, (tuple, list)):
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
        if name in self.top:
            raise NagaError(item[1], f"'{name}' was already created on line {self.top[name][1]}. Pick another name.")
        self.top[name] = item

    def function(self, item):
        _, line, self.side, _, parameters, body = item
        self.scopes = [{}]
        for name in parameters:
            self.create(name, line)
        self.yields = yields(body)
        if self.yields and self.side == "server" and (item[3] == "main" or item[3].startswith("every.")):
            raise NagaError(line, "nothing is waiting for the values here, so it can't use yield.")
        self.block(body)
        self.yields = False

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
        older = self.top[name][1] if name in self.top else self.find(name)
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
                raise NagaError(line, "a live block only works in a client fn.")
            if self.live:
                raise NagaError(line, "a live block can't be inside another one.")
            loops, self.loops, self.live = self.loops, 0, True
            self.block(item[2])
            self.loops, self.live = loops, False
        elif kind == "return":
            if self.live:
                raise NagaError(line, "return can't be used inside a live block.")
            if item[2] is not None:
                if self.yields:
                    raise NagaError(line, "a function with yield can't return a value. Use yield, or return on its own.")
                self.expr(item[2])
        elif kind == "yield":
            if self.side != "server":
                raise NagaError(line, "yield only works in a server fn. Use show(x) here.")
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
            self.block(item[4], item[3], line)
        elif kind == "assign":
            target = box = item[2]
            while box[0] in ("index", "attr"):
                box = box[2]
            if box[0] == "name" and self.side == "client" and self.find(box[2]) is None:
                if box[2] in self.top and self.top[box[2]][2] in LIVE:
                    raise NagaError(line, f"'{box[2]}' is a {self.top[box[2]][2]} let, so only a server fn can change it.")
            if target[0] == "name" and self.find(target[2]) is None:
                name = target[2]
                if name in self.top and self.top[name][0] == "shared":
                    self.expr(target)
                    self.expr(item[3])
                    return
                if name in self.top or name in BUILTINS:
                    raise NagaError(line, f"'{name}' is a function or an import, so it can't be changed.")
                raise NagaError(line, f"'{name}' doesn't exist here. Create it first: let {name} = ...")
            self.expr(target)
            self.expr(item[3])
        elif kind == "expr":
            self.expr(item[2])
        elif kind not in ("type", "every") and not self.loops:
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
        elif kind in ("not", "neg", "attr"):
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
                if key in seen:
                    raise NagaError(line, f'the key "{key}" is in this dictionary twice.')
                seen.add(key)
                self.expr(value)
        elif kind == "call":
            self.call(item)

    def call(self, item, in_for=False):
        _, line, function, arguments = item
        name = function[2] if function[0] == "name" and self.find(function[2]) is None else None
        if name in BUILTINS and name not in self.top:
            sides, least, most = BUILTINS[name]
            if self.side not in sides:
                other = {"show": "print(x)", "print": "show(x)"}.get(name)
                fix = f"Use {other} here." if other else f"Only a {sides[0]} fn can use it."
                raise NagaError(line, f"'{name}' doesn't work in a {self.side} fn. {fix}")
            if not least <= len(arguments) <= most:
                amount = count(least, "argument") if least == most else f"{least} to {most} arguments"
                raise NagaError(line, f"'{name}' needs {amount}, but got {len(arguments)}.")
        elif name in self.top and self.top[name][0] == "fn":
            target = self.top[name]
            if self.side == "server" and target[2] == "client":
                raise NagaError(
                    line, f"'{name}' is a client fn, so a server fn can't call it. Return a value to the client instead."
                )
            if self.live and target[2] == "server":
                raise NagaError(line, "a live block can't call a server fn, because it runs again and again. Use a live let instead.")
            if len(arguments) != len(target[4]):
                raise NagaError(line, f"'{name}' needs {count(len(target[4]), 'argument')}, but got {len(arguments)}.")
            if not in_for and self.is_stream(name):
                raise NagaError(line, f"'{name}' gives its values one at a time, so use it in a loop: for x in {name}(...)")
        else:
            self.expr(function)
        for value in arguments:
            self.expr(value)
        if name == "button" and arguments[1][0] == "name" and self.find(arguments[1][2]) is None:
            # The values after the function are given to it when the button is clicked
            target, given = self.top[arguments[1][2]], len(arguments) - 2
            if target[0] == "fn" and given != len(target[4]):
                wanted = count(len(target[4]), "value")
                raise NagaError(line, f"'{target[3]}' needs {wanted}, but this button gives it {given}. "
                                      f'Add them after the function: button("Go", {", ".join([target[3], *target[4]])})')

    def name(self, name, line):
        if self.find(name) is not None:
            return
        if name in BUILTINS:
            raise NagaError(line, f"'{name}' is a built-in function, so it can only be called: {name}(...)")
        item = self.top.get(name)
        if item is None:
            if name in HABITS:
                raise NagaError(line, f"'{name}' doesn't exist in Naga. Use {HABITS[name]}.")
            raise NagaError(line, f"'{name}' doesn't exist here. Check the spelling, or create it with let.")
        if item[0] == "shared" and item[2] in LIVE:
            if self.at_top and self.side == "client":
                raise NagaError(line, f"a client let can't use '{name}', because the page doesn't have it yet. Use it in main.")
            return
        if item[0] == "shared" and item[2] != self.side:
            raise NagaError(line, f"'{name}' is a {item[2]} let, so a {self.side} fn can't use it. Pass the value in instead.")
        if item[0] == "fn" and item[2] != self.side:
            fix = "Wrap it in a client fn first." if self.side == "client" else "Return a value to the client instead."
            raise NagaError(line, f"'{name}' is a {item[2]} fn, so a {self.side} fn can't pass it around. {fix}")
        if item[0] == "import_python" and self.side == "client":
            raise NagaError(
                line,
                f"'{name}' is a python import, so a client fn can't use it.\n"
                "Put that code in a server fn and call it from here.",
            )
        if item[0] == "import_js" and self.side == "server":
            raise NagaError(
                line,
                f"'{name}' is a js import, so a server fn can't use it.\n"
                "Put that code in a client fn, and give it the values it needs.",
            )
        if self.is_stream(name):
            raise NagaError(line, f"'{name}' gives its values one at a time, so use it in a loop: for x in {name}(...)")
