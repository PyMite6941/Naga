import pytest

from naga.errors import NagaError
from naga.format import write_naga
from naga.lexer import lex
from naga.parser import parse


def body(source):
    return parse(lex("func frontend() {\n" + source + "\n}"))[3][0][5]


def plain(item):
    # The tree without line numbers
    if isinstance(item, tuple) and len(item) > 1 and type(item[1]) is int:
        return (item[0], *map(plain, item[2:]))
    if isinstance(item, (tuple, list)):
        return type(item)(map(plain, item)) if type(item) in (tuple, list) else tuple(map(plain, item))
    return item


def value(source):
    return plain(body(source)[0])[1]


def error(source):
    with pytest.raises(NagaError) as caught:
        parse(lex(source))
    return caught.value


@pytest.mark.parametrize(
    "short, brackets",
    [
        ("2 + 3 * 4", "2 + (3 * 4)"),
        ("10 - 3 - 2", "(10 - 3) - 2"),
        ("not a == b", "not (a == b)"),
        ("a or b and c", "a or (b and c)"),
        ("-a.b[0](1)", "-(((a.b)[0])(1))"),
        ("not a in b", "not (a in b)"),
        ("a not in b", "not (a in b)"),
        ("a + 1 in b", "(a + 1) in b"),
        ("7 // 2 % 3", "(7 // 2) % 3"),
    ],
)
def test_grouping(short, brackets):
    assert value(short) == value(brackets)


def test_new_line_rule():
    assert [item[0] for item in body("let a = b\n(c)")] == ["let", "expr"]
    assert len(body("let a = b\n-c")) == 2
    assert len(body("let a = (b\n+ c)")) == 1
    assert len(body("return\n5")) == 2


def test_missing_bracket_points_at_the_opening():
    assert error("func frontend() {\n  if a {\n  let b = 1\n}").line == 1
    assert "never closed" in error("func frontend() {").message


def test_elif_and_else_if_are_the_same():
    assert plain(body("if a { } elif b { } else { }")) == plain(body("if a { } else if b { } else { }"))


def test_trailing_commas():
    assert value("[1, 2,]") == value("[1, 2]")
    assert value('{"a": 1,}') == value('{"a": 1}')


@pytest.mark.parametrize(
    "source, hint",
    [
        ("def add(a) { }", "'func' instead of 'def'"),
        ("function add(a) { }", "'func' instead of 'function'"),
        ("func frontend() { const x = 1 }", "let"),
        ("func frontend() { if a: }", "{ }"),
        ("func frontend() { // hello\n}", "comments start with #"),
        ("func frontend() { a < b < c }", "and"),
        ("func frontend() { f() += 1 }", "variable"),
        ("func frontend() { a[f()] += 1 }", "variable first"),
        ("import python a.b", "as b"),
    ],
)
def test_helpful_errors(source, hint):
    assert hint in error(source).message


@pytest.mark.parametrize("source", ["(" * 5000, "[" * 5000, "- " * 5000 + "1", "1" + " + 1" * 5000, "if a { " * 5000], ids="([-+{")
def test_deep_nesting_is_an_error_not_a_crash(source):
    assert error("func frontend() { " + source).line == 1


def test_formatting_keeps_the_meaning():
    source = """import python a.b as c
import js "x" as y
func backend() {
let z = 1
func f(a, b) {
    let x = (1 + 2) * -3 - (4 - 5) / 6 // 7
    x += 1
    a[0] = {"k": [1, "q\\"\\\\\\n"], "z": null}
    if not (a and b) or a not in b { return } elif (a == b) == true { break } else { continue }
    while not (not a) { a.b(1)[2:] [:3] [:] }
    for i in range(3) { (a or b).c }
    return -(-x)
}
print(z)
}"""
    tree = parse(lex(source))
    text = write_naga(tree)
    assert plain(parse(lex(text))) == plain(tree)
    assert write_naga(parse(lex(text))) == text
