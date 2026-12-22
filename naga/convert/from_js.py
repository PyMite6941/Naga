# JavaScript source -> Naga tree
from naga.builtins import JS_GLOBALS
from naga.convert.common import ConvertError, Lowerer, Unsupported, assign, call, name, negate, place, text
from naga.convert.js_parser import parse_js

COMPARE = {"===": "==", "==": "==", "!==": "!=", "!=": "!=", "<": "<", ">": ">", "<=": "<=", ">=": ">="}
NULL = ("null", 0)
# These call the function they are given later, and don't use what it returns
CALLS_LATER = ("setTimeout", "setInterval", "addEventListener", "requestAnimationFrame", "queueMicrotask")
LOOPS = ("map", "filter", "forEach", "some", "every", "find", "reduce")
TRUTH = "[] and {} count as false in Naga, like in Python"


def walk(node):
    if isinstance(node, (tuple, list)):
        if node and isinstance(node, tuple) and isinstance(node[0], str) and len(node) > 1 and isinstance(node[1], int):
            yield node
        for part in node:
            yield from walk(part)


def walk_here(node):
    # Like walk, but doesn't go into other functions
    if isinstance(node, (tuple, list)):
        if isinstance(node, tuple) and node[:1] == ("function",):
            return
        if node and isinstance(node, tuple) and isinstance(node[0], str) and len(node) > 1 and isinstance(node[1], int):
            yield node
        for part in node:
            yield from walk_here(part)


def changed(node, wanted):
    # Is this variable given a new value in here?
    return any(
        item[0] == "assign" and item[3][0] == "name" and item[3][2] == wanted
        or item[0] == "update" and item[4][0] == "name" and item[4][2] == wanted
        for item in walk(node)
    )


def is_constant(node):
    if node is not None and node[0] == "unary" and node[2] == "-":
        node = node[3]
        return node[0] == "num"
    return node is not None and node[0] in ("num", "str", "bool", "null")


def kind_of(node):
    # What we can be sure a JavaScript expression gives, or None
    kind = node[0]
    if kind in ("num", "bool", "str"):
        return kind
    if kind == "template":
        return "str"
    if kind == "unary":
        return {"!": "bool", "-": "num", "+": "num", "delete": "bool"}.get(node[2])
    if kind == "update" or kind == "member" and node[3] == "length":
        return "num"
    if kind == "binary":
        symbol = node[2]
        if symbol in COMPARE or symbol in ("in", "instanceof"):
            return "bool"
        kinds = kind_of(node[3]), kind_of(node[4])
        if symbol == "+":
            return "str" if "str" in kinds else "num" if kinds == ("num", "num") else None
        if symbol in ("&&", "||"):
            return kinds[0] if kinds[0] == kinds[1] else None
        return "num" if symbol != "??" else None
    if kind == "choose":
        kinds = kind_of(node[3]), kind_of(node[4])
        return kinds[0] if kinds[0] == kinds[1] else None
    if kind == "call":
        function = node[2]
        if function[0] == "name":
            return {"String": "str", "Number": "num", "Boolean": "bool", "parseInt": "num", "parseFloat": "num"}.get(function[2])
        if function[0] == "member":
            if function[2] == ("name", function[2][1], "Math"):
                return "num"
            return {"toString": "str", "toFixed": "str", "join": "str", "toUpperCase": "str", "toLowerCase": "str",
                    "trim": "str", "startsWith": "bool", "endsWith": "bool", "includes": "bool"}.get(function[3])  # fmt: skip
    return None


def convert_js(source):
    body, comments = parse_js(source)
    return JsConverter().program(body, comments)


class JsConverter(Lowerer):
    def program(self, body, comments):
        self.functions, self.packages, self.constants, self.globals = {}, {}, {}, set()
        self.scopes, self.visible, self.lifted = [], [set()], []
        self.top.add("main")
        code = []
        for item in body:
            made = self.named_function(item)
            if made:
                self.functions[made[2]] = [None, made]
            elif item[0] == "import":
                self.packages[item[2]] = item
            elif item[0] == "declare" and len(item[3]) == 1 and self.required(item[3][0][1]):
                self.packages[item[3][0][0]] = ("import", item[1], item[3][0][0], item[3][0][1][3][0][2])
            else:
                code.append(item)

        # main() on its own at the end is what Naga does anyway
        main = self.functions.get("main")
        calls_main = [item for item in code if item[0] == "expr" and item[2] == ("call", item[2][1], ("name", item[2][1], "main"), [])]
        main_is_main = main is not None and not main[1][3] and len(code) == len(calls_main) == 1
        for key, entry in self.functions.items():
            if key == "main" and main_is_main:
                entry[0] = "main"
            else:
                entry[0] = self.fresh_top("js_main" if key == "main" else key)
        if main_is_main:
            code = []
        for alias, (_, line, _, package) in self.packages.items():
            if package.startswith((".", "/", "http", "node:")):
                self.problems.append((line, f'only npm packages can be imported, not "{package}".'))
            else:
                self.packages[alias] = self.use("import_js", package, alias)

        for item in code:
            for node in walk_here(item) if item[0] != "declare" else [item]:
                if node[0] == "declare" and (node is item or node[2] == "var"):
                    self.globals |= {key for key, _ in node[3]}
        for item in code:
            if item[0] == "declare" and item[2] != "var":
                for key, value in item[3]:
                    if is_constant(value) and not changed(body, key):
                        self.constants[key] = value

        result = []
        for new, item in self.functions.values():
            try:
                result.append(self.function(new, item))
            except Unsupported as problem:
                self.problems.append(problem.problem)
        if not main_is_main:
            used = {node[2] for node in walk(code) if node[0] == "name"}
            kept = []
            for item in code:
                if item[0] == "declare":
                    left = [pair for pair in item[3] if pair[0] in used or pair[0] not in self.constants]
                    item = (*item[:3], left)
                kept.append(item)
            result.append(("fn", 0, "client", "main", [], self.body(kept, [])[1]))
        if self.problems:
            raise ConvertError(sorted(self.problems))
        if not main_is_main and not code:
            self.note(0, "main is empty, because the JavaScript file only had functions. Call one from it")
        if comments:
            self.note(0, "comments are not copied")
        # Functions made from callbacks go first, and main reads best at the end
        result.sort(key=lambda item: item[3] == "main")
        return ("program", 1, self.import_nodes(), [*self.lifted, *result]), self.note_list()

    def required(self, value):
        return (
            value is not None and value[0] == "call" and value[2][0] == "name" and value[2][2] == "require"
            and len(value[3]) == 1 and value[3][0][0] == "str"
        )  # fmt: skip

    def named_function(self, item):
        # function add() {} and const add = () => {}
        if item[0] == "function":
            return item
        if item[0] == "declare" and len(item[3]) == 1:
            key, value = item[3][0]
            if value is not None and value[0] == "function":
                return ("function", item[1], key, *value[3:])
        return None

    # Functions and scope

    def function(self, new, item):
        _, line, _, parameters, body = item
        for _, default in parameters:
            if default is not None and not is_constant(default):
                raise Unsupported(line, "a default value has to be a number, text, true, false or null.")
        names, lowered = self.body(body, [key for key, _ in parameters])
        return ("fn", 0, "client", new, names, lowered)

    def body(self, body, parameters):
        saved = self.scopes, self.visible, self.taken, self.out
        self.scopes, self.visible, self.taken, self.out = [{}], [set()], set(), []
        for key in parameters:
            self.declare(key)
        # var belongs to the whole function, wherever it's written
        hoisted = []
        for node in walk_here(body):
            if node[0] == "declare" and node[2] == "var":
                hoisted += [key for key, _ in node[3]]
            elif node[0] in ("for_of", "for_in") and node[2] == "var":
                hoisted.append(node[3])
        for key in dict.fromkeys(hoisted):
            if key not in self.scopes[0]:
                self.declare(key)
        names = [self.scopes[0][key] for key in parameters]
        lowered = self.block(body)
        for key in dict.fromkeys(hoisted):
            if key not in parameters:
                place(lowered, self.scopes[0][key])
        self.scopes, self.visible, self.taken, self.out = saved
        return names, lowered

    def fresh(self, wanted):
        # Two blocks next to each other can both use a name, so only the visible ones are taken
        self.taken = set().union(*self.visible) | self.taken_by_var()
        result = super().fresh(wanted)
        self.visible[-1].add(result)
        return result

    def taken_by_var(self):
        return set(self.scopes[0].values()) if self.scopes else set()

    def fresh_top(self, wanted):
        self.visible.append(set(self.ever))
        try:
            result = self.fresh(wanted)
        finally:
            self.visible.pop()
        self.top.add(result)
        return result

    def declare(self, key):
        self.scopes[-1][key] = new = self.fresh(key)
        return new

    def find(self, key):
        for scope in reversed(self.scopes):
            if key in scope:
                return scope[key]
        return None

    def capture(self, work, *arguments):
        self.visible.append(set())
        try:
            before, result = super().capture(work, *arguments)
        finally:
            seen = self.visible.pop()
        # The caller may put these statements in its own block, so their names count there too
        self.visible[-1] |= seen if work != self.scoped else set()
        return before, result

    def scoped(self, body):
        self.scopes.append({})
        self.statements(body)
        self.scopes.pop()

    def block(self, body):
        return self.capture(self.scoped, body)[0]

    # Statements

    def statement(self, item):
        kind, line = item[:2]
        if kind == "block":
            self.scopes.append({})
            self.statements(item[2])
            self.scopes.pop()
        elif kind == "declare":
            for key, value in item[3]:
                if value is not None and value[0] == "function":
                    raise Unsupported(line, "move this function to the top level.")
                if item[2] == "var":
                    if value is not None:
                        self.out.append(assign(name(self.find(key)), self.expr(value)))
                    continue
                new = NULL if value is None else self.expr(value)
                self.out.append(("let", 0, self.declare(key), new))
        elif kind == "function":
            raise Unsupported(line, "move this function to the top level.")
        elif kind == "import":
            raise Unsupported(line, "move the import to the top of the file.")
        elif kind == "expr":
            self.expr_statement(item[2])
        elif kind == "return":
            self.out.append(("return", 0, None if item[2] is None else self.expr(item[2])))
        elif kind == "if":
            test = self.truth(item[2])
            self.out.append(("if", 0, test, self.block(item[3]), self.block(item[4]) or None))
        elif kind == "while":
            self.while_(item[2], self.block(item[3]))
        elif kind == "do":
            if any(node[0] == "continue" for node in walk_here(item[2])):
                raise Unsupported(line, "'continue' inside do/while can't be converted. Use a while loop.")

            def round_():
                self.scoped(item[2])
                self.out.append(("if", 0, negate(self.truth(item[3])), [("break", 0)], None))

            self.out.append(("while", 0, ("bool", 0, True), self.capture(round_)[0]))
        elif kind == "for":
            self.for_(item)
        elif kind in ("for_of", "for_in"):
            _, _, way, key, items, body = item
            items = self.expr(items)
            if kind == "for_in":
                items = call(("attr", 0, self.web("Object"), "keys"), items)
            self.each(key, items, body, way == "var")
        elif kind == "switch":
            self.switch(item)
        else:
            self.out.append((kind, 0))

    def each(self, key, items, body, is_var):
        def round_():
            self.scopes.append({})
            if is_var:
                loop = self.fresh("item")
                self.out.append(assign(name(self.find(key)), name(loop)))
            else:
                loop = self.declare(key)
            self.statements(body)
            self.scopes.pop()
            return loop

        inside, loop = self.capture(round_)
        self.out.append(("for", 0, loop, items, inside))

    def for_(self, item):
        _, line, start, test, change, body = item
        counting = self.counting(start, test, change, body)
        if counting:
            key, numbers = counting
            self.each(key, call(name("range"), *numbers), body, False)
            return
        self.scopes.append({})
        if start is not None:
            self.statement(start)
        inside = self.block(body)
        if change is not None:
            extra = self.capture(self.expr_statement, change)[0]
            inside = [*self.before_continue(inside, extra), *extra]
        self.while_(test or ("bool", line, True), inside)
        self.scopes.pop()

    def before_continue(self, body, extra):
        # continue in a for(;;) loop still runs the last part, like i++
        result = []
        for item in body:
            if item[0] == "continue":
                result += extra
            elif item[0] == "if":
                no = item[4] and self.before_continue(item[4], extra)
                item = (*item[:3], self.before_continue(item[3], extra), no)
            result.append(item)
        return result

    def counting(self, start, test, change, body):
        """Spots for (let i = 0; i < n; i++), which is range(n) in Naga."""
        if start is None or start[0] != "declare" or start[2] != "let" or len(start[3]) != 1:
            return None
        key, first = start[3][0]
        if first is None or test is None or change is None or changed(body, key):
            return None
        if test[0] != "binary" or test[3][0] != "name" or test[3][2] != key:
            return None
        if change[0] == "update" and change[4][0] == "name" and change[4][2] == key:
            step = 1 if change[2] == "++" else -1
        elif change[0] == "assign" and change[2] in ("+=", "-=") and change[3][0] == "name" and change[3][2] == key:
            if change[4][0] != "num" or change[4][2] < 1 or change[4][2] != int(change[4][2]):
                return None
            step = int(change[4][2]) * (1 if change[2] == "+=" else -1)
        else:
            return None
        symbol, last = test[2], test[4]
        if symbol not in (("<", "<=") if step > 0 else (">", ">=")) or not self.steady(last, body):
            return None
        if kind_of(first) != "num" or kind_of(last) != "num" or first[0] == "num" and first[2] != int(first[2]):
            return None
        begin, end = self.all([first, last])
        if symbol in ("<=", ">="):
            if end[0] == "num" and symbol == "<=":
                end = ("num", 0, str(int(end[2]) + 1)) if end[2].isdigit() else None
            elif end[0] == "num":
                end = ("num", 0, str(int(end[2]) - 1)) if end[2].isdigit() and end[2] != "0" else ("neg", 0, ("num", 0, "1"))
            else:
                end = ("bin", 0, "+" if symbol == "<=" else "-", end, ("num", 0, "1"))
            if end is None:
                return None
        numbers = [begin, end]
        if step != 1:
            numbers.append(("num", 0, str(step)) if step > 0 else ("neg", 0, ("num", 0, str(-step))))
        elif begin == ("num", 0, "0"):
            numbers = [end]
        return key, numbers

    def steady(self, last, body):
        # Does the end of the loop stay the same while it runs? range only works it out once
        if last[0] == "num":
            return last[2] == int(last[2])
        if last[0] != "member" or last[3] != "length" or last[2][0] != "name":
            return False
        key = last[2][2]
        allowed = 0
        for node in walk(body):
            if node[0] in ("call", "new") and not (node[2][0] == "member" and node[2][2][0] == "name" and node[2][2][2] in ("console", "Math")):
                return False
            if node[0] in ("assign", "update"):
                target = node[3] if node[0] == "assign" else node[4]
                if target[0] == "index" and target[2][0] == "name" and target[2][2] == key:
                    return False
            if node[0] == "index" and node[2][0] == "name" and node[2][2] == key:
                allowed += 1
            if node[0] == "member" and node[3] == "length" and node[2][0] == "name" and node[2][2] == key:
                allowed += 1
        return allowed == sum(node[0] == "name" and node[2] == key for node in walk(body))

    def switch(self, item):
        _, line, value, cases = item
        value = self.keep(self.expr(value), "choice")
        groups, waiting, default = [], [], None
        for i, (test, body) in enumerate(cases):
            waiting.append(test)
            if not body and i < len(cases) - 1:
                continue
            if body and body[-1][0] == "block" and len(body) == 1:
                body = body[0][2]
            last = body[-1][0] if body else None
            if last not in ("break", "return", "continue") and i < len(cases) - 1:
                raise Unsupported(line, "every case in a switch has to end with break or return.")
            body = body[:-1] if last == "break" else body
            if self.breaks(body):
                raise Unsupported(line, "a switch with 'break' in the middle of a case can't be converted.")
            if None in waiting:
                if i < len(cases) - 1:
                    raise Unsupported(line, "put 'default' last in the switch.")
                default = body
            else:
                groups.append((waiting, body))
            waiting = []
        result = self.block(default) if default is not None else None
        for tests, body in reversed(groups):
            before, checks = self.capture(self.all, tests)
            if before:
                raise Unsupported(line, "this switch is too complicated. Use if and else.")
            test = ("bin", 0, "==", value, checks[0])
            for other in checks[1:]:
                test = ("bin", 0, "or", test, ("bin", 0, "==", value, other))
            result = [("if", 0, test, self.block(body), result or None)]
        self.out += result or []

    def breaks(self, body):
        # Is there a break in here that belongs to the switch?
        for item in body:
            if item[0] == "break":
                return True
            if item[0] == "if" and (self.breaks(item[3]) or self.breaks(item[4])):
                return True
            if item[0] == "block" and self.breaks(item[2]):
                return True
        return False

    def expr_statement(self, value):
        kind = value[0]
        if kind in ("assign", "update"):
            self.change(value, False)
        elif kind == "binary" and value[2] in ("&&", "||"):
            # ready && start()
            test = self.truth(value[3])
            inside = self.capture(self.expr_statement, value[4])[0]
            self.out.append(("if", 0, test if value[2] == "&&" else negate(test), inside, None))
        elif kind == "choose":
            test = self.truth(value[2])
            yes = self.capture(self.expr_statement, value[3])[0]
            self.out.append(("if", 0, test, yes, self.capture(self.expr_statement, value[4])[0] or None))
        elif kind == "call":
            lowered = self.call(value, False)
            if lowered != NULL:
                self.out.append(("expr", 0, lowered))
        elif kind != "str":  # "use strict"
            self.out.append(("expr", 0, self.expr(value)))

    def change(self, node, wants_value=True):
        # =, += and ++. Gives back the value when something uses it
        line = node[1]
        if node[0] == "update":
            symbol, target, value = node[2][0], node[4], ("num", line, 1)
        else:
            symbol, target, value = node[2][:-1], node[3], node[4]
        if symbol in ("&&", "||", "??"):
            raise Unsupported(line, f"Naga doesn't have '{symbol}='. Use if.")

        if target[0] == "name":
            new = self.find(target[2])
            if new is None:
                if target[2] in self.globals:
                    raise Unsupported(line, f"'{target[2]}' is a global variable. Pass it in and return the new value.")
                raise Unsupported(line, f"'{target[2]}' can't be changed here.")
            spot = name(new)
            parts = []
        else:
            parts = [target[2], target[3]] if target[0] == "index" else [target[2], ("str", line, target[3])]
        if symbol == "" and value[0] == "function":
            value = ("lifted", line, self.lift(value))
        lowered = self.all([*parts, value])
        if parts:
            box, key = lowered[:2]
            if symbol or wants_value:
                box, key = self.keep(box, "box"), self.keep(key, "key")
            spot = ("index", 0, box, key)
        value_now = lowered[-1]

        old = None
        if node[0] == "update" and not node[3] and wants_value:
            old = self.fresh("old")
            self.out.append(("let", 0, old, spot))
        if symbol:
            if symbol == "+":
                as_text = kind_of(value) == "str"
                value_now = ("bin", 0, "+=", spot, value_now)
                if as_text:
                    self.note(line, "if the left side of += isn't text, Naga stops. Use str(x) there")
            else:
                value_now = self.arithmetic(line, symbol, spot, value_now, target)
        elif wants_value:
            value_now = self.keep(value_now)
        self.out.append(assign(spot, value_now))
        if old:
            return name(old)
        return value_now if wants_value and not symbol else spot

    # Expressions

    def web(self, key):
        return ("attr", 0, self.use("import_js", JS_GLOBALS, "web"), key)

    def truth(self, node):
        if kind_of(node) is None and node[0] not in ("binary", "null"):
            self.note(node[1], TRUTH)
        return self.expr(node)

    def expr(self, node):
        kind, line = node[:2]
        if kind == "lifted":
            return name(node[2])
        if kind == "num":
            return self.number(node[2], line)
        if kind == "str":
            return self.string(node[2], line)
        if kind == "bool":
            return ("bool", 0, node[2])
        if kind == "null":
            return NULL
        if kind == "name":
            return self.name(node)
        if kind == "template":
            return self.join(node[2])
        if kind == "array":
            return ("list", 0, self.all(node[2]))
        if kind == "object":
            values = dict(zip([key for key, _ in node[2]], self.all([value for _, value in node[2]])))
            return ("dict", 0, [(self.string(key, line)[2], value) for key, value in values.items()])
        if kind == "unary":
            return self.unary(node)
        if kind in ("update", "assign"):
            return self.change(node)
        if kind == "binary":
            return self.binary(node)
        if kind == "choose":
            if kind_of(node[2]) is None:
                self.note(line, TRUTH)
            return self.choose(node[2], node[3], node[4])
        if kind == "call":
            return self.call(node, True)
        if kind == "new":
            if any(value[0] == "function" for value in node[3]):
                raise Unsupported(line, "Naga can't pass a function to 'new'.")
            made = self.all([node[2], *node[3]])
            return call(("attr", 0, self.web("Reflect"), "construct"), made[0], ("list", 0, made[1:]))
        if kind == "member":
            return self.attr(self.expr(node[2]), node[3], line)
        if kind == "index":
            key = node[3]
            if key[0] == "unary" or key[0] == "binary" and key[2] == "-":
                self.note(line, "list[-1] is the last item in Naga, and undefined in JavaScript")
            return ("index", 0, *self.all([node[2], key]))
        if kind == "function":
            raise Unsupported(line, "Naga can't use a function made in the middle of code. Give it a name at the top level.")
        raise Unsupported(line, f"can't convert this ({kind}).")

    def name(self, node):
        key = node[2]
        found = self.find(key)
        if found is not None:
            return name(found)
        if key in self.functions:
            return name(self.functions[key][0])
        if key in self.packages:
            return self.packages[key]
        if key in self.constants:
            return self.expr(self.constants[key])
        if key in self.globals:
            raise Unsupported(node[1], f"'{key}' is a global variable. Pass it to the function instead.")
        if key == "undefined":
            return NULL
        if key == "arguments":
            raise Unsupported(node[1], "Naga doesn't have 'arguments'.")
        return self.attr(self.web(key)[2], key, node[1])

    def as_text(self, node, value):
        if kind_of(node) == "str":
            return value
        if kind_of(node) is None:
            self.note(node[1], "lists and dictionaries look different as text in Naga")
        return call(name("str"), value)

    def join(self, parts):
        if not parts:
            return text("")
        pieces = [self.as_text(part, value) for part, value in zip(parts, self.all(parts))]
        result = pieces[0]
        for piece in pieces[1:]:
            result = ("bin", 0, "+", result, piece)
        return result

    def unary(self, node):
        _, line, symbol, value = node
        if symbol == "!":
            return ("not", 0, self.truth(value))
        if symbol == "-":
            return ("neg", 0, self.expr(value))
        if symbol == "+":
            return call(self.web("Number"), self.expr(value))
        if symbol == "delete" and value[0] in ("member", "index"):
            key = ("str", line, value[3]) if value[0] == "member" else value[3]
            return call(("attr", 0, self.web("Reflect"), "deleteProperty"), *self.all([value[2], key]))
        raise Unsupported(line, f"Naga doesn't have '{symbol}'.")

    def arithmetic(self, line, symbol, left, right, left_node):
        if symbol == "**":
            return call(("attr", 0, self.web("Math"), "pow"), left, right)
        if symbol == "%" and not (left_node[0] == "num" or left_node[0] == "member" and left_node[3] == "length"):
            self.note(line, "% with a negative number follows Python: -1 % 5 is 4")
        return ("bin", 0, symbol, left, right)

    def binary(self, node):
        _, line, symbol, left, right = node
        if symbol in ("&&", "||"):
            if kind_of(left) is None:
                self.note(line, TRUTH)
            return self.logic("and" if symbol == "&&" else "or", left, right)
        if symbol == "??":
            first = self.keep(self.expr(left))
            before, second = self.capture(self.expr, right)
            result = name(self.fresh("result"))
            self.out.append(("let", 0, result[2], first))
            test = ("bin", 0, "==", result, NULL)
            self.out.append(("if", 0, test, [*before, assign(result, second)], None))
            return result
        a, b = self.all([left, right])
        if symbol in COMPARE:
            if symbol in ("==", "!=") and NULL not in (a, b):
                self.note(line, "== is strict in Naga, like === in JavaScript")
            if left[0] in ("array", "object") or right[0] in ("array", "object"):
                self.note(line, "== compares what's inside lists and dictionaries")
            return ("bin", 0, COMPARE[symbol], a, b)
        if symbol == "+" and "str" in (kind_of(left), kind_of(right)):
            return ("bin", 0, "+", self.as_text(left, a), self.as_text(right, b))
        if symbol in ("+", "-", "*", "/", "%", "**"):
            return self.arithmetic(line, symbol, a, b, left)
        if symbol == "in":
            return call(("attr", 0, self.web("Reflect"), "has"), b, a)
        raise Unsupported(line, f"Naga doesn't have '{symbol}'.")

    # Calls

    def call(self, node, wants_value):
        _, line, function, arguments = node
        if function[0] == "member" and self.is_global(function[2], "console"):
            if function[3] not in ("log", "info", "warn", "error", "debug"):
                raise Unsupported(line, f"Naga doesn't have console.{function[3]}.")
            self.note(0, "console.log becomes show, which writes on the page")
            parts = []
            for value in arguments:
                parts += [("str", line, " "), value] if parts else [value]
            if len(parts) == 1:
                return call(name("show"), self.expr(parts[0]))
            return call(name("show"), self.join(parts))
        if function[0] == "name" and self.is_global(function, "String") and len(arguments) == 1:
            return self.as_text(arguments[0], self.expr(arguments[0]))
        if function[0] == "name" and function[2] in self.functions and self.find(function[2]) is None:
            new, item = self.functions[function[2]]
            self.no_functions(arguments)
            parameters = [(key, default or NULL) for key, default in item[3]]
            return call(name(new), *self.fill(line, function[2], parameters, arguments, [], self.expr))

        has_function = [i for i, value in enumerate(arguments) if self.is_function(value)]
        method = function[3] if function[0] == "member" else function[2] if function[0] == "name" else None
        if has_function:
            if function[0] == "member" and method in LOOPS and has_function == [0]:
                return self.loop(line, function[2], method, arguments)
            if method not in CALLS_LATER:
                raise Unsupported(line, f"'{method or 'this'}' can't be given a function in Naga. Use a loop instead.")
            arguments = [
                ("lifted", value[1], self.lift(value)) if i in has_function else value for i, value in enumerate(arguments)
            ]
        if function[0] == "member":
            values = self.all([function[2], *arguments])
            if method == "push" and len(values) == 2 and not wants_value:
                return call(name("push"), *values)
            return call(self.attr(values[0], method, line), *values[1:])
        values = self.all([function, *arguments])
        return call(values[0], *values[1:])

    def is_global(self, node, key):
        return (
            node[0] == "name" and node[2] == key and self.find(key) is None
            and key not in self.functions and key not in self.packages and key not in self.globals
        )  # fmt: skip

    def is_function(self, node):
        return node[0] == "function" or node[0] == "name" and node[2] in self.functions and self.find(node[2]) is None

    def no_functions(self, arguments):
        for value in arguments:
            if value[0] == "function":
                raise Unsupported(value[1], "give this function a name at the top level first.")

    def lift(self, node):
        """Moves a callback to the top level. That only works if it doesn't use variables from around it."""
        if node[0] == "name":
            new, item = self.functions[node[2]]
            return new
        made = {key for key, _ in node[3]}
        for part in walk(node[4]):
            if part[0] == "declare":
                made |= {key for key, _ in part[3]}
            elif part[0] in ("for_of", "for_in"):
                made.add(part[3])
        for part in walk(node[4]):
            if part[0] == "name" and part[2] not in made and self.find(part[2]) is not None and part[2] not in self.constants:
                raise Unsupported(part[1], f"this callback uses '{part[2]}' from outside it, which Naga can't do.")
        new = self.fresh_top("callback")
        scopes, self.scopes = self.scopes, []
        try:
            self.lifted.append(self.function(new, node))
        finally:
            self.scopes = scopes
        return new

    def loop(self, line, items, method, arguments):
        """Turns xs.map(x => x * 2) and friends into a for loop."""
        function = arguments[0]
        if len(arguments) != (2 if method == "reduce" else 1):
            extra = "Give reduce a starting value." if method == "reduce" else "It has too many arguments."
            raise Unsupported(line, f"this '{method}' can't be converted. {extra}")
        if function[0] == "name":
            count = len(self.functions[function[2]][1][3])
            names = ["total", "item", "index"] if method == "reduce" else ["item", "index"]
            if count > len(names):
                raise Unsupported(line, f"the function given to '{method}' takes too many values.")
            parameters = [(key, None) for key in names[:count]]
            body = [("return", line, ("call", line, function, [("name", line, key) for key in names[:count]]))]
        else:
            parameters, body = function[3], function[4]
        if len(parameters) > (3 if method == "reduce" else 2) or any(default for _, default in parameters):
            raise Unsupported(line, f"the function given to '{method}' takes too many values.")
        returns = [node for node in walk_here(body) if node[0] == "return"]
        if len(returns) > 1 or returns and body[-1] is not returns[0]:
            raise Unsupported(line, f"the function given to '{method}' returns early. Use a for loop.")
        value = returns[0][2] if returns else None
        body = body[:-1] if returns else body
        if any(node[0] == "declare" and node[2] == "var" for node in walk_here(body)):
            raise Unsupported(line, "use let instead of var inside this function.")
        value = value or ("null", line)

        start = {"map": ("list", 0, []), "filter": ("list", 0, []), "some": ("bool", 0, False),
                 "every": ("bool", 0, True), "find": NULL}  # fmt: skip
        if method == "reduce":
            source, first = self.all([items, arguments[1]])
        else:
            source, first = self.expr(items), start.get(method)
        if first is not None:
            result = name(self.fresh("total" if method == "reduce" else "result"))
            self.out.append(("let", 0, result[2], first))
        keys = [key for key, _ in parameters]
        if method == "reduce":
            total_key = keys.pop(0) if keys else None
        counter = None
        if len(keys) > 1:
            counter = name(self.fresh(keys[1]))
            self.out.append(("let", 0, counter[2], ("num", 0, "0")))

        def round_():
            self.scopes.append({})
            if method == "reduce" and total_key:
                self.scopes[-1][total_key] = result[2]
            loop = self.declare(keys[0]) if keys else self.fresh("item")
            if counter:
                self.scopes[-1][keys[1]] = counter[2]
            self.statements(body)
            stop = [("break", 0)]
            if method == "forEach":
                self.expr_statement(value) if value[0] != "null" else None
            elif method == "map":
                self.out.append(("expr", 0, call(name("push"), result, self.expr(value))))
            elif method == "reduce":
                self.out.append(assign(result, self.expr(value)))
            else:
                test = self.truth(value)
                found = {
                    "filter": ("expr", 0, call(name("push"), result, name(loop))),
                    "some": assign(result, ("bool", 0, True)),
                    "every": assign(result, ("bool", 0, False)),
                    "find": assign(result, name(loop)),
                }[method]
                test = negate(test) if method == "every" else test
                self.out.append(("if", 0, test, [found] if method == "filter" else [found, *stop], None))
            if counter:
                self.out.append(assign(counter, ("bin", 0, "+=", counter, ("num", 0, "1"))))
            self.scopes.pop()
            return loop

        inside, loop = self.capture(round_)
        self.out.append(("for", 0, loop, source, inside))
        return NULL if method == "forEach" else result
