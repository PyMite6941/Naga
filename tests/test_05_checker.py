import pytest

from naga.checker import check
from naga.errors import NagaError
from naga.lexer import lex
from naga.parser import parse

START = """import python math
import js "canvas-confetti" as confetti
server fn double(x) { return x * 2 }
client fn helper(x) { return x }
"""


@pytest.mark.parametrize(
    "code, line, hint",
    [
        ("client fn main() {\n show(nothing)\n}", 6, "doesn't exist"),
        ("client fn main() {\n if true { let a = 1 }\n show(a)\n}", 7, "doesn't exist"),
        ("client fn main() {\n let a = 1\n let a = 2\n}", 7, "line 6"),
        ("client fn main() {\n let a = 1\n if true { let a = 2 }\n}", 7, "already created"),
        ("client fn main() {\n let math = 1\n}", 6, "already created"),
        ("client fn main() {\n let len = 1\n}", 6, "built-in"),
        ("client fn main() {\n show(math.pi)\n}", 6, "python import"),
        ("server fn f() {\n confetti()\n}\nclient fn main() { }", 6, "js import"),
        ("server fn f() {\n helper(1)\n}\nclient fn main() { }", 6, "client fn"),
        ("server fn f() {\n show(1)\n}\nclient fn main() { }", 6, "print"),
        ("client fn main() {\n print(1)\n}", 6, "show"),
        ("client fn main() {\n double()\n}", 6, "1 argument"),
        ("client fn main() {\n len(1, 2)\n}", 6, "1 argument"),
        ("client fn main() {\n button('x', double)\n}", 6, "Wrap it"),
        ("client fn main() {\n button('x', helper)\n}", 6, 'button("Go", helper, x)'),
        ("client fn main() {\n x = 1\n}", 6, "let x"),
        ("client fn main() {\n helper = 1\n}", 6, "can't be changed"),
        ("client fn main() {\n break\n}", 6, "loop"),
        ("client fn main() {\n show(None)\n}", 6, "null"),
        ("client fn main() {\n show({'a': 1, 'a': 2})\n}", 6, "twice"),
        ("client fn main() {\n show(9007199254740993)\n}", 6, "accuracy"),
        ("client fn main(x) { }", 5, "parameters"),
        ("server fn other() { }", 1, "never starts anything"),
        ("client fn helper() { }", 5, "already created"),
    ],
)
def test_mistakes(code, line, hint):
    with pytest.raises(NagaError) as caught:
        check(parse(lex(START + code)))
    assert (caught.value.line, hint in caught.value.message) == (line, True), str(caught.value)


@pytest.mark.parametrize("package", ["../x", "a b", 'x";alert(1)//', "", "https://evil"])
def test_strange_packages(package):
    text = package.replace('"', '\\"')
    with pytest.raises(NagaError):
        check(parse(lex(f'import js "{text}" as x\nclient fn main() {{ }}')))


def test_names_can_be_used_again_in_another_block():
    check(parse(lex("client fn main() { for i in range(2) { let a = i } for i in range(2) { let a = i } }")))
