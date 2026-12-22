# Python source -> Naga tree, using Python's own ast module
import ast
import builtins
import io
import tokenize

from naga.convert.common import ConvertError, Lowerer, Unsupported, assign, call, name, negate, place, text

BINARY = {
    ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.FloorDiv: "//", ast.Mod: "%",
}  # fmt: skip
COMPARE = {
    ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.Gt: ">", ast.LtE: "<=", ast.GtE: ">=",
}  # fmt: skip
# Not in Naga itself, but Python's operator module has a function for each one
OPERATORS = {
    ast.Pow: "pow", ast.BitAnd: "and_", ast.BitOr: "or_", ast.BitXor: "xor",
    ast.LShift: "lshift", ast.RShift: "rshift", ast.MatMult: "matmul",
}  # fmt: skip

HINTS = {
    ast.ClassDef: "classes. Use dictionaries and functions instead",
    ast.Try: "try. Check for the problem with if instead",
    ast.With: "with. Call open and close yourself, or use pathlib",
    ast.Raise: "raise",
    ast.Assert: "assert",
    ast.Global: "global. Pass the value in and return the new one",
    ast.Nonlocal: "nonlocal",
    ast.Lambda: "lambda. Make a named function instead",
    ast.FunctionDef: "functions inside functions. Move it to the top level",
    ast.AsyncFunctionDef: "async functions",
    ast.Yield: "yield. Build a list and return it",
    ast.YieldFrom: "yield. Build a list and return it",
    ast.Await: "await",
    ast.NamedExpr: ":=. Assign on its own line first",
    ast.Match: "match. Use if and elif",
    ast.Starred: "* unpacking",
}


def is_constant(node):
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return isinstance(node.operand, ast.Constant) and type(node.operand.value) in (int, float)
    return isinstance(node, ast.Constant) and isinstance(node.value, (int, float, str, bool, type(None)))


def is_main_check(node):
    return isinstance(node, ast.If) and ast.unparse(node.test) in ("__name__ == '__main__'", "'__main__' == __name__")


def stored(body):
    # Every name given a value in these statements, not counting the ones inside comprehensions
    found = {}
    waiting = list(reversed(body))
    while waiting:
        node = waiting.pop()
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            found.setdefault(node.id, node.lineno)
        if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.Lambda, ast.AsyncFunctionDef)):
            continue
        children = list(ast.iter_child_nodes(node))
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            continue
        waiting += reversed(children)
    return found


def outside_own_loop(body, wanted):
    # Is this loop variable used anywhere except inside "for wanted in ..." loops?
    def visit(node, loops):
        if isinstance(node, ast.Name) and node.id == wanted:
            return loops != 1
        if isinstance(node, ast.For) and isinstance(node.target, ast.Name) and node.target.id == wanted:
            return visit(node.iter, loops) or any(visit(child, loops + 1) for child in node.body)
        return any(visit(child, loops) for child in ast.iter_child_nodes(node))

    return any(visit(node, 0) for node in body)


def convert_python(source):
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError) as problem:
        raise ConvertError([(getattr(problem, "lineno", 0) or 0, f"this isn't valid Python: {problem}")]) from None
    return PythonConverter(source).program(tree)


class PythonConverter(Lowerer):
    def program(self, tree):
        body = []
        for node in tree.body:
            body += node.body if is_main_check(node) else [node]
        functions = [node for node in body if isinstance(node, ast.FunctionDef)]
        code = [node for node in body if not isinstance(node, (ast.FunctionDef, ast.Import, ast.ImportFrom))]
        code = [node for node in code if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant))]

        self.top.add("main")
        self.functions, self.members, self.constants = {}, {}, {}
        self.globals = stored(code)
        for node in functions:
            if node.name in self.functions:
                self.problems.append((node.lineno, f"the function '{node.name}' is made twice."))
            new = self.fresh("py_main" if node.name == "main" else node.name)
            self.top.add(new)
            self.functions[node.name] = (new, node)
        self.modules = {}
        for node in body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                try:
                    self.import_(node)
                except Unsupported as problem:
                    self.problems.append(problem.problem)

        # A value that is set once and never changes can be copied into the functions that use it
        counts = {}
        for node in ast.walk(ast.Module(code, [])):
            if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
                counts[node.id] = counts.get(node.id, 0) + 1
        for node in code:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                key = node.targets[0].id
                if counts[key] == 1 and is_constant(node.value):
                    self.constants[key] = node.value

        result = []
        for new, node in self.functions.values():
            try:
                result.append(self.function(node, new))
            except Unsupported as problem:
                self.problems.append(problem.problem)
        start = []
        if code:
            self.taken = set()
            runner = self.fresh_top("run")
            used = {n.id for node in code for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
            dropped = [key for key in self.constants if key not in used]
            code = [
                node
                for node in code
                if not (isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in dropped)
            ]
            if code:
                result.append(("fn", 0, "server", runner, [], self.body(code, [])))
                start = [("expr", 0, call(name(runner)))]
        if self.problems:
            raise ConvertError(sorted(self.problems))
        if not start:
            self.note(0, "main is empty, because the Python file only had functions. Call one from it")
        self.count_comments()
        result.append(("fn", 0, "client", "main", [], start))
        return ("program", 1, self.import_nodes(), result), self.note_list()

    def __init__(self, source):
        super().__init__()
        self.source = source

    def count_comments(self):
        lines = [t.start[0] for t in tokenize.generate_tokens(io.StringIO(self.source).readline) if t.type == tokenize.COMMENT]
        if lines:
            self.note(0, "comments are not copied")

    def import_(self, node):
        if isinstance(node, ast.Import):
            for item in node.names:
                if "." in item.name and not item.asname:
                    short = item.name.split(".")[-1]
                    raise Unsupported(node.lineno, f"write 'import {item.name} as {short}' first.")
                self.modules[item.asname or item.name] = self.use("import_python", item.name, item.asname or item.name)
            return
        if node.module == "__future__":
            return
        if node.level or node.names[0].name == "*":
            raise Unsupported(node.lineno, "only 'from package import name' can be converted.")
        for item in node.names:
            package = self.use("import_python", node.module, node.module.replace(".", "_"))
            self.members[item.asname or item.name] = self.attr(package, item.name, node.lineno)

    # Functions

    def function(self, node, new):
        if node.decorator_list:
            raise Unsupported(node.lineno, "Naga doesn't have decorators.")
        self.parameters(node)
        names = [argument.arg for argument in node.args.posonlyargs + node.args.args + node.args.kwonlyargs]
        body = node.body
        if ast.get_docstring(node, clean=False) is not None:
            body = body[1:]
        self.taken = set()
        lowered = self.body(body, names)
        return ("fn", 0, "server", new, [self.locals[key] for key in names], lowered)

    def parameters(self, node):
        # (name, default) for each parameter
        arguments = node.args
        if arguments.vararg or arguments.kwarg:
            raise Unsupported(node.lineno, "Naga doesn't have *args or **kwargs. Pass a list or a dictionary.")
        plain = arguments.posonlyargs + arguments.args
        defaults = [None] * (len(plain) - len(arguments.defaults)) + arguments.defaults + arguments.kw_defaults
        for default in defaults:
            if default is not None and not is_constant(default):
                raise Unsupported(node.lineno, "a default value has to be a number, text, True, False or None.")
        return [(argument.arg, default) for argument, default in zip(plain + arguments.kwonlyargs, defaults)]

    def body(self, body, parameters):
        self.locals = {}
        for key in [*parameters, *stored(body)]:
            if key not in self.locals:
                self.locals[key] = self.fresh(key)
        self.loop_only = {key for key in stored(body) if key not in parameters and not outside_own_loop(body, key)}
        self.scopes = []
        lowered = self.block(body)
        for key, new in self.locals.items():
            if key not in parameters and key not in self.loop_only:
                place(lowered, new)
        return lowered

    # Statements

    def statement(self, node):
        line = node.lineno
        if isinstance(node, ast.Pass):
            return
        if isinstance(node, ast.Expr):
            if isinstance(node.value, ast.Constant):
                return
            self.out.append(("expr", 0, self.expr(node.value)))
        elif isinstance(node, ast.Return):
            value = None if node.value is None else self.expr(node.value)
            self.out.append(("return", 0, value))
        elif isinstance(node, ast.Assign):
            self.assign(node)
        elif isinstance(node, ast.AnnAssign):
            if node.value is not None:
                self.store(node.target, self.expr(node.value))
        elif isinstance(node, ast.AugAssign):
            self.change(node)
        elif isinstance(node, ast.If):
            test = self.expr(node.test)
            self.out.append(("if", 0, test, self.block(node.body), self.block(node.orelse) or None))
        elif isinstance(node, (ast.While, ast.For)):
            if node.orelse:
                raise Unsupported(line, "Naga doesn't have else on loops.")
            if isinstance(node, ast.While):
                self.while_(node.test, self.block(node.body))
            else:
                self.for_(node)
        elif isinstance(node, (ast.Break, ast.Continue)):
            self.out.append(("break" if isinstance(node, ast.Break) else "continue", 0))
        elif isinstance(node, ast.Delete):
            for target in node.targets:
                if not isinstance(target, ast.Subscript):
                    raise Unsupported(line, "del only works on list items and dictionary keys.")
                self.out.append(("expr", 0, call(self.operator("delitem"), *self.box_and_key(target))))
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            raise Unsupported(line, "move the import to the top of the file.")
        else:
            self.unsupported(node)

    def assign(self, node):
        target = node.targets[0]
        same = isinstance(target, (ast.Tuple, ast.List)) and isinstance(node.value, (ast.Tuple, ast.List))
        if len(node.targets) == 1 and same and len(target.elts) == len(node.value.elts):
            # a, b = b, a: work out every value before changing anything
            values = []
            for value in self.all(node.value.elts):
                if value[0] not in ("num", "str", "bool", "null"):
                    kept = self.fresh("kept")
                    self.out.append(("let", 0, kept, value))
                    value = name(kept)
                values.append(value)
            for part, value in zip(target.elts, values):
                self.store(part, value)
            return
        value = self.expr(node.value)
        if len(node.targets) > 1:
            value = self.keep(value)
        for target in node.targets:
            self.store(target, value)

    def store(self, target, value):
        if isinstance(target, ast.Name):
            self.out.append(assign(name(self.locals[target.id]), value))
        elif isinstance(target, ast.Subscript):
            value = self.keep(value) if self.needs_statements(target) else value
            if isinstance(target.slice, ast.Slice):
                self.out.append(("expr", 0, call(self.operator("setitem"), *self.box_and_key(target), value)))
            else:
                self.out.append(assign(("index", 0, *self.box_and_key(target)), value))
        elif isinstance(target, ast.Attribute):
            value = self.keep(value) if self.needs_statements(target) else value
            self.out.append(assign(self.attr(self.expr(target.value), target.attr, target.lineno), value))
        elif isinstance(target, (ast.Tuple, ast.List)):
            value = self.keep(value, "parts")
            for i, part in enumerate(target.elts):
                if isinstance(part, ast.Starred):
                    self.unsupported(part)
                self.store(part, ("index", 0, value, ("num", 0, str(i))))
        else:
            self.unsupported(target)

    def needs_statements(self, node):
        return any(isinstance(n, (ast.Call, ast.ListComp, ast.IfExp, ast.DictComp)) for n in ast.walk(node))

    def box_and_key(self, target):
        return self.all([target.value, target.slice])

    def change(self, node):
        # x += 1. A box or key that isn't simple is stored, so it only runs once
        target = node.target
        if isinstance(target, ast.Attribute):
            box = self.keep(self.expr(target.value), "box")
            spot = self.attr(box, target.attr, node.lineno)
            self.out.append(assign(spot, self.binary(node.op, spot, self.expr(node.value))))
            return
        if isinstance(target, ast.Name):
            place_ = name(self.locals[target.id])
        else:
            box, key = self.box_and_key(target)
            place_ = ("index", 0, self.keep(box, "box"), self.keep(key, "key"))
        before, value = self.capture(self.expr, node.value)
        if before and isinstance(target, ast.Subscript):
            raise Unsupported(node.lineno, "work out the value on its own line first.")
        self.out += before
        if isinstance(node.op, ast.Add):
            self.out.append(assign(place_, ("bin", 0, "+=", place_, value)))
        else:
            self.out.append(assign(place_, self.binary(node.op, place_, value)))

    def for_(self, node):
        items = self.expr(node.iter)
        if isinstance(node.target, ast.Name) and node.target.id in self.loop_only:
            self.out.append(("for", 0, self.locals[node.target.id], items, self.block(node.body)))
            return
        item = self.fresh("item")
        unpack = self.capture(self.store, node.target, name(item))[0]
        self.out.append(("for", 0, item, items, [*unpack, *self.block(node.body)]))

    # Expressions

    def builtin(self, key):
        return ("attr", 0, self.use("import_python", "builtins", "builtins"), key)

    def operator(self, key):
        return ("attr", 0, self.use("import_python", "operator", "operator"), key)

    def unsupported(self, node):
        thing = next((hint for kind, hint in HINTS.items() if isinstance(node, kind)), None)
        thing = thing or type(node).__name__.lower()
        raise Unsupported(node.lineno, f"Naga doesn't have {thing}.")

    def expr(self, node):
        if isinstance(node, ast.Constant):
            return self.constant(node)
        if isinstance(node, ast.Name):
            return self.name(node)
        if isinstance(node, ast.BinOp):
            left, right = self.all([node.left, node.right])
            if isinstance(node.op, ast.Mod) and left[0] == "str":
                raise Unsupported(node.lineno, "use an f-string instead of % with text.")
            return self.binary(node.op, left, right)
        if isinstance(node, ast.BoolOp):
            word = "and" if isinstance(node.op, ast.And) else "or"
            values = node.values
            result = values[0]
            for value in values[1:]:
                result = Logic(word, result, value)
            return self.expr(result)
        if isinstance(node, Logic):
            return self.logic(node.word, node.left, node.right)
        if isinstance(node, ast.UnaryOp):
            if isinstance(node.op, ast.Not):
                return ("not", 0, self.expr(node.operand))
            if isinstance(node.op, ast.USub):
                return ("neg", 0, self.expr(node.operand))
            return call(self.operator("pos" if isinstance(node.op, ast.UAdd) else "invert"), self.expr(node.operand))
        if isinstance(node, ast.Compare):
            return self.compare(node)
        if isinstance(node, ast.IfExp):
            return self.choose(node.test, node.body, node.orelse)
        if isinstance(node, ast.Tuple):
            self.note(node.lineno, "tuples become lists")
            return ("list", 0, self.all(node.elts))
        if isinstance(node, ast.List):
            return ("list", 0, self.all(node.elts))
        if isinstance(node, ast.Set):
            return call(self.builtin("set"), ("list", 0, self.all(node.elts)))
        if isinstance(node, ast.Dict):
            if not all(isinstance(key, ast.Constant) and isinstance(key.value, str) for key in node.keys):
                raise Unsupported(node.lineno, "dictionary keys have to be text in quotes.")
            pairs = dict(zip([key.value for key in node.keys], self.all(node.values)))
            return ("dict", 0, [(self.string(key, node.lineno)[2], value) for key, value in pairs.items()])
        if isinstance(node, ast.Attribute):
            return self.attr(self.expr(node.value), node.attr, node.lineno)
        if isinstance(node, ast.Subscript):
            return self.subscript(node)
        if isinstance(node, ast.Slice):
            return self.slice(node)
        if isinstance(node, ast.JoinedStr):
            return self.f_string(node)
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            return self.comprehension(node)
        if isinstance(node, ast.Call):
            return self.call(node)
        self.unsupported(node)

    def constant(self, node):
        value = node.value
        if value is None:
            return ("null", 0)
        if isinstance(value, bool):
            return ("bool", 0, value)
        if isinstance(value, (int, float)):
            return self.number(value, node.lineno)
        if isinstance(value, str):
            return self.string(value, node.lineno)
        raise Unsupported(node.lineno, f"Naga doesn't have {type(value).__name__} values.")

    def name(self, node):
        key = node.id
        for scope in reversed(self.scopes):
            if key in scope:
                return name(scope[key])
        if key in self.locals:
            return name(self.locals[key])
        if key in self.modules:
            return self.modules[key]
        if key in self.members:
            return self.members[key]
        if key in self.functions:
            return name(self.functions[key][0])
        if key in self.constants:
            return self.expr(self.constants[key])
        if key in self.globals:
            raise Unsupported(node.lineno, f"'{key}' is a global variable. Pass it to the function instead.")
        if hasattr(builtins, key):
            return self.builtin(key)
        raise Unsupported(node.lineno, f"'{key}' doesn't exist here.")

    def binary(self, kind, left, right):
        if type(kind) in BINARY:
            return ("bin", 0, BINARY[type(kind)], left, right)
        return call(self.operator(OPERATORS[type(kind)]), left, right)

    def compare(self, node):
        values = [node.left, *node.comparators]
        if len(values) > 2:
            # a < b < c only works out b once, and skips c when a < b is false
            for middle in values[1:-1]:
                if not (is_constant(middle) or isinstance(middle, ast.Name)):
                    raise Unsupported(node.lineno, "store the middle of a < b < c in a variable first.")
            pairs = [ast.Compare(a, [op], [b], lineno=node.lineno) for a, op, b in zip(values, node.ops, values[1:])]
            result = pairs[0]
            for pair in pairs[1:]:
                result = Logic("and", result, pair)
            return self.expr(result)
        left, right = self.all(values)
        op = node.ops[0]
        if type(op) in COMPARE:
            return ("bin", 0, COMPARE[type(op)], left, right)
        if isinstance(op, (ast.In, ast.NotIn)):
            result = ("bin", 0, "in", left, right)
        elif right[0] in ("null", "bool"):
            result = ("bin", 0, "==", left, right)
        else:
            result = call(self.operator("is_"), left, right)
        if isinstance(op, (ast.NotIn, ast.IsNot)):
            return ("bin", 0, "!=", *result[3:]) if result[0] == "bin" and result[2] == "==" else negate(result)
        return result

    def subscript(self, node):
        part = node.slice
        if isinstance(part, ast.Slice) and part.step is None:
            wanted = [x for x in (node.value, part.lower, part.upper) if x is not None]
            values = iter(self.all(wanted))
            box = next(values)
            start = next(values) if part.lower is not None else None
            stop = next(values) if part.upper is not None else None
            return ("slice", 0, box, start, stop)
        box, key = self.box_and_key(node)
        if isinstance(part, ast.Slice):
            return call(self.operator("getitem"), box, key)
        return ("index", 0, box, key)

    def slice(self, node):
        empty = ast.Constant(None, lineno=node.lineno)
        return call(self.builtin("slice"), *self.all([part or empty for part in (node.lower, node.upper, node.step)]))

    def f_string(self, node):
        parts = []
        inner = [part.value if isinstance(part, ast.FormattedValue) else part for part in node.values]
        for part, value in zip(node.values, self.all(inner)):
            if isinstance(part, ast.Constant):
                parts.append(value)
                continue
            if part.conversion in (ord("r"), ord("a")):
                value = call(self.builtin("repr" if part.conversion == ord("r") else "ascii"), value)
            if part.format_spec is not None:
                value = call(self.builtin("format"), value, self.expr(part.format_spec))
            elif part.conversion not in (ord("r"), ord("a")):
                self.note(part.lineno, "text is written the Naga way: 2 and not 2.0, true and not True")
                value = call(name("str"), value)
            parts.append(value)
        if not parts:
            return text("")
        result = parts[0]
        for part in parts[1:]:
            result = ("bin", 0, "+", result, part)
        return result

    def comprehension(self, node):
        is_dict = isinstance(node, ast.DictComp)
        result = name(self.fresh("result"))
        self.out.append(("let", 0, result[2], ("dict", 0, []) if is_dict else ("list", 0, [])))
        scope = {}

        def build(generators):
            if not generators:
                if is_dict:
                    key, value = self.all([node.key, node.value])
                    self.out.append(assign(("index", 0, result, key), value))
                else:
                    self.out.append(("expr", 0, call(name("push"), result, self.expr(node.elt))))
                return
            first = generators[0]
            if first.is_async:
                raise Unsupported(node.lineno, "Naga doesn't have async.")
            items = self.expr(first.iter)
            outer = self.out
            self.out = body = []
            try:
                if isinstance(first.target, ast.Name):
                    scope[first.target.id] = item = self.fresh(first.target.id)
                elif isinstance(first.target, ast.Tuple) and all(isinstance(x, ast.Name) for x in first.target.elts):
                    item = self.fresh("item")
                    for i, part in enumerate(first.target.elts):
                        scope[part.id] = new = self.fresh(part.id)
                        body.append(("let", 0, new, ("index", 0, name(item), ("num", 0, str(i)))))
                else:
                    raise Unsupported(node.lineno, "this comprehension is too complicated. Use a for loop.")
                for test in first.ifs:
                    condition = self.expr(test)
                    inside = []
                    self.out.append(("if", 0, condition, inside, None))
                    self.out = inside
                build(generators[1:])
            finally:
                self.out = outer
            self.out.append(("for", 0, item, items, body))

        self.scopes.append(scope)
        try:
            build(node.generators)
        finally:
            self.scopes.pop()
        return call(self.builtin("set"), result) if isinstance(node, ast.SetComp) else result

    def is_builtin(self, node, key):
        return (
            isinstance(node, ast.Name) and node.id == key
            and not any(key in scope for scope in self.scopes)
            and key not in self.locals and key not in self.functions
            and key not in self.modules and key not in self.members and key not in self.globals
        )  # fmt: skip

    def call(self, node):
        function = node.func
        if any(isinstance(value, ast.Starred) for value in node.args) or any(k.arg is None for k in node.keywords):
            raise Unsupported(node.lineno, "Naga doesn't have * or ** in calls.")
        if isinstance(function, ast.Name) and function.id in self.functions and function.id not in self.locals:
            new, target = self.functions[function.id]
            keywords = [(item.arg, item.value) for item in node.keywords]
            values = self.fill(node.lineno, function.id, self.parameters(target), node.args, keywords, self.expr)
            return call(name(new), *values)
        if self.is_builtin(function, "print"):
            if node.keywords:
                raise Unsupported(node.lineno, "print in Naga has no sep or end.")
            return self.print(node)
        if node.keywords:
            raise Unsupported(
                node.lineno, f"Naga calls don't have named arguments like {node.keywords[0].arg}=. Give the values in order."
            )
        if self.is_builtin(function, "str") and len(node.args) == 1:
            self.note(node.lineno, "text is written the Naga way: 2 and not 2.0, true and not True")
            return call(name("str"), self.expr(node.args[0]))
        if self.is_builtin(function, "len") and len(node.args) == 1:
            return call(name("len"), self.expr(node.args[0]))
        if self.is_builtin(function, "range") and node.args:
            return call(name("range"), *self.all(node.args))
        lowered = self.all([function.value if isinstance(function, ast.Attribute) else function, *node.args])
        first = lowered[0]
        if isinstance(function, ast.Attribute):
            first = self.attr(first, function.attr, node.lineno)
        return call(first, *lowered[1:])

    def print(self, node):
        values = self.all(node.args)
        if len(values) == 1:
            if not (values[0][0] == "str" or isinstance(node.args[0], ast.JoinedStr)):
                self.note(node.lineno, "text is written the Naga way: 2 and not 2.0, true and not True")
            return call(name("print"), values[0])
        result = text("")
        for i, value in enumerate(values):
            if value[0] != "str":
                self.note(node.lineno, "text is written the Naga way: 2 and not 2.0, true and not True")
                value = call(name("str"), value)
            result = value if i == 0 else ("bin", 0, "+", ("bin", 0, "+", result, text(" ")), value)
        return call(name("print"), result)


class Logic:
    # Python keeps "a and b and c" as one flat list. This is the same thing in pairs
    def __init__(self, word, left, right):
        self.word, self.left, self.right = word, left, right
