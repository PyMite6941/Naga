# Stage 3: tree -> Python source
import json
import keyword

from naga.builtins import BUILTINS
from naga.runtime import PYTHON, PYTHON_SERVER

HELPERS = {
    "//": "_floor", "in": "_has", "+=": "_grow", "+": "_add", "-": "_sub", "*": "_mul", "/": "_div", "%": "_mod",
    "==": "_eq", "<": "_less", ">": "_more", "<=": "_less_eq", ">=": "_more_eq",
}  # fmt: skip


def number(text):
    # 007 is an error in Python and means something else in JavaScript
    return text.lstrip("0") or "0" if "." not in text else repr(float(text))


def calls_in(item, found):
    # Collects the name of every function called anywhere inside item
    if isinstance(item, (tuple, list)):
        if len(item) == 4 and item[0] == "call" and item[2][0] == "name":
            found.add(item[2][2])
        for part in item:
            calls_in(part, found)
    return found


def write_python(tree):
    _, _, imports, functions = tree
    lines = ["# Made by the Naga compiler. Change the .naga file, not this one.", PYTHON]
    lines += [f"import {package} as {alias}_" for kind, _, package, alias in imports if kind == "import_python"]
    for item in functions:
        if item[2] == "server":
            names = ", ".join(name + "_" for name in item[4])
            lines += ["", "", f"def {item[3]}_({names}):", *block(item[5], 1)]

    # Only functions that a client fn calls can be reached over the network
    called = calls_in([item[5] for item in functions if item[2] == "client"], set())
    table = [
        f"    {json.dumps(item[3])}: ({item[3]}_, {len(item[4])}),"
        for item in functions
        if item[2] == "server" and item[3] in called
    ]
    lines += ["", "", "_functions = {", *table, "}", PYTHON_SERVER]
    return "\n".join(lines)


def block(body, depth):
    if not body:
        return ["    " * depth + "pass"]
    return [line for item in body for line in statement(item, depth)]


def statement(item, depth):
    kind = item[0]
    space = "    " * depth
    if kind == "let":
        return [f"{space}{item[2]}_ = {expr(item[3])}"]
    if kind == "return":
        return [f"{space}return" + (f" {expr(item[2])}" if item[2] is not None else "")]
    if kind == "if":
        lines, word = [], "if"
        while True:
            lines += [f"{space}{word} {expr(item[2])}:", *block(item[3], depth + 1)]
            no = item[4]
            if no and len(no) == 1 and no[0][0] == "if":
                item, word = no[0], "elif"
                continue
            return lines + ([f"{space}else:", *block(no, depth + 1)] if no else [])
    if kind == "while":
        return [f"{space}while {expr(item[2])}:", *block(item[3], depth + 1)]
    if kind == "for":
        return [f"{space}for {item[2]}_ in {loop_over(item[3])}:", *block(item[4], depth + 1)]
    if kind == "assign":
        target = item[2]
        if target[0] == "name":
            return [f"{space}{target[2]}_ = {expr(item[3])}"]
        if target[0] == "attr":
            return [f"{space}setattr({expr(target[2])}, {target[3]!r}, {expr(item[3])})"]
        return [f"{space}_set({expr(target[2])}, {expr(target[3])}, {expr(item[3])})"]
    if kind == "expr":
        return [space + expr(item[2])]
    return [space + kind]


def loop_over(item):
    # Counting doesn't need the whole list in memory
    if item[0] == "call" and item[2][:1] == ("name",) and item[2][2] == "range":
        return f"_steps({', '.join(map(expr, item[3]))})"
    return f"_iter({expr(item)})"


def expr(item):
    kind = item[0]
    if kind == "num":
        return number(item[2])
    if kind == "str":
        return repr(item[2])
    if kind == "name":
        return item[2] + "_"
    if kind == "bool":
        return str(item[2])
    if kind == "null":
        return "None"
    if kind == "list":
        return f"[{', '.join(map(expr, item[2]))}]"
    if kind == "dict":
        return "{" + ", ".join(f"{key!r}: {expr(value)}" for key, value in item[2]) + "}"
    if kind == "not":
        return f"(not {expr(item[2])})"
    if kind == "neg":
        return f"_neg({expr(item[2])})"
    if kind == "index":
        return f"_get({expr(item[2])}, {expr(item[3])})"
    if kind == "slice":
        return f"_slice({', '.join('None' if part is None else expr(part) for part in item[2:])})"
    if kind == "attr":
        if keyword.iskeyword(item[3]):
            return f"getattr({expr(item[2])}, {item[3]!r})"
        # Brackets because 5.real is not valid Python
        box = f"({expr(item[2])})" if item[2][0] == "num" else expr(item[2])
        return f"{box}.{item[3]}"
    if kind == "call":
        function = item[2]
        is_builtin = function[0] == "name" and function[2] in BUILTINS
        name = "_" + function[2] if is_builtin else expr(function)
        return f"{name}({', '.join(map(expr, item[3]))})"
    if item[2] in ("and", "or"):
        return f"({expr(item[3])} {item[2]} {expr(item[4])})"
    if item[2] == "!=":
        return f"(not _eq({expr(item[3])}, {expr(item[4])}))"
    return f"{HELPERS[item[2]]}({expr(item[3])}, {expr(item[4])})"
