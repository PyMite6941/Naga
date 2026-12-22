# Stage 2: tokens -> tree
# One function per grammar rule in COMPILER.md. Every node is (kind, line, ...)
from naga.errors import NagaError

# Python refuses very deeply nested brackets, so Naga stops well before that
MAX_DEPTH = 80
MAX_NESTING = 40
MAX_BLOCKS = 18

COMPARE = ("==", "!=", "<", ">", "<=", ">=")
CHANGE = ("+=", "-=", "*=", "/=")

# Words from Python and JavaScript, and what to write instead
HABITS = {
    "def": "'server fn' or 'client fn'",
    "function": "'server fn' or 'client fn'",
    "async": "'server fn' or 'client fn'. Naga waits for you",
    "const": "'let'",
    "var": "'let'",
    "from": "'import python package' and then package.name",
}


def has_call(item):
    if isinstance(item, (tuple, list)):
        return item[:1] == ("call",) or any(has_call(part) for part in item)
    return False


class Node(tuple):
    # A tuple that remembers how deep it is
    depth = 1


def node(kind, line, *parts):
    result = Node((kind, line, *parts))
    children = [part for part in parts if isinstance(part, Node)]
    for part in parts:
        if type(part) is list:
            for item in part:
                children += [item] if isinstance(item, Node) else [x for x in item if isinstance(x, Node)]
    result.depth = 1 + max((child.depth for child in children), default=0)
    if result.depth > MAX_DEPTH:
        raise NagaError(line, "this expression is too long. Split it up using let.")
    return result


def parse(tokens):
    return Parser(tokens).program()


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0
        self.inside = 0  # how many ( [ or dictionary { are open
        self.nesting = 0
        self.blocks = 0

    # Helpers

    @property
    def now(self):
        return self.tokens[self.position]

    def next(self):
        token = self.now
        if token.kind != "end":
            self.position += 1
        return token

    def is_at(self, *texts):
        return self.now.kind in ("keyword", "symbol") and self.now.text in texts

    def continues(self, *texts):
        # The new line rule: a symbol only continues an expression on the same line, or inside brackets
        if not self.is_at(*texts):
            return False
        return self.inside > 0 or self.now.line == self.tokens[self.position - 1].line

    def take(self, text):
        if self.is_at(text):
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

    def check_habit(self):
        # Only a mistake when another word follows: "def add", but not "def = 1"
        after = self.tokens[min(self.position + 1, len(self.tokens) - 1)]
        if self.now.kind == "name" and self.now.text in HABITS and after.kind in ("name", "keyword"):
            raise NagaError(self.now.line, f"use {HABITS[self.now.text]} instead of '{self.now.text}'.")

    # Programs

    def program(self):
        imports, functions = [], []
        while self.now.kind != "end":
            if self.is_at("import"):
                imports.append(self.import_())
            elif self.is_at("server", "client"):
                functions.append(self.function())
            else:
                self.check_habit()
                raise NagaError(
                    self.now.line,
                    f"expected an import, 'server fn' or 'client fn', but found {self.found()}. "
                    "All other code goes inside a function.",
                )
        return ("program", 1, imports, functions)

    def import_(self):
        line = self.next().line
        if self.take("python"):
            path = [self.need_name("a python package name")]
            while self.take("."):
                path.append(self.need_name("a python package name"))
            if self.take("as"):
                alias = self.need_name("a name for the import")
            elif len(path) > 1:
                raise NagaError(line, f"add a short name: import python {'.'.join(path)} as {path[-1]}")
            else:
                alias = path[0]
            return ("import_python", line, ".".join(path), alias)
        if self.take("js"):
            if self.now.kind != "str":
                raise NagaError(line, f"expected a package in quotes, but found {self.found()}.")
            package = self.next().text
            self.need("as", "after the package")
            return ("import_js", line, package, self.need_name("a name for the import"))
        raise NagaError(line, "expected 'python' or 'js' after import.")

    def function(self):
        side = self.next()
        self.need("fn", f"after '{side.text}'")
        name = self.need_name("a function name")
        self.need("(", "after the function name")
        parameters = []
        while not self.is_at(")"):
            parameters.append(self.need_name("a parameter name"))
            if not self.take(","):
                break
        self.need(")", "after the parameters")
        return ("fn", side.line, side.text, name, parameters, self.block())

    # Statements

    def block(self):
        if self.is_at(":"):
            raise NagaError(self.now.line, "blocks go inside { } instead of after a ':'.")
        opening = self.need("{", "to start a block")
        self.blocks += 1
        if self.blocks > MAX_BLOCKS:
            raise NagaError(opening.line, "too many blocks inside each other. Move some code into a function.")
        statements = []
        while not self.is_at("}"):
            if self.now.kind == "end":
                raise NagaError(opening.line, "this '{' is never closed. Add a '}'.")
            statements.append(self.statement())
        self.next()
        self.blocks -= 1
        return statements

    def statement(self):
        line = self.now.line
        self.check_habit()
        if self.take("let"):
            name = self.need_name("a variable name")
            self.need("=", f"after 'let {name}'")
            return ("let", line, name, self.expr())
        if self.take("return"):
            has_value = self.now.line == line and self.now.kind != "end" and not self.is_at("}")
            return ("return", line, self.expr() if has_value else None)
        if self.is_at("if"):
            return self.if_()
        if self.take("while"):
            return ("while", line, self.expr(), self.block())
        if self.take("for"):
            name = self.need_name("a variable name")
            self.need("in", f"after 'for {name}'")
            return ("for", line, name, self.expr(), self.block())
        if self.take("break"):
            return ("break", line)
        if self.take("continue"):
            return ("continue", line)

        value = self.expr()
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
        return ("expr", line, value)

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
        result = self.or_()
        self.nesting -= 1
        return result

    def or_(self):
        left = self.and_()
        while self.is_at("or"):
            line = self.next().line
            left = node("bin", line, "or", left, self.and_())
        return left

    def and_(self):
        left = self.not_()
        while self.is_at("and"):
            line = self.next().line
            left = node("bin", line, "and", left, self.not_())
        return left

    def not_(self):
        lines = []
        while self.is_at("not"):
            lines.append(self.next().line)
        value = self.compare()
        for line in reversed(lines):
            value = node("not", line, value)
        return value

    def compare(self):
        left = self.add()
        if self.is_at("in") or self.is_at("not") and self.continues("not"):
            line = self.now.line
            is_not = self.take("not")
            self.need("in", "after 'not'")
            left = node("bin", line, "in", left, self.add())
            return node("not", line, left) if is_not else left
        if self.continues(*COMPARE):
            symbol = self.next()
            left = node("bin", symbol.line, symbol.text, left, self.add())
            if self.continues(*COMPARE):
                raise NagaError(self.now.line, "comparisons can't be chained. Use 'and': a < b and b < c.")
        return left

    def add(self):
        left = self.multiply()
        while self.continues("+", "-"):
            symbol = self.next()
            left = node("bin", symbol.line, symbol.text, left, self.multiply())
        return left

    def multiply(self):
        left = self.minus()
        while self.continues("*", "/", "//", "%"):
            symbol = self.next()
            left = node("bin", symbol.line, symbol.text, left, self.minus())
        return left

    def minus(self):
        lines = []
        while self.is_at("-"):
            lines.append(self.next().line)
        value = self.postfix()
        for line in reversed(lines):
            value = node("neg", line, value)
        return value

    def postfix(self):
        value = self.atom()
        while self.continues("(", "[", "."):
            symbol = self.next()
            if symbol.text == "(":
                value = node("call", symbol.line, value, self.values(")"))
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

    def values(self, closing):
        self.inside += 1
        items = []
        while not self.is_at(closing):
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
            return node(token.kind, token.line, token.text)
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
        if self.take("["):
            return node("list", token.line, self.values("]"))
        if self.take("{"):
            return self.dictionary(token.line)
        if self.is_at("//"):
            raise NagaError(token.line, "comments start with #. In Naga // divides and rounds down, like in Python.")
        raise NagaError(token.line, f"expected a value, but found {self.found()}.")

    def dictionary(self, line):
        self.inside += 1
        pairs = []
        while not self.is_at("}"):
            if self.now.kind != "str":
                raise NagaError(self.now.line, f'dictionary keys need quotes, like "name". Found {self.found()}.')
            key = self.next().text
            self.need(":", "after the key")
            pairs.append((key, self.expr()))
            if not self.take(","):
                break
        self.need("}", "to close the dictionary")
        self.inside -= 1
        return node("dict", line, pairs)
