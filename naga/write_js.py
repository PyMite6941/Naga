# Stage 4: tree -> JavaScript source
import json

from naga.builtins import BUILTINS, JS_GLOBALS
from naga.runtime import JAVASCRIPT, JAVASCRIPT_PAGE
from naga.write_python import HELPERS, number


def write_js(tree):
    _, _, imports, functions = tree
    servers = {item[3] for item in functions if item[2] == "server"}
    writer = Writer(servers)
    lines = ["// Made by the Naga compiler. Change the .naga file, not this one."]
    for kind, _, package, alias in imports:
        if kind == "import_js" and package == JS_GLOBALS:
            lines.append(f"const {alias}_ = globalThis;")
        elif kind == "import_js":
            lines.append(f"import {alias}_ from {json.dumps('https://esm.sh/' + package)};")
    lines += [JAVASCRIPT, JAVASCRIPT_PAGE]
    for item in functions:
        if item[2] == "client":
            names = ", ".join(name + "_" for name in item[4])
            writer.temporary = 0
            body = writer.block(item[5], 1)
            if writer.temporary:
                body.insert(0, f"    let {', '.join(f'_t{i + 1}' for i in range(writer.temporary))};")
            lines += ["", f"async function {item[3]}_({names}) {{", *body, "    return null;", "}"]
    lines += ["", "main_().catch(_fail);", ""]
    return "\n".join(lines)


class Writer:
    def __init__(self, servers):
        self.servers = servers
        self.temporary = 0

    def block(self, body, depth):
        return [line for item in body for line in self.statement(item, depth)]

    def statement(self, item, depth):
        kind = item[0]
        space = "    " * depth
        if kind == "let":
            return [f"{space}let {item[2]}_ = {self.expr(item[3])};"]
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
            head = f"{space}for (let {item[2]}_ of {self.loop_over(item[3])}) {{"
            return [head, *self.block(item[4], depth + 1), space + "}"]
        if kind == "assign":
            target = item[2]
            if target[0] == "name":
                return [f"{space}{target[2]}_ = {self.expr(item[3])};"]
            if target[0] == "attr":
                return [f"{space}_set_attr({self.expr(target[2])}, {json.dumps(target[3])}, {self.expr(item[3])});"]
            return [f"{space}_set({self.expr(target[2])}, {self.expr(target[3])}, {self.expr(item[3])});"]
        if kind == "expr":
            text = self.expr(item[2])
            # A line starting with { would be read as a block
            return [f"{space}({text});" if text.startswith("{") else f"{space}{text};"]
        return [f"{space}{kind};"]

    def loop_over(self, item):
        if item[0] == "call" and item[2][:1] == ("name",) and item[2][2] == "range":
            return f"_steps({self.all(item[3])})"
        return f"_iter({self.expr(item)})"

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
        if kind == "name":
            return item[2] + "_"
        if kind == "bool":
            return "true" if item[2] else "false"
        if kind == "null":
            return "null"
        if kind == "list":
            return f"[{self.all(item[2])}]"
        if kind == "dict":
            # [key] keeps "__proto__" an ordinary key
            pairs = (f"[{json.dumps(key)}]: {self.expr(value)}" for key, value in item[2])
            return "{" + ", ".join(pairs) + "}"
        if kind == "not":
            return f"(!{self.condition(item[2])})"
        if kind == "neg":
            return f"_neg({self.expr(item[2])})"
        if kind == "index":
            return f"_get({self.expr(item[2])}, {self.expr(item[3])})"
        if kind == "slice":
            return f"_slice({', '.join('null' if part is None else self.expr(part) for part in item[2:])})"
        if kind == "attr":
            return f"_attr({self.expr(item[2])}, {json.dumps(item[3])})"
        if kind == "call":
            return self.call(item)
        if item[2] in ("and", "or"):
            # The left side is kept in a temporary, so it only runs once
            self.temporary += 1
            name = f"_t{self.temporary}"
            test = f"_true({name} = {self.expr(item[3])})"
            right = self.expr(item[4])
            return f"({test} ? {right} : {name})" if item[2] == "and" else f"({test} ? {name} : {right})"
        if item[2] == "!=":
            return f"(!_eq({self.expr(item[3])}, {self.expr(item[4])}))"
        return f"{HELPERS[item[2]]}({self.expr(item[3])}, {self.expr(item[4])})"

    def call(self, item):
        function, arguments = item[2], self.all(item[3])
        if function[0] == "attr":
            # Called directly on its box, so 'this' is right
            box = self.expr(function[2])
            return f"(await ({box}).{function[3]}({arguments}))"
        if function[0] == "name" and function[2] in BUILTINS:
            return f"_{function[2]}({arguments})"
        if function[0] == "name" and function[2] in self.servers:
            return f"(await _call_server({json.dumps(function[2])}, [{arguments}]))"
        return f"(await {self.expr(function)}({arguments}))"
