# The shell: type Naga one piece at a time, like Python's own shell
#
# It runs server code, because there's no page here. Variables last until you leave
import json
import os
import sys

from naga import __version__
from naga.checker import Checker
from naga.errors import NagaError
from naga.lexer import lex
from naga.link import Linker
from naga.parser import Parser
from naga.runtime import PYTHON
from naga.write_python import block, class_, expr, function, mangle

HELP = """Type Naga and press Enter. A line that isn't finished yet, like one ending in {, continues on the next one.

  2 + 3                         shows the answer
  let name = "Ana"              variables stay until you leave
  fn double(x) { return x * 2 }
  class Dog { let name }        then: Dog("Rex")
  import python math            any Python package
  import naga files             Naga's own: ai, files, internet, accounts
  run app.naga                  runs a whole program
  exit                          leaves (or press Ctrl+C twice)"""


class Unfinished(Exception):
    pass


class Shell:
    def __init__(self, folder="."):
        self.space = {"__name__": "naga_shell"}
        exec(compile(PYTHON, "helpers.py", "exec"), self.space)
        self.linker = Linker(folder)
        self.loaded = set()  # library parts that already ran
        self.imports = []  # the libraries imported so far
        self.top = {}  # name -> its part of the tree

    def read(self, text, last=False):
        """Splits what was typed into (tree part, is it a statement). last means no more lines are coming."""
        parser = Parser(lex(text), self.top)
        parts = []
        try:
            while parser.now.kind != "end":
                if parser.is_at("import"):
                    parts.append((parser.import_(), False))
                elif parser.is_at("fn"):
                    # fn on its own means server fn here
                    side = type(parser.now)("keyword", "server", parser.now.line)
                    parts.append((parser.function(side), False))
                elif parser.is_class():
                    parts.append((parser.class_("both", parser.now.line), False))
                elif parser.is_word("live", "let") or parser.is_word("saved", "let"):
                    parser.next()  # with no page, it's the same as let
                    parts += [(item, True) for item in parser.statement()]
                elif parser.is_at("server", "client"):
                    side = parser.next()
                    if side.text == "client":
                        raise NagaError(side.line, "the shell has no page, so client code needs a .naga file.")
                    if parser.is_at("let"):
                        parts += [(item, True) for item in parser.statement()]
                    elif parser.is_class():
                        parts.append((parser.class_(side.text, side.line), False))
                    else:
                        parts.append((parser.function(side), False))
                else:
                    parts += [(item, True) for item in parser.statement()]
        except NagaError:
            if parser.now.kind == "end" and not last:
                raise Unfinished from None
            raise
        return parts

    def run(self, text, last=False):
        for part, is_statement in self.read(text, last):
            self.one(part, is_statement)

    def one(self, part, is_statement):
        kind, line = part[:2]
        if kind == "yield":
            raise NagaError(line, "yield only works inside a function.")
        if kind == "return":
            raise NagaError(line, "return only works inside a function.")
        if kind == "let":
            # A let here can be used by every function, and typing it again replaces it
            part, is_statement = ("shared", line, "server", part[2], part[3]), False
        if kind == "import_js":
            raise NagaError(line, "the shell has no page, so npm packages need a .naga file.")

        imports = [item for item in self.imports if kind != "import_naga" or item[3] != part[3]]
        if kind == "import_naga":
            imports.append(part)
        # A statement is checked as if it were inside a function
        whole = ("fn", line, "server", " ", [], [part]) if is_statement else part
        lists = [[*imports], [], [], []]
        lists[0 if kind.startswith("import") else {"fn": 1, "shared": 2, "class": 3}[whole[0]]] += [whole] if kind != "import_naga" else []
        linked = self.linker.link(("program", 1, *lists))

        library_parts = [x for _, inside in self.linker.libraries.values() for group in inside[2:] for x in group]
        checker = Checker(("program", 1, [], [], [], []))
        checker.side = "server"
        checker.top = {item[3]: item for item in library_parts} | self.top
        new = next((item for group in linked[2:] for item in group), None)
        if new:
            if not is_statement:
                checker.top.pop(new[3], None)
            self.check(checker, new)
        self.load(library_parts)
        self.imports = imports
        if kind == "import_naga":
            self.top.pop(part[3], None)
        if new is None:
            return
        if is_statement:
            self.statement(new[5][0])
            return
        self.execute(new)
        self.top[new[3]] = new

    def check(self, checker, item):
        if item[0] == "fn":
            if item[3] != " ":
                checker.add_top(item[3], item)
            checker.function(item)
        elif item[0] == "class":
            checker.add_top(item[3], item)
            checker.shape(item)
            checker.class_(item)
        elif item[0] == "shared":
            checker.scopes = [{}]
            checker.expr(item[4])
            checker.add_top(item[3], item)
        else:
            checker.import_(item)

    def load(self, parts):
        for item in parts:
            if item[3] not in self.loaded and item[0] != "import_js" and item[2] != "client":
                self.execute(item, {x[3] for x in parts if x[0] == "shared"})
                self.loaded.add(item[3])

    def execute(self, item, shared=None):
        if item[0] == "import_python":
            text = f"import {item[2]} as {mangle(item[3])}"
        elif item[0] == "fn":
            names = shared if shared is not None else {name for name, x in self.top.items() if x[0] == "shared"}
            text = "\n".join(function(item, names))
        elif item[0] == "class":
            text = "\n".join(class_(item, {name for name, x in self.top.items() if x[0] == "shared"} | (shared or set())))
        else:
            text = f"{mangle(item[3])} = {expr(item[4])}"
        exec(compile(text, "<shell>", "exec"), self.space)

    def statement(self, item):
        if item[0] == "expr":
            value = eval(compile(expr(item[2]), "<shell>", "eval"), self.space)
            if value is not None:
                print(json.dumps(value, ensure_ascii=False) if type(value) is str else self.space["_str"](value))
            return
        exec(compile("\n".join(block([item], 0)), "<shell>", "exec"), self.space)


def attempt(shell, text, last=False):
    """Runs what was typed. Gives back False if it needs another line."""
    try:
        shell.run(text, last)
    except Unfinished:
        return False
    except NagaError as problem:
        print(problem.message if problem.line == 1 else problem)
    except RecursionError:
        print("error: a function keeps calling itself")
    except Exception as problem:
        print(f"error: {shell.space['_message'](problem)}")
    return True


def shell():
    from naga.main import main, read_settings, use_environment

    use_environment(".")
    read_settings(".")
    sys.path.insert(0, os.getcwd())
    current = Shell()
    typing = sys.stdin.isatty()
    if typing:
        print(f"Naga {__version__}. Type help for help, or exit to leave.")
        try:
            import readline  # noqa: F401, the up arrow brings back older lines
        except ImportError:
            pass  # Windows does that by itself
    waiting = ""
    tired = False  # was the last thing Ctrl+C?
    while True:
        try:
            line = input(("...   " if waiting else "naga> ") if typing else "")
        except EOFError:
            if waiting:
                attempt(current, waiting, True)
            if typing:
                print()
            return 0
        except KeyboardInterrupt:
            print()
            if tired:
                return 0
            waiting, tired = "", True
            continue
        tired = False
        word = line.strip()
        if not waiting:
            if word in ("exit", "quit", "exit()", "quit()"):
                return 0
            if word == "help":
                print(HELP)
                continue
            if word.startswith("run ") and word.endswith(".naga"):
                try:
                    main(["run", word[4:].strip().strip("\"'")])
                except (SystemExit, KeyboardInterrupt) as problem:
                    print(problem)
                continue
        if waiting and not word and typing:
            # An empty line means there's no more coming, so show what's wrong
            attempt(current, waiting, True)
            waiting = ""
            continue
        text = waiting + line + "\n"
        try:
            waiting = "" if attempt(current, text) else text
        except KeyboardInterrupt:
            print("stopped")
            waiting = ""

