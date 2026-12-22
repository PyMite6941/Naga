# Stage 1. Run with: python -m pytest tests/test_01_lexer.py -x
from pathlib import Path

import pytest

from naga.errors import NagaError
from naga.lexer import KEYWORDS, lex


def pairs(source):
    # (kind, text) for every token except the end token
    tokens = lex(source)
    assert tokens[-1].kind == "end"
    return [(t.kind, t.text) for t in tokens[:-1]]


def error_line(source):
    with pytest.raises(NagaError) as caught:
        lex(source)
    return caught.value.line


# The three "Done when" checks from COMPILER.md

def test_let_with_comment():
    assert pairs("let x = 5 # hi") == [("keyword", "let"), ("name", "x"), ("symbol", "="), ("num", "5")]


def test_two_character_symbol_is_one_token():
    assert pairs("a>=b") == [("name", "a"), ("symbol", ">="), ("name", "b")]


def test_bad_character_reports_its_line():
    assert error_line("let a = 1\nlet b = 2\nlet x = $") == 3


# The rest of the token table

def test_empty_file():
    assert pairs("") == []


@pytest.mark.parametrize("word", sorted(KEYWORDS))
def test_keywords(word):
    assert pairs(word) == [("keyword", word)]


def test_a_name_can_start_with_a_keyword():
    assert pairs("letter _x2 format") == [("name", "letter"), ("name", "_x2"), ("name", "format")]


@pytest.mark.parametrize("symbol", "== != <= >= += -= *= /= // + - * / % < > = ( ) { } [ ] , . :".split())
def test_symbols(symbol):
    assert pairs(symbol) == [("symbol", symbol)]


def test_numbers():
    assert pairs("12 3.5") == [("num", "12"), ("num", "3.5")]


def test_minus_is_a_separate_token():
    assert pairs("-5") == [("symbol", "-"), ("num", "5")]


def test_string_drops_the_quotes():
    assert pairs('"hello there"') == [("str", "hello there")]


def test_string_escapes():
    assert pairs(r'"a\"b\\c\nd\te"') == [("str", 'a"b\\c\nd\te')]


def test_escaped_backslash_before_n_is_not_a_new_line():
    assert pairs(r'"\\n"') == [("str", r"\n")]


def test_hash_inside_a_string_is_not_a_comment():
    assert pairs('"#1" # real comment') == [("str", "#1")]


def test_emoji_in_a_string():
    assert pairs('"🎉"') == [("str", "🎉")]


def test_unclosed_string_reports_its_line():
    assert error_line('let a = 1\nlet b = "oops\nlet c = 3') == 2


def test_line_numbers():
    tokens = lex("let a = 1\n\n# comment\nlet b = 2")
    assert [t.line for t in tokens if t.text == "let"] == [1, 4]


def test_demo_file():
    source = (Path(__file__).parent.parent / "examples" / "demo.naga").read_text(encoding="utf-8")
    assert ("str", "canvas-confetti") in pairs(source)


def test_single_quotes():
    assert pairs("""'say "hi"' 'it\\'s'""") == [("str", 'say "hi"'), ("str", "it's")]


@pytest.mark.parametrize(
    "source, fix",
    [("a === b", "=="), ("a && b", "and"), ("a || b", "or"), ("!a", "not"), ("a++", "+= 1"), ("let a = 1;", "semicolons")],
)
def test_javascript_habits_get_a_hint(source, fix):
    with pytest.raises(NagaError) as caught:
        lex(source)
    assert fix in caught.value.message
