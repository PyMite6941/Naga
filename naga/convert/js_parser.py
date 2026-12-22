# JavaScript source -> a tree of (kind, line, ...), for the parts of JavaScript that Naga can match
import re

from naga.convert.common import ConvertError, Unsupported

TOKEN = re.compile(
    r"""
    (?P<space>   [ \t\r\n\ufeff]+ | //[^\n]* | /\*[\s\S]*?\*/ )
  | (?P<num>     0[xX][0-9a-fA-F_]+ | 0[bB][01_]+ | 0[oO][0-7_]+
               | (?:[0-9][0-9_]*(?:\.[0-9_]*)?|\.[0-9][0-9_]*)(?:[eE][-+]?[0-9]+)? )
  | (?P<str>     "(?:[^"\\\n]|\\[\s\S])*" | '(?:[^'\\\n]|\\[\s\S])*' )
  | (?P<name>    [A-Za-z_$][\w$]* )
  | (?P<symbol>  >>>=|\.\.\.|===|!==|\*\*=|<<=|>>=|>>>|&&=|\|\|=|\?\?=|=>|==|!=|<=|>=|&&|\|\||\?\?|\?\.(?![0-9])
               | \+\+|--|\+=|-=|\*=|/=|%=|&=|\|=|\^=|<<|>>|\*\*|[-+*/%<>=!?:;,.(){}\[\]&|^~\#@] )
    """,
    re.VERBOSE,
)
WORDS = set(
    "break case catch class const continue debugger default delete do else export extends false finally for function if "
    "import in instanceof new null return super switch this throw true try typeof var void while with yield let".split()
)
SIMPLE_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0", "\n": ""}
ASSIGN = ("=", "+=", "-=", "*=", "/=", "%=", "**=", "&&=", "||=", "??=")
BINARY = {
    "??": 1, "||": 2, "&&": 3, "|": 4, "^": 5, "&": 6, "==": 7, "!=": 7, "===": 7, "!==": 7,
    "<": 8, ">": 8, "<=": 8, ">=": 8, "in": 8, "instanceof": 8, "<<": 9, ">>": 9, ">>>": 9,
    "+": 10, "-": 10, "*": 11, "/": 11, "%": 11, "**": 12,
}  # fmt: skip


def unescape(text, line):
    def swap(match):
        code = match.group(1)
        if code[0] in "xu" and len(code) > 1:
            return chr(int(code.strip("xu{}"), 16))
        if code in "xu" or code in "123456789":
            raise Unsupported(line, f"this text has an escape Naga can't read: \\{code}")
        return SIMPLE_ESCAPES.get(code, code)

    result = re.sub(r"\\(x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|u\{[0-9a-fA-F]{1,6}\}|\r\n|[\s\S])", swap, text)
    # An emoji can be written as two \u halves
    return result.encode("utf-16", "surrogatepass").decode("utf-16", "surrogatepass")


class Tokens:
    def __init__(self, source, line=1):
        self.items = []  # (kind, text, line, is it the first thing on its line)
        self.comments = {}  # line -> what the comments there say
        position, new_line = 0, True
        while position < len(source):
            if source[position] == "`":
                position, line = self.template(source, position, line, new_line)
                new_line = False
                continue
            match = TOKEN.match(source, position)
            if match is None:
                raise Unsupported(line, f"can't read this: {source[position]}")
            kind, text = match.lastgroup, match.group()
            if kind == "space":
                if text[0] == "/":
                    said = [part.strip().removeprefix("*").strip() for part in text.strip("/").strip("*").split("\n")]
                    self.comments.setdefault(line, []).extend(part for part in said if part)
                new_line = new_line or "\n" in text
            else:
                if text in ("/", "/=") and self.expects_value():
                    raise Unsupported(line, "Naga doesn't have /patterns/ (regular expressions).")
                if kind == "name" and text in WORDS:
                    kind = "word"
                if kind == "str":
                    text = unescape(text[1:-1], line)
                self.items.append((kind, text, line, new_line))
                new_line = False
            line += match.group().count("\n")
            position = match.end()
        self.items.append(("end", "", line, True))

    def expects_value(self):
        if not self.items:
            return True
        kind, text = self.items[-1][:2]
        return kind == "symbol" and text not in (")", "]", "}") or kind == "word" and text not in ("this", "null", "true", "false")

    def template(self, source, position, line, new_line):
        # `a ${b} c` becomes ["a ", tokens of b, " c"]
        start, parts, text = line, [], ""
        position += 1
        while True:
            if position >= len(source):
                raise Unsupported(start, "this `text` is never closed.")
            character = source[position]
            if character == "`":
                parts.append(unescape(text, start))
                self.items.append(("template", parts, start, new_line))
                return position + 1, line
            if source.startswith("${", position):
                end = self.closing(source, position + 2, start)
                parts += [unescape(text, start), Tokens(source[position + 2 : end], line)]
                line += source.count("\n", position, end)
                text, position = "", end + 1
                continue
            step = 2 if character == "\\" else 1
            text += source[position : position + step]
            line += source.count("\n", position, position + step)
            position += step

    def closing(self, source, position, line):
        depth = 1
        while position < len(source):
            character = source[position]
            if character == "`":
                raise Unsupported(line, "a `text` inside another `text` is too complicated. Use a variable.")
            if character in "\"'":
                match = TOKEN.match(source, position)
                position = match.end() if match else position + 1
                continue
            depth += {"{": 1, "}": -1}.get(character, 0)
            if depth == 0:
                return position
            position += 1
        raise Unsupported(line, "this `text` is never closed.")


def parse_js(source):
    try:
        tokens = Tokens(source)
        return JsParser(tokens.items).program(), tokens.comments
    except Unsupported as problem:
        raise ConvertError([problem.problem]) from None


class JsParser:
    def __init__(self, items):
        self.items = items
        self.position = 0

    # Helpers

    @property
    def now(self):
        return self.items[self.position]

    @property
    def line(self):
        return self.now[2]

    def next(self):
        item = self.now
        if item[0] != "end":
            self.position += 1
        return item

    def is_at(self, *texts):
        return self.now[0] in ("symbol", "word") and self.now[1] in texts

    def is_name(self, text, ahead=0):
        item = self.items[min(self.position + ahead, len(self.items) - 1)]
        return item[0] == "name" and item[1] == text

    def ahead(self, text, by=1):
        item = self.items[min(self.position + by, len(self.items) - 1)]
        return item[0] in ("symbol", "word") and item[1] == text

    def take(self, text):
        if self.is_at(text):
            self.next()
            return True
        return False

    def need(self, text):
        if not self.take(text):
            found = self.now[1] if self.now[0] != "end" else "the end of the file"
            raise Unsupported(self.line, f"expected '{text}' but found '{found}'.")

    def name(self):
        if self.now[0] != "name":
            if self.is_at("{", "["):
                raise Unsupported(self.line, "Naga can't unpack with { } or [ ]. Read each value on its own line.")
            if self.is_at("..."):
                raise Unsupported(self.line, "Naga doesn't have '...'.")
            raise Unsupported(self.line, f"expected a name but found '{self.now[1]}'.")
        return self.next()[1]

    def end(self):
        # A statement ends at ; or } or a new line
        if self.take(";") or self.is_at("}") or self.now[0] == "end" or self.now[3]:
            return
        raise Unsupported(self.line, f"didn't expect '{self.now[1]}' here.")

    # Statements

    def program(self):
        body = []
        while self.now[0] != "end":
            body.append(self.statement())
        return body

    def block(self):
        self.need("{")
        body = []
        while not self.take("}"):
            if self.now[0] == "end":
                raise Unsupported(self.line, "a '{' is never closed.")
            body.append(self.statement())
        return body

    def body(self):
        return self.block() if self.is_at("{") else [self.statement()]

    def bracketed(self):
        self.need("(")
        value = self.expr()
        self.need(")")
        return value

    def statement(self):
        line = self.line
        if self.now[0] == "name" and self.ahead(":"):
            raise Unsupported(line, "Naga doesn't have labels.")
        if self.is_at("{"):
            return ("block", line, self.block())
        if self.take(";"):
            return ("block", line, [])
        if self.is_at("import"):
            return self.import_()
        if self.take("export"):
            self.take("default")
            if self.is_at("{", "*"):
                raise Unsupported(line, "only 'export function' and 'export const' can be converted.")
            return self.statement()
        if self.is_at("const", "let", "var"):
            result = self.declaration()
            self.end()
            return result
        if self.is_at("function") or self.is_name("async") and self.ahead("function"):
            result = self.function()
            if result[2] is None:
                raise Unsupported(line, "this function needs a name.")
            return result
        if self.take("return"):
            value = None if self.is_at(";", "}") or self.now[3] else self.expr()
            self.end()
            return ("return", line, value)
        if self.take("if"):
            test, yes = self.bracketed(), self.body()
            return ("if", line, test, yes, self.body() if self.take("else") else [])
        if self.take("while"):
            return ("while", line, self.bracketed(), self.body())
        if self.take("do"):
            body = self.body()
            self.need("while")
            test = self.bracketed()
            self.take(";")
            return ("do", line, body, test)
        if self.take("for"):
            return self.for_(line)
        if self.is_at("break", "continue"):
            word = self.next()[1]
            if self.now[0] == "name" and not self.now[3]:
                raise Unsupported(line, "Naga doesn't have labels.")
            self.end()
            return (word, line)
        if self.take("switch"):
            return self.switch(line)
        if self.take("throw"):
            value = self.expr()
            self.end()
            return ("throw", line, value)
        if self.take("try"):
            body, name = self.block(), None
            if self.is_at("finally"):
                raise Unsupported(self.line, "Naga doesn't have finally. Put that code after the try.")
            self.need("catch")
            if self.take("("):
                name = self.name()
                self.need(")")
            caught = self.block()
            if self.is_at("finally"):
                raise Unsupported(self.line, "Naga doesn't have finally. Put that code after the try.")
            return ("try", line, body, name, caught)
        if self.is_at("class", "with", "debugger"):
            hint = {"class": "classes. Use dictionaries and functions instead"}.get(self.now[1], self.now[1])
            raise Unsupported(line, f"Naga doesn't have {hint}.")
        value = self.expr()
        self.end()
        return ("expr", line, value)

    def import_(self):
        line = self.next()[2]
        if self.is_at("{", "*") or self.now[0] == "str" or self.is_at("("):
            raise Unsupported(line, "only 'import name from \"package\"' can be converted.")
        alias = self.name()
        if self.is_at(",") or not self.is_name("from"):
            raise Unsupported(line, "only 'import name from \"package\"' can be converted.")
        self.next()
        kind, package = self.next()[:2]
        if kind != "str":
            raise Unsupported(line, "expected a package in quotes.")
        self.end()
        return ("import", line, alias, package)

    def declaration(self):
        line = self.line
        kind = self.next()[1]
        items = []
        while True:
            name = self.name()
            items.append((name, self.value() if self.take("=") else None))
            if not self.take(","):
                return ("declare", line, kind, items)

    def for_(self, line):
        if self.is_name("await"):
            raise Unsupported(line, "Naga doesn't have 'for await'.")
        self.need("(")
        start = test = change = None
        if self.is_at("const", "let", "var") and self.items[self.position + 1][0] == "name":
            word = self.items[self.position + 2]
            if word[1] in ("of", "in") and word[0] in ("name", "word"):
                kind, name, way = self.next()[1], self.name(), self.next()[1]
                items = self.expr()
                self.need(")")
                return ("for_" + way, line, kind, name, items, self.body())
        if self.is_at("const", "let", "var"):
            start = self.declaration()
        elif not self.is_at(";"):
            start = ("expr", line, self.expr())
        self.need(";")
        if not self.is_at(";"):
            test = self.expr()
        self.need(";")
        if not self.is_at(")"):
            change = self.expr()
        self.need(")")
        return ("for", line, start, test, change, self.body())

    def switch(self, line):
        value = self.bracketed()
        self.need("{")
        cases = []
        while not self.take("}"):
            if self.take("default"):
                test = None
            else:
                self.need("case")
                test = self.expr()
            self.need(":")
            body = []
            while not self.is_at("case", "default", "}"):
                body.append(self.statement())
            cases.append((test, body))
        return ("switch", line, value, cases)

    def function(self):
        line = self.line
        if self.is_name("async"):
            self.next()
        self.need("function")
        if self.is_at("*"):
            raise Unsupported(line, "Naga doesn't have function*. Build a list and return it.")
        name = self.name() if self.now[0] == "name" else None
        return ("function", line, name, self.parameters(), self.block())

    def parameters(self):
        self.need("(")
        result = []
        while not self.take(")"):
            name = self.name()
            result.append((name, self.value() if self.take("=") else None))
            if not self.is_at(")"):
                self.need(",")
        return result

    # Expressions

    def expr(self):
        value = self.value()
        if self.is_at(","):
            raise Unsupported(self.line, "Naga can't do two things with a comma. Put them on their own lines.")
        return value

    def is_arrow(self):
        start = self.position + (self.is_name("async") and not self.ahead("=>"))
        if start >= len(self.items):
            return False
        if self.items[start][0] == "name":
            return self.items[min(start + 1, len(self.items) - 1)][1] == "=>"
        if self.items[start][:2] != ("symbol", "("):
            return False
        depth = 0
        for i in range(start, len(self.items) - 1):
            if self.items[i][0] == "symbol":
                depth += {"(": 1, ")": -1}.get(self.items[i][1], 0)
                if depth == 0:
                    return self.items[i + 1][:2] == ("symbol", "=>")
        return False

    def value(self):
        line = self.line
        if self.is_arrow():
            if self.is_name("async") and not self.ahead("=>"):
                self.next()
            parameters = [(self.name(), None)] if self.now[0] == "name" else self.parameters()
            self.need("=>")
            if self.is_at("{"):
                return ("function", line, None, parameters, self.block())
            return ("function", line, None, parameters, [("return", line, self.value())])
        left = self.binary(1)
        if self.take("?"):
            yes = self.value()
            self.need(":")
            return ("choose", line, left, yes, self.value())
        if self.is_at(*ASSIGN):
            if left[0] not in ("name", "member", "index"):
                raise Unsupported(line, "Naga can't unpack with { } or [ ]. Read each value on its own line.")
            symbol = self.next()[1]
            return ("assign", line, symbol, left, self.value())
        return left

    def binary(self, lowest):
        left = self.unary()
        while self.now[0] in ("symbol", "word") and BINARY.get(self.now[1], 0) >= lowest:
            _, symbol, line, _ = self.next()
            # ** groups from the right
            right = self.binary(BINARY[symbol] + (symbol != "**"))
            left = ("binary", line, symbol, left, right)
        return left

    def unary(self):
        line = self.line
        if self.is_at("!", "-", "+", "typeof", "delete", "void", "~"):
            symbol = self.next()[1]
            return ("unary", line, symbol, self.unary())
        if self.is_at("++", "--"):
            symbol = self.next()[1]
            return self.update(line, symbol, True, self.unary())
        if self.is_name("await") and not self.ahead("=") and not self.ahead(")"):
            # Naga waits for everything already
            self.next()
            return self.unary()
        value = self.postfix(self.atom())
        if self.is_at("++", "--") and not self.now[3]:
            return self.update(line, self.next()[1], False, value)
        return value

    def update(self, line, symbol, is_first, target):
        if target[0] not in ("name", "member", "index"):
            raise Unsupported(line, f"only a variable can have {symbol}.")
        return ("update", line, symbol, is_first, target)

    def postfix(self, value):
        while True:
            line = self.line
            if self.take("."):
                if self.now[0] not in ("name", "word"):
                    raise Unsupported(line, "expected a name after '.'.")
                value = ("member", line, value, self.next()[1])
            elif self.take("["):
                key = self.expr()
                self.need("]")
                value = ("index", line, value, key)
            elif self.is_at("("):
                value = ("call", line, value, self.arguments())
            elif self.is_at("?."):
                raise Unsupported(line, "Naga doesn't have '?.'. Check for null with if first.")
            elif self.now[0] == "template":
                raise Unsupported(line, "Naga doesn't have tagged `text`.")
            else:
                return value

    def arguments(self):
        self.need("(")
        items = []
        while not self.take(")"):
            if self.is_at("..."):
                raise Unsupported(self.line, "Naga doesn't have '...'.")
            items.append(self.value())
            if not self.is_at(")"):
                self.need(",")
        return items

    def atom(self):
        kind, text, line, _ = self.now
        if kind == "num":
            self.next()
            plain = text.replace("_", "")
            if re.match(r"0[0-9]", plain):
                raise Unsupported(line, "numbers can't start with 0.")
            whole = re.fullmatch(r"0[xXbBoO].*|[0-9]+", plain)
            return ("num", line, int(plain, 0) if whole else float(plain))
        if kind == "str":
            self.next()
            return ("str", line, text)
        if kind == "template":
            self.next()
            parts = []
            for part in text:
                if isinstance(part, Tokens):
                    inner = JsParser(part.items)
                    parts.append(inner.expr())
                    if inner.now[0] != "end":
                        raise Unsupported(line, "can't read the ${ } in this text.")
                elif part:
                    parts.append(("str", line, part))
            return ("template", line, parts)
        if self.is_at("function") or self.is_name("async") and self.ahead("function"):
            return self.function()
        if kind == "name":
            self.next()
            return ("name", line, text)
        if self.is_at("true", "false"):
            return ("bool", line, self.next()[1] == "true")
        if self.take("null"):
            return ("null", line)
        if self.is_at("("):
            return self.bracketed()
        if self.take("["):
            items = []
            while not self.take("]"):
                if self.is_at("...", ","):
                    raise Unsupported(line, "Naga lists can't have '...' or empty spots.")
                items.append(self.value())
                if not self.is_at("]"):
                    self.need(",")
            return ("array", line, items)
        if self.take("{"):
            return self.object(line)
        if self.take("new"):
            box = self.atom()
            while self.take("."):
                box = ("member", line, box, self.next()[1])
            return ("new", line, box, self.arguments() if self.is_at("(") else [])
        hint = {"this": "'this'. Pass the value in as a parameter", "class": "classes", "super": "classes"}.get(text)
        raise Unsupported(line, f"Naga doesn't have {hint}." if hint else f"didn't expect '{text or 'the end of the file'}' here.")

    def object(self, line):
        pairs = []
        while not self.take("}"):
            kind, key, _, _ = self.next()
            if kind == "num":
                key = str(int(key)) if key.isdigit() else None
            if kind not in ("name", "word", "str", "num") or key is None or self.is_at("("):
                raise Unsupported(line, "only simple 'key: value' pairs can go in a dictionary.")
            if kind == "name" and self.is_at(",", "}"):
                pairs.append((key, ("name", line, key)))
            else:
                self.need(":")
                pairs.append((key, self.value()))
            if not self.is_at("}"):
                self.need(",")
        return ("object", line, pairs)
