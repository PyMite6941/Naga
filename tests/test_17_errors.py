# How the native version shows mistakes: naga check, fix and explain, and what a running program says
import json
import os
import re
import subprocess

import pytest

from tests.test_11_native import naga, needs_go  # noqa: F401

pytestmark = needs_go


def run(naga, folder, *words):
    settings = {key: value for key, value in os.environ.items() if key != "NAGA_ERRORS"}
    done = subprocess.run([naga, *words], cwd=folder, capture_output=True, text=True, encoding="utf-8", env=settings, timeout=30)
    return done.returncode, done.stdout, done.stderr


def write(folder, text, name="app.naga"):
    (folder / name).write_text(text, encoding="utf-8", newline="\n")


def test_a_mistake_is_shown_like_this(naga, tmp_path):
    write(tmp_path, 'let names = ["Ana"]\nprint(nmaes[0])')
    assert run(naga, tmp_path, "app.naga") == (1, "", """error[N201]: 'nmaes' doesn't exist here
 --> app.naga:2:7
   |
 2 | print(nmaes[0])
   |       ^^^^^ did you mean 'names'?
   |
   fix: write it like this
 2 | print(names[0])
   |       ~~~~~

app.naga has 1 error.
To learn more: naga explain N201
""")


def test_wide_letters_and_long_lines(naga, tmp_path):
    write(tmp_path, 'print("日本", x)\nprint("' + "a" * 300 + '", y)')
    said = run(naga, tmp_path, "app.naga")[2].split("\n")
    assert said[4] == "   |               ^" and "app.naga:1:13" in said[1]
    assert max(map(len, said)) < 130


CRASHES = [
    # (program, what has to be in the answer)
    ('func f(x) { return x["b"] }\nprint(f({"a": 1}))', ["key not found: b", "app.naga:1, in f", '^^^^^^', 'x = {"a": 1}', "called from app.naga:2, in backend"]),
    ("func down(n) { return down(n + 1) }\ndown(1)", ["keeps calling itself", "app.naga:1, in down", "from app.naga:2, in backend"]),
    ("class Cat { let name func say() { return self.name + 1 } }\nlet cat = Cat('Tom')\ncat.say()", ["in say", 'self = Cat(name: "Tom")', "app.naga:3, in backend"]),
    ("let password = 'abc'\nlet user = {'token': 'abc'}\nprint(user[password])", ["password = (hidden", '"token": (hidden)']),
    ("func f() { yield 1 yield [1][3] }\nfor x in f() { print(x) }", ["in f", "^^^^^^", "called from app.naga:2"]),
    ("func f() { yield 1 }\nfor x in f() {\n    print(1 / 0)\n}", ["app.naga:3, in backend", "^^^^^"]),
    ("import naga files\nprint(files.read('no.txt'))", ["can't find no.txt", "app.naga:2, in backend", "^^^^^^^^^^^^^^^^^^^^"]),
    ("let a = 1\nwhile a < 5 {\n    a += 1\n    if a == 3 { a = 'x' }\n}", ["app.naga:2, in backend", 'a = "x"']),
    ("print([1 / x for x in [1, 0]])", ["x = 0"]),
    ("print([x for x in 5])", ["app.naga:1"]),
    ("func half(n: num) { return n / 2 }\nhalf('a')", ["app.naga:2, in backend"]),
]


@pytest.mark.parametrize("source, wanted", CRASHES)
def test_a_running_program_says_where(naga, tmp_path, source, wanted):
    write(tmp_path, source)
    code, _, said = run(naga, tmp_path, "app.naga")
    assert code == 1
    for part in wanted:
        assert part in said, said
    assert "'abc'" not in said and '"abc"' not in said


def test_catch_only_gets_the_message(naga, tmp_path):
    write(tmp_path, "try { print([1][5]) } catch e { print(e) }")
    assert run(naga, tmp_path, "app.naga") == (0, "index out of range\n", "")


def test_a_mistake_in_a_library(naga, tmp_path):
    write(tmp_path, "func backend() {\n    func half(x) { return x / 2 }\n    func bad() { return x }\n}", "mine.naga")
    write(tmp_path, "import 'mine.naga'\nprint(mine.half('a'))")
    said = run(naga, tmp_path, "app.naga")[2]
    assert "mine.naga, which this program imports" in said and "--> mine.naga:3:25" in said and "N201" in said
    write(tmp_path, "func backend() {\n    func half(x) { return x / 2 }\n}", "mine.naga")
    said = run(naga, tmp_path, "app.naga")[2]
    assert "--> mine.naga:2, in half" in said and "called from app.naga:2, in backend" in said


def test_check(naga, tmp_path):
    write(tmp_path, "print(1)")
    assert run(naga, tmp_path, "check") == (0, "app.naga is fine\n", "")
    write(tmp_path, "import naga files\nlet a = 1\nprint('never printed')")
    code, said, _ = run(naga, tmp_path, "check")
    assert code == 0 and said.count("warning:") == 2 and "2 warnings" in said and "\nnever" not in said
    write(tmp_path, "let a = 1\nprint('ä', a && a)")
    for words in (["check", "--json"], ["check", "app.naga", "--json"], ["check", "--json", "app.naga"]):
        code, said, _ = run(naga, tmp_path, *words)
        found = json.loads(said)
        assert code == 1 and [(x["line"], x["column"], x["length"], x["code"]) for x in found] == [(2, 14, 2, "N101")]
        assert found[0]["fix"] == {"line": 2, "column": 14, "length": 2, "text": "and", "sure": True}


def test_fix(naga, tmp_path):
    write(tmp_path, "def f(x) {\n    return x === None;\n}\nprint(f(1) || true)\nprint(nope)")
    code, said, problems = run(naga, tmp_path, "fix")
    assert code == 1 and "5 changes in app.naga" in said and "'nope' doesn't exist" in problems
    assert (tmp_path / "app.naga").read_text() == "func f(x) {\n    return x == null\n}\nprint(f(1) or true)\nprint(nope)"


def test_explain(naga, tmp_path):
    codes = re.findall(r"N\d\d\d(?=  )", run(naga, tmp_path, "explain")[1])
    assert len(codes) == len(set(codes)) > 20
    assert "Wrong" in run(naga, tmp_path, "explain", "n201")[1]
    assert run(naga, tmp_path, "explain", "N999")[0] == 1


def test_a_program_without_the_right_parts(naga, tmp_path):
    write(tmp_path, "server func now() { return 5 }\nshow(now())")
    assert "it needs func frontend() { }" in run(naga, tmp_path, "check")[2]
    write(tmp_path, "client fn main() {\n    show(1)\n}")
    assert "'client fn main' is now 'func frontend'" in run(naga, tmp_path, "fix")[1]
    assert run(naga, tmp_path, "check")[1] == "app.naga is fine\n"
