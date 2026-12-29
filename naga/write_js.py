# Stage 4: tree -> JavaScript source
import json

from naga.builtins import BUILTINS, HELPER, JS_GLOBALS, WAITS
from naga.checker import least, yields
from naga.link import in_order
from naga.runtime import JAVASCRIPT, JAVASCRIPT_PAGE
from naga.write_python import HELPERS, live_names, mangle, number, timers


def write_js(tree, packages=()):
    # packages is the npm packages that the environment has a local copy of
    _, _, imports, functions, shared, classes = tree
    servers = {item[3]: yields(item[5]) for item in functions if item[2] == "server"}
    needs = {item[3]: amount(item) for item in functions if item[2] == "server"}
    live = live_names(tree)
    writer = Writer(servers, live, {item[3]: item for item in classes}, needs)
    lines = ["// Made by the Naga compiler. Change the .naga file, not this one."]
    for kind, _, package, alias in imports:
        if kind == "import_js" and package == JS_GLOBALS:
            lines.append(f"const {mangle(alias)} = globalThis;")
        elif kind == "import_js":
            name = package_name(package)
            address = f"/packages/{file_name(name)}" if package in packages else "https://esm.sh/" + package
            lines.append(f"import * as _module{mangle(alias)} from {json.dumps(address)};")
            # Some packages are one thing, and some are a box of things
            lines.append(f"const {mangle(alias)} = _module{mangle(alias)}.default ?? _module{mangle(alias)};")
    lines += [JAVASCRIPT, JAVASCRIPT_PAGE]
    for item in in_order(classes):
        if item[2] != "server":
            lines += ["", *writer.class_(item)]
    shared_temporaries = 0
    for item in shared:
        if item[2] == "client":
            writer.temporary = 0
            text = f"let {mangle(item[3])} = {writer.expr(item[4])};"
            lines += [f"let _t{i + 1};" for i in range(shared_temporaries, writer.temporary)]
            shared_temporaries = max(shared_temporaries, writer.temporary)
            lines.append(text)
    for item in functions:
        if item[2] == "client":
            names = ", ".join(map(mangle, item[4]))
            lines += ["", f"async function {mangle(item[3])}({names}) {{", *writer.body(item[5], 1), "    return null;", "}"]
    if any(item[2] == "client" for item in classes):
        # Objects on the page are drawn again when one of these changes too
        lines += ["", f"_page_lets = () => [{', '.join(mangle(item[3]) for item in shared if item[2] == 'client')}];"]
    start = "_start_live().then(frontend_)" if live else "frontend_()"
    if waiting := timers(tree, "client"):
        start += ".then(() => { " + " ".join(f"_every({seconds}, {name}).catch(_report);" for seconds, name in waiting) + " })"
    lines += ["", start + ".catch(_report);", ""]
    return "\n".join(lines)


def amount(item):
    # How many values it takes: 2, or 1, 2 for one or two
    fewest, most = least(item), len(item[4])
    return str(most) if fewest == most else f"{fewest}, {most}"


def package_name(package):
    # "@scope/name@1.2/part" -> "@scope/name/part"
    head, at, rest = package[1:].partition("@")
    return package[0] + head + (rest[rest.index("/") :] if "/" in rest else "" if at else "")


def file_name(name):
    return name.replace("/", "__") + ".js"


class Writer:
    def __init__(self, servers, live, classes, needs):
        self.needs = needs
        self.servers = servers
        self.classes = classes
        self.live = live
        self.temporary = 0

    def body(self, body, depth):
        self.temporary = 0
        lines = self.block(body, depth)
        return self.temporaries(depth) + lines

    def temporaries(self, depth):
        return ["    " * depth + f"let {', '.join(f'_t{i + 1}' for i in range(self.temporary))};"] if self.temporary else []

    def class_(self, item):
        _, _, side, name, base, fields, methods = item
        above = mangle(base[2]) if base is not None else "_Object"
        lines = [f"class {mangle(name)} extends {above} {{"]
        if fields:
            self.temporary = 0
            firsts = []
            for _, _, field, value in fields:
                word = json.dumps(field)
                first = "null" if value is None else self.expr(value)
                firsts.append(f"        _self[{word}] = Object.hasOwn(_given, {word}) ? _given[{word}] : {first};")
            lines += ["    static async _fill(_self, _given) {", *self.temporaries(2), "        await super._fill(_self, _given);", *firsts, "    }"]
        for _, _, _, method, parameters, body in methods:
            lines.append(f"    async {method}({', '.join(map(mangle, parameters))}) {{")
            wanted = amount(("fn", 0, side, method, parameters, body))
            lines += [f'        _count("{method}", arguments, {wanted});', "        const self_ = this;"]
            lines += [*self.body(body, 2), "        return null;", "    }"]
        inputs = {method[3]: [least(method), *(word.rstrip(".") for word in method[4])] for method in methods if method[4]}
        return [*lines, "}", f"_class({mangle(name)}, {json.dumps(name)}, \"{side}\", {json.dumps([field[2] for field in fields])}, {json.dumps(inputs)});"]

    def block(self, body, depth):
        return [line for item in body for line in self.statement(item, depth)]

    def statement(self, item, depth):
        kind = item[0]
        space = "    " * depth
        if kind == "let":
            return [f"{space}let {mangle(item[2])} = {self.expr(item[3])};"]
        if kind == "return":
            return [f"{space}return {self.expr(item[2]) if item[2] is not None else 'null'};"]
        if kind == "if":
            lines, word = [], "if"
            while True:
                lines += [f"{space}{word} ({self.condition(item[2])}) {{", *self.block(item[3], depth + 1)]
                no = item[4]
                if no and len(no) == 1 and no[0][0] == "if":
                    item, word = no[0], "} else if"
                    continue
                return lines + ([f"{space}}} else {{", *self.block(no, depth + 1)] if no else []) + [space + "}"]
        if kind == "while":
            return [f"{space}while ({self.condition(item[2])}) {{", *self.block(item[3], depth + 1), space + "}"]
        if kind == "for":
            word = "for await" if self.is_stream(item[3]) else "for"
            head = f"{space}{word} (let {mangle(item[2])} of {self.loop_over(item[3])}) {{"
            return [head, *self.block(item[4], depth + 1), space + "}"]
        if kind == "assign":
            target = item[2]
            if target[0] == "name":
                return [f"{space}{mangle(target[2])} = {self.expr(item[3])};"]
            if target[0] == "attr":
                return [f"{space}_set_attr({self.expr(target[2])}, {json.dumps(target[3])}, {self.expr(item[3])});"]
            return [f"{space}_set({self.expr(target[2])}, {self.expr(target[3])}, {self.expr(item[3])});"]
        if kind == "try":
            inside = [f"{space}    let {mangle(item[3])} = _message(_error);"] if item[3] else []
            lines = [f"{space}try {{", *self.block(item[2], depth + 1)]
            if item[4] is not None:
                lines += [f"{space}}} catch (_error) {{", *inside, *self.block(item[4], depth + 1)]
            if item[5] is not None:
                lines += [f"{space}}} finally {{", *self.block(item[5], depth + 1)]
            return [*lines, space + "}"]
        if kind == "live":
            return [f"{space}await _live_block(async () => {{", *self.block(item[2], depth + 1), space + "});"]
        if kind == "every":
            return []
        if kind == "default":
            return [f"{space}if ({mangle(item[2])} === undefined) {mangle(item[2])} = {self.expr(item[3])};"]
        if kind == "type":
            return [f'{space}_need_type({mangle(item[2])}, "{item[3]}", "{item[2].rstrip(".")}");']
        if kind == "expr":
            text = self.expr(item[2])
            # A line starting with { would be read as a block
            return [f"{space}({text});" if text.startswith("{") else f"{space}{text};"]
        return [f"{space}{kind};"]

    def loop_over(self, item):
        if item[0] == "call" and item[2][:1] == ("name",) and item[2][2] == "range":
            return f"_steps({self.all(item[3])})"
        if self.is_stream(item):
            return f"_stream_server({json.dumps(item[2][2])}, [{self.all(item[3])}])"
        return f"_iter({self.expr(item)})"

    def is_stream(self, item):
        return item[0] == "call" and item[2][0] == "name" and self.servers.get(item[2][2], False)

    def condition(self, item):
        # JavaScript has its own idea of what counts as true, so _true follows Python's
        if item[0] == "bin" and item[2] in ("and", "or"):
            symbol = "&&" if item[2] == "and" else "||"
            return f"({self.condition(item[3])} {symbol} {self.condition(item[4])})"
        sure = item[0] in ("not", "bool") or item[0] == "bin" and item[2] in ("==", "!=", "<", ">", "<=", ">=", "in")
        return self.expr(item) if sure else f"_true({self.expr(item)})"

    def all(self, items):
        return ", ".join(map(self.expr, items))

    def expr(self, item):
        kind = item[0]
        if kind == "num":
            return number(item[2])
        if kind == "str":
            return json.dumps(item[2])
        if kind == "name" and item[2] in self.servers:
            return f"_backend({json.dumps(item[2])}, {self.needs[item[2]]})"
        if kind == "name":
            return f"_live_get({json.dumps(item[2])})" if item[2] in self.live else mangle(item[2])
        if kind == "bool":
            return "true" if item[2] else "false"
        if kind == "null":
            return "null"
        if kind == "missing":
            return "undefined"
        if kind == "small":
            return self.small(item)
        if kind == "list":
            return f"[{self.all(item[2])}]"
        if kind == "dict":
            # [key] keeps "__proto__" an ordinary key
            pairs = (f"[{json.dumps(key) if type(key) is str else f'_key({self.expr(key)})'}]: {self.expr(value)}" for key, value in item[2])
            return "{" + ", ".join(pairs) + "}"
        if kind == "not":
            return f"(!{self.condition(item[2])})"
        if kind == "neg":
            return f"_neg({self.expr(item[2])})"
        if kind == "index":
            return f"_get({self.expr(item[2])}, {self.expr(item[3])})"
        if kind == "slice":
            return f"_slice({', '.join('null' if part is None else self.expr(part) for part in item[2:])})"
        if kind == "mine":
            return f"_mine({self.expr(item[2])})"
        if kind == "attr":
            return f"_attr({self.expr(item[2])}, {json.dumps(item[3])})"
        if kind == "call":
            return self.call(item)
        if kind == "pick":
            return f"({self.condition(item[2])} ? {self.expr(item[3])} : {self.expr(item[4])})"
        if kind == "comp":
            names = ", ".join(map(mangle, item[3].split(" ")))
            amount = 1 if "," not in names else names.count(",") + 1
            over = f"_iter({self.expr(item[4])})" if amount == 1 else f"_apart({self.expr(item[4])}, {amount})"
            test = "" if item[5] is None else f"!{self.condition(item[5])} ? null : "
            return f"(await _gather({over}, async ({names if amount == 1 else f'[{names}]'}) => {test}[{self.expr(item[2])}]))"
        if kind == "tag":
            return self.tag(item)
        if kind == "handler":
            return self.handler(item[2])
        if item[2] in ("and", "or"):
            # The left side is kept in a temporary, so it only runs once
            self.temporary += 1
            name = f"_t{self.temporary}"
            test = f"_true({name} = {self.expr(item[3])})"
            right = self.expr(item[4])
            return f"({test} ? {right} : {name})" if item[2] == "and" else f"({test} ? {name} : {right})"
        if item[2] == "!=":  # Python has its own, for packages
            return f"(!_eq({self.expr(item[3])}, {self.expr(item[4])}))"
        return f"{HELPERS[item[2]]}({self.expr(item[3])}, {self.expr(item[4])})"

    def tag(self, item):
        _, _, what, attributes, children = item
        given = ", ".join(f"[{json.dumps(name)}]: {self.expr(value)}" for _, _, name, value in attributes)
        inside = f"{{{given}}}, [{self.all(children)}]"
        if type(what) is str:
            return f"_tag({json.dumps(what)}, {inside})"
        return f"(await _tagged({mangle(what[2])}, {self.first_names(what[2])}, {inside}))"

    def first_names(self, name):
        # What init wants, in order. null if there is no init
        while name is not None:
            item = self.classes[name]
            for method in item[6]:
                if method[3] == "init":
                    return json.dumps([word.rstrip(".") for word in method[4]])
            name = item[4] and item[4][2]
        return "null"

    def handler(self, item):
        if item[0] != "call":
            return self.expr(item)
        inside, text = self.later(item)
        return f"async () => {{ {inside}{text}; }}"

    def later(self, item):
        # This runs later, so it can't share its temporaries with the code around it
        before, self.temporary = self.temporary, 0
        text = self.expr(item)
        inside = "".join(line.strip() + " " for line in self.temporaries(0))
        self.temporary = before
        return inside, text

    def small(self, item):
        _, _, names, around, body = item
        inside, text = self.later(body)
        text = f"{{ {inside}return {text}; }}" if inside else f"({text})" if text.startswith("{") else text
        text = f"async ({', '.join(map(mangle, names))}) => {text}"
        if around:
            # The variables around it are remembered as they are now
            around = ", ".join(map(mangle, around))
            text = f"(({around}) => {text})({around})"
        return f"_small({len(names)}, {text})"

    def call(self, item):
        function = item[2]
        if item[3] and item[3][-1][0] == "named":
            plain = self.all([part for part in item[3] if part[0] != "named"])
            named = ", ".join(f"[{json.dumps(part[2])}]: {self.expr(part[3])}" for part in item[3] if part[0] == "named")
            return f"(await _run_named({self.expr(function[2])}, {json.dumps(function[3])}, [{plain}], {{{named}}}))"
        arguments = self.all(item[3])
        if function[0] == "attr":
            # Called directly on its box, so 'this' is right
            if function[2][0] == "name" and function[2][2] == "super":
                return f"(await super.{function[3]}({arguments}))"
            return f"(await _run({self.expr(function[2])}, {json.dumps(function[3])}, [{arguments}]))"
        if function[0] == "name" and function[2] in BUILTINS:
            text = f"{HELPER.get(function[2], '_' + function[2].lstrip('.'))}({arguments})"
            return f"(await {text})" if function[2] in WAITS else text
        if function[0] == "name" and function[2] in self.classes:
            return f"(await _new({mangle(function[2])}, [{arguments}]))"
        if function[0] == "name" and function[2] in self.servers:
            return f"(await _call_server({json.dumps(function[2])}, [{arguments}]))"
        return f"(await {self.expr(function)}({arguments}))"
