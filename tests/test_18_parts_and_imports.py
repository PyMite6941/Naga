# func frontend(), func backend(), tags on their own, and every kind of import, in both versions
import sys

import pytest

from naga.compile import compile_source
from naga.errors import NagaError
from tests.test_06_server import ask
from tests.test_11_native import END, naga, needs_go, run, serve  # noqa: F401
from tests.tools import call_client, call_server, needs_node

# This library has something for both sides, and imports a library and a package itself
GREET = """import "deeper.naga"
import python math

func backend() {
    let count = 0
    func next() { count += 1 return count }
    func root(x) { return math.sqrt(x) + deeper.one() }
    func _hidden() { return "secret" }
}

func frontend() {
    func hello(name) { return "Hi " + name + " " + str(next()) }
}

class Point {
    let x = 0
    let y = 0
    func sum() { return self.x + self.y }
}
"""


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "greet.naga").write_text(GREET, encoding="utf-8")
    (tmp_path / "deeper.naga").write_text("func backend() { func one() { return 1 } }", encoding="utf-8")
    (tmp_path / "helper.py").write_text("def double(x): return x * 2", encoding="utf-8")
    (tmp_path / "needs.py").write_text("import not_a_package_x", encoding="utf-8")
    return tmp_path


PROGRAMS = [
    # (program, what it prints)
    ("print(1)", "1"),
    ("func backend() { print(1) }", "1"),
    ("fn backend() { print(f()) fn f() { return 2 } }", "2"),
    ("func backend() { let a = 1 func up() { a += 1 return a } up() print(up(), a) }", "3 3"),
    ("func backend() { let a = 1 for i in range(3) { a += i } print(a) }", "4"),
    ("func double(x) { return x * 2 }\nfunc backend() { print(double(4)) }", "8"),
    ("func main() { return 5 }\nprint(main())", "5"),
    ("import python math\nprint(math.floor(2.5))", "2"),
    ("import python math as m\nprint(m.floor(2.5))", "2"),
    ("func backend() { import python math print(math.floor(2.5)) }", "2"),
    ("func backend() { print(math.floor(2.5)) import python math }", "2"),
    ("import python os.path as paths\nprint(paths.basename('a/b.txt'))", "b.txt"),
    ("import python helper\nprint(helper.double(21))", "42"),
    ("import python builtins\nprint(builtins.pow(2, 5))", "32"),
    ("import naga json\nprint(json.write([1, null]))", "[1, null]"),
    ("func backend() { import naga files print(files.exists('helper.py'), files.exists('no')) }", "true false"),
    ("import 'greet.naga'\nprint(greet.next(), greet.next(), greet.root(81))", "1 2 10"),
    ("import 'greet.naga' as g\nprint(g.Point(3, 4).sum())", "7"),
    ("import 'greet.naga'\nimport 'deeper.naga'\nprint(greet.root(4) + deeper.one())", "4"),
]


@needs_go
@pytest.mark.parametrize("source, printed", PROGRAMS)
def test_native(naga, folder, source, printed):
    (folder / "a.naga").write_text(source, encoding="utf-8")
    assert run(naga, "a.naga", folder=folder) == (printed + "\n", "")


@pytest.mark.parametrize("source, printed", PROGRAMS)
def test_python_version(folder, capsys, monkeypatch, source, printed):
    monkeypatch.chdir(folder)
    monkeypatch.syspath_prepend(str(folder))
    monkeypatch.delitem(sys.modules, "helper", raising=False)
    assert call_server(compile_source(source, folder)[0], [("backend", [])])[0][0] == "ok"
    assert printed in capsys.readouterr().out.split("\n")


MISTAKES = [
    ("func frontend() { import python math show(1) }", 1, "only work in the backend"),
    ("func backend() {\n import js 'x' as y\n print(1)\n}", 2, "only work in the frontend"),
    ("func backend() {\n func f() {\n import naga files\n }\n}", 3, "an import can't be in here"),
    ("if true { import python math }", 1, "an import can't be in here"),
    ("import python math\nfunc backend() { }\nfunc frontend() { show(math.pi) }", 3, "'math' is a python import"),
    ("import js 'x' as y\nfunc frontend() { }\nfunc backend() { y() }", 3, "'y' is a js import"),
    ("import numpy as np", 1, "import python numpy"),
    ("import confetti from 'canvas-confetti'", 1, 'import js "canvas-confetti" as confetti'),
    ("import { a } from 'b'", 1, "'python', 'js', 'naga' or a file"),
    ("from math import pi", 1, "import python package"),
    ("import python os.path", 1, "import python os.path as path"),
    ("import js 'x'\nshow(1)", 2, "expected 'as'"),
    ("import naga nothing", 1, "there is no library called 'nothing'"),
    ("import 'greet.naga'\nprint(greet._hidden())", 2, "doesn't have '_hidden'"),
    ("import 'greet.naga'\nprint(greet.nope())", 2, "doesn't have 'nope'"),
    ("import 'greet.naga'\nprint(greet)", 2, "is a library"),
    ("import python math\nimport python math", 2, "already created on line 1"),
    ("import naga files\nfunc backend() { }\nfunc frontend() { files.read('a') }", 3, "can't be used from the page"),
    ("func frontend() { }\nfunc frontend() { }", 2, "already has a func frontend()"),
    ("func backend(x) { }", 1, "can't have parameters"),
    ("func backend() { }\nprint(1)", 2, "other code goes inside it"),
    ("func f() { }\nfunc backend() { }\nfunc frontend() { }", 1, "can't tell where 'f' runs"),
    ("server func f() { return 1 }\nfunc frontend() { show(f()) }", 1, "func backend()"),
    ("func frontend() { live let a = 1 }", 1, "belongs to the backend"),
    ("func frontend() {\n server func f() { }\n}", 2, "leave out 'server'"),
    ("func backend() { backend() }", 1, "backend"),
    ("func backend() { let a = 1 func f() { return a } }\nfunc frontend() { show(a) }", 2, "a"),
]


@pytest.mark.parametrize("source, line, words", MISTAKES)
def test_mistakes(folder, source, line, words):
    with pytest.raises(NagaError) as caught:
        compile_source(source, folder)
    assert str(caught.value).startswith(f"error on line {line}:"), str(caught.value)
    assert any(word in str(caught.value) for word in words.split("|")), str(caught.value)


@needs_go
def test_the_same_mistakes(naga, folder):
    for source, _, _ in MISTAKES:
        (folder / "a.naga").write_text(source, encoding="utf-8")
        with pytest.raises(NagaError) as caught:
            compile_source(source, folder)
        assert run(naga, "a.naga", folder=folder)[1].strip() == str(caught.value), source


@needs_go
def test_a_package_that_is_not_there(naga, folder):
    for name, wanted in [("not_a_package_x", "naga add python not_a_package_x"), ("needs", "naga add python not_a_package_x"), ("os.nope as x", "os doesn't have os.nope")]:
        (folder / "a.naga").write_text(f"import python {name}\nprint(1)", encoding="utf-8")
        out, problems = run(naga, "a.naga", folder=folder)
        assert not out and wanted in problems and "Traceback" not in problems


PAGE = """import "greet.naga"
func backend() {
    let ready = false
    func check() { return ready }
    func twice(x) { return helper.double(x) }
    import python helper
    ready = true
}
func frontend() {
    import js "js:globals" as web
    let clicks = 0
    <p>{greet.hello("Ana")}</p>
    if check() { show(1) }
    <b>{twice(web.Math.max(1, 5))}</b>
    func more() { clicks += 1 return clicks }
}
"""


@needs_node
def test_a_page(folder):
    script = compile_source(PAGE, folder)[1]
    assert "secret" not in script and "helper" not in script
    assert call_client(compile_source("func frontend() { let n = 0\n func up() { n += 1 return n } }", folder)[1], [("frontend", []), ("up", []), ("up", [])])[1:] == [["ok", 1], ["ok", 2]]


@needs_go
def test_the_server_of_a_page(naga, folder):
    (folder / "a.naga").write_text(PAGE, encoding="utf-8")
    process, port = serve(naga, folder, "a.naga", "--port", "0")
    try:
        # The backend's own code has run before the first visitor
        assert ask(port, path="/call/check", body="[]") == (200, '{"result": true}')
        assert ask(port, path="/call/twice", body="[4]") == (200, '{"result": 8}')
        assert ask(port, path="/call/greet.next", body="[]") == (200, '{"result": 1}')
        for hidden in ["backend", "frontend", "greet.root", "greet._hidden", "more"]:
            assert ask(port, path="/call/" + hidden, body="[]")[0] == 404, hidden
    finally:
        process.kill()
        process.wait()


@needs_go
def test_a_library_from_the_environment_and_in_a_built_program(naga, folder):
    place = folder / "naga_env" / "libraries"
    place.mkdir(parents=True)
    (folder / "greet.naga").rename(place / "greet.naga")
    (folder / "deeper.naga").rename(place / "deeper.naga")
    (folder / "a.naga").write_text("import naga greet\nprint(greet.next(), greet.Point(1, 2).sum())", encoding="utf-8")
    assert run(naga, "a.naga", folder=folder) == ("1 3\n", "")
    run(naga, "build", "a.naga", "--out", "app" + END, folder=folder)
    (place / "greet.naga").unlink()
    assert run(str(folder / ("app" + END)), folder=folder) == ("1 3\n", "")


@pytest.mark.parametrize("source", ["func frontend() {\n <p>a</p>\n}", "func frontend() {\n let x = 1\n <p>a</p>\n}", "func frontend() {\n if true { }\n <p>a</p>\n}"])
def test_a_tag_on_its_own_is_shown(source):
    shown = source.replace("<p>a</p>", "show(<p>a</p>)")
    assert compile_source(source, ".")[1] == compile_source(shown, ".")[1]
    # In the middle of a line, < still compares
    compile_source("let a = 1\nlet p = 2\nprint(a <p)", ".")
