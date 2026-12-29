# The native naga has to give the same answers, the same JavaScript and the same messages as the Python version
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from naga.compile import compile_pages, compile_source
from naga.errors import NagaError
from tests.test_06_server import SOURCE, ask, raw
from tests.test_07_same_answer import CASES, ERROR, PROGRAMS
from tests.tools import call_client, call_server, needs_node

ROOT = Path(__file__).parent.parent
WINDOWS = sys.platform == "win32"
END = ".exe" if WINDOWS else ""
needs_go = pytest.mark.skipif(not (shutil.which("go") or os.environ.get("NAGA_NATIVE")), reason="needs Go")
pytestmark = needs_go


@pytest.fixture(scope="session")
def naga(tmp_path_factory):
    if os.environ.get("NAGA_NATIVE"):
        return os.path.abspath(os.environ["NAGA_NATIVE"])
    path = tmp_path_factory.mktemp("native") / ("naga" + END)
    subprocess.run(["go", "build", "-o", str(path), "./cmd/naga"], cwd=ROOT, check=True)
    return str(path)


def run(naga, *words, folder=None, text=None, **settings):
    environment = {**os.environ, "NAGA_PYTHON": sys.executable, **settings}
    done = subprocess.run([naga, *words], cwd=folder, input=text, capture_output=True, text=True, encoding="utf-8", timeout=60, env=environment)
    return done.stdout, done.stderr


def answers(naga, folder, source, calls):
    """Runs server fns, and gives ["ok", value] or ["error", message] for each, like call_server."""
    lines = ["import naga json as _json", source, "func backend() {", "let _all = []"]
    for name, values in calls:
        given = ", ".join(json.dumps(value, ensure_ascii=False) for value in values)
        lines.append(f'try {{ push(_all, ["ok", {name}({given})]) }} catch _e {{ push(_all, ["error", _e]) }}')
    (folder / "calls.naga").write_text("\n".join([*lines, "print(_json.write(_all))", "}"]), encoding="utf-8")
    out, problems = run(naga, "calls.naga", folder=folder)
    assert not problems, problems
    return json.loads(out)


def test_same_answers(naga, tmp_path):
    bodies = [(source, f"return {source}", answer) for source, answer in CASES if not source.startswith("str(1" + "0" * 20)]
    bodies += [(name, body, answer) for name, (body, answer) in PROGRAMS.items()]
    source = "\n".join(f"server fn s{i}() {{\n{body}\n}}" for i, (_, body, _) in enumerate(bodies))
    calls = [(f"s{i}", []) for i in range(len(bodies))]
    left = call_server(compile_source(source + "\nfunc backend() { }")[0], calls)
    right = answers(naga, tmp_path, source, calls)
    wrong = []
    for (name, _, answer), a, b in zip(bodies, left, right):
        if not (a == b and (answer is ERROR) == (b[0] == "error")):
            wrong.append((name, a, b))
    assert not wrong, "\n".join(map(str, wrong))


METHODS = r"""
"  a b ".strip() | "xxaxx".strip("x") | " a".lstrip() | "a ".rstrip() | "a,b,,c".split(",") | " a  b c ".split() | "a b c".split(null, 1)
"a b c".rsplit(null, 1) | "a-b-c".rsplit("-", 1) | "a-b-c".split("-", 1) | "".split() | "".split(",") | "a".split("") | "x y".title() | "it's ok".title()
"hELLO wORLD".capitalize() | "Ab".upper() | "Ab".lower() | "abcb".find("b") | "abcb".rfind("b") | "é🎉b".find("b") | "abc".find("x") | "abc".index("x")
"banana".count("a") | "aaa".replace("a", "b") | "aaa".replace("a", "b", 2) | "abc".startswith("ab") | "abc".endswith("bc") | "-5".zfill(4) | "7".zfill(3)
"12".isdigit() | "".isdigit() | "ab".isalpha() | "a1".isalnum() | "a ".isalnum() | "AB".isupper() | "aB".islower() | " ".isspace() | "1".isupper()
"ab".center(5) | "ab".center(5, "*") | "abc".center(6) | "abc".center(8) | "ab".ljust(4) + "|" | "ab".rjust(4, "0") | ", ".join(["a", "b"]) | "-".join("abc")
"a=b=c".partition("=")[2] | "a=b=c".rpartition("=")[0] | "abc".removeprefix("ab") | "abc".removesuffix("c") | "a\nb\n".splitlines() | "a\n\nb".splitlines()
{"a": 1}.get("a") | {"a": 1}.get("b") | {"a": 1}.get("b", 2) | len({"a": 1}.items()) | {"a": 1, "b": 2}.pop("a") | {"a": 1}.pop("x", 5)
[3, 1, 2].index(1) | [1, 2, 1].count(1) | [1, 2].copy() | [1, 2, 3].pop() | [1, 2, 3].pop(0) | {"a": 1}.setdefault("a", 3) | {"a": [1]}.copy()
"""  # fmt: skip
CHANGES = {
    "sort": "let a = [3, 1, 2] a.sort() return a", "sort text": "let a = ['b', 'a', 'B'] a.sort() return a",
    "sort lists": "let a = [[2, 'b'], [1, 'z'], [2, 'a']] a.sort() return a", "reverse": "let a = [1, 2] a.reverse() return a",
    "insert": "let a = [1, 2] a.insert(1, 5) a.insert(-1, 6) a.insert(99, 7) return a", "remove": "let a = [1, 2, 1] a.remove(1) return a",
    "extend": "let a = [1] a.extend([2, 3]) a.extend('ab') return a", "clear": "let a = [1] a.clear() return a",
    "update": "let d = {'a': 1} d.update({'b': 2, 'a': 3}) return d", "many keys": "let d = {} for i in range(30) { d[str(i)] = i } for i in range(0, 30, 2) { d.pop(str(i)) } d['x'] = 1 return [d, d['29'], '0' in d]",
    "itself": "let a = [1] a.extend(a) return a", "items": "let out = [] for pair in {'a': 1, 'b': 2}.items() { push(out, pair[0] + str(pair[1])) } return out",
    "grow while looping": "let a = [1] for x in a { if len(a) < 5 { push(a, x + 1) } } return a",
    "shared default": "let f = 'a-b'.split return f('-')", "deep": "let a = [] for i in range(5000) { a = [a] } return len(a)",
    "break in try": "let n = 0 for i in range(5) { try { if i == 3 { break } n += 1 } catch { } } return n",
    "error in a call": "let n = 1 try { n = [1, 2][n + 5] } catch e { return [e, n] }",
}  # fmt: skip


@needs_node
def test_methods_match_on_the_page():
    """Text, lists and dictionaries have the same functions in a client fn."""
    names = [part.strip() for line in METHODS.strip().splitlines() for part in re.split(r" \| ", line)]
    bodies = [f"return {name}" for name in names] + list(CHANGES.values())
    source = "\n".join(f"{side} fn {side[0]}{i}() {{\n{body}\n}}" for side in ("server", "client") for i, body in enumerate(bodies))
    server, client = compile_source(source + "\nfunc backend() { } func frontend() { }")
    left = call_server(server, [(f"s{i}", []) for i in range(len(bodies))])
    right = call_client(client, [(f"c{i}", []) for i in range(len(bodies))])
    wrong = [(body, a, b) for body, a, b in zip(bodies, left, right) if a[0] != b[0] or a[0] == "ok" and a != b]
    assert not wrong, "\n".join(map(str, wrong))


def test_methods_match_python(naga, tmp_path):
    bodies = [f"return {part.strip()}" for line in METHODS.strip().splitlines() for part in re.split(r" \| ", line)]
    bodies += CHANGES.values()
    source = "\n".join(f"server fn s{i}() {{\n{body}\n}}" for i, body in enumerate(bodies))
    calls = [(f"s{i}", []) for i in range(len(bodies))]
    left = call_server(compile_source(source + "\nfunc backend() { }")[0], calls)
    right = answers(naga, tmp_path, source, calls)
    # Errors from Python's own methods are worded differently, but have to be errors
    wrong = [(body, a, b) for body, a, b in zip(bodies, left, right) if a[0] != b[0] or a[0] == "ok" and a != b]
    assert not wrong, "\n".join(map(str, wrong))


def programs():
    """Every program in the tests and docs, good or bad."""
    found = {path.read_text(encoding="utf-8") for path in (ROOT / "examples").glob("*.naga")}
    for path in [*(ROOT / "docs").glob("*.md"), ROOT / "README.md"]:
        found.update(re.findall(r"```naga\n(.*?)```", path.read_text(encoding="utf-8"), re.S))
    for path in (ROOT / "tests").glob("test_*.py"):
        for text in re.findall(r'"((?:[^"\\\n]|\\.)+)"', path.read_text(encoding="utf-8")):
            text = re.sub(r"\\([^'\"nrtxuU0-7])", lambda found: found[0] if found[1] == "\\" else "\\" + found[0], text)  # \[red]
            text = text.encode("latin-1", "backslashreplace").decode("unicode_escape", "replace")
            if any("\ud800" <= letter <= "\udfff" for letter in text) or "\r" in text:
                continue
            found.update([text, "func frontend() {\n" + text + "\n}", "func backend() {\n" + text + "\n}"])
    for path in (ROOT / "naga/new").glob("*/app.naga"):
        found.add(path.read_text(encoding="utf-8").replace("import python work", "import python math as work"))
    for text in re.findall(r'"""\n(.*?)"""', (ROOT / "tests/test_14_objects.py").read_text(encoding="utf-8"), re.S):
        found.update([text, text + "\nfunc frontend() { }"])
    from tests import test_15_markup as markup

    found.update([markup.OBJECTS, markup.DATA + "\nfunc backend() { }"])
    found.update(f"func frontend() {{ let name = 1\nshow({tag}) }}" for tag, _ in markup.TAGS + markup.BAD_TAGS)
    found.update(f"func backend() {{ print({text}) }}" for text, _ in markup.COLOURS)
    for path in (ROOT / "naga/library").glob("*.naga"):
        found.add(path.read_text(encoding="utf-8") + "\nfunc frontend() { }")
    return sorted(found)


def batch(texts, folder):
    """What the native version makes of many programs, in one go: ["ok", JavaScript] or ["error", message]."""
    path = folder / "programs.json"
    path.write_text(json.dumps(texts), encoding="utf-8")
    environment = {**os.environ, "NAGA_BATCH": str(path), "NAGA_FOLDER": str(ROOT / "examples")}
    subprocess.run(["go", "test", "-count=1", "-run", "TestBatch", "./cmd/naga"], cwd=ROOT, env=environment, check=True)
    return json.loads(Path(str(path) + ".out").read_text(encoding="utf-8"))


def test_same_javascript_and_messages(naga, tmp_path):
    texts = programs()
    assert len(texts) > 500
    wanted = []
    for text in texts:
        try:
            wanted.append(["ok", "".join(compile_pages(text, ROOT / "examples")[1].values())])
        except NagaError as problem:
            wanted.append(["error", str(problem)])
    for text, a, b in zip(texts, wanted, batch(texts, tmp_path)):
        assert a == b, text
    # And a part of them with the real program, many at the same time, because starting it one by one is slow
    shutil.copytree(ROOT / "examples", tmp_path, dirs_exist_ok=True)
    some = [i for i in range(0, len(texts), 10) if 'func frontend("' not in texts[i]]  # test_22 has the ones with more pages
    for i in some:
        (tmp_path / f"p{i}.naga").write_text(texts[i], encoding="utf-8", newline="\n")
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda i: run(naga, "js", f"p{i}.naga", folder=tmp_path), some))
    for i, result in zip(some, results):
        kind, answer = wanted[i]
        assert result == ((answer, "") if kind == "ok" else ("", answer + "\n")), texts[i]


# Python packages


def test_python_packages(naga, tmp_path):
    (tmp_path / "helper.py").write_text("""
held = [1, 2]
class Box:
    def __init__(self): self.items = [1]; self.name = "box"
    def __len__(self): return 3
def change(a, d): a.append(a); a.pop(); a[0] = d; d["new"] = [5]; return a
def twice(f, x): return f(f(x))
def numbers():
    yield 1
    yield 2
def oops(): raise KeyError("gone")
""", encoding="utf-8")
    source = """import python helper
import python builtins
import python math as maths
import python random as dice
server func inc(x) { return x + 1 }
server func bad(x) { fail("from naga") }
server func a() { let list = [0, 1] let box = {"k": 1} let same = helper.change(list, box) box["more"] = 1 return [list, box, len(same)] }
server func b() { push(helper.held, 3) return [str(helper.held), len(helper.held), helper.held[-1], 3 in helper.held, helper.held == [1, 2, 3]] }
server func c() { let box = helper.Box() box.items += [2] box.name = "new" return [str(box.items), box.name, len(box), not box] }
server func d() { return [helper.twice(inc, 1), builtins.sum([1, 2.5]), builtins.abs(-3)] }
server func e() { let out = [] for x in helper.numbers() { push(out, x) } return out }
server func f() { return helper.twice(bad, 1) }
server func g() { return helper.oops() }
server func h() { return str(maths.factorial(25)) }
server func i() { let big = maths.factorial(25) return [big // maths.factorial(24), big > 5, big == big, str(big + 1)] }
server func j() { let list = [1, 2, 3, 4] dice.shuffle(list) list.sort() return list }
server func k() { return helper.nope }
server func l() { return builtins.tuple([1, "a"]) }
server func m() { return builtins.str(maths.inf) + str(maths.inf) }
server func n(x: list) { return len(x) }
server func o() { return n(helper.held) }
server func p() { let total = 0 for x in helper.held { total += x } return total }"""
    names = "abcdefghijklmop".replace("n", "")
    calls = [(name, []) for name in names]
    right = dict(zip(names, answers(naga, tmp_path, source, calls)))
    sys.path.insert(0, str(tmp_path))
    try:
        left = dict(zip(names, call_server(compile_source(source + "\nfunc backend() { }")[0], calls)))
    finally:
        sys.path.pop(0)
        sys.modules.pop("helper", None)
    assert right == left
    assert right["a"] == ["ok", [[{"k": 1, "new": [5], "more": 1}, 1], {"k": 1, "new": [5], "more": 1}, 2]]
    assert right["b"] == ["ok", ["[1, 2, 3]", 3, 3, True, True]] and right["f"] == ["error", "from naga"]


def test_python_can_stop_the_program_and_read_input(naga, tmp_path):
    source = "import python sys\nimport python builtins\nfunc backend() { print(sys.argv[1:]) print(builtins.input()) sys.exit('bye') print(1) }"
    (tmp_path / "a.naga").write_text(source, encoding="utf-8")
    assert run(naga, "a.naga", "x", "--", "--port", folder=tmp_path, text="typed\n") == ('["x", "--port"]\ntyped\n', "bye\n")


def test_without_python(naga, tmp_path):
    (tmp_path / "a.naga").write_text("import python sys\nfunc backend() { }", encoding="utf-8")
    assert "needs Python" in run(naga, "a.naga", folder=tmp_path, NAGA_PYTHON="nothing-here")[1]
    (tmp_path / "a.naga").write_text("import naga math\nfunc backend() { print(math.sqrt(16)) }", encoding="utf-8")
    assert run(naga, "a.naga", folder=tmp_path, NAGA_PYTHON="nothing-here") == ("4\n", "")


# Libraries


def test_libraries(naga, tmp_path):
    source = """import naga files
import naga json
import naga math
import naga random
import naga time
import naga internet
import naga system
import naga accounts
server func numbers() { return [math.floor(-2.5), math.ceil(2.1), math.round(2.5), math.abs(-3), math.min([3, 1]), math.max([3, 1]), math.sum([1, 2]), math.sqrt(9), math.power(2, 3)] }
server func others() { return [json.read(json.write({"a": [1, null]})), len(random.mixed([1, 2, 3])), random.pick([5]), random.number(2, 2), len(time.date()), len(time.clock())] }
server func no_root() { return math.sqrt(-1) }
server func bad() { return json.read("{") }
server func web() { return internet.get("file:///etc/passwd") }
server func disk() {
    files.write("a.txt", "é\\n") files.append("a.txt", "b") files.save("b.json", {"x": [1]})
    let result = [files.read("a.txt"), files.load("b.json", 0), files.load("c.json", 0), files.names("sub")]
    files.delete("a.txt") push(result, files.exists("a.txt")) return result
}
server func gone() { return files.read("nope.txt") }
server func setting() { return [system.setting("NAGA_X"), system.setting("NAGA_NOPE")] }
server let mine = [""]
server func join() { mine[0] = accounts.sign_up(" Ana ", "correct horse") return accounts.who(mine[0]) }
server func again() { let other = accounts.log_in("ANA", "correct horse") accounts.log_out(mine[0]) return accounts.who(other) }
server func old() { return accounts.who(mine[0]) }
server func taken() { return accounts.sign_up("ana", "12345678") }
server func wrong() { return accounts.log_in("bob", "whatever 1") }
server func guess() { for i in range(9) { try { accounts.log_in("bob", "whatever 1") } catch { } } accounts.log_in("bob", "whatever 1") }
"""
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b").touch()
    (tmp_path / "sub" / "a").touch()
    (tmp_path / ".env").write_text("NAGA_X = 'y'\n")
    names = "numbers others no_root bad web disk gone setting join again old taken wrong guess".split()
    found = dict(zip(names, answers(naga, tmp_path, source, [(name, []) for name in names])))
    assert found["numbers"] == ["ok", [-3, 3, 3, 3, 1, 3, 3, 3, 8]]
    assert found["others"] == ["ok", [{"a": [1, None]}, 3, 5, 2, 10, 5]]
    assert found["no_root"] == ["error", "that has no answer"] and found["bad"] == ["error", "that isn't JSON"]
    assert "https://" in found["web"][1] and "nope.txt" in found["gone"][1]
    assert found["disk"] == ["ok", ["é\nb", {"x": [1]}, 0, ["a", "b"], False]]
    assert found["setting"] == ["ok", ["y", ""]]
    assert found["join"] == found["again"] == ["ok", "ana"]
    for name, words in (("old", "log in first"), ("taken", "taken"), ("wrong", "wrong name or password"), ("guess", "too many tries")):
        assert found[name][0] == "error" and words in found[name][1]
    # The Python version can read the same accounts
    text = (tmp_path / "accounts.json").read_text(encoding="utf-8")
    assert "correct horse" not in text
    old = os.getcwd()
    os.chdir(tmp_path)
    try:
        login = "import naga accounts\nserver func f() { return accounts.who(accounts.log_in('ana', 'correct horse')) }\nfunc backend() { }"
        assert call_server(compile_source(login)[0], [("f", [])]) == [["ok", "ana"]]
    finally:
        os.chdir(old)


def test_your_own_library_is_not_replaced(naga, tmp_path):
    (tmp_path / "math.naga").write_text("server func _work(a, b, c) { return 'mine' }\nserver func f() { return _work(1, 2, 3) }", encoding="utf-8")
    (tmp_path / "a.naga").write_text("import 'math.naga'\nfunc backend() { print(math.f()) }", encoding="utf-8")
    assert run(naga, "a.naga", folder=tmp_path) == ("mine\n", "")


# Server


def serve(naga, folder, *words):
    environment = {**os.environ, "NAGA_PYTHON": sys.executable}
    process = subprocess.Popen([naga, *words], cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=environment)
    return process, int(process.stdout.readline().split("127.0.0.1:")[1].split()[0])


@pytest.fixture(scope="module")
def port(naga, tmp_path_factory):
    folder = tmp_path_factory.mktemp("serve")
    extra = "server let total = 0\nserver func slow(n) { for i in range(n) { total += 1 } return total }\n"
    (folder / "a.naga").write_text(extra + SOURCE.replace("broken()\n}", "broken()\nslow(1)\n}"), encoding="utf-8")
    process, port = serve(naga, folder, "a.naga", "--port", "0")
    yield port
    process.kill()
    process.wait()


def test_calls(port):
    assert ask(port) == (200, '{"result": 3}')
    for status, options in [
        (404, {"path": "/call/hidden", "body": "[]"}), (404, {"path": "/call/print", "body": "[1]"}), (404, {"path": "/average"}),
        (415, {"Content_Type": "text/plain"}), (400, {"body": "nope"}), (400, {"body": "[]"}), (400, {"body": '{"scores": 1}'}),
        (400, {"body": "[" * 20_000}), (403, {"Host": "evil.example"}), (413, {"body": "[" + " " * 1_000_001 + "]"}),
        (500, {"path": "/call/broken", "body": "[]"}), (500, {"path": "/call/odd", "body": "[]"}),
        (404, {"method": "GET", "path": "/a.naga"}), (404, {"method": "GET", "path": "/../a.naga"}),
        (404, {"method": "GET", "path": "/packages/..%2f..%2fa.naga"}), (405, {"method": "PUT", "path": "/"}),
    ]:  # fmt: skip
        found = ask(port, **options)
        assert found[0] == status, options
        assert "error" in json.loads(found[1])
    assert json.loads(ask(port, path="/call/odd", body="[]")[1])["error"].startswith("only numbers, strings")


def test_odd_requests(port):
    for data in (
        b"nonsense\r\n\r\n", b"GET / HTTP/1.1\r\nHost: localhost\r\nHost: evil\r\n\r\n", b"GET / HTTP/1.1\r\n\r\n",
        b"GET / HTTP/1.1\r\nHost: localhost\r\nA: " + b"a" * 90_000 + b"\r\n\r\n",
        b"POST /call/average HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\nContent-Length: -5\r\n\r\n",
        b"POST /call/average HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\nConnection: close\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n",
    ):  # fmt: skip
        assert raw(port, data).split()[1][:1] == b"4", data[:60]


def test_the_page(port):
    assert "/client.js" in ask(port, "GET", "/")[1] and "_call_server" in ask(port, "GET", "/client.js")[1]
    assert "<svg" in ask(port, "GET", "/icon.svg")[1]


def test_visitors_take_turns(port):
    results = []

    def visit():
        for _ in range(5):
            results.append(json.loads(ask(port, path="/call/slow", body="[20000]")[1])["result"])

    threads = [threading.Thread(target=visit) for _ in range(8)]
    [thread.start() for thread in threads]
    # A long one doesn't stop the others
    started = time.time()
    long = threading.Thread(target=ask, args=(port,), kwargs={"path": "/call/slow", "body": "[20000000]"})
    long.start()
    time.sleep(0.1)
    assert ask(port) == (200, '{"result": 3}')
    quick = time.time() - started
    [thread.join() for thread in threads]
    long.join()
    assert len(results) == 40 and quick < time.time() - started


def test_online(naga, tmp_path):
    (tmp_path / "a.naga").write_text(SOURCE, encoding="utf-8")
    process, port = serve(naga, tmp_path, "a.naga", "--port", "0", "--online", "example.com")
    try:
        assert ask(port, Host="example.com") == (200, '{"result": 3}')
        assert ask(port, Host="other.com")[0] == 403
        found = [ask(port, "GET", "/", Host="example.com", X_Forwarded_For=f"{i}, 9.9.9.9")[0] for i in range(250)]
        assert 200 in found and 429 in found
        assert ask(port, Host="example.com", X_Forwarded_For="8.8.8.8")[0] == 200
    finally:
        process.kill()
        process.wait()


# Commands


def test_a_built_program(naga, tmp_path):
    (tmp_path / "lib.naga").write_text("server func f() { return 'from lib' }", encoding="utf-8")
    source = "import 'lib.naga'\nimport naga system\nfunc backend() { print([lib.f(), system.words(), system.setting('NAGA_X')]) }"
    (tmp_path / "a.naga").write_text(source, encoding="utf-8")
    out, problems = run(naga, "build", "a.naga", folder=tmp_path)
    assert out.startswith("made ") and not problems
    elsewhere = tmp_path / "other"
    elsewhere.mkdir()
    shutil.move(tmp_path / "build" / ("a" + END), elsewhere / ("b" + END))
    (tmp_path / "lib.naga").unlink()
    (elsewhere / ".env").write_text("NAGA_X=1")
    assert run(str(elsewhere / ("b" + END)), "--port", "x") == ('["from lib", ["--port", "x"], "1"]\n', "")


def test_a_built_page(naga, tmp_path):
    web = tmp_path / "naga_env" / "web"
    web.mkdir(parents=True)
    (web / "packages.txt").write_text("@a/b\n@a/b@1.2.0\n")
    (web / "@a__b.js").write_text("export default 1")
    (tmp_path / "a.naga").write_text('import js "@a/b" as x\nfunc frontend() { show(x) }', encoding="utf-8")
    run(naga, "build", "a.naga", "--out", "app" + END, folder=tmp_path)
    shutil.rmtree(web)
    process, port = serve(str(tmp_path / ("app" + END)), tmp_path, "--port", "0")
    try:
        assert ask(port, "GET", "/packages/@a__b.js") == (200, "export default 1")
        assert ask(port, "GET", "/packages/packages.txt")[0] == 404
    finally:
        process.kill()
        process.wait()


@pytest.mark.parametrize(
    "words, message",
    [
        (["nope"], "no command called 'nope'"), (["js"], "which file"), (["nope.naga"], "can't find nope.naga"),
        (["a.naga", "--port", "x"], "needs a number"), (["a.naga", "--port"], "needs a value"), (["build", "a.naga", "b"], "didn't expect 'b'"),
        (["add", "python"], "say where"), (["add", "rust", "x"], "say where"), (["add", "python", "--index-url=x"], "isn't a package name"),
        (["add", "python", "git+https://x"], "isn't a package name"), (["add", "js", "a;b"], "isn't a package name"),
        (["add", "js", "../a"], "isn't a package name"), (["install"], "no naga.json"), (["env", "x"], "didn't expect"), (["setup", "x"], "didn't expect"),
    ],
)  # fmt: skip
def test_command_mistakes(naga, tmp_path, words, message):
    (tmp_path / "a.naga").write_text("func backend() { }", encoding="utf-8")
    assert message in run(naga, *words, folder=tmp_path)[1]
    assert not (tmp_path / "naga_env").exists()


def test_convert(naga, tmp_path):
    (tmp_path / "a.py").write_text("for i in range(3):\n    print(i)\n")
    assert "wrote" in run(naga, "convert", "a.py", folder=tmp_path)[0]
    assert run(naga, "a.naga", folder=tmp_path) == ("0\n1\n2\n", "")
    assert "already exists" in run(naga, "convert", "a.py", folder=tmp_path)[1]


def test_setup(naga, tmp_path):
    folder = tmp_path / "it's here" if WINDOWS else tmp_path / "it is here"
    settings = {"HOME": str(tmp_path), "SHELL": "/bin/bash"}
    if WINDOWS:
        import winreg

        # A spare place in the registry, so the tests never touch the real PATH
        settings["NAGA_TEST_KEY"] = key = r"Software\NagaTest"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as place:
            winreg.SetValueEx(place, "Path", 0, winreg.REG_EXPAND_SZ, r"%USERPROFILE%\bin;C:\b;")
    try:
        for _ in range(2):
            out, problems = run(naga, "setup", "--folder", str(folder), **settings)
            assert "installed" in out and "couldn't" not in out and not problems
        if WINDOWS:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as place:
                assert winreg.QueryValueEx(place, "Path") == (rf"%USERPROFILE%\bin;C:\b;{folder}", winreg.REG_EXPAND_SZ)
        else:
            assert (tmp_path / ".bashrc").read_text().count(str(folder)) == 1
    finally:
        if WINDOWS:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
    installed = str(folder / ("naga" + END))
    assert run(installed, "--version")[0].startswith("Naga ")
    assert "installed" in run(installed, "setup", "--folder", str(folder), "--no-path")[0]
    assert sorted(os.listdir(folder)) == ["naga" + END]


def test_shell(naga):
    lines = ["1 + 2", "let x = 'a'", "x", "x = 5", "x", "func f(a) { return a * 2 }", "func g(a) { return f(a) }", "func f(a) { return a * 3 }", "g(2)",
             "1 / 0", "y", "func h(n) { return h(n) }", "h(1)", "let x = 6 x", "import naga math", "math.sqrt(9)", "import python math as m", "m.floor(2.5)",
             "for i in range(2) {", "print(i)", "}", "return 1", "client func f() { }", "try { fail('no') } catch e { print(e) }", "let t = math.pi", "t()",
             "[1, 'a']", "exit", "9"]  # fmt: skip
    out, problems = run(naga, text="\n".join(lines))
    assert not problems
    assert out.splitlines() == [
        "3", '"a"', "5", "6", "error: division by zero", "'y' doesn't exist here. Check the spelling, or create it with let.",
        "error: a function keeps calling itself", "6", "3", "2", "0", "1", "return only works inside a function.",
        "the shell has no page, so client code needs a .naga file.", "no", "3.141592653589793", '[1, "a"]',
    ]  # fmt: skip
