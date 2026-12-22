# Stage 1: text -> tokens
import re
from dataclasses import dataclass

from naga.errors import NagaError


@dataclass
class Token:
    kind: str  # num, str, name, keyword, symbol or end
    text: str  # for a str, the text inside the quotes with \n, \" etc. already swapped in
    line: int  # starts at 1


KEYWORDS = set(
    "import python js as server client fn let return if elif else while for in break continue "
    "and or not true false null".split()
)

# Two-character symbols come before one-character symbols, so >= is never read as > then =
TOKEN = re.compile(
    r"""
    (?P<space>   [ \t\r]+ | \#[^\n]* )
  | (?P<newline> \n )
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
    line = 1
    position = 0
    while position < len(source):
        for habit, fix in JS_HABITS.items():
            if source.startswith(habit, position):
                raise NagaError(line, fix)
        match = TOKEN.match(source, position)
        if match is None:
            raise NagaError(line, explain(source, position))
        kind, text = match.lastgroup, match.group()
        position = match.end()

        if kind == "newline":
            line += 1
        elif kind == "num":
            if re.match(r"[A-Za-z0-9_]", source[position : position + 1]):
                raise NagaError(line, f"a name can't start with a digit: '{text}{source[position]}...'")
            if len(text) > MAX_NUMBER_LENGTH:
                raise NagaError(line, "this number is too long")
            tokens.append(Token(kind, text, line))
        elif kind == "str":
            text = re.sub(r"\\.", lambda escape: ESCAPES[escape.group()], text[1:-1])
            tokens.append(Token(kind, text, line))
        elif kind == "name" and text in KEYWORDS:
            tokens.append(Token("keyword", text, line))
        elif kind != "space":
            tokens.append(Token(kind, text, line))

    tokens.append(Token("end", "", line))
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
