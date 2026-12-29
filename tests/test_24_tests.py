# test "..." { }, assert, naga test and naga watch
import json
import os
import signal
import subprocess
import threading
import time

import pytest

from naga.compile import compile_source
from naga.errors import NagaError
from tests.test_06_server import ask
from tests.test_11_native import WINDOWS, needs_go, run, serve
from tests.test_11_native import naga as naga  # the fixture that builds the native version

TESTED = """
import naga database
func backend() {
    let start = 10
    let notes = database.table("notes")
    saved let seen = 1
    private let clicks = 0
    print("never")
    func add(a, b) { return a + b + start }
    func click() { clicks += 1 seen += 1 return [clicks, seen] }
    func note(x) { return notes.add({"x": x}) }
    test "inside the backend" { assert add(1, 2) == 13 }
}
func frontend() { show(add(1, 2), click(), note(1)) }
test "sides" { assert add(1, 2) == "13" }
test "message" { assert not add(1, 2), "too " + "much" }
test "clicks" { click() assert click() == [2, 3] assert note("a") == 1 }
test "again" { assert click() == [1, 2] assert notes.count() == 0 }
"""

MISTAKES = [
    ('func frontend() { test "a" { } }', 1, "can only test the backend"),
    ('func backend() { } test " " { }', 1, "say what this tests"),
    ('func backend() { }\ntest "a" { assert }', 2, "'assert' doesn't exist"),
    ('func backend() { }\ntest "a" {\nassert nope == 1 }', 3, "'nope' doesn't exist"),
    ('func backend() { }\nfunc frontend() { let x = 1 }\ntest "a" { show(1) }', 3, "show"),
    ('func backend() { let x = 1 }\ntest "a" { yield x }', 2, "can't use yield"),
    ('func backend() { let x = 1 }\ntest "a" { assert x ==\n}', 3, "expected"),
]


@pytest.mark.parametrize("code, line, hint", MISTAKES)
def test_mistakes(code, line, hint):
    with pytest.raises(NagaError) as caught:
        compile_source(code)
    assert caught.value.line == line and hint in str(caught.value), str(caught.value)


@needs_go
def test_the_same_mistakes(naga, tmp_path):  # noqa: F811
    for code, line, _ in MISTAKES:
        with pytest.raises(NagaError) as caught:
            compile_source(code)
        (tmp_path / "wrong.naga").write_text(code, encoding="utf-8")
        found = json.loads(run(naga, "check", "--json", "wrong.naga", folder=tmp_path)[0])
        assert (found[0]["line"], found[0]["message"]) == (line, str(caught.value).split(": ", 1)[1]) and found[0]["code"], code


def test_tests_are_not_in_the_program():
    without = "\n".join(line for line in TESTED.splitlines() if not line.strip().startswith("test "))
    lines = lambda text: [line for line in text.splitlines() if line]  # noqa: E731
    assert [lines(text) for text in compile_source(TESTED)] == [lines(text) for text in compile_source(without)]


def test_the_words_still_work_as_names():
    compile_source('func test(x) { return x }\nfunc assert(x) { return x }\nfunc backend() { let a = test("x") assert(a) }'.replace("func backend", "\nfunc backend"))
    compile_source('func backend() { let test = 1 let assert = [2] print(test, assert[0], assert) }')


@needs_go
def test_running_them(naga, tmp_path):  # noqa: F811
    (tmp_path / "parts").mkdir()
    (tmp_path / "app.naga").write_text('import "parts/more.naga"\n' + TESTED.replace("return a + b +", "return more.both(a, b) +"), encoding="utf-8")
    (tmp_path / "parts" / "more.naga").write_text('import "other.naga"\nfunc backend() { func both(a, b) { return a + b } }\ntest "in a file" { assert both(1, 2) == other.three() }')
    (tmp_path / "parts" / "other.naga").write_text("func backend() { func three() { return 3 } }")
    before = sorted(os.listdir(tmp_path))
    done = subprocess.run([naga, "test"], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8")
    said = done.stdout.splitlines()
    assert done.returncode == 1 and not done.stderr
    assert [line for line in said if line.startswith(("ok", "wrong"))] == ["ok    inside the backend", "wrong sides", "wrong message", "ok    clicks", "ok    again", "ok    in a file"]
    assert 'error: this should be true, but the left side is 13 and the right side is "13"' in said and "error: too much" in said
    assert said[-1] == "2 tests went wrong, 4 went well" and "never" not in said and "parts/more.naga" in said
    # The real saved variables and tables stay as they are
    assert sorted(os.listdir(tmp_path)) == before

    (tmp_path / "app.naga").write_text('func backend() { }\ntest "fine" { assert 1 < 2 }')
    done = subprocess.run([naga, "test"], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8")
    assert (done.returncode, done.stdout) == (0, "ok    fine\n\n1 test went well\n")
    (tmp_path / "app.naga").write_text("func backend() { }")
    assert "has no tests yet" in run(naga, "test", folder=tmp_path)[1]


@needs_go
def test_watching(naga, tmp_path):  # noqa: F811
    def save(name, text):
        (tmp_path / name).write_text(text, encoding="utf-8")

    page = 'import "lib.naga"\nfunc backend() { func f() { return lib.word() + "%s" } }\nfunc frontend() { show(f()) }'
    save("lib.naga", 'func backend() { func word() { return "a" } }')
    save("app.naga", page % 1)
    process = subprocess.Popen([naga, "watch", "--port", "0"], cwd=tmp_path, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", bufsize=1)
    lines = []
    threading.Thread(target=lambda: lines.extend(iter(process.stdout.readline, "")), daemon=True).start()

    def wait(words, amount=1):
        end = time.time() + 20
        while sum(words in line for line in lines) < amount:
            assert time.time() < end, lines
            time.sleep(0.05)
        return int([line for line in lines if words in line][-1].split("127.0.0.1:")[1].split()[0]) if words == "running at" else 0

    try:
        port = wait("running at")
        assert "/watch.js" in ask(port, "GET", "/")[1] and "EventSource" in ask(port, "GET", "/watch.js")[1]
        assert ask(port, path="/call/f", body="[]") == (200, '{"result": "a1"}')
        save("app.naga", page.replace("show(", "shw(") % 2)
        wait("still running")
        assert ask(port, path="/call/f", body="[]") == (200, '{"result": "a1"}')
        save("app.naga", page % 2)
        assert ask(wait("running at", 2), path="/call/f", body="[]") == (200, '{"result": "a2"}')
        save("lib.naga", 'func backend() { func word() { return "b" } }')
        port = wait("running at", 3)
        assert ask(port, path="/call/f", body="[]") == (200, '{"result": "b2"}')
        if not WINDOWS:
            process.send_signal(signal.SIGTERM)
            process.wait(10)
            with pytest.raises(OSError):
                ask(port)
    finally:
        process.kill()
        process.wait()


@needs_go
def test_a_normal_run_has_no_watching(naga, tmp_path):  # noqa: F811
    (tmp_path / "a.naga").write_text("func frontend() { show(1) }")
    process, port = serve(naga, tmp_path, "a.naga", "--port", "0")
    assert "watch" not in ask(port, "GET", "/")[1] and ask(port, "GET", "/watch")[0] == 404
    process.kill()
    process.wait()
    assert "leave --window out" in run(naga, "watch", "a.naga", "--window", folder=tmp_path)[1]

