# Python source -> Naga tree, using Python's own ast module
import ast
import builtins
import io
import tokenize

from naga.builtins import SPARE, START
from naga.convert.common import ConvertError, Lowerer, Unsupported, assign, call, mentions, name, negate, place, text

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
    ast.With: "with. Call open and close yourself, or use pathlib",
    ast.Nonlocal: "nonlocal",
    ast.Lambda: "a lambda. Make a named function instead, or write it yourself in Naga: x => x * 2",
    ast.FunctionDef: "functions inside functions. Move it to the top level",
    ast.AsyncFunctionDef: "async functions",
    ast.Yield: "yield. Build a list and return it",
    ast.YieldFrom: "yield. Build a list and return it",
    ast.Await: "await",
    ast.NamedExpr: ":=. Assign on its own line first",
    ast.Match: "match with patterns. Use if and elif, or write match x { case 1 { } } yourself in Naga",
    ast.Starred: "* unpacking",
}


def is_constant(node):
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return isinstance(node.operand, ast.Constant) and type(node.operand.value) in (int, float)
    return isinstance(node, ast.Constant) and isinstance(node.value, (int, float, str, bool, type(None)))


def is_static(node):
    # A value that doesn't depend on anything else
    if isinstance(node, ast.List):
        return all(map(is_static, node.elts))
    if isinstance(node, ast.Dict):
        return all(is_static(key) for key in node.keys) and all(map(is_static, node.values))
    return is_constant(node)


def uses(node, key):
    return any(isinstance(n, ast.Name) and n.id == key for n in ast.walk(node))


def parameter_names(node):
    return {argument.arg for argument in ast.walk(node.args) if isinstance(argument, ast.arg)}


def declared_global(node):
    return {key for n in ast.walk(node) if isinstance(n, ast.Global) for key in n.names}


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
        self.place_comments(tree)
        header = [*(ast.get_docstring(tree) or "").splitlines()]
        for node in body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                header += self.comments_of(node)
        comments = {"": header, None: list(self.comments.values())}
        code = [node for node in code if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant))]

        self.top |= START.keys()
        self.functions, self.members, self.shared, self.scopes, self.locals = {}, {}, {}, [], {}
        self.globals = stored(code)
        wanted = set()
        for node in functions:
            declared = declared_global(node)
            self.globals |= dict.fromkeys(declared, node.lineno)
            own = parameter_names(node) | set(stored(node.body)) - declared
            wanted |= declared | {n.id for n in ast.walk(node) if isinstance(n, ast.Name)} - own
        wanted = [key for key in self.globals if key in wanted and key not in {node.name for node in functions}]

        # Variables that functions use become shared ones. If the first value is simple, it goes right there
        first_values = {}
        for i, node in enumerate(code):
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                key = node.targets[0].id
                if key in wanted and is_static(node.value) and not any(uses(older, key) for older in code[:i]):
                    first_values[key] = node
        code = [node for node in code if node not in first_values.values()]
        mains = [node for node in functions if node.name == "main" and not parameter_names(node)]
        main_is_main = len(mains) == len(code) == 1 and ast.unparse(code[0]) == "main()"
        for node in functions:
            if node.name in self.functions:
                self.problems.append((node.lineno, f"the function '{node.name}' is made twice."))
            is_main = node.name == "main" and main_is_main
            new = "backend" if is_main else self.fresh(node.name)
            self.top.add(new)
            self.functions[node.name] = (new, node)
        self.modules = {}
        for node in body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                try:
                    self.import_(node)
                except Unsupported as problem:
                    self.problems.append(problem.problem)

        for key in wanted:
            self.shared[key] = self.fresh_top(key)
        shared = []
        for key in wanted:
            value = ("null", 0)
            if key in first_values:
                comments[self.shared[key]] = self.comments_of(first_values[key])
                try:
                    value = self.expr(first_values[key].value)
                except Unsupported as problem:
                    self.problems.append(problem.problem)
            shared.append(("shared", 0, "server", self.shared[key], value))

        result = []
        for new, node in self.functions.values():
            try:
                result.append(self.function(node, new))
            except Unsupported as problem:
                self.problems.append(problem.problem)
            comments[new] = [*self.comments_of(node), *(ast.get_docstring(node) or "").splitlines()]
        if not main_is_main:
            self.taken = set()
            self.skip = set(self.shared)
            result.append(("fn", 0, "server", "backend", [], self.body(code, [])))
        if self.problems:
            raise ConvertError(sorted(self.problems))
        if not code:
            self.note(0, "func backend() only has functions, like the Python file. Call one in it")
        return ("program", 1, self.import_nodes(), result, shared, comments), self.note_list()

    def __init__(self, source):
        super().__init__()
        self.source = source
        self.comments = {}  # line -> text, for the comments that aren't placed yet
        self.skip = set()  # names in this function that belong to the whole file
        self.errors = []  # the names of the errors we're inside the except of

    def place_comments(self, tree):
        """Gives each comment to the statement after it, or to the one it's on the same line as."""
        columns = {}
        for token in tokenize.generate_tokens(io.StringIO(self.source).readline):
            if token.type == tokenize.COMMENT and not token.string.startswith("#!"):
                columns[token.start[0]] = token.start[1]
                self.comments[token.start[0]] = token.string.removeprefix("#").removeprefix(" ")

        def claim(last):
            return [self.comments.pop(line) for line in sorted(self.comments) if line <= last]

        def visit(body):
            for i, node in enumerate(body):
                blocks = [getattr(node, part, None) for part in ("body", "orelse", "finalbody")]
                blocks = [block for block in blocks if isinstance(block, list) and block]
                node.naga_comments = claim(node.lineno - 1 if blocks else node.end_lineno)
                for block in blocks[:1]:
                    visit(block)
                for handler in getattr(node, "handlers", []):
                    visit(handler.body)
                for block in blocks[1:]:
                    visit(block)
                if isinstance(node, ast.FunctionDef):
                    # Comments at the end of a function are only known by how far in they are
                    after = body[i + 1].lineno if i + 1 < len(body) else float("inf")
                    node.naga_tail = []
                    for line in sorted(self.comments):
                        if line >= after or columns[line] < node.body[0].col_offset:
                            break
                        node.naga_tail.append(self.comments.pop(line))

        visit(tree.body)

    def comments_of(self, node):
        return getattr(node, "naga_comments", [])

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
        self.skip = declared_global(node)
        lowered = self.body(body, names)
        lowered += [("comment", 0, line) for line in getattr(node, "naga_tail", [])]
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
        made = [key for key in stored(body) if key not in self.skip]
        for key in [*parameters, *made]:
            if key not in self.locals:
                self.locals[key] = self.fresh(key)
        self.loop_only = {key for key in made if key not in parameters and not outside_own_loop(body, key)}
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
        elif isinstance(node, ast.Global):
            return
        elif isinstance(node, ast.Assert):
            before, message = self.capture(self.expr, node.msg or ast.Constant("assertion failed", lineno=line))
            test = self.expr(node.test)
            self.out.append(("if", 0, negate(test), [*before, ("expr", 0, call(name("fail"), message))], None))
        elif isinstance(node, ast.Raise):
            self.raise_(node)
        elif isinstance(node, ast.Try):
            self.try_(node)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            raise Unsupported(line, "move the import to the top of the file.")
        else:
            self.unsupported(node)

    def raise_(self, node):
        problem = node.exc
        if problem is None:
            if not self.errors:
                raise Unsupported(node.lineno, "raise needs a message here.")
            message = name(self.errors[-1])
        elif isinstance(problem, ast.Name) and any(problem.id in scope for scope in self.scopes):
            message = self.name(problem)
        elif isinstance(problem, ast.Name) and problem.id[:1].isupper():
            message = text(problem.id)
        elif isinstance(problem, ast.Call) and len(problem.args) < 2 and not problem.keywords:
            message = self.expr(problem.args[0]) if problem.args else text(ast.unparse(problem.func))
        else:
            raise Unsupported(node.lineno, 'only raise Problem("message") can be converted.')
        kind = ast.unparse(problem.func if isinstance(problem, ast.Call) else problem) if problem else ""
        if kind in ("SystemExit", "KeyboardInterrupt"):
            raise Unsupported(node.lineno, f"Naga can't raise {kind}. Use sys.exit.")
        self.out.append(("expr", 0, call(name("fail"), message)))

    def try_(self, node):
        line = node.lineno
        for part in node.finalbody:
            for inside in ast.walk(part):
                if isinstance(inside, (ast.Return, ast.Break, ast.Continue)):
                    raise Unsupported(inside.lineno, "return, break or continue inside finally can't be converted. Put it after the try.")
        if not node.handlers:
            body = self.block(node.body)
            self.out.append(("try", 0, body, None, None, self.block(node.finalbody)))
            return
        if node.finalbody and node.orelse:
            raise Unsupported(line, "a try with both else and finally can't be converted. Put the else part at the end of the try.")
        if len(node.handlers) != 1:
            raise Unsupported(line, "Naga has one catch for every problem. Use a single except.")
        handler = node.handlers[0]
        kind = ast.unparse(handler.type) if handler.type else "Exception"
        if kind not in ("Exception", "BaseException"):
            self.note(line, f"catch catches every problem, not only {kind}")
        if handler.name:
            self.check_error_name(handler)
            self.note(line, "an error is just its message as text, and Naga words some messages differently")
        body = self.block(node.body)
        if node.orelse:
            worked = self.fresh("worked")
            self.out.append(("let", 0, worked, ("bool", 0, False)))
            body.append(assign(name(worked), ("bool", 0, True)))
        problem = self.fresh(handler.name or "problem")
        self.scopes.append({handler.name: problem} if handler.name else {})
        self.errors.append(problem)
        caught = self.block(handler.body)
        self.errors.pop()
        self.scopes.pop()
        last = self.block(node.finalbody) if node.finalbody else None
        self.out.append(("try", 0, body, problem if mentions(caught, problem) else None, caught, last))
        if node.orelse:
            self.out.append(("if", 0, name(worked), self.block(node.orelse), None))

    def check_error_name(self, handler):
        # Only its text can be used, because that's all Naga keeps
        fine = set()
        for node in ast.walk(handler):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("str", "print"):
                fine |= {id(value) for value in node.args}
            elif isinstance(node, ast.FormattedValue) and node.conversion == -1:
                fine.add(id(node.value))
            elif isinstance(node, ast.Raise):
                fine |= {id(node.exc), id(node.cause)}
        for node in ast.walk(handler):
            if isinstance(node, ast.Name) and node.id == handler.name and id(node) not in fine:
                raise Unsupported(node.lineno, f"only the text of an error can be used in Naga: str({handler.name}).")

    def variable(self, key):
        return name(self.locals[key] if key in self.locals else self.shared[key])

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
            self.out.append(assign(self.variable(target.id), value))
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
            place_ = self.variable(target.id)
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
        raise Unsupported(node.lineno, f"can't convert {thing}.")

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
        if key in self.shared:
            return name(self.shared[key])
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

    def short(self, node):
        """[x * 2 for x in xs if x] stays like that, if nothing in it needs statements first."""
        first = node.generators[0]
        parts = first.target.elts if isinstance(first.target, ast.Tuple) else [first.target]
        if len(node.generators) > 1 or first.is_async or len(first.ifs) > 1 or not all(isinstance(x, ast.Name) for x in parts):
            return None
        taken, ever = set(self.taken), set(self.ever)
        before, items = self.capture(self.expr, first.iter)
        scope = {part.id: self.fresh(part.id) for part in parts}
        self.scopes.append(scope)
        try:
            test_before, test = self.capture(self.expr, first.ifs[0]) if first.ifs else ([], None)
            value_before, value = self.capture(self.expr, node.elt)
        finally:
            self.scopes.pop()
        if test_before or value_before or len(scope) < len(parts):
            self.taken, self.ever = taken, ever
            return None
        self.out += before
        return ("comp", 0, value, " ".join(scope.values()), items, test)

    def comprehension(self, node):
        is_dict = isinstance(node, ast.DictComp)
        if not is_dict and (short := self.short(node)):
            return call(self.builtin("set"), short) if isinstance(node, ast.SetComp) else short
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
        if node.keywords and not isinstance(function, ast.Attribute):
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
        if isinstance(function, ast.Name) and self.is_builtin(function, function.id) and self.same_here(function.id, node.args):
            return call(name(function.id if function.id == "input" else "." + function.id), *self.all(node.args))
        lowered = self.all([function.value if isinstance(function, ast.Attribute) else function, *node.args, *(item.value for item in node.keywords)])
        first = lowered[0]
        # Only packages have these. Naga says so if it turns out to be something else
        plain = 1 + len(node.args)
        lowered[plain:] = [("named", node.lineno, item.arg, value) for item, value in zip(node.keywords, lowered[plain:])]
        if isinstance(function, ast.Attribute):
            first = self.attr(first, function.attr, node.lineno)
        return call(first, *lowered[1:])

    def same_here(self, key, given):
        # Naga's own int, float and sum don't count True as 1, so those are only used when that can't matter
        if key in ("int", "float"):
            return len(given) == 1 and (isinstance(given[0], ast.JoinedStr) or isinstance(given[0], ast.Call) and self.is_builtin(given[0].func, "input"))
        return key == "input" and len(given) < 2 or key != "sum" and key in SPARE and SPARE[key][1] <= len(given) <= SPARE[key][2]

    def print(self, node):
        values = self.all(node.args)
        if len(values) == 1:
            if not (values[0][0] == "str" or isinstance(node.args[0], ast.JoinedStr)):
                self.note(node.lineno, "text is written the Naga way: 2 and not 2.0, true and not True")
            return call(name("print"), values[0])
        if any(value[0] != "str" for value in values):
            self.note(node.lineno, "text is written the Naga way: 2 and not 2.0, true and not True")
        return call(name("print"), *values)


class Logic:
    # Python keeps "a and b and c" as one flat list. This is the same thing in pairs
    def __init__(self, word, left, right):
        self.word, self.left, self.right = word, left, right
