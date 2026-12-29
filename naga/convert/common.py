# The parts both converters share
import re
from decimal import Decimal

from naga.builtins import BUILTINS
from naga.checker import BIGGEST_NUMBER
from naga.lexer import KEYWORDS

RESERVED = KEYWORDS | set(BUILTINS)


class ConvertError(Exception):
    def __init__(self, problems):
        lines = [f"line {line}: {message}" if line else message for line, message in problems]
        super().__init__("can't convert this yet:\n  " + "\n  ".join(lines))
        self.problems = problems


class Unsupported(Exception):
    def __init__(self, line, message):
        super().__init__(message)
        self.problem = (line, message)


def name(text):
    return ("name", 0, text)


def text(value):
    return ("str", 0, value)


def call(function, *arguments):
    return ("call", 0, function, list(arguments))


def assign(target, value):
    return ("assign", 0, target, value)


def negate(value):
    return value[2] if value[0] == "not" else ("not", 0, value)


def mentions(item, wanted):
    if not isinstance(item, (tuple, list)):
        return False
    if len(item) == 3 and item[0] == "name" and item[2] == wanted:
        return True
    return any(mentions(part, wanted) for part in item)


def assigns(body, wanted):
    # Is the variable given a new value anywhere in these statements?
    if not isinstance(body, (tuple, list)):
        return False
    if len(body) == 4 and body[0] == "assign" and body[2][0] == "name" and body[2][2] == wanted:
        return True
    return any(assigns(part, wanted) for part in body)


def place(body, wanted, strict=False):
    """Finds the best place to create a variable that Python (or var) makes for a whole function.

    Turns its first "x = 1" into "let x = 1" when every use comes after that, in the same block or
    deeper. Otherwise it adds "let x = null" before the first use. strict means only the first way is
    allowed: used inside loops, where a new null each time round would lose the old value.
    """
    used = [i for i, item in enumerate(body) if mentions(item, wanted)]
    if not used:
        return True
    first = body[used[0]]
    if first[0] == "assign" and first[2] == name(wanted) and not mentions(first[3], wanted):
        body[used[0]] = ("let", first[1], wanted, first[3])
        return True
    if len(used) == 1 and first[0] in ("if", "while", "for", "try"):
        blocks = {"if": (3, 4), "while": (3,), "for": (4,), "try": (2, 4, 5)}[first[0]]
        header = [part for i, part in enumerate(first) if i > 1 and i not in blocks]
        inside = [first[i] for i in blocks if first[i] and mentions(first[i], wanted)]
        if not mentions(header, wanted) and len(inside) == 1:
            if place(inside[0], wanted, strict or first[0] in ("while", "for")):
                return True
    if strict:
        return False
    body.insert(used[0], ("let", 0, wanted, ("null", 0)))
    return True


class Lowerer:
    """Turns one function at a time into Naga statements.

    Some expressions need extra statements first (x = a if b else c). Those are added to self.out
    before the statement that needs them, and all() keeps everything running in the original order.
    """

    def __init__(self):
        self.out = []
        self.taken = set()  # every Naga name used so far in this function, plus the top-level ones
        self.top = set()
        self.ever = set()
        self.notes = {}
        self.problems = []
        self.imports = {}  # (kind, package) -> name

    def note(self, line, message):
        self.notes.setdefault(message, []).append(line)

    def note_list(self):
        return [
            f"{message} (line {', '.join(map(str, sorted(set(lines))))})" if any(lines) else message
            for message, lines in self.notes.items()
        ]

    def fresh(self, wanted):
        # A Naga name close to the wanted one that nothing else uses
        wanted = "".join(c if c.isascii() and (c.isalnum() or c == "_") else "_" for c in wanted) or "x"
        if wanted[0].isdigit():
            wanted = "_" + wanted
        result, number = wanted, 2
        while result in RESERVED or result in self.taken or result in self.top:
            result = f"{wanted}{number}"
            number += 1
        self.taken.add(result)
        self.ever.add(result)
        return result

    def fresh_top(self, wanted):
        # Like fresh, but also different from every name in the functions already done
        taken, self.taken = self.taken, self.taken | self.ever
        result = self.fresh(wanted)
        self.taken = taken
        self.top.add(result)
        return result

    def use(self, kind, package, wanted):
        # Adds an import the first time it's needed
        key = (kind, package)
        if key not in self.imports:
            self.imports[key] = self.fresh_top(wanted)
        return name(self.imports[key])

    def import_nodes(self):
        return [(kind, 0, package, alias) for (kind, package), alias in self.imports.items()]

    def attr(self, box, key, line):
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise Unsupported(line, f"the name '{key}' has letters or symbols that Naga names can't use.")
        return ("attr", 0, box, key)

    def number(self, value, line):
        if value != value or abs(value) > BIGGEST_NUMBER:
            raise Unsupported(line, "this number is too big to be exact in JavaScript.")
        whole = isinstance(value, int) or value.is_integer()
        return ("num", 0, str(int(value)) if whole else format(Decimal(repr(value)), "f"))

    def string(self, value, line):
        # Colours for the terminal are fine
        if any(ord(c) < 32 and c not in "\n\t" for c in re.sub(r"\x1b\[[\d;]*m", "", value)) or any(0xD800 <= ord(c) < 0xE000 for c in value):
            raise Unsupported(line, "this text has a control character that Naga can't write.")
        return text(value)

    def capture(self, work, *arguments):
        # Runs some lowering, and gives back its statements separately
        outer, self.out = self.out, []
        try:
            result = work(*arguments)
            return self.out, result
        finally:
            self.out = outer

    def keep(self, value, wanted="kept"):
        # Stores a value in a new variable, unless it's already simple
        if value[0] in ("name", "num", "str", "bool", "null"):
            return value
        kept = self.fresh(wanted)
        self.out.append(("let", 0, kept, value))
        return name(kept)

    def all(self, items):
        """Lowers several expressions, left to right.

        If a later one needs statements first, the earlier ones are stored before those run.
        """
        results = []
        for item in items:
            before, value = self.capture(self.expr, item)
            if before:
                for i, result in enumerate(results):
                    if result[0] == "name" and assigns(before, result[2]) or result[0] not in (
                        "name", "num", "str", "bool", "null",
                    ):  # fmt: skip
                        kept = self.fresh("kept")
                        self.out.append(("let", 0, kept, result))
                        results[i] = name(kept)
                self.out += before
            results.append(value)
        return results

    def logic(self, word, left, right):
        # left and right are ready to lower. The right side must only run when it's needed
        first = self.expr(left)
        before, second = self.capture(self.expr, right)
        if not before:
            return ("bin", 0, word, first, second)
        result = name(self.fresh("result"))
        self.out.append(("let", 0, result[2], first))
        test = result if word == "and" else ("not", 0, result)
        self.out.append(("if", 0, test, [*before, assign(result, second)], None))
        return result

    def choose(self, condition, yes, no):
        # x if c else y, and c ? x : y
        test = self.expr(condition)
        yes_before, yes_value = self.capture(self.expr, yes)
        no_before, no_value = self.capture(self.expr, no)
        if not yes_before and not no_before:
            return ("pick", 0, test, yes_value, no_value)
        result = name(self.fresh("result"))
        self.out.append(("let", 0, result[2], ("null", 0)))
        self.out.append(
            ("if", 0, test, [*yes_before, assign(result, yes_value)], [*no_before, assign(result, no_value)])
        )
        return result

    def while_(self, condition, body):
        # body is a list of Naga statements that are already lowered
        before, test = self.capture(self.expr, condition)
        if before:
            body = [*before, ("if", 0, negate(test), [("break", 0)], None), *body]
            test = ("bool", 0, True)
        self.out.append(("while", 0, test, body))

    def comments_of(self, item):
        return []

    def statements(self, body):
        # One bad statement doesn't stop the rest, so every problem is reported at once
        for item in body:
            self.out += [("comment", 0, line) for line in self.comments_of(item)]
            try:
                self.statement(item)
            except Unsupported as problem:
                self.problems.append(problem.problem)

    def block(self, body):
        return self.capture(self.statements, body)[0]

    def fill(self, line, function, parameters, positional, keywords, lower):
        """Puts call arguments in order, using default values for the missing ones."""
        names = [parameter for parameter, _ in parameters]
        if len(positional) > len(names):
            raise Unsupported(line, f"'{function}' is given too many arguments.")
        given = dict(zip(names, positional))
        order = list(given)
        for key, value in keywords:
            if key not in names or key in given:
                raise Unsupported(line, f"'{function}' has no free parameter called '{key}'.")
            given[key] = value
            order.append(key)
        values = dict(zip(order, self.all([given[key] for key in order])))
        for parameter, default in parameters:
            if parameter not in values:
                if default is None:
                    raise Unsupported(line, f"'{function}' needs a value for '{parameter}'.")
                values[parameter] = lower(default)
        return [values[parameter] for parameter in names]
