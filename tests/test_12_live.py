# live let, live { }, every, windows, and Python inside a built program
import http.client
import json
import os
import shutil
import subprocess
import sys
import time

import pytest

from naga.compile import compile_source
from naga.errors import NagaError
from tests.test_06_server import ask
from tests.test_11_native import END, WINDOWS, needs_go, run, serve
from tests.test_11_native import naga as naga  # the fixture that builds the native version
from tests.tools import client_script, needs_node, node

SOURCE = """
live let votes = {"a": 0}
live let unused = "secret"
live let ticks = 0
server let times = [0]
server every 0.1 { times[0] += 1 ticks = times[0] // 1000 }
server func vote(name) { votes[name] += 1 }
server func count() { return times[0] }
server func spoil() { votes["f"] = vote }
func backend() { } func frontend() {
    show("start")
    live { for name in votes { show(name + str(votes[name])) } show(ticks) }
    show("end")
    vote("a")
    count()
    try { change(votes) } catch e { show(e) }
    if false { spoil() }
}
client func change(all) { all["a"] = 9 }
"""


@pytest.mark.parametrize(
    "code, line, hint",
    [
        ("live let a = 1\nfunc backend() { } func frontend() { a = 2 }", 2, "only the backend can change it"),
        ("live let a = [1]\nfunc backend() { } func frontend() { a[0] = 2 }", 2, "only the backend can change it"),
        ("live let a = 1\nclient let b = a\nfunc backend() { } func frontend() { }", 2, "Use it in func frontend()"),
        ("func backend() { live { } }", 1, "in the frontend"),
        ("func frontend() { live { live { } } }", 1, "inside another"),
        ("func frontend() {\nlive { return }\n}", 2, "return"),
        ("func frontend() { for i in [1] { live { break } } }", 1, "loop"),
        ("server func f() { }\nfunc backend() { } func frontend() { live { f() } }", 2, "live let instead"),
        ("server every { }\nfunc backend() { } func frontend() { }", 1, "how many seconds"),
        ("server every 0 { }\nfunc backend() { } func frontend() { }", 1, "least is 0.1"),
        ("live let len = 1\nfunc backend() { } func frontend() { }", 1, "built-in"),
        ("live let a\nfunc backend() { } func frontend() { }", 2, "after 'live let a'"),
    ],
)
def test_mistakes(code, line, hint):
    with pytest.raises(NagaError) as caught:
        compile_source(code)
    assert caught.value.line == line and hint in str(caught.value)


def test_the_new_words_still_work_as_names():
    compile_source("func frontend() { let live = 1 let every = live + 1 live = 2 show(live) show(every) }")


def test_a_library_cannot_use_every(tmp_path):
    (tmp_path / "lib.naga").write_text("server every 1 { }\nserver func f() { }", encoding="utf-8")
    with pytest.raises(NagaError, match="library can't use 'every'"):
        compile_source("import 'lib.naga'\nfunc frontend() { }", tmp_path)


@pytest.fixture(scope="module", params=["python", pytest.param("native", marks=needs_go)])
def port(request, tmp_path_factory):
    folder = tmp_path_factory.mktemp("live")
    (folder / "a.naga").write_text(SOURCE, encoding="utf-8")
    if request.param == "native":
        process, port = serve(request.getfixturevalue("naga"), folder, "a.naga", "--port", "0")
    else:
        (folder / "server.py").write_text(compile_source(SOURCE)[0], encoding="utf-8")
        (folder / "client.js").write_text("", encoding="utf-8")
        process = subprocess.Popen([sys.executable, "-u", "server.py", "0"], cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        port = int(process.stdout.readline().split("127.0.0.1:")[1].split()[0])
    yield port
    process.kill()
    process.wait()


def listen(port):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.request("GET", "/live")
    reply = connection.getresponse()
    assert reply.status == 200 and reply.getheader("Content-Type").startswith("text/event-stream")
    return reply


def news(reply):
    while True:
        line = reply.readline().decode()
        if line.startswith("data: "):
            return json.loads(line[6:])


def plain(news):
    """name -> value, without the versions."""
    return {name: item["value"] for name, item in news["values"].items()}


def test_every_visitor_hears_about_a_change(port):
    first, second = listen(port), listen(port)
    before = news(first)
    assert news(second) == before and set(before["values"]) == {"votes", "ticks"}  # not what the page doesn't use
    answer = json.loads(ask(port, path="/call/vote", body='["a"]')[1])
    count = plain(before)["votes"]["a"] + 1
    assert answer["result"] is None and plain(answer["live"])["votes"] == {"a": count}
    for reply in (first, second):
        while "votes" not in (heard := plain(news(reply))):
            pass  # ticks changes by itself
        assert heard["votes"] == {"a": count}
    assert answer["live"]["version"] > before["version"]


def test_every_runs_in_the_background(port):
    count = lambda: json.loads(ask(port, path="/call/count", body="[]")[1])["result"]  # noqa: E731
    first = count()
    time.sleep(0.6)
    assert 2 <= count() - first <= 7


def test_live_is_protected_like_the_rest(port):
    assert ask(port, "GET", "/live", Host="evil.example")[0] == 403
    # Runs last, because a function can't be sent and so breaks the live values
    status, text = ask(port, path="/call/spoil", body="[]")
    assert status == 500 and "only" in json.loads(text)["error"]


@needs_node
def test_the_page_redraws_its_live_part():
    page = client_script(compile_source(SOURCE)[1], """
        let send;
        globalThis.EventSource = class { constructor() { send = values => this.onmessage({ data: JSON.stringify(values) }); } };
        let calls = 0;
        globalThis.fetch = async path => {
            if (path.includes("vote")) return { json: async () => ({ result: null, live: all(5, { a: 1 }, 0) }) };
            return { json: async () => ({ result: ++calls }) };
        };
        const all = (version, votes, ticks) => ({ version, values: { votes: { version, value: votes }, ticks: { version, value: ticks } } });
        const started = _start_live();
        send(all(3, { a: 0 }, 0));
        await started;
        await frontend_();
        const seen = [_lines()];
        await _use_live(all(4, { old: 1 }, 0));
        seen.push(_lines());
        await _use_live(all(6, { a: 2, b: 1 }, 3));
        seen.push(_lines());
        console.log(JSON.stringify(seen));""")  # fmt: skip
    message = "only the backend can change a live let"
    after_vote = ["start", "a1", "0", "end", message]
    assert node(page) == [after_vote, after_vote, ["start", "a2", "b1", "3", "end", message]]


# Windows. A small program pretends to be the browser


def fake_browser(folder, code):
    (folder / "browser.py").write_text("import sys, urllib.request, time, os\nurl = [x for x in sys.argv if x.startswith('--app=')][0][6:]\n" + code, encoding="utf-8")
    path = folder / ("browser.bat" if WINDOWS else "browser.sh")
    start = f'@"{sys.executable}" "{folder / "browser.py"}" %*\n' if WINDOWS else f'#!/bin/sh\nexec "{sys.executable}" "{folder / "browser.py"}" "$@"\n'
    path.write_text(start, encoding="utf-8")
    path.chmod(0o755)
    return {"NAGA_BROWSER": str(path), "LOCALAPPDATA": str(folder / "cache"), "XDG_CACHE_HOME": str(folder / "cache"), "HOME": str(folder)}


@needs_go
def test_a_window(naga, tmp_path):
    (tmp_path / "my app.naga").write_text('func frontend() { show("hi") }', encoding="utf-8")
    settings = fake_browser(tmp_path, "open('seen.txt', 'w').write(url + '\\n' + urllib.request.urlopen(url).read().decode())")
    build = run(naga, "build", "my app.naga", folder=tmp_path)
    assert build[0].startswith("made ") and not build[1]
    for words in ([naga, "my app.naga", "--window"], [str(tmp_path / "build" / ("my app" + END))]):
        # It ends by itself when the browser does
        assert run(*words, folder=tmp_path, **settings) == ("", "")
        url, page = (tmp_path / "seen.txt").read_text().split("\n", 1)
        assert "<title>my app</title>" in page
        with pytest.raises(OSError):
            ask(int(url.split(":")[2].strip("/")), "GET", "/")
        (tmp_path / "seen.txt").unlink()


@needs_go
def test_window_mistakes(naga, tmp_path):
    (tmp_path / "a.naga").write_text("func backend() { }", encoding="utf-8")
    assert "needs a page" in run(naga, "a.naga", "--window", folder=tmp_path)[1]
    (tmp_path / "a.naga").write_text("func frontend() { }", encoding="utf-8")
    assert "the window stopped" in run(naga, "a.naga", "--window", folder=tmp_path, **fake_browser(tmp_path, "sys.exit(3)"))[1]


@needs_go
@pytest.mark.skipif(not WINDOWS, reason="only Windows programs can bring Python along")
def test_a_built_program_brings_python(naga, tmp_path):
    (tmp_path / "helper.py").write_text("import other, sys\ndef where(): return [other.word, sys.executable]", encoding="utf-8")
    (tmp_path / "other.py").write_text("word = 'from other'", encoding="utf-8")
    (tmp_path / "unused.py").write_text("password = 1", encoding="utf-8")
    source = "import python helper\nimport python sqlite3\nimport python ssl\nfunc backend() { print(helper.where()) }"
    (tmp_path / "a.naga").write_text(source, encoding="utf-8")
    out, problems = run(naga, "build", "a.naga", folder=tmp_path)
    assert "made " in out and "note" not in out and "error" not in problems and problems.count("warning:") == 2 and "--> a.naga:2:1" in problems
    elsewhere = tmp_path / "other"
    elsewhere.mkdir()
    shutil.move(tmp_path / "build" / "a.exe", elsewhere)
    # A file with a tricky name next to the program is not used
    (elsewhere / "sqlite3.py").write_text("raise SystemExit('wrong file')")
    (tmp_path / "helper.py").unlink()
    settings = {"LOCALAPPDATA": str(tmp_path / "cache"), "NAGA_PYTHON": "nothing", "PATH": os.environ["SystemRoot"] + r"\System32", "PYTHONHOME": "nothing"}
    for _ in range(2):
        out, problems = run(str(elsewhere / "a.exe"), folder=elsewhere, **settings)
        word, python = json.loads(out)
        assert word == "from other" and python.startswith(str(tmp_path / "cache")) and not problems
    assert not list((tmp_path / "cache").rglob("unused.py"))


@needs_go
@pytest.mark.skipif(not WINDOWS, reason="only Windows programs can bring Python along")
def test_a_missing_package_stops_the_build(naga, tmp_path):
    (tmp_path / "a.naga").write_text("import python not_there\nfunc backend() { }", encoding="utf-8")
    assert "naga add python not_there" in run(naga, "build", "a.naga", folder=tmp_path)[1]
    assert "needs Python" in run(naga, "build", "a.naga", "--no-python", folder=tmp_path)[0]
