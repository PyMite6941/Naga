# The part of the lexer for <tags> and for \[colours]. Both are rare, so lexer.py only calls this when it finds one
import re

from naga.errors import NagaError

# What a terminal needs to start and stop each one. page.js knows the same numbers
COLOURS = {
    "red": "31", "green": "32", "yellow": "33", "blue": "34", "purple": "35", "cyan": "36", "gray": "90",
    "white": "97", "black": "30", "orange": "38;5;208", "pink": "38;5;213",
}  # fmt: skip
STYLES = {"bold": ("1", "22"), "italic": ("3", "23"), "underline": ("4", "24")}
COLOUR = re.compile(r"""\\\[(\\?)([^\]\\"'\n]*)\]""")
MAX_TAGS = 40

SPACE = re.compile(r"[ \t\r\n]*")
OPEN = re.compile(r"<([A-Za-z][A-Za-z0-9_.-]*)")
CLOSE = re.compile(r"</([A-Za-z][A-Za-z0-9_.-]*)[ \t\r\n]*>")
CLASS = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?")
ATTRIBUTE = re.compile(r"[A-Za-z_][A-Za-z0-9_:.-]*")
TEXT_END = re.compile(r"[<{]")
ENTITIES = {"&lt;": "<", "&gt;": ">", "&quot;": '"', "&apos;": "'", "&nbsp;": "\u00a0", "&amp;": "&"}


def codes(name, line):
    if name in STYLES:
        return STYLES[name]
    if name in COLOURS:
        return COLOURS[name], "39"
    if re.fullmatch(r"#([0-9a-fA-F]{3}){1,2}", name):
        digits = name[1:] if len(name) == 7 else "".join(letter * 2 for letter in name[1:])
        return "38;2;" + ";".join(str(int(digits[i : i + 2], 16)) for i in (0, 2, 4)), "39"
    raise NagaError(line, f"there is no colour called '{name}'. There are {', '.join([*COLOURS, *STYLES])}, and ones like #ff8800.")


def colour(text, line, swap):
    """Swaps every \\[red] for what a terminal understands, and does swap to the text in between."""
    out, at, opened = [], 0, []
    for found in COLOUR.finditer(text):
        # An even number of \ in front means that this one is on its own
        if (len(text[at : found.start()]) - len(text[at : found.start()].rstrip("\\"))) % 2:
            continue
        out.append(swap(text[at : found.start()]))
        at = found.end()
        name = found.group(2)
        start, stop = codes(name, line)
        if not found.group(1):
            opened.append((name, start, stop))
        elif opened and opened[-1][0] != name:
            raise NagaError(line, f"close \\[{opened[-1][0]}] first, with \\[\\{opened[-1][0]}].")
        else:
            opened = opened[:-1]
            # Back to the one around it
            start = next((older for _, older, end in reversed(opened) if end == stop), stop)
        out.append(f"\x1b[{start}m")
    return "".join([*out, swap(text[at:])])


def entities(text):
    return re.sub(r"&(?:lt|gt|quot|apos|nbsp|amp);", lambda found: ENTITIES[found.group()], text)


def is_class(name):
    return "A" <= name[0] <= "Z" or "." in name


def squeeze(text):
    # Line breaks and the spaces around them only make the code easier to read, like in HTML
    lines = text.split("\n")
    for i in range(len(lines)):
        if i > 0:
            lines[i] = lines[i].lstrip(" \t\r")
        if i < len(lines) - 1:
            lines[i] = lines[i].rstrip(" \t\r")
    return lines[0] if len(lines) == 1 else " ".join(line for line in lines if line)


def markup(source, position, line, add, code, depth):
    """Reads from a < to the end of that tag. Gives back the new position and line."""
    opened = []
    while True:
        if source.startswith("<!--", position):
            end = source.find("-->", position + 4)
            if end < 0:
                raise NagaError(line, "this comment is never closed. Add --> at the end.")
            line += source.count("\n", position, end)
            position = end + 3
        elif source.startswith("<", position):
            if found := CLOSE.match(source, position):
                name = found.group(1)
                if name != opened[-1][0]:
                    raise NagaError(line, f"</{name}> doesn't fit here, because <{opened[-1][0]}> on line {opened[-1][1]} is still open.")
                opened.pop()
                add("close", name, line)
                line += source.count("\n", position, found.end())
                position = found.end()
            elif found := OPEN.match(source, position):
                start = line
                position, line, stays_open = tag(source, found, line, add, code, depth + len(opened))
                if stays_open:
                    opened.append((found.group(1), start))
            else:
                raise NagaError(line, "write &lt; to show a < on the page.")
            if not opened:
                return position, line
        else:
            found = TEXT_END.search(source, position)
            if not found:
                raise NagaError(opened[-1][1], f"<{opened[-1][0]}> is never closed. Add </{opened[-1][0]}>, or write <{opened[-1][0]}/>.")
            words = squeeze(source[position : found.start()])
            if words:
                add("words", colour(words, line, entities), line)
            line += source.count("\n", position, found.start())
            position = found.start()
            if found.group() == "{":
                add("symbol", "{", line)
                position, line = code(position + 1, line, depth + len(opened) + 1)


def tag(source, found, line, add, code, depth):
    name, start = found.group(1), line
    if is_class(name) and not CLASS.fullmatch(name):
        raise NagaError(line, f"'{name}' can't be the name of a tag.")
    if name.lower() == "script":
        raise NagaError(line, "there's no <script> in Naga. Write a func in the frontend, or use: import js")
    if depth >= MAX_TAGS:
        raise NagaError(line, "this is nested too deeply. Split it up into functions.")
    add("tag", name, line)
    position = found.end()
    while True:
        space = SPACE.match(source, position)
        line += space.group().count("\n")
        position = space.end()
        if source.startswith("/>", position):
            add("tagend", "/>", line)
            return position + 2, line, False
        if source.startswith(">", position):
            add("tagend", ">", line)
            position += 1
            if name == "style":
                # CSS has its own { }
                end = source.find("</style", position)
                if end < 0:
                    raise NagaError(start, "<style> is never closed. Add </style>.")
                if source[position:end].strip(" \t\r\n"):
                    add("words", source[position:end], line)
                line += source.count("\n", position, end)
                position = end
            return position, line, True
        word = ATTRIBUTE.match(source, position)
        if not word:
            if position == len(source):
                raise NagaError(start, f"<{name}> is never closed. Add a > at the end.")
            raise NagaError(line, f"'{source[position]}' doesn't fit inside <{name}>.")
        add("attr", word.group(), line)
        position = word.end()
        if not source.startswith("=", position):
            continue
        quote = source[position + 1 : position + 2]
        if quote == "{":
            add("symbol", "{", line)
            position, line = code(position + 2, line, depth + 1)
        elif quote and quote in "\"'":
            end = source.find(quote, position + 2)
            if end < 0 or "\n" in source[position + 2 : end]:
                raise NagaError(line, f"this text is never closed. Add a {quote} at the end.")
            add("str", colour(source[position + 2 : end], line, entities), line)
            position = end + 1
        else:
            raise NagaError(line, f'write {word.group()}="text" or {word.group()}={{value}}.')
