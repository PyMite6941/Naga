# import naga database: tables that stay
import json
import os
import subprocess
import sys
import threading

import pytest

from tests.test_06_server import ask
from tests.test_11_native import ROOT, needs_go, serve
from tests.test_11_native import naga as naga  # the fixture that builds the native version

START = 'import naga database\nfunc backend() {\nlet t = database.table("notes")\n'


@pytest.fixture(params=["python", pytest.param("native", marks=needs_go)])
def version(request):
    return request.param if request.param == "python" else request.getfixturevalue("naga")


def do(version, folder, code):
    (folder / "a.naga").write_text(START + code + "\n}", encoding="utf-8")
    command = [sys.executable, "-m", "naga"] if version == "python" else [version]
    environment = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([*command, "a.naga"], cwd=folder, capture_output=True, text=True, encoding="utf-8", timeout=60, env=environment)
    return done.stdout.splitlines() + done.stderr.splitlines()


def test_rows_stay(version, tmp_path):
    assert do(version, tmp_path, 'print(t.add({"text": "é", "tags": ["x"]}), t.add({"text": "b"}))\nt.change(1, {"done": true})\nt.delete(2)') == ["1 2"]
    code = """
    print(t.all(), t.count(), t.get(2), t.get("1")["text"])
    let mine = t.get(1)
    push(mine["tags"], "y")
    print(t.get(1)["tags"], t.find(x => x["done"]) == t.all(), t.find(x => false))
    print(t.add({}), database.table("notes").count())
    t.delete(3)
    print(t.add({}))"""
    assert do(version, tmp_path, code) == [
        '[{"id": 1, "text": "é", "tags": ["x"], "done": true}] 1 null é', '["x"] true []', "3 2", "4",
    ]  # fmt: skip


def test_what_goes_wrong(version, tmp_path):
    tries = ['t.add({"id": 1})', "t.change(5, {})", 't.change(1, {"id": 2})', 'database.table("../x")', 't.add("x")']
    code = "t.add({})\nfor x in [" + ", ".join("() => " + one for one in tries) + "] { try { x() } catch e { print(e) } }\nprint(t.all())"
    said = do(version, tmp_path, code)
    for line, wanted in zip(said, ["gives every row its own id", "'notes' has nothing with id 5", "can't change", "can only have letters", "row", '[{"id": 1}]'], strict=True):
        assert wanted in line
    assert (tmp_path / "notes.table").read_text() == "[1, {}]\n"


def test_a_crash_and_a_damaged_file(version, tmp_path):
    file = tmp_path / "notes.table"
    file.write_text('[1, {"a": 1}]\n[2, {"a"', encoding="utf-8")
    assert do(version, tmp_path, 'print(t.all(), t.add({"a": 2}))') == ['[{"id": 1, "a": 1}] 2']
    assert file.read_text() == '["next", 2]\n[1, {"a": 1}]\n[2, {"a": 2}]\n'
    file.write_text('[1, {"a": 1}]\noops\n[2, {}]\n', encoding="utf-8")
    assert "notes.table is damaged on line 2" in "\n".join(do(version, tmp_path, "print(1)"))
    assert "oops" in file.read_text()


def test_the_file_stays_small(version, tmp_path):
    file = tmp_path / "notes.table"
    file.write_text("[1, {}]\n" + "".join(f'[2, {{"n": {i}}}]\n' for i in range(300)) + "[3, {}]\n[3, null]\n", encoding="utf-8")
    assert do(version, tmp_path, "print(t.all(), t.add({}))") == ['[{"id": 1}, {"id": 2, "n": 299}] 4']
    assert file.read_text() == '["next", 4]\n[1, {}]\n[2, {"n": 299}]\n[4, {}]\n'


def test_many_visitors(version, tmp_path):
    source = START + "func put(x) { return t.add({\"x\": x}) }\nfunc more(id) { t.change(id, {\"more\": true}) }\n}\nfunc frontend() { put(1) more(1) }"
    (tmp_path / "a.naga").write_text(source, encoding="utf-8")
    if version == "python":
        subprocess.run([sys.executable, "-m", "naga", "build", str(tmp_path / "a.naga")], cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
        process, port = serve(sys.executable, tmp_path, "-u", "build/a/server.py", "0")
    else:
        process, port = serve(version, tmp_path, "a.naga", "--port", "0")
    try:
        ids = []

        def visit(person):
            for i in range(20):
                ids.append(json.loads(ask(port, path="/call/put", body=json.dumps([[person, i]]))[1])["result"])
                ask(port, path="/call/more", body=json.dumps([ids[-1]]))

        threads = [threading.Thread(target=visit, args=[person]) for person in range(8)]
        [thread.start() for thread in threads]
        [thread.join() for thread in threads]
        assert sorted(ids) == list(range(1, 161))
    finally:
        process.kill()
        process.wait()
    assert do(version, tmp_path, 'print(t.count(), len(t.find(x => x["more"])))') == ["160 160"]
