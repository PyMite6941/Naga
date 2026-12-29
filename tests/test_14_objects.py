# Classes, objects that draw themselves, the ui library, and naga new
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from naga.compile import compile_source
from naga.errors import NagaError
from tests.test_06_server import ask
from tests.test_11_native import ROOT, answers, needs_go, run, serve
from tests.test_11_native import naga as naga  # the fixture that builds the native version
from tests.test_12_live import plain
from tests.tools import call_client, call_server, client_script, needs_node, node

ANIMALS = """
class Animal {
    let name
    let tricks = []
    func say() { return self.name + " says " + self.sound() }
    func sound() { return "nothing" }
    func learn(trick) { push(self.tricks, trick) return self }
}
class Dog extends Animal {
    let owner = null
    func sound() { return "woof" }
    func older(name) { let next = Dog(name, [], self) return next }
}
class Puppy extends Dog {
    func init(name) { self.name = name + " junior" self.tricks = ["cry"] }
    func sound() { return super.sound() + "?" }
}
class Counter { let n = 0 func up(by) { self.n += by return self.n } }
class Same { let self_ = 1 let extends = 2 let value = 3 func len() { return self.extends + self.value } }
"""
# (what a function does, its answer, or part of its error)
SAME = [
    ('return Dog("Rex").say()', "Rex says woof"),
    ('return Puppy("Rex").say()', "Rex junior says woof?"),
    ('return str(Dog("Rex").learn("sit"))', 'Dog {"name": "Rex", "tricks": ["sit"], "owner": null}'),
    ('return str([Dog("A").older("B")])', '[Dog {"name": "B", "tricks": [], "owner": Dog}]'),
    ('let a = Dog("a") let b = Dog("a") return [a == a, a == b, a in [b, a], a in [b], not a]', [True, False, True, False, False]),
    ('Dog("a").learn("x") return Dog("b").tricks', []),
    ("let c = Counter() let up = c.up up(2) up(3) return [c.n, c.up == up, Counter().up == up]", [5, True, False]),
    ("let c = Counter(5) c.n -= 1 return c.n", 4),
    ("return Same().len()", 5),
    ("let extends = 2 let self = 3 return extends + self", 5),
    ('Dog("a").nme', ".nme doesn't exist here"),
    ('Dog("a").nme = 1', ".nme doesn't exist here"),
    ('Dog("a").say = 1', ".say can't be changed here"),
    ('Dog("a").say(1)', "'say' needs 0 arguments"),
    ("let up = Counter().up up()", "'up' needs 1 argument"),
    ('return Dog("a") + 1', "+ needs two numbers"),
    ('return Dog("a") + "a"', "+ can't join"),
    ('return len(Dog("a"))', "len needs"),
    ('return Dog("a")["name"]', "[ ] needs"),
    ('return Dog("a")[:1]', ""),
    ('return 1 in Dog("a")', ""),
    ('Dog("a")["name"] = 1', "[ ]"),
    ('for x in Dog("a") { }', "for needs"),
    ('return Dog("a") < Dog("b")', ""),
    ('need(Dog("a"))', "has to be a str, but it got Dog"),
]
BODIES = [body if "return" in body else body + "\nreturn null" for body, _ in SAME]
HOLDER = ANIMALS + "SIDE func need(x: str) { }\n" + "\n".join(f"SIDE fn f{i}() {{\n{body}\n}}" for i, body in enumerate(BODIES))
CALLS = [(f"f{i}", []) for i in range(len(SAME))]
SERVER = HOLDER.replace("SIDE", "server")


def check(results):
    for (body, wanted), (kind, answer) in zip(SAME, results):
        if kind == "ok":
            assert answer == wanted, body
        else:
            assert wanted in answer, body


def test_objects_in_python():
    check(call_server(compile_source(SERVER + "\nfunc backend() { }")[0], CALLS))


@needs_node
def test_objects_in_javascript():
    text = compile_source(HOLDER.replace("SIDE", "client") + "\nfunc frontend() { }")[1]
    results = call_client(text, CALLS)
    check(results)
    assert results == call_server(compile_source(SERVER + "\nfunc backend() { }")[0], CALLS)


@needs_go
def test_objects_in_native(naga, tmp_path):
    results = answers(naga, tmp_path, SERVER, CALLS)
    check(results)
    assert results == call_server(compile_source(SERVER + "\nfunc backend() { }")[0], CALLS)


MISTAKES = [
    ("class A { let x = 1 let x = 2 }", 1, "already created"),
    ("class A { let x func x() { } }", 1, "already created"),
    ("class A { x = 1 }", 1, "only has 'let' and 'func'"),
    ("class A {\nlet x", 1, "never closed"),
    ("class A extends B { }", 1, "'B' isn't a class"),
    ("class A extends b.C { }", 1, "'b.C' isn't a class"),
    ("class A extends B { }\nclass B extends A { }", 1, "extending itself"),
    ("class A { let x }\nclass B extends A { let x }", 2, "already has 'x'"),
    ("class A { func x() { } }\nclass B extends A { func x(y) { } }", 2, "needs 0 arguments"),
    ("class A { func constructor() { } }", 1, "use 'init'"),
    ("class A { func __init__() { } }", 1, "use 'init'"),
    ("class A { let then }", 1, "Pick another name"),
    ("class A { func f() {\nreturn self.typo } }", 2, "Add it at the top of the class: let typo = null"),
    ("class A { func f() { this.x = 1 } }", 1, "self"),
    ("class A { func f() { self.f = 1 } }", 1, "can't be changed"),
    ("class A { func f(x) { self.f() } }", 1, "needs 1 argument"),
    ("class A { func f() { super.f() } }", 1, "doesn't extend"),
    ("class A { func f() { return super } }", 1, "super only works"),
    ("class A { func f(self) { } }", 1, "means something else"),
    ("class A { func f() { yield 1 } }", 1, "yield doesn't work"),
    ("class A { let x }\nserver func f() { A() }", 2, "needs 1 argument (x)"),
    ("class A { let x let y = 1 }\nserver func f() { A(1, 2, 3) }", 2, "1 to 2 arguments (x, y)"),
    ("class A { func init(q) { } }\nserver func f() { A() }", 2, "(q)"),
    ("class A { }\nserver func f() { return A }", 2, "make an object with it"),
    ("class A { }\nserver func f() { return new A() }", 2, "on its own"),
    ("class A { }\nserver func f() { A = 1 }", 2, ""),
    ("server class A { }\nclient func f() { A() }", 2, "belongs to the backend"),
    ("server class A { }\nclass B extends A { }", 2, "has to be in the backend too"),
    ("class A { func f() { show(1) } }", 1, "into the frontend"),
    ("server func g() { }\nclass A { func f() { g() } }", 2, "for both sides can't use 'g'"),
    ("server let g = 1\nclass A { func f() { return g } }", 2, "for both sides can't use 'g'"),
    ("client class A { let x = 1 func draw() { self.x = 2 } }", 1, "draw can't change"),
    ("server func g() { }\nclient class A { func draw() { g() } }", 2, "draw can't call the backend"),
    ("client class A { func draw() { live { } } }", 1, "doesn't need a live block"),
    ("client class A { func f(x) { } func draw() { button(\"a\", self.f) } }", 1, "needs 1 value"),
    ("private\nimport js \"js:globals\" as web\nclient func f(x) { x.innerHTML = 1 }", 2, ""),
    ("private\nclass A { let x }\nclient func f(y) { y.innerHTML = 1 }", 3, "whole browser"),
]


def whole(code):
    return code + ("\nfunc backend() { }" if "server " in code else "") + "\nfunc frontend() { }"


@pytest.mark.parametrize("code, line, hint", MISTAKES)
def test_mistakes(code, line, hint):
    with pytest.raises(NagaError) as caught:
        compile_source(whole(code))
    assert caught.value.line == line, caught.value
    assert hint in str(caught.value)


@needs_go
def test_the_same_mistakes(tmp_path):
    texts = [whole(code) for code, _, _ in MISTAKES]
    texts += [path.read_text(encoding="utf-8") for path in (ROOT / "naga" / "new").glob("*/app.naga")]
    texts += [HOLDER.replace("SIDE", "client") + "\nfunc frontend() { }"]
    path = tmp_path / "programs.json"
    path.write_text(json.dumps(texts), encoding="utf-8")
    environment = {**os.environ, "NAGA_BATCH": str(path), "NAGA_FOLDER": str(ROOT / "naga" / "new" / "python")}
    subprocess.run(["go", "test", "-count=1", "-run", "TestBatch", "./cmd/naga"], cwd=ROOT, env=environment, check=True)
    for text, found in zip(texts, json.loads(Path(str(path) + ".out").read_text(encoding="utf-8"))):
        try:
            wanted = ["ok", compile_source(text, ROOT / "naga" / "new" / "python")[1]]
        except NagaError as problem:
            wanted = ["error", str(problem)]
        assert found == wanted, text


# Between the page and the server

NETWORK = """
class Point { let x let y = 2 func sum() { return self.x + self.y } }
server class Secret { let word = "hidden" }
class Loop { let next = null }
saved let points = []
server let secrets = [Secret()]
server func sum(point) { return point.sum() }
server func far(point) { point.x += 1 return [point] }
server func keep(point) { push(points, point) return len(points) }
server func leak() { return secrets }
server func round() { let a = Loop() a.next = a return a }
server func what(x) { return str(x) }
func backend() { } func frontend() {
    let p = Point(5)
    show(sum(p))
    show(far(p)[0].sum())
    show(p.x)
    keep(p)
    show(points[0].sum())
    leak() round() what(1)
}
"""


@pytest.fixture(params=["python", pytest.param("native", marks=needs_go)])
def port(request, tmp_path):
    (tmp_path / "app.naga").write_text(NETWORK, encoding="utf-8")
    if request.param == "native":
        process, port = serve(request.getfixturevalue("naga"), tmp_path, "app.naga", "--port", "0")
    else:
        (tmp_path / "server.py").write_text(compile_source(NETWORK)[0], encoding="utf-8")
        (tmp_path / "client.js").write_text("", encoding="utf-8")
        process, port = serve(sys.executable, tmp_path, "-u", "server.py", "0")
    yield port
    process.kill()
    process.wait()


def test_objects_cross_the_network(port):
    point = {"naga class": "Point", "x": 5, "y": 2}
    news = []

    def call(name, *values):
        answer = json.loads(ask(port, path="/call/" + name, body=json.dumps(values))[1])
        news.append(answer.pop("live", None))
        return answer

    assert call("sum", point) == {"result": 7}
    assert call("far", point) == {"result": [{"naga class": "Point", "x": 6, "y": 2}]}
    # What's missing gets its first value, what's extra is dropped, and unknown classes are only dictionaries
    assert call("sum", {"naga class": "Point", "x": 1, "z": 3}) == {"result": 3}
    assert call("what", {"naga class": "Point", "sum": 3}) == {"result": 'Point {"x": null, "y": 2}'}
    assert call("what", {"naga class": "Secret", "word": "x"}) == {"result": '{"naga class": "Secret", "word": "x"}'}
    assert call("what", {"naga class": "Nope"}) == {"result": '{"naga class": "Nope"}'}
    assert call("what", {"naga class": [1]}) == {"result": '{"naga class": [1]}'}
    assert "belongs to the backend" in call("leak")["error"]
    assert "error" in call("round")
    assert call("keep", point) == {"result": 1}
    assert plain(news[-1]) == {"points": [point]}


@needs_node
def test_objects_reach_the_page():
    text = compile_source(NETWORK)[1]
    after = """
    const wire = x => JSON.parse(JSON.stringify(x));
    const got = await _receive(wire(_sendable([await _new(Point_, [1]), 1])));
    const p = await _new(Point_, [4]);
    const back = await _receive(wire(_sendable({a: p})));
    console.log(JSON.stringify([got[0] instanceof Point_, await back.a.sum(), back.a === p]));"""
    assert node(client_script(text, after)) == [True, 6, False]


def test_saved_objects(naga, tmp_path):
    (tmp_path / "app.naga").write_text(
        "class P { let n = 1 let more = 7 }\nserver class S { let p }\nsaved let all = []\n"
        "func backend() { push(all, S(P(len(all)))) print(all[-1].p.n) print(all[0].p.more) }", encoding="utf-8")
    assert run(naga, "app.naga", folder=tmp_path)[0].split() == ["0", "7"]
    assert run(naga, "app.naga", folder=tmp_path)[0].split() == ["1", "7"]


# On the page

DOM = """
class Node2 extends Element {
    append(...items) { for (const item of items) { if (item?.remove) item.remove(); if (typeof item === "object") item.parent = this; this.children.push(item); } }
    remove() { if (this.parent) this.parent.children = this.parent.children.filter(x => x !== this); this.parent = null; }
    replaceChildren(...items) { for (const x of this.children) if (typeof x === "object") x.parent = null; this.children = []; this.append(...items); }
    get childNodes() { return [...this.children]; }
    get isConnected() { return this === document.body || (this.parent?.isConnected ?? false); }
}
document.body = new Node2("body");
document.createElement = tag => new Node2(tag);
const later = () => new Promise(done => setTimeout(done, 5));
"""


@needs_node
def test_an_object_draws_itself_again():
    text = compile_source("""
client let extra = "a"
client class Name { let text = "x" }
client class Card {
    let name = Name()
    let list = []
    let draws = [0]
    func draw() { count_one(self.name) show(self.name.text + str(self.list) + extra) }
    func change() { self.name.text = "z" push(self.list, 1) self.list[0] = 2 }
}
client let drawn = {"times": 0}
client func count_one(x) { }
client func set_extra() { extra = "b" }
client let card = Card()
client class Bad { let x = [1] func draw() { sneaky(self) } }
client func sneaky(box) { box.x = 2 }
client func bad() { show(Bad()) }
func frontend() { show(card) show(card.name) }
""")[1]
    after = """
    const seen = [];
    await frontend_(); await later(); seen.push(_lines());
    const box = document.body.children[0];
    await card_.change(); await later(); seen.push(_lines());
    await set_extra_(); _touch(); await later(); seen.push(_lines());
    seen.push([box === document.body.children[0], box.className]);
    await bad_(); await later(); seen.push(_lines().at(-1));
    console.log(JSON.stringify(seen));"""
    text = client_script(text, after).replace("const _lines", DOM + "const _lines")
    assert node(text) == [
        ["x[]a", 'Name {"text": "x"}'],
        ["z[2]a", 'Name {"text": "x"}'],
        ["z[2]b", 'Name {"text": "x"}'],
        [True, "Card"],
        "Error: draw can't change the object, because every change draws it again. Do it in another func.",
    ]


def test_the_ui_library_only_adds_what_is_used():
    small = compile_source("func frontend() { show(1) }")[1]
    assert "ui." not in small
    text = compile_source('import naga ui\nfunc frontend() { let w = ui.Window("a") w.add(ui.Text("b")) w.open() }')[1]
    assert '"ui.Text"' in text and "ui.LineChart" not in text


# Files and new projects

CSV = '\ufeffa,b,"c ""x"""\r\n1,007,"two\nlines"\r\n\r\n-2.5,,x"y"\r\n"5"6,1e5,z,extra\r\n9'
ROWS = [
    {"a": 1, "b": "007", 'c "x"': "two\nlines"},
    {"a": -2.5, "b": None, 'c "x"': 'x"y"'},
    {"a": 56, "b": "1e5", 'c "x"': "z"},
    {"a": 9, "b": None, 'c "x"': None},
]


def rows_program(folder):
    (folder / "t.csv").write_text(CSV, encoding="utf-8", newline="")
    (folder / "empty.csv").write_text("", encoding="utf-8")
    path = json.dumps(str(folder / "t.csv")), json.dumps(str(folder / "empty.csv"))
    return f"import naga files\nserver func rows() {{ return [files.rows({path[0]}), files.rows({path[1]})] }}"


def test_rows(tmp_path):
    assert call_server(compile_source(rows_program(tmp_path) + "\nfunc backend() { }")[0], [("rows", [])]) == [["ok", [ROWS, []]]]


@needs_go
def test_rows_native(naga, tmp_path):
    assert answers(naga, tmp_path, rows_program(tmp_path), [("rows", [])]) == [["ok", [ROWS, []]]]


@needs_go
def test_new_projects(naga, tmp_path):
    assert "naga new myapp terminal" in run(naga, "new", folder=tmp_path)[1]
    assert "no kind called 'game'" in run(naga, "new", "a", "game", folder=tmp_path)[1]
    for bad in ("../a", "a/b", "C:x", "-a", "a?", "a."):
        assert "can't be a folder's name" in run(naga, "new", bad, folder=tmp_path)[1], bad
    for kind in ("app", "ai", "python", "data", "terminal"):
        out, problems = run(naga, "new", "my " + kind, kind, folder=tmp_path)
        assert not problems and 'cd "my ' + kind in out
        project = tmp_path / ("my " + kind)
        assert (project / "naga.json").exists() and (project / "README.md").read_text(encoding="utf-8").startswith("# my " + kind)
        assert "frontend_" in run(naga, "js", "app.naga", folder=project)[0]
    assert "already exists" in run(naga, "new", "my app", folder=tmp_path)[1]
    out, problems = run(naga, "run", folder=tmp_path / "my terminal", text="Ana\n")
    assert "Hello Ana! You were here 1 time." in out, problems
    # In the folder you're in, without replacing anything
    here = tmp_path / "here"
    here.mkdir()
    (here / "README.md").write_text("mine", encoding="utf-8")
    assert "won't be replaced" in run(naga, "new", ".", folder=here)[1]
    assert os.listdir(here) == ["README.md"]
    (here / "README.md").unlink()
    assert "made here" in run(naga, "new", ".", folder=here)[0]


@needs_go
def test_which_program(naga, tmp_path):
    assert "no .naga file" in run(naga, "run", folder=tmp_path)[1]
    (tmp_path / "one.naga").write_text('func backend() { print("one") }', encoding="utf-8")
    assert run(naga, "run", folder=tmp_path)[0].strip() == "one"
    (tmp_path / "two.naga").write_text('func backend() { print("two") }', encoding="utf-8")
    assert "say which" in run(naga, "run", folder=tmp_path)[1]
    (tmp_path / "app.naga").write_text('func backend() { print("app") }', encoding="utf-8")
    assert run(naga, "run", folder=tmp_path)[0].strip() == "app"
