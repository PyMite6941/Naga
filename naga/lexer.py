# Stage 1: text -> tokens
import re

from naga.errors import NagaError


class Token:
    # kind is num, str, name, keyword, symbol or end. line starts at 1
    # For a str, text is what's inside the quotes, with \n, \" etc. already swapped in
    __slots__ = ("kind", "text", "line")

    def __init__(self, kind, text, line):
        self.kind = kind
        self.text = text
        self.line = line


KEYWORDS = set(
    "import python js as server client fn let return yield if elif else while for in break continue "
    "try catch and or not true false null".split()
)

# Two-character symbols come before one-character symbols, so >= is never read as > then =
TOKEN = re.compile(
    r"""
    (?P<space>   [ \t\r]+ | \#[^\n]* )
  | (?P<newline> \n )
  | (?P<habit>   ===|!==|&&|\|\||\+\+|=>|/\* )
  | (?P<num>     [0-9]+(?:\.[0-9]+)? )
  | (?P<str>     "(?:[^"\\\n]|\\["'\\nt])*" | '(?:[^'\\\n]|\\["'\\nt])*' )
  | (?P<name>    [A-Za-z_][A-Za-z0-9_]* )
  | (?P<symbol>  ==|!=|<=|>=|\+=|-=|\*=|/=|//|[-+*/%<>=(){}\[\],.:] )
    """,
    re.VERBOSE,
)

# Habits from JavaScript, and what to write instead
JS_HABITS = {
    "===": "use '==' instead of '==='.",
    "!==": "use '!=' instead of '!=='.",
    "&&": "use 'and' instead of '&&'.",
    "||": "use 'or' instead of '||'.",
    "++": "use '+= 1' instead of '++'.",
    "=>": "Naga has no arrow functions. Make a client fn or server fn instead.",
    "/*": "comments start with #.",
}
ESCAPES = {"\\'": "'", '\\"': '"', "\\\\": "\\", "\\n": "\n", "\\t": "\t"}
MAX_NUMBER_LENGTH = 300


def lex(source):
    tokens = []
    add = tokens.append
    line = 1
    position = 0
    scan = TOKEN.scanner(source).match
    while match := scan():
        kind = match.lastgroup
        position = match.end()
        if kind == "space":
            continue
        if kind == "newline":
            line += 1
            continue
        text = match.group()
        if kind == "name":
            if text in KEYWORDS:
                kind = "keyword"
        elif kind == "str":
            text = text[1:-1]
            if "\\" in text:
                text = re.sub(r"\\.", lambda escape: ESCAPES[escape.group()], text)
        elif kind == "num":
            if re.match(r"[A-Za-z0-9_]", source[position : position + 1]):
                raise NagaError(line, f"a name can't start with a digit: '{text}{source[position]}...'")
            if len(text) > MAX_NUMBER_LENGTH:
                raise NagaError(line, "this number is too long")
        elif kind == "habit":
            raise NagaError(line, JS_HABITS[text])
        add(Token(kind, text, line))
    if position < len(source):
        raise NagaError(line, explain(source, position))
    add(Token("end", "", line))
    return tokens


def explain(source, position):
    # Works out why nothing matched, so the message can say how to fix it
    character = source[position]
    if character in "\"'":
        rest = source[position:].split("\n", 1)[0]
        bad = re.search(r'''\\[^"'\\nt]''', re.sub(r"\\\\", "  ", rest))
        if bad:
            return f'{bad.group()} is not allowed in text. Use \\" \\\\ \\n or \\t.'
        return f"this text is never closed. Add a {character} at the end."
    if character == "`":
        return 'text needs " or \' around it. Join pieces with +.'
    if character == ";":
        return "Naga has no semicolons. Start a new line instead."
    if character == "!":
        return "use 'not' instead of '!'."
    return f"'{character}' is not part of Naga."
