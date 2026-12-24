import subprocess
import sys

import pytest

from naga.shell import Shell, Unfinished, attempt


def typed(capsys, *lines):
    shell = Shell()
    for line in lines:
        assert attempt(shell, line)
    return capsys.readouterr().out.splitlines()


@pytest.mark.parametrize(
    "lines, shown",
    [
        (["1 + 2"], ["3"]),
        (["let x = 'a'", "x", "x = 5", "x", "let x = 6", "x"], ['"a"', "5", "6"]),
        (["func f(a) { return a * 2 }", "f(4)", "func f(a) { return 'new' }", "f(4)"], ["8", '"new"']),
        (["let n = 1", "func up() { n += 1 }", "up()", "n"], ["2"]),
        (["import python math", "math.floor(2.5)"], ["2"]),
        (["import naga files as f", "f.exists('nothing')", "let y = f.exists('no')", "y"], ["false", "false"]),
        (["for i in range(2) { print(i) }"], ["0", "1"]),
        (["1 / 0", "2"], ["error: division by zero", "2"]),
        (["let a = b", "a"], ["'b' doesn't exist here. Check the spelling, or create it with let."] + ["'a' doesn't exist here. Check the spelling, or create it with let."]),
        (["func f(n) { return f(n) }", "f(1)"], ["error: a function keeps calling itself"]),
        (["let a = 1 let b = 2 a + b"], ["3"]),
        (["try { fail('x') } catch e { print(e) }"], ["x"]),
        (["return 1"], ["return only works inside a function."]),
        (["client func f() { }"], ["the shell has no page, so client code needs a .naga file."]),
    ],
)  # fmt: skip
def test_shell(capsys, lines, shown):
    assert typed(capsys, *lines) == shown


@pytest.mark.parametrize("text", ["func f() {", "f(1,", "let a =", "if true {\n", "[1,\n2"])
def test_unfinished_lines_continue(text):
    with pytest.raises(Unfinished):
        Shell().run(text)
    assert not attempt(Shell(), text)


def test_piping_a_program_in(tmp_path):
    lines = "func double(x) {\n    return x * 2\n\n}\ndouble(21)\nexit\n1"
    done = subprocess.run([sys.executable, "-m", "naga"], input=lines, capture_output=True, text=True, timeout=20)
    assert (done.stdout, done.stderr) == ("42\n", "")
