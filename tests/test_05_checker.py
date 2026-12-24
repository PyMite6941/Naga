import pytest

from naga.checker import check
from naga.errors import NagaError
from naga.lexer import lex
from naga.parser import parse

START = """import python math
import js "canvas-confetti" as confetti
server func double(x) { return x * 2 }
client func helper(x) { return x }
"""


@pytest.mark.parametrize(
    "code, line, hint",
    [
        ("func frontend() {\n show(nothing)\n}", 6, "doesn't exist"),
        ("func frontend() {\n if true { let a = 1 }\n show(a)\n}", 7, "doesn't exist"),
        ("func frontend() {\n let a = 1\n let a = 2\n}", 7, "line 6"),
        ("func frontend() {\n let a = 1\n if true { let a = 2 }\n}", 7, "already created"),
        ("func frontend() {\n let math = 1\n}", 6, "already created"),
        ("func frontend() {\n let len = 1\n}", 6, "built-in"),
        ("func frontend() {\n show(math.pi)\n}", 6, "python import"),
        ("server func f() {\n confetti()\n}\nfunc frontend() { }", 6, "js import"),
        ("server func f() {\n helper(1)\n}\nfunc frontend() { }", 6, "in the frontend"),
        ("server func f() {\n show(1)\n}\nfunc frontend() { }", 6, "print"),
        ("func frontend() {\n print(1)\n}", 6, "show"),
        ("func frontend() {\n double()\n}", 6, "1 argument"),
        ("func frontend() {\n len(1, 2)\n}", 6, "1 argument"),
        ("func frontend() {\n button('x', double)\n}", 6, "Wrap it"),
        ("func frontend() {\n button('x', helper)\n}", 6, 'button("Go", helper, x)'),
        ("func frontend() {\n x = 1\n}", 6, "let x"),
        ("func frontend() {\n helper = 1\n}", 6, "can't be changed"),
        ("func frontend() {\n break\n}", 6, "loop"),
        ("func frontend() {\n show(None)\n}", 6, "null"),
        ("func frontend() {\n show({'a': 1, 'a': 2})\n}", 6, "twice"),
        ("func frontend() {\n show(9007199254740993)\n}", 6, "accuracy"),
        ("func frontend(x) { }", 5, "parameters"),
                ("client func helper() { }\nfunc frontend() { }", 5, "already created"),
    ],
)
def test_mistakes(code, line, hint):
    with pytest.raises(NagaError) as caught:
        check(parse(lex(START + code.replace("func frontend", "func backend() { } func frontend"))))
    assert (caught.value.line, hint in caught.value.message) == (line, True), str(caught.value)


@pytest.mark.parametrize("package", ["../x", "a b", 'x";alert(1)//', "", "https://evil"])
def test_strange_packages(package):
    text = package.replace('"', '\\"')
    with pytest.raises(NagaError):
        check(parse(lex(f'import js "{text}" as x\nfunc frontend() {{ }}')))


def test_never_starts():
    with pytest.raises(NagaError, match="line 1: this program never starts anything"):
        check(parse(lex("server func other() { }")))


def test_names_can_be_used_again_in_another_block():
    check(parse(lex("func frontend() { for i in range(2) { let a = i } for i in range(2) { let a = i } }")))
