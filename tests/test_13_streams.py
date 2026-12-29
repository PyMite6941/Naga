# yield, saved let, private and the search library, in both versions
import http.client
import json
import os
import subprocess
import sys
import time
from threading import Thread

import pytest

from naga.compile import compile_source
from naga.errors import NagaError
from tests.test_06_server import ask
from tests.test_11_native import needs_go, run, serve
from tests.test_11_native import naga as naga  # the fixture that builds the native version
from tests.test_12_live import listen, news
from tests.tools import client_script, needs_node, node

PAGE = "\nfunc backend() { } func frontend() { }"


@pytest.mark.parametrize(
    "code, line, hint",
    [
        ("func frontend() { yield 1 }", 1, "in the backend"),
        ("func backend() { yield 1 }", 1, "nothing is waiting"),
        ("server every 1 { yield 1 }" + PAGE, 1, "nothing is waiting"),
        ("server func f() { yield 1\nreturn 2 }" + PAGE, 2, "can't return a value"),
        ("server func f() { yield 1 }\nserver func g() { return f() }" + PAGE, 2, "for x in f(...)"),
        ("server func f() { yield 1 }\nserver func g() { return f }" + PAGE, 2, "for x in f(...)"),
        ("server func f() { yield 1 }\nfunc backend() { } func frontend() { show(f()) }", 2, "for x in f(...)"),
        ("server func f() { yield 1 }\nserver let a = f()" + PAGE, 2, "for x in f(...)"),
        ("server func f() { yield 1 }\nfunc backend() { } func frontend() { for x in [f()] { } }", 2, "for x in f(...)"),
        ("server func f() { yield 1 }\nfunc backend() { } func frontend() { live { for x in f() { } } }", 2, "live let instead"),
        ("saved let a = 1\nfunc backend() { } func frontend() { a = 2 }", 2, "is a saved let"),
        ("private\nprivate" + PAGE, 2, "already on line 1"),
        ("private\nimport python os" + PAGE, 2, "Python packages"),
        ("import js 'js:globals' as web\nprivate" + PAGE, 1, "js imports"),
        ("private\nimport naga internet" + PAGE, 2, "the internet"),
        ("private\nfunc frontend() { let box = input('') show(box.ownerDocument) }", 2, ".ownerDocument"),
        ("private\nfunc frontend() { let box = input('') box.ownerDocument.x = 1 }", 2, "whole browser"),
        ("import 'outside.naga'\nprivate" + PAGE, 1, "in outside.naga, error on line 1: a private program can't use Python"),
        ("import 'secret.naga'" + PAGE, 1, "belongs in the program"),
    ],
)
def test_mistakes(tmp_path, code, line, hint):
    (tmp_path / "outside.naga").write_text("import python os\nserver func f() { }", encoding="utf-8")
    (tmp_path / "secret.naga").write_text("private\nserver func f() { }", encoding="utf-8")
    with pytest.raises(NagaError) as caught:
        compile_source(code, tmp_path)
    assert caught.value.line == line and hint in str(caught.value)


def test_a_private_program_can_use_the_page_and_the_ai():
    source = "private\nimport naga ai\nimport naga files\nimport naga window\nclient let all = []\n"
    compile_source(source + "func frontend() { window.title('a') ai.chat('') all.append(input('').value.strip()) let saved = 1 show(saved) }")


FLOW = """
server let log = []
server func count(n: num) { for i in range(n) { push(log, i) yield i } push(log, "end") }
server func twice(n) { for x in count(n) { yield x yield x * 10 } }
server func stops() { yield 1 if len(log) > 0 { return } yield 2 }
server func careful() { try { yield 1 yield 2 } catch { yield "never" } }
server func breaks() { try { yield 1 fail("no") } catch e { yield e } }
server func deep(n) { if n > 0 { for x in deep(n - 1) { yield x } yield n } }
server func never() { if false { yield 1 } }
server func first(n) { for x in twice(n) { if x == 10 { return x } } }
server func collect() {
    let all = []
    for x in twice(2) { push(all, x) }
    for x in twice(9) { if x == 1 { break } push(all, x) }
    push(all, first(9))
    for x in stops() { push(all, x) }
    try { for x in careful() { push(all, x) fail("mine") } } catch e { push(all, e) }
    for x in breaks() { push(all, x) }
    for x in deep(4) { push(all, x) }
    for x in never() { push(all, "no") }
    try { for x in count("a") { } } catch e { push(all, e) }
    return [all, log]
}
"""


def test_yield_works_the_same(naga, tmp_path):
    from tests.test_11_native import answers
    from tests.tools import call_server

    left = call_server(compile_source(FLOW + PAGE)[0], [("collect", [])])
    values, log = left[0][1]
    assert values[:4] == [0, 0, 1, 10] and values[4:6] == [0, 0] and values[6:13] == [10, 1, 1, "mine", 1, "no", 1] and values[13:16] == [2, 3, 4]
    assert log == [0, 1, "end", 0, 1, 0, 1]
    assert answers(naga, tmp_path, FLOW, [("collect", [])]) == left


SERVED = """
saved let total = 0
server let seen = []
server func count(n) { for i in range(n) { total += 1 yield {"i": i} } }
server func slow() { for i in range(200) { push(seen, i) sleep.sleep(0.02) yield i } }
server func how_many() { return len(seen) }
server func bad() { yield 1 yield bad2 }
server func bad2() { }
server func broken() { yield 1 fail("oh no") }
func backend() { } func frontend() { for x in count(3) { } for x in slow() { } for x in bad() { } for x in broken() { } show(total) how_many() }
"""


@pytest.fixture(scope="module", params=["python", pytest.param("native", marks=needs_go)])
def served(request, tmp_path_factory):
    folder = tmp_path_factory.mktemp("served")
    if request.param == "native":
        (folder / "a.naga").write_text("import naga time as sleep\n" + SERVED, encoding="utf-8")
        process, port = serve(request.getfixturevalue("naga"), folder, "a.naga", "--port", "0")
        saved = folder / "a.saved.json"
    else:
        (folder / "server.py").write_text(compile_source("import python time as sleep\n" + SERVED)[0], encoding="utf-8")
        saved = folder / "saved.json"
        process = subprocess.Popen([sys.executable, "-u", "server.py", "0"], cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        port = int(process.stdout.readline().split("127.0.0.1:")[1].split()[0])
    yield port, saved
    process.kill()
    process.wait()


def call(port, name, *values):
    return json.loads(ask(port, path="/call/" + name, body=json.dumps(values))[1])


def pieces(port, name, *values):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    connection.request("POST", "/call/" + name, json.dumps(values), {"Content-Type": "application/json"})
    reply = connection.getresponse()
    assert reply.status == 200 and reply.headers["Content-Type"].startswith("application/x-ndjson")
    lines = [json.loads(line) for line in reply.read().decode().splitlines()]
    connection.close()
    return lines


def test_values_arrive_one_by_one(served):
    port, saved = served
    lines = pieces(port, "count", 3)
    assert lines[:3] == [{"value": {"i": i}} for i in range(3)]
    assert len(lines) == 4 and list(lines[3]) == ["live"] and lines[3]["live"]["values"]["total"] == json.loads(saved.read_text())["total"]
    assert pieces(port, "broken") == [{"value": 1}, {"error": "oh no"}]
    lines = pieces(port, "bad")
    assert lines[0] == {"value": 1} and "can be sent" in lines[1]["error"]


def test_it_stops_when_the_visitor_leaves(served):
    port, _ = served
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    connection.request("POST", "/call/slow", "[]", {"Content-Type": "application/json"})
    reply = connection.getresponse()
    started = time.time()
    assert json.loads(reply.readline()) == {"value": 0}
    assert time.time() - started < 1  # not only when everything is done
    reply.close()
    connection.close()
    time.sleep(1)
    before = call(port, "how_many")["result"]
    time.sleep(0.5)
    assert call(port, "how_many")["result"] == before < 150


def test_a_page_hears_about_changes_in_the_middle(naga, tmp_path):
    source = 'import naga time\nlive let n = 0\nserver func go() { for i in range(3) { n += 1 yield i time.sleep(0.4) } }\nfunc backend() { } func frontend() { show(n) for x in go() { } }'
    (tmp_path / "a.naga").write_text(source, encoding="utf-8")
    process, port = serve(naga, tmp_path, "a.naga", "--port", "0")
    try:
        reply = listen(port)
        news(reply)
        thread = Thread(target=pieces, args=(port, "go"))
        started = time.time()
        thread.start()
        assert news(reply)["values"]["n"] >= 1 and time.time() - started < 0.8
        thread.join()
    finally:
        process.kill()
        process.wait()


@needs_node
def test_the_page_reads_pieces():
    text = compile_source("server func f() { yield 1 }\nfunc backend() { } func frontend() { for x in f() { show(x) if x == 'é' { break } } }")[1]
    after = """
    let closed = 0;
    const answer = parts => { globalThis.fetch = async () => ({ body: { getReader: () => ({
        read: async () => parts.length ? { done: false, value: parts.shift() } : { done: true },
        cancel: async () => { closed++; } }) } }); };
    const bytes = text => new TextEncoder().encode(text);
    const all = bytes('{"value": 1}\\n{"value": "é"}\\n{"value": 3}\\n{}\\n'), results = [];
    for (const parts of [[all.slice(0, 5), all.slice(5, 25), all.slice(25)], [bytes('{"value": 1}\\n{}\\n')],
                         [bytes('{"value": 1}\\n{"error": "no"}\\n')], [bytes('{"value": 1}\\n{"val')], [bytes('{"error": "busy"}')], []]) {
        document.body = new Element("body");
        answer(parts);
        await frontend_().catch(_report);
        results.push(_lines());
    }
    console.log(JSON.stringify([results, closed]));"""
    results, closed = node(client_script(text, after))
    assert results[:3] == [["1", "é"], ["1"], ["1", "Error: no"]] and closed == 6
    assert results[3][0] == "1" and results[3][1].startswith("Error") and results[4] == ["Error: busy"] and results[5] == ["Error: can't reach the server"]


# saved let


@pytest.mark.parametrize("version", ["python", pytest.param("native", marks=needs_go)])
def test_saved(request, tmp_path, version):
    def start(source):
        (tmp_path / "a.naga").write_text(source, encoding="utf-8")
        if version == "native":
            return run(request.getfixturevalue("naga"), "a.naga", folder=tmp_path)
        environment = {**os.environ, "PYTHONPATH": os.getcwd(), "PYTHONUTF8": "1"}
        done = subprocess.run([sys.executable, "-m", "naga", "a.naga"], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", timeout=60, env=environment)
        return done.stdout, done.stderr

    source = 'saved let n = 1\nsaved let names = ["é"]\nfunc backend() { print(n) n += 1 push(names, n) print(names) }'
    assert start(source) == ('1\n["é", 2]\n', "")
    assert start(source) == ('2\n["é", 2, 3]\n', "")
    out, problem = start(source.replace("print(names)", 'fail("oh")'))
    assert (out, problem) == ("3\n", "error: oh\n")
    assert json.loads((tmp_path / "a.saved.json").read_text(encoding="utf-8")) == {"n": 4, "names": ["é", 2, 3, 4]}
    (tmp_path / "a.saved.json").write_text('{"n": ', encoding="utf-8")
    assert "Repair it, or delete it" in start(source)[1]
    assert (tmp_path / "a.saved.json").read_text(encoding="utf-8") == '{"n": '


def test_saved_twice_and_older(naga, tmp_path):
    (tmp_path / "a.saved.json").write_text('{"n": 5, "from newer": [1]}', encoding="utf-8")
    (tmp_path / "a.naga").write_text("saved let n = 0\nserver func up() { n += 1 }\nfunc backend() { } func frontend() { up() show(n) }", encoding="utf-8")
    process, port = serve(naga, tmp_path, "a.naga", "--port", "0")
    try:
        assert "already open" in run(naga, "a.naga", "--port", "0", folder=tmp_path)[1]
        assert call(port, "up")["live"]["values"] == {"n": 6}
        assert json.loads((tmp_path / "a.saved.json").read_text()) == {"n": 6, "from newer": [1]}
    finally:
        process.kill()
        process.wait()


# private. What it can talk to is tested in cmd/naga/private_test.go


def test_private_page(naga, tmp_path):
    (tmp_path / "a.naga").write_text("private\nfunc frontend() { show(1) }", encoding="utf-8")
    assert "can't go online" in run(naga, "a.naga", "--online", "example.com", folder=tmp_path)[1]
    process, port = serve(naga, tmp_path, "a.naga", "--port", "0")
    try:
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        connection.request("GET", "/")
        reply = connection.getresponse()
        assert "connect-src 'self'" in reply.headers["Content-Security-Policy"] and 'writingsuggestions="false"' in reply.read().decode()
    finally:
        process.kill()
        process.wait()
    environment = {**os.environ, "PYTHONPATH": os.getcwd(), "PYTHONUTF8": "1"}
    done = subprocess.run([sys.executable, "-m", "naga", "a.naga"], cwd=tmp_path, capture_output=True, text=True, timeout=60, env=environment)
    assert "native naga" in done.stderr


# search


def test_search_is_the_same(naga, tmp_path):
    from tests.test_11_native import answers
    from tests.tools import call_server

    notes = tmp_path / "notes"
    (notes / "deep" / ".hidden").mkdir(parents=True)
    words = "The cat sat. Dogs run in the park! Évora is a town;\r\nsnake_case and x1 don't".split(" ")
    for i in range(12):
        text = "\n\n".join(" ".join(words[(i * j + k) % len(words)] for k in range(j % 40)) for j in range(30 + i))
        (notes / ("deep" if i % 2 else ".") / f"n{i}.{'md' if i % 3 else 'TXT'}").write_text(text, encoding="utf-8")
    (notes / "deep" / ".hidden" / "a.md").write_text("dogs dogs dogs", encoding="utf-8")
    (notes / "bad.txt").write_bytes(b"dog \xff dog")
    (notes / "picture.png").write_text("dog", encoding="utf-8")
    source = "import naga search\nserver func f(q) { return search.find(" + json.dumps(str(notes)) + ", q) }"
    questions = ["where do the dogs run?", "évora", "x1 snake", "", "nothing here matches zzz", "the the the cat", "bad"]
    calls = [("f", [q]) for q in questions]
    left = call_server(compile_source(source + PAGE)[0], calls)
    assert len(left[0][1]) == 5 and left[3] == ["ok", []] and left[6][1][0]["file"] == "bad.txt"
    assert answers(naga, tmp_path, source, calls) == left
