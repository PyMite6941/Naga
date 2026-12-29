# Stage 1: text -> tokens
import re

from naga.errors import NagaError


class Token:
    # kind is num, str, name, keyword, symbol, format or end, and tag, attr, tagend, words or close for a <tag>. line starts at 1
    # Text with values in it is an open, then every str and { value }, and then a shut
    # For a str, text is what's inside the quotes, with \n, \" etc. already swapped in
    __slots__ = ("kind", "text", "line")

    def __init__(self, kind, text, line):
        self.kind = kind
        self.text = text
        self.line = line


KEYWORDS = set(
    "import python js as server client func fn let return yield if elif else while for in break continue "
    "try catch and or not true false null".split()
)

# Two-character symbols come before one-character symbols, so >= is never read as > then =
TOKEN = re.compile(
    r"""
    (?P<space>   [ \t\r]+ | \#[^\n]* )
  | (?P<newline> \n )
  | (?P<habit>   ===|!==|&&|\|\||\+\+|/\* )
  | (?P<num>     [0-9]+(?:\.[0-9]+)? )
  | (?P<str>     "(?:[^"\\\n]|\\["'\\nt]|\\\[\\?[^\]\\"'\n]*\])*" | '(?:[^'\\\n]|\\["'\\nt]|\\\[\\?[^\]\\"'\n]*\])*' )
  | (?P<name>    [A-Za-z_][A-Za-z0-9_]* )
  | (?P<tick>    ` )
  | (?P<symbol>  =>|\*\*|==|!=|<=|>=|\+=|-=|\*=|/=|//|[-+*/%<>=(){}\[\],.:] )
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
    "/*": "comments start with #.",
}
ESCAPES = {"\\'": "'", '\\"': '"', "\\\\": "\\", "\\n": "\n", "\\t": "\t", "\\`": "`", "\\$": "$"}
MAX_NUMBER_LENGTH = 300


def lex(source):
    tokens = []
    position, line = code(source, 0, 1, tokens, 0)
    tokens.append(Token("end", "", line))
    return tokens


def code(source, position, line, tokens, depth):
    """Reads Naga code until the end of the file, or until the } that ends a value in a tag."""
    add = tokens.append
    start = line
    braces = 0  # how many are open: { and also ( and [
    scan = TOKEN.scanner(source, position).match
    while match := scan():
        kind = match.lastgroup
        position = match.end()
        if kind == "space":
            continue
        if kind == "newline":
            line += 1
            continue
        text = match.group()
        if kind == "tick" or text in ("f", "F") and source[position : position + 1] in ('"', "'"):
            position, line = with_values(source, position - (kind == "tick"), line, tokens, depth)
            scan = TOKEN.scanner(source, position).match
            continue
        if kind == "name":
            if text in KEYWORDS:
                kind = "keyword"
        elif kind == "str":
            text = text[1:-1]
            if "\\" in text:
                text = swap(text, line)
        elif kind == "num":
            if re.match(r"[A-Za-z0-9_]", source[position : position + 1]):
                raise NagaError(line, f"a name can't start with a digit: '{text}{source[position]}...'")
            if len(text) > MAX_NUMBER_LENGTH:
                raise NagaError(line, "this number is too long")
        elif kind == "habit":
            raise NagaError(line, JS_HABITS[text])
        elif text == "<" and source[position : position + 1] in LETTERS and starts_value(tokens, line):
            from naga.markup import markup

            position, line = markup(
                source, position - 1, line, lambda *parts: add(Token(*parts)), lambda *at: code(source, *at[:2], tokens, at[2]), depth
            )
            scan = TOKEN.scanner(source, position).match
            continue
        elif depth and text == ":" and not braces:
            # {price:.2f} has a format, up to the }
            end = FORMAT.match(source, position).end()
            add(Token("format", source[position:end], line))
            position = end
            scan = TOKEN.scanner(source, position).match
            continue
        elif depth and text in OPENS:
            braces += 1
        elif depth and text in CLOSES:
            braces -= braces > 0 or text == "}"
            if braces < 0:
                add(Token(kind, text, line))
                return position, line
        add(Token(kind, text, line))
    if position < len(source):
        raise NagaError(line, explain(source, position))
    if depth:
        raise NagaError(start, "this '{' is never closed. Add a '}'.")
    return position, line


OPENS, CLOSES = ("{", "(", "["), ("}", ")", "]")
FORMAT = re.compile(r"[^}\n]*")
PLAIN = re.compile(r"""[^"'`\\{}$\n]+""")
COLOUR = re.compile(r"""\\\[\\?[^\]\\"'\n]*\]""")
MAX_INSIDE = 40


def with_values(source, position, line, tokens, depth):
    """Reads f"text {value}" or `text ${value}`. position is where the quote is."""
    quote, first = source[position], line
    tick = quote == "`"
    if depth >= MAX_INSIDE:
        raise NagaError(line, "too many values inside each other. Split it up using let.")
    tokens.append(Token("open", "text with values", line))
    position += 1
    # A colour can start before a value and stop after it, so the text is done as a whole, with \0 where the values go
    raw, places = "", [len(tokens)]
    tokens.append(None)
    while True:
        c, two = source[position : position + 1], source[position : position + 2]
        if c == "" or c == "\n" and not tick or two in ("\\", "\\\n"):
            raise NagaError(first, f"this text is never closed. Add a {quote} at the end.")
        if c == quote:
            for place, piece in zip(places, (swap(raw, first) if "\\" in raw else raw).split("\0")):
                tokens[place] = Token("str", piece, first)
            tokens.append(Token("shut", "", line))
            return position + 1, line
        if two == ("${" if tick else "{") or c == "{" and not tick and two != "{{":
            tokens.append(Token("symbol", "{", line))
            position, line = code(source, position + (2 if tick else 1), line, tokens, depth + 1)
            raw += "\0"
            places.append(len(tokens))
            tokens.append(None)
            continue
        if c == "\0":
            raise NagaError(line, "this text has a character that Naga can't read.")
        if found := PLAIN.match(source, position) or COLOUR.match(source, position):
            piece = found.group()
        elif c == "\\":
            if two[1] not in ("\"'\\nt`$" if tick else "\"'\\nt"):
                raise NagaError(line, COLOUR_HELP if two[1] == "[" else BAD_ESCAPE.format(two))
            piece = two
        elif not tick and two in ("{{", "}}"):
            position += 1
            piece = c
        else:
            piece = c
            line += c == "\n"
        raw += piece
        position += len(piece)


BAD_ESCAPE = '{} is not allowed in text. Use \\" \\\\ \\n or \\t.'
COLOUR_HELP = "\\[ starts a colour, like this: \\[red]text\\[\\red]. For a normal [, leave out the \\."

LETTERS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")


def starts_value(tokens, line):
    # After a value, < compares. Anywhere else, it can only be a tag. The same goes for the start of a line that isn't in ( ) or [ ]
    if not tokens:
        return True
    last = tokens[-1]
    if last.line < line and not in_brackets(tokens):
        return True
    return last.kind in ("keyword", "symbol") and last.text not in (")", "]", "}", "true", "false", "null")


def in_brackets(tokens):
    closed = 0
    for token in reversed(tokens):
        if token.kind == "symbol" and token.text in ")]}":
            closed += 1
        elif token.kind == "symbol" and token.text in "([{":
            if not closed:
                return token.text != "{"
            closed -= 1
    return False


def swap(text, line):
    def plain(part):
        return re.sub(r"\\.", lambda escape: ESCAPES[escape.group()], part)

    if "\\[" not in text:
        return plain(text)
    from naga.markup import colour

    return colour(text, line, plain)


def explain(source, position):
    # Works out why nothing matched, so the message can say how to fix it
    character = source[position]
    if character in "\"'":
        rest = source[position:].split("\n", 1)[0]
        bad = re.search(r'''\\[^"'\\nt]''', re.sub(r"""\\\\|\\\[\\?[^\]\\"'\n]*\]""", "  ", rest))
        if bad and bad.group() == "\\[":
            return COLOUR_HELP
        if bad:
            return BAD_ESCAPE.format(bad.group())
        return f"this text is never closed. Add a {character} at the end."
    if character == ";":
        return "Naga has no semicolons. Start a new line instead."
    if character == "?":
        return "Naga has no '?'. Write it like this: 1 if ready else 2."
    if character == "!":
        return "use 'not' instead of '!'."
    return f"'{character}' is not part of Naga."
