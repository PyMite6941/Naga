# tree -> tidy Naga source, the reverse of the parser
from naga.builtins import START
from naga.markup import COLOURS, STYLES

LEVELS = {"or": 1, "and": 2, "in": 4, "+": 5, "-": 5, "*": 6, "/": 6, "//": 6, "%": 6}
LEVELS |= dict.fromkeys(("==", "!=", "<", ">", "<=", ">="), 4)


def write_naga(tree):
    _, _, imports, functions, shared, *rest = tree
    comments = next((part for part in rest if type(part) is dict), {})
    lines = [f"# {text}".rstrip() for text in comments.get("", [])]
    for kind, _, package, alias in imports:
        if kind == "import_naga":
            lines.append(f"import {quote(package) if package.endswith('.naga') else 'naga ' + package}" + (f" as {alias}" if alias != package else ""))
        elif kind == "import_js":
            lines.append(f"import js {quote(package)} as {alias}")
        else:
            lines.append(f"import python {package}" + (f" as {alias}" if alias != package else ""))
    for start, side in reversed(START.items()):
        mine, body = [item for item in shared if item[2] == side], []
        for _, _, _, name, value in mine:
            body += [f"# {text}".rstrip() for text in comments.get(name, [])]
            body.append(f"let {name} = {expr(value)}")
        own = [item for item in functions if item[2] == side]
        for item in own:
            if item[3] != start:
                body += [""] * bool(body) + [f"# {text}".rstrip() for text in comments.get(item[3], [])]
                body += [f"func {item[3]}({', '.join(item[4])}) {{", *block(item[5], 1), "}"]
        for item in own:
            if item[3] == start:
                body += [""] * bool(body and item[5]) + block(item[5], 0)
        if mine or own:
            lines += [""] * bool(lines) + [f"# {text}".rstrip() for text in comments.get(start, [])]
            lines += [f"func {start}() {{", *(f"    {line}".rstrip() for line in body), "}"]
    if comments.get(None):
        lines += ["", *(f"# {text}".rstrip() for text in comments[None])]
    return "\n".join(lines) + "\n"


def quote(text):
    for plain, escaped in (("\\", "\\\\"), ('"', '\\"'), ("\n", "\\n"), ("\t", "\\t")):
        text = text.replace(plain, escaped)
    if "\x1b[" in text:
        # Colours for the terminal have names in Naga
        for name, code in (*COLOURS.items(), *((name, start) for name, (start, _) in STYLES.items())):
            text = text.replace(f"\x1b[{code}m", f"\\[{name}]")
    return f'"{text}"'


def block(body, depth):
    return [line for item in body for line in statement(item, depth)]


def statement(item, depth):
    kind = item[0]
    space = "    " * depth
    if kind == "comment":
        return [f"{space}# {item[2]}".rstrip()]
    if kind == "try":
        lines = [f"{space}try {{", *block(item[2], depth + 1)]
        if item[4] is not None:
            lines += [f"{space}}} catch{' ' + item[3] if item[3] else ''} {{", *block(item[4], depth + 1)]
        if item[5] is not None:
            lines += [f"{space}}} finally {{", *block(item[5], depth + 1)]
        return [*lines, space + "}"]
    if kind == "let":
        return [f"{space}let {item[2]} = {expr(item[3])}"]
    if kind == "return":
        return [f"{space}return" + (f" {expr(item[2])}" if item[2] is not None else "")]
    if kind == "if":
        lines, head = [], f"{space}if"
        while True:
            lines += [f"{head} {expr(item[2])} {{", *block(item[3], depth + 1)]
            no = item[4]
            if not no:
                return [*lines, space + "}"]
            if len(no) > 1 or no[0][0] != "if":
                return [*lines, space + "} else {", *block(no, depth + 1), space + "}"]
            item, head = no[0], f"{space}}} elif"
    if kind == "while":
        return [f"{space}while {expr(item[2])} {{", *block(item[3], depth + 1), space + "}"]
    if kind == "for":
        return [f"{space}for {item[2]} in {expr(item[3])} {{", *block(item[4], depth + 1), space + "}"]
    if kind == "assign":
        target, value = item[2], item[3]
        if target[0] == "name" and value[0] == "bin" and value[2] in "-*/" and value[3][::2] == target[::2]:
            return [f"{space}{expr(target)} {value[2]}= {expr(value[4])}"]
        if value[0] == "bin" and value[2] == "+=":
            return [f"{space}{expr(target)} += {expr(value[4])}"]
        return [f"{space}{expr(target)} = {expr(value)}"]
    if kind == "expr":
        return [space + expr(item[2])]
    return [space + kind]


def expr(item, needed=0):
    text, level = piece(item)
    return f"({text})" if level < needed else text


def piece(item):
    kind = item[0]
    if kind in ("num", "name"):
        return item[2].lstrip("."), 9
    if kind == "str":
        return quote(item[2]), 9
    if kind == "bool":
        return "true" if item[2] else "false", 9
    if kind == "null":
        return "null", 9
    if kind == "list":
        return f"[{', '.join(map(expr, item[2]))}]", 9
    if kind == "dict":
        return "{" + ", ".join(f"{quote(key)}: {expr(value)}" for key, value in item[2]) + "}", 9
    if kind == "pick":
        return f"{expr(item[3], 1)} if {expr(item[2], 1)} else {expr(item[4])}", 0
    if kind == "comp":
        test = "" if item[5] is None else f" if {expr(item[5], 1)}"
        return f"[{expr(item[2])} for {', '.join(item[3].split(' '))} in {expr(item[4], 1)}{test}]", 9
    if kind == "not":
        inner = item[2]
        if inner[0] == "bin" and inner[2] == "in":
            return f"{expr(inner[3], 5)} not in {expr(inner[4], 5)}", 4
        return f"not {expr(inner, 3)}", 3
    if kind == "neg":
        return f"-{expr(item[2], 7)}", 7
    if kind == "call":
        return f"{expr(item[2], 8)}({', '.join(map(expr, item[3]))})", 8
    if kind == "named":
        return f"{item[2]}={expr(item[3])}", 9
    if kind == "index":
        return f"{expr(item[2], 8)}[{expr(item[3])}]", 8
    if kind == "slice":
        start, stop = ("" if part is None else expr(part) for part in item[3:])
        return f"{expr(item[2], 8)}[{start}:{stop}]", 8
    if kind == "attr":
        return f"{expr(item[2], 8)}.{item[3]}", 8
    symbol = item[2]
    level = LEVELS[symbol]
    left = level + 1 if level == 4 else level
    return f"{expr(item[3], left)} {symbol} {expr(item[4], level + 1)}", level
