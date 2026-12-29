# The frontend uses the backend's funcs like its own, and each part has its own names
import pytest

from naga.compile import compile_source
from naga.errors import NagaError
from tests.test_06_server import ask
from tests.test_11_native import naga, needs_go, run, serve  # noqa: F401
from tests.tools import call_client, needs_node

BACK = "func backend() { func add(a: num, b: num) { return a + b } func now() { return 5 } func hidden() { return 1 } func count() { yield 1 } }\n"

FINE = [
    BACK + "func frontend() { button('x', now) }",
    BACK + "func frontend() { button('x', add, 1, 2) }",
    BACK + "func frontend() { live { button('x', now) } }",
    BACK + "func frontend() { <button onclick={now}>x</button> }",
    BACK + "func frontend() { <button onclick={add(1, 2)}>x</button> }",
    BACK + "func frontend() { let all = [now, add] show(all[1](1, 2)) }",
    # The same names in both parts
    "func backend() { func save(name) { let box = name return box } }\nfunc frontend() { let name = 1 let box = 2 show(save(name)) func f() { return [name, box] } }",
    "func backend() { let total = 1 func get() { return total } }\nfunc frontend() { let total = get() func f() { return total } show(f()) }",
    "import python math\nfunc backend() { func pi() { return math.pi } }\nfunc frontend() { let math = pi() show(math) }",
    "import js 'x' as x\nfunc backend() { func f(x) { return x } }\nfunc frontend() { x(f(1)) }",
    "class A { let n func add(where) { return where } }\nfunc backend() { }\nfunc frontend() { let where = 1 func f() { return where } show(A(1).add(2)) }",
    "class A { let n func add(where) { where += 1 return where } }\nfunc backend() { let where = 1 func f() { return where } }\nfunc frontend() { show(f()) }",
    "func backend() { helper(1) func helper(x) { print(x) } }\nfunc frontend() { let print_it = 1 func show_it() { show(print_it) } show_it() }",
]
MISTAKES = [
    (BACK + "func frontend() { button('x', add) }", "'add' needs 2 values, but this button gives it 0"),
    (BACK + "func frontend() { <button onclick={add}>x</button> }", "'add' needs 2 values"),
    (BACK + "func frontend() { button('x', count) }", "one at a time"),
    (BACK + "func frontend() { let now = 1 }", "'now' was already created"),  # the frontend sees this one
    (BACK + "func frontend() { func now() { } }", "'now' was already created"),
    (BACK + "func frontend() { now = 1 }", "can't be changed"),
    ("func backend() { live let n = 1 }\nfunc frontend() { let n = 2 }", "'n' was already created"),
    ("func backend() { let n = 1 func f() { return n } }\nfunc frontend() { show(n) }", "belongs to the backend"),
    ("func backend() { f() }\nfunc frontend() { func f() { } }", "is in the frontend"),
    ("func backend() { print(f) }\nfunc frontend() { func f() { } }", "can't pass it around"),
    ("class A { func f() { return g } }\nfunc backend() { func g() { } }\nfunc frontend() { }", "a class for both sides"),
    ("func backend() { let n = 1 func f(n) { return n } func g() { return n } }", "'n' was already created"),
]


@needs_go
def test_both_versions_agree(naga, tmp_path):
    for source in FINE:
        compile_source(source, tmp_path)
        (tmp_path / "a.naga").write_text(source, encoding="utf-8")
        out, problems = run(naga, "check", "a.naga", folder=tmp_path)
        assert "error" not in out + problems, source
    for source, words in MISTAKES:
        with pytest.raises(NagaError) as caught:
            compile_source(source, tmp_path)
        assert words in str(caught.value), source
        (tmp_path / "a.naga").write_text(source, encoding="utf-8")
        assert run(naga, "a.naga", folder=tmp_path)[1].strip() == str(caught.value), source


def test_values_the_same_names_have():
    source = "func backend() { let n = 1 func get() { n += 1 return n } }\nfunc frontend() { let n = 10 func up() { n += 1 return n } }"
    server, client = compile_source(source)
    assert "global n_" in server and "let n_ = null;" in client


@needs_node
def test_same_names_on_the_page():
    source = "func backend() { let n = 1 func get() { return n } get() }\nfunc frontend() { let n = 10 func up() { n += 1 return n } }"
    assert call_client(compile_source(source)[1], [("frontend", []), ("up", []), ("up", [])])[1:] == [["ok", 11], ["ok", 12]]


@needs_node
@pytest.mark.parametrize("code, wanted", [
    ("xs.map(twice)", [6, 2, 4]), ("xs.filter(big)", [3, 2]), ("xs.find(big)", 3), ("xs.findIndex(big)", 0), ("xs.some(big)", True),
    ("xs.every(big)", False), ("xs.reduce(plus)", 6), ("xs.reduce(plus, 4)", 10), ("xs.sort(less)", [1, 2, 3]), ("xs.flatMap(pair)", [3, 3, 1, 1, 2, 2]),
    ("xs.map(Cat(5).add)", [8, 6, 7]), ("[].find(big)", None), ("[4, 3, 3, 9, 1, 2].sort(less)", [1, 2, 3, 3, 4, 9]),
])  # fmt: skip
def test_lists_wait_for_funcs(code, wanted):
    source = f"""class Cat {{ let n func add(x) {{ return x + self.n }} }}
func frontend() {{
    func twice(x) {{ return x * 2 }}
    func big(x) {{ return x > 1 }}
    func plus(a, b) {{ return a + b }}
    func less(a, b) {{ return a - b }}
    func pair(x) {{ return [x, x] }}
    func f() {{ let xs = [3, 1, 2] return {code} }}
}}"""
    assert call_client(compile_source(source)[1], [("f", [])]) == [["ok", wanted]]


USED = BACK + """func frontend() {
    let all = [now, add]
    show(all[0](), all[1](1, 2), all[0] == now, [1, 2].map(now))
    button("x", add, 1, 2)
}"""


@needs_go
def test_only_what_the_page_uses_can_be_reached(naga, tmp_path):
    (tmp_path / "a.naga").write_text(USED, encoding="utf-8")
    process, port = serve(naga, tmp_path, "a.naga", "--port", "0")
    try:
        assert ask(port, path="/call/now", body="[]") == (200, '{"result": 5}')
        assert ask(port, path="/call/add", body="[1, 2]") == (200, '{"result": 3}')
        assert ask(port, path="/call/add", body="[1]")[0] == 400
        assert ask(port, path="/call/hidden", body="[]")[0] == 404
    finally:
        process.kill()
        process.wait()
    server, client = compile_source(USED)
    assert '"now": (now_, 0, 0)' in server and '"hidden"' not in server
    assert '_backend("add", 2)' in client
