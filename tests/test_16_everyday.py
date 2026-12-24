# Code outside functions, a fn without a side, and the built-in functions a program can also use as names
import subprocess
import sys

import pytest

from naga.compile import compile_source
from naga.errors import NagaError
from tests.test_11_native import ROOT, naga, needs_go, run  # noqa: F401
from tests.tools import needs_node, shown

# (program, what's typed, what it prints)
TERMINAL = [
    ('print("hi")', "", "hi\n"),
    ('print("a", 2, [null])\nprint()\nprint("b")', "", "a 2 [null]\n\nb\n"),
    ("func add(a, b) { return a + b }\nprint(add(1, 2))", "", "3\n"),
    ("print(add(1, 2))\nfn add(a, b) { return a + b }", "", "3\n"),
    ("let total = 1\nfn more(n) { total += n }\nmore(4)\nmore(5)\nprint(total)", "", "10\n"),
    ("let a, b = 1, 2\nfn both() { return a + b }\nprint(both())", "", "3\n"),
    ("func main() { print(1) }\nmain()", "", "1\n"),
    ("func backend() { print(two()) }\nfn two() { return 2 }", "", "2\n"),
    ('let name = input("Name? ")\nprint(f"hi {name}")', "Ana\n", "Name? hi Ana\n"),
    ("print(input())", "x\n", "x\n"),
    ("func max(a, b) { return 'mine' }\nprint(max(1, 2), min(1, 2))", "", "mine 1\n"),
    ("let max = max([1, 5])\nprint(max)", "", "5\n"),
    ("for i in range(3) { if i == 1 { continue } print(i) }", "", "0\n2\n"),
    ("class Dog { let name func bark() { return f'{self.name}!' } }\nlet dog = Dog('Rex')\nprint(dog.bark())", "", "Rex!\n"),
    ("import naga math\nprint(math.max([1, 2]), max(3, 4))", "", "2 4\n"),
    ("let x = 5\nprint([x for y in [1]])", "", "[5]\n"),
    ("try { let a = [1] a.push(2) } catch e { print(e) }", "", ".push doesn't exist here. Use .append(x)\n"),
    ("try { print('a'.length) } catch e { print(e) }", "", ".length doesn't exist here. Use len(x)\n"),
    (r'print(f"\[red]{1 + 1}\[\red]!")', "", "2!\n"),
]


def in_python(source, typed, folder):
    (folder / "p.naga").write_text(source, encoding="utf-8", newline="\n")
    done = subprocess.run([sys.executable, "-m", "naga", str(folder / "p.naga")], cwd=ROOT, input=typed, capture_output=True, text=True, encoding="utf-8")
    return done.stdout, done.stderr


@pytest.mark.parametrize("source, typed, wanted", TERMINAL)
def test_terminal(source, typed, wanted, tmp_path):
    assert in_python(source, typed, tmp_path) == (wanted, "")


@needs_go
def test_terminal_native(naga, tmp_path):  # noqa: F811
    for source, typed, wanted in TERMINAL:
        (tmp_path / "a.naga").write_text(source, encoding="utf-8")
        assert run(naga, "a.naga", folder=tmp_path, text=typed) == (wanted, ""), source


@needs_node
@pytest.mark.parametrize(
    "source, wanted",
    [
        ('show("hi")', ["hi"]),
        ('show("a", 1, [2])', ["a 1 [2]"]),
        ("let n = 1\nfn up() { n += 1 }\nup()\nshow(n)", ["2"]),
        ("func start() { show(f'{max(1, 2)}') }\nstart()", ["2"]),
        ("let xs = [10, 9, 1]\nxs.sort()\nxs.append(3)\nshow(xs)\nshow('a-b'.upper().split('-'))", ["[1, 9, 10, 3]", '["A", "B"]']),
        ("let d = {'a': 1}\nfor k, v in d.items() { show(k, v) }\nshow(d.get('b', 0))", ["a 1", "0"]),
        ("show('aXbX'.replace('X', '-'))", ["a-b-"]),
        ("show('abc'.includes('b'), [1, 2].concat([3]))", ["true [1, 2, 3]"]),
        ("show(1)\nlet x = [1].nope()", ["1", "Error: .nope doesn't exist here"]),
    ],
)
def test_page(source, wanted):
    assert shown(source) == wanted


@pytest.mark.parametrize(
    "source, line, hint",
    [
        ("func backend() { }\nprint(1)", 2, "this program has a func backend()"),
        ("func f() { }", 1, "never starts anything"),
        ("func f() { func g() { } }", 1, "directly in func frontend()"),
        ("print(max)", 1, "can only be called: max(...)"),
        ("print(max())", 1, "'max' needs at least 1 argument, but got 0"),
        ("print(1 ? 2 : 3)", 1, "1 if ready else 2"),
        ("print(1 if 2)", 1, "expected 'else'"),
        ("print([x for x in [1] for y in [2]])", 1, "only have one 'for'"),
        ("print(f'{1:.2f}')", 1, "round(x, 2)"),
        ("print(f'{1')", 1, "never closed"),
        ("print(f'abc)", 1, "never closed"),
        ("print(`abc)", 1, "never closed"),
        ("print(f'{}')", 1, "expected a value"),
        (r"print(f'\d')", 1, "not allowed in text"),
        ("let a, 5 = [1, 2]", 1, "expected a variable name"),
        ("1, 2 = 3, 4", 1, "only variables"),
        ("print(a b)", 1, "expected ')'"),
        ("server func ask() { return input('x') }\nfunc backend() { } func frontend() { }", 1, "'input' makes a box on the page"),
        ("let x = 1\nlet x = 2\nfn f() { return x }", 2, "already created"),
        ("print(x)\nlet y = [x for x in [1]]", 1, "doesn't exist"),
    ],
)
def test_messages(source, line, hint):
    with pytest.raises(NagaError) as caught:
        compile_source(source)
    assert (caught.value.line, True) == (line, hint in caught.value.message), str(caught.value)


def test_a_library_says_which_side(tmp_path):
    for text, hint in (("func f() { }", "put it in func frontend() or func backend()"), ("print(1)", "can't start anything")):
        (tmp_path / "mine.naga").write_text(text, encoding="utf-8")
        with pytest.raises(NagaError, match="mine.naga") as caught:
            compile_source("import naga mine\nmine.f()", tmp_path)
        assert hint in str(caught.value)
