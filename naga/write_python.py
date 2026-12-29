# Stage 3: tree -> Python source
import json
import keyword

from naga.builtins import BUILTINS, HELPER
from naga.checker import LIVE, PRIVATE, least, names_in
from naga.link import in_order
from naga.runtime import PYTHON, PYTHON_SERVER

HELPERS = {
    "//": "_floor", "in": "_has", "+=": "_grow", "+": "_add", "-": "_sub", "*": "_mul", "/": "_div", "%": "_mod", "**": "_pow",
    "==": "_eq", "!=": "_ne", "<": "_less", ">": "_more", "<=": "_less_eq", ">=": "_more_eq",
}  # fmt: skip


def mangle(name):
    # A name from a library has a dot in it: ai.ask
    return f"_{name.replace('.', '__')}_" if "." in name else name + "_"


def client_file(address):
    # "/shop/new-books" -> "client.shop.new-books.js"
    return f"client{address.rstrip('/').replace('/', '.')}.js"


def live_names(tree):
    # The live variables that this page uses. Only these are sent to it
    used = set()
    for item in tree[3]:
        if item[2] == "client":
            names_in(item[5], used)
    for item in tree[5]:
        if item[2] == "client":
            names_in(item[5:], used)
    return [item[3] for item in tree[4] if item[2] in LIVE and item[3] in used]


def timers(tree, side):
    return [(number(item[5][0][2]), mangle(item[3])) for item in tree[3] if item[2] == side and item[3].startswith("every.")]


def assigned(body, found):
    # Every plain variable given a new value in these statements
    for item in body:
        if item[0] == "assign" and item[2][0] == "name":
            found.add(item[2][2])
        for part in item[2:]:
            if type(part) is list:
                assigned(part, found)
    return found


def number(text):
    # 007 is an error in Python and means something else in JavaScript
    return text.lstrip("0") or "0" if "." not in text else repr(float(text))


def is_terminal(functions):
    return "frontend" not in [item[3] for item in functions]


def write_python(tree):
    _, _, imports, functions, shared, classes = tree
    private = [item for item in shared if item[2] in PRIVATE]
    if private:
        names = {item[3] for item in private}
        functions = [mine(item, names) if item[2] == "server" else item for item in functions]
        shared = [mine(item, names) if item[2] != "client" else item for item in shared]
        classes = [mine(item, names) if item[2] == "server" else item for item in classes]
    lines = ["# Made by the Naga compiler. Change the .naga file, not this one.", PYTHON]
    if not is_terminal(functions) and any(kind == "import_python" for kind, *_ in imports):
        lines.append('__import__("os").environ.setdefault("MPLBACKEND", "Agg")  # pictures go to the page, not into a window')
    lines += [f"import {package} as {mangle(alias)}" for kind, _, package, alias in imports if kind == "import_python"]
    changeable = {item[3] for item in shared if item[2] != "client"}
    for item in functions:
        if item[2] == "server":
            lines += ["", "", *function(item, changeable)]
    for item in in_order(classes):
        if item[2] != "client":
            # A class for both sides has no shared variables, so a name that's also one of those is its own
            lines += ["", "", *class_(item, changeable if item[2] == "server" else set())]
    if private:
        firsts = [f"    {json.dumps(mangle(item[3]))}: lambda: {expr(item[4])}," for item in shared if item[2] in PRIVATE]
        lines += ["", "", "_mine = _Mine({", *firsts, "})"]
    lines += [""] + [first_value(item) for item in shared if item[2] != "client" and item[2] not in PRIVATE]
    if saved := [item[3] for item in shared if item[2] == "saved"]:
        lines += ["", "_saved = {", *(f"    {json.dumps(name)}: lambda: {mangle(name)}," for name in saved), "}"]

    # Only functions that the frontend uses can be reached over the network
    called = set()
    names_in([[item[5:] for item in [*functions, *classes] if item[2] == "client"], [item[4] for item in shared if item[2] == "client"]], called)
    table = [
        f"    {json.dumps(item[3])}: ({mangle(item[3])}, {least(item)}, {len(item[4])}),"
        for item in functions
        if item[2] == "server" and item[3] in called
    ]
    if any(item[0] == "private" for item in imports):
        lines += ["", "", 'if __name__ == "__main__":', '    _sys.exit("a private program needs the native naga, because only that one can keep it private")']
    if is_terminal(functions):
        start = [f"    _every({seconds}, {name})" for seconds, name in timers(tree, "server")]
        lines += ["", "", 'if __name__ == "__main__":', *start, "    _run_main(backend_)", ""]
    else:
        lines += ["", "", "_functions = {", *table, "}"]
        pages = getattr(tree, "pages", None) or {"/": tree}
        hidden = {item[3] for item in private}
        used = dict.fromkeys(name for page in pages.values() for name in live_names(page))
        lines += ["_live = {", *(f"    {json.dumps(name)}: lambda: {'_mine.' if name in hidden else ''}{mangle(name)}," for name in used), "}"]
        lines += [f"_private = {{{', '.join(json.dumps(name) for name in used if name in hidden)}}}" if hidden & {*used} else "_private = ()"]
        lines += ["_pages = {", *(f"    {json.dumps(address)}: ({json.dumps(client_file(address))}, {json.dumps(live_names(page))})," for address, page in pages.items()), "}"]
        lines.append("_begin = " + ("backend_" if any(item[3] == "backend" for item in functions) else "None"))
        lines += [f"_timers = [{', '.join(f'({seconds}, {name})' for seconds, name in timers(tree, 'server'))}]", PYTHON_SERVER]
    return "\n".join(lines)


def mine(item, names):
    # Every visitor has their own of these, so they're looked up in _mine
    if type(item) is list:
        return [mine(part, names) for part in item]
    if not isinstance(item, tuple):
        return item
    if len(item) == 3 and item[0] == "name" and item[2] in names:
        return (*item, "mine")
    return tuple(mine(part, names) for part in item)


def first_value(item):
    value = expr(item[4])
    # What was kept last time wins
    return f"{mangle(item[3])} = " + (f"_kept({json.dumps(item[3])}, lambda: {value})" if item[2] == "saved" else value)


def function(item, shared):
    optional = {part[2] for part in item[5] if part[0] == "default"}
    names = ", ".join(mangle(name) + ("=_missing" if name in optional else "") for name in item[4])
    changed = sorted(assigned(item[5], set()) & shared)
    extra = [f"    global {', '.join(map(mangle, changed))}"] if changed else []
    return [f"def {mangle(item[3])}({names}):", *extra, *block(item[5], 1)]


def class_(item, shared):
    # Methods are written as normal functions, so names in them can't clash with Python's own rules for classes
    _, line, side, name, base, fields, methods = item
    start = "_of_" + mangle(name)
    lines, table = [], []
    for _, _, _, method, parameters, body in methods:
        body = with_above(body, mangle(base[2]) if base is not None else "")
        made = function(("fn", line, side, "", ["self", *parameters], body), shared)
        lines += [made[0].replace("def _(", f"def {start}{method}(", 1), *made[1:], "", ""]
        names = [name.rstrip(".") for name in parameters]
        table.append(f"{json.dumps(method)}: ({start}{method}, {least(('fn', line, side, method, parameters, body))}, {json.dumps(names)})")
    firsts = [f"{json.dumps(field)}: " + ("None" if value is None else f"lambda: {expr(value)}") for _, _, field, value in fields]
    above = mangle(base[2]) if base is not None else "_Object"
    return [*lines, f"{mangle(name)} = _class({json.dumps(name)}, {above}, {json.dumps(side)}, {{{', '.join(firsts)}}}, {{{', '.join(table)}}})"]


def with_above(item, above):
    # super becomes the class above this one. It's known here, because it isn't always the class above the object's own
    if type(item) is list:
        return [with_above(part, above) for part in item]
    if not isinstance(item, tuple):
        return item
    if len(item) == 3 and item[0] == "name" and item[2] == "super":
        return (*item, above)
    return tuple(with_above(part, above) for part in item)


def block(body, depth):
    if not body:
        return ["    " * depth + "pass"]
    return [line for item in body for line in statement(item, depth)]


def statement(item, depth):
    kind = item[0]
    space = "    " * depth
    if kind == "let":
        return [f"{space}{mangle(item[2])} = {expr(item[3])}"]
    if kind == "return":
        return [f"{space}return" + (f" {expr(item[2])}" if item[2] is not None else "")]
    if kind == "yield":
        return [f"{space}yield {expr(item[2])}"]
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
        return [f"{space}for {mangle(item[2])} in {loop_over(item[3])}:", *block(item[4], depth + 1)]
    if kind == "assign":
        target = item[2]
        if target[0] == "name":
            return [f"{space}{expr(target)} = {expr(item[3])}"]
        if target[0] == "attr":
            return [f"{space}setattr({expr(target[2])}, {target[3]!r}, {expr(item[3])})"]
        return [f"{space}_set({expr(target[2])}, {expr(target[3])}, {expr(item[3])})"]
    if kind == "try":
        inside = [f"{space}    {mangle(item[3])} = _message(_error)"] if item[3] else []
        lines = [f"{space}try:", *block(item[2], depth + 1)]
        if item[4] is not None:
            lines += [f"{space}except Exception as _error:", *inside, *(block(item[4], depth + 1) if item[4] or not inside else [])]
        return lines + ([f"{space}finally:", *block(item[5], depth + 1)] if item[5] is not None else [])
    if kind == "every":
        return [space + "pass"]
    if kind == "default":
        return [f"{space}if {mangle(item[2])} is _missing:", f"{space}    {mangle(item[2])} = {expr(item[3])}"]
    if kind == "type":
        return [f'{space}_need_type({mangle(item[2])}, "{item[3]}", "{item[2].rstrip(".")}")']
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
        return ("_mine." if len(item) > 3 and item[3] == "mine" else "") + mangle(item[2])
    if kind == "bool":
        return str(item[2])
    if kind == "null":
        return "None"
    if kind == "list":
        return f"[{', '.join(map(expr, item[2]))}]"
    if kind == "dict":
        return "{" + ", ".join(f"{repr(key) if type(key) is str else f'_key({expr(key)})'}: {expr(value)}" for key, value in item[2]) + "}"
    if kind == "not":
        return f"(not {expr(item[2])})"
    if kind == "neg":
        return f"_neg({expr(item[2])})"
    if kind == "index":
        return f"_get({expr(item[2])}, {expr(item[3])})"
    if kind == "slice":
        return f"_slice({', '.join('None' if part is None else expr(part) for part in item[2:])})"
    if kind == "mine":
        return expr(item[2])
    if kind == "pick":
        return f"({expr(item[3])} if {expr(item[2])} else {expr(item[4])})"
    if kind == "comp":
        names = item[3].split(" ")
        over = f"_iter({expr(item[4])})" if len(names) == 1 else f"_apart({expr(item[4])}, {len(names)})"
        test = "" if item[5] is None else f" if {expr(item[5])}"
        return f"[{expr(item[2])} for {', '.join(map(mangle, names))} in {over}{test}]"
    if kind == "attr":
        if keyword.iskeyword(item[3]):
            return f"getattr({expr(item[2])}, {item[3]!r})"
        # Brackets because 5.real is not valid Python
        box = f"({expr(item[2])})" if item[2][0] == "num" else expr(item[2])
        return f"{box}.{item[3]}"
    if kind == "named":
        return f"{item[2]}={expr(item[3])}"
    if kind == "missing":
        return "_missing"
    if kind == "small":
        # The variables around it are remembered as they are now
        names = [*map(mangle, item[2]), *(f"{mangle(name)}={mangle(name)}" for name in item[3])]
        return f"_small({len(item[2])}, lambda {', '.join(names)}: {expr(item[4])})"
    if kind == "call":
        function = item[2]
        if function[0] == "attr" and function[2][0] == "name" and len(function[2]) == 4:
            above = ", ".join(["self_", *map(expr, item[3])])
            return f"{function[2][3]}.{function[3]}({above})"
        if item[3] and item[3][-1][0] == "named":
            return f"_named({expr(function[2])}).{function[3]}({', '.join(map(expr, item[3]))})"
        is_builtin = function[0] == "name" and function[2] in BUILTINS
        if function[0] == "name" and function[2] == ".format":
            return f"_format({expr(item[3][0])}, {item[3][1][2]!r})"
        name = HELPER.get(function[2], "_" + function[2].lstrip(".")) if is_builtin else expr(function)
        return f"{name}({', '.join(map(expr, item[3]))})"
    if item[2] in ("and", "or"):
        return f"({expr(item[3])} {item[2]} {expr(item[4])})"
    return f"{HELPERS[item[2]]}({expr(item[3])}, {expr(item[4])})"
