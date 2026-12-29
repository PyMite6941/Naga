# Default values, values by name, small funcs, formats, match, finally, ** and sets.
# Every program runs three times: in Python, in JavaScript and in the native version
import os
import subprocess
import sys

import pytest

from naga.compile import compile_source
from naga.errors import NagaError
from tests.test_11_native import ROOT, naga, needs_go, run  # noqa: F401
from tests.tools import needs_node, shown

GREET = 'func greet(name, word="Hi", end="!") { return f"{word} {name}{end}" }\n'
DOG = """class Dog {
    let name
    let age = 1
    func say(word="Woof", times: num = 1) { return f"{self.name}: {word * times}" }
    func older(by=1) { self.age += by return self }
}
class Puppy extends Dog {
    func say(word="Yip", times=1, end=".") { return super.say(times=times, word=word) + end }
}
class Box {
    let items
    func init(first=null, more=[]) { self.items = [first] + more }
}
"""

# (program, what it says). say(x) is print(x) or show(x)
SAME = [
    # Default values
    (GREET + 'say(greet("Ana"), greet("Bo", "Hey"), greet("Cy", "Yo", "?"))', ["Hi Ana! Hey Bo! Yo Cy?"]),
    ("func add(x, to=[]) { to.append(x) return to }\nadd(1)\nsay(add(2), add(3, [0]))", ["[2] [0, 3]"]),
    ("func area(w, h=w * 2) { return w * h }\nsay(area(3), area(3, 1))", ["18 3"]),
    ('func f(a: num = 1, b: str = "x") { return f"{a}{b}" }\nsay(f(), f(2), f(b="y"))\ntry { f("no") } catch e { say(e) }', ["1x 2x 1y", "'a' has to be a num, but it got str"]),
    ("func f(a=null) { return a }\nsay(f(), f(null), f(3))", ["null null 3"]),
    # Values by name
    (GREET + 'say(greet(name="Ana"), greet("Bo", end="."), greet(end="", word="Yo", name="Cy"))', ["Hi Ana! Hi Bo. Yo Cy"]),
    (DOG + 'let d = Dog("Rex")\nsay(d.say(), d.say("Arf"), d.say(times=2), d.say(times=3, word="a"))\nsay(d.older().older(by=5).age)',
     ["Rex: Woof Rex: Arf Rex: WoofWoof Rex: aaa", "7"]),
    (DOG + 'let p = Puppy(age=4, name="Bit")\nsay(p.say(), p.say(end="?"), p.age)', ["Bit: Yip. Bit: Yip? 4"]),
    (DOG + "say(Box().items, Box(more=[1]).items, Box(5).items)", ["[null] [null, 1] [5]"]),
    (DOG + 'let d = Dog("Rex")\ntry { d.say(loud=true) } catch e { say(e) }\ntry { d.say(1, word="x") } catch e { say(e) }',
     ["'say' doesn't have 'loud'. It has word, times.", "'word' already has a value, because the values without a name are used first."]),
    (DOG + 'let d = Dog("Rex")\ntry { d.say(1, 2, 3) } catch e { say(e) }\ntry { d.name.upper(x=1) } catch e { say(e) }',
     ["'say' needs 0 to 2 arguments", "values with a name only work for your own funcs, and functions from Python packages"]),
    # Small funcs
    ("let double = x => x * 2\nsay(double(4), (() => 5)(), ((a, b) => a - b)(9, 2))", ["8 5 7"]),
    ("let n = 1\nlet add = x => x + n\nn = 100\nsay(add(1))", ["2"]),
    ("let all = []\nfor i in range(3) { all.append(() => i) }\nsay([f() for f in all])", ["[0, 1, 2]"]),
    ("let all = [() => i for i in range(3)]\nsay([f() for f in all])", ["[0, 1, 2]"]),
    ("let make = a => b => a + b\nsay(make(1)(2))", ["3"]),
    ("let f = x => x or 5\nsay(f(0), f(3))\nsay((x => ({\"a\": x}))(1))", ["5 3", '{"a": 1}']),
    ("try { (x => x)() } catch e { say(e) }", ["this func needs 1 argument"]),
    ("class A { let n = 1 func f() { return [1, 2].copy() } func g() { return (x => x + self.n)(1) } }\nsay(A().g())", ["2"]),
    # Sorting with a key
    ('let people = [["Bo", 30], ["Ana", 25], ["Cy", 30]]\nsay(sorted(people, key=p => p[1]))\nsay(sorted(people, key=p => p[1], reverse=true))\n'
     "say(max(people, key=p => p[1]), min(people, key=p => p[1]))\npeople.sort(key=p => p[0], reverse=true)\nsay(people)",
     ['[["Ana", 25], ["Bo", 30], ["Cy", 30]]', '[["Bo", 30], ["Cy", 30], ["Ana", 25]]', '["Bo", 30] ["Ana", 25]', '[["Cy", 30], ["Bo", 30], ["Ana", 25]]']),
    ('func size(x) { return len(x) }\nsay(sorted(["ccc", "a", "bb"], key=size), sorted([1, 3, 2], reverse=true))', ['["a", "bb", "ccc"] [3, 2, 1]']),
    ("try { sorted([1], key=5) } catch e { say(e) }\ntry { max([], key=x => x) } catch e { say(e) }", ["key needs a func", "max needs at least one value"]),
    ('try { [1].sort(by=1) } catch e { say(e) }\ntry { sorted([1, "a"], key=x => x) } catch e { say(e) }',
     ["'sort' doesn't have 'by'. It has key and reverse.", "< and > need two numbers or two strings"]),
    # Formats
    ('let p = 1234.5\nsay(f"{p:.2f}|{p:,}|{p:,.2f}|{p:>10}|{p:<8}|{p:^9.1f}|{p:+}")', ["1234.50|1,234.5|1,234.50|    1234.5|1234.5  | 1234.5  |+1234.5"]),
    ('say(f"{0.125:.2f} {0.375:.2f} {2.5:.0f} {3.5:.0f} {1.005:.2f} {-0.001:.2f} {-1.5:.0f} {0.5:.0f}")', ["0.12 0.38 2 4 1.00 0.00 -2 0"]),
    ('say(f"{0.256:.1%} {1:%} {7:03} {-7:05d} {10 ** 22:d}")', ["25.6% 100.000000% 007 -0007 10000000000000000000000"]),
    ('say(f"{\'ab\':>5}|{\'ab\':*^6}|{\'🎉\':-<3}|{true:>5}|{[1]:>5}|{\'long\':2}")', ["   ab|**ab**|🎉--| true|  [1]|long"]),
    ('let w = {"a": 5}\nsay(f"{w["a"]:>3}|{[1, 2, 3][0:2]}|{{x}}", `${1 / 3:.3f}`)', ["  5|[1, 2]|{x} 0.333"]),
    ('try { f"{\'a\':.2f}" } catch e { say(e) }\ntry { f"{1.5:d}" } catch e { say(e) }',
     ["the format ':.2f' needs a number, but it got str", "the format ':d' needs a whole number, but it got 1.5"]),
    ('say(f"{1234567:,} {999:,} {-1234:,} {10 ** 21:,} {0.1 + 0.2:,}")', ["1,234,567 999 -1,234 1e+21 0.30000000000000004"]),
    # Keys that are worked out
    ('let name = "age"\nlet d = {name: 5, "b": 1, name + "2": 6, f"{name}!": 7}\nsay(d)', ['{"age": 5, "b": 1, "age2": 6, "age!": 7}']),
    ('say({w: len(w) for w in ["a", "bb"] if w != "x"}, {b: a for a, b in [[1, "x"], [2, "y"]]})', ['{"a": 1, "bb": 2} {"x": 1, "y": 2}']),
    ("let n = 5\ntry { say({n: 1}) } catch e { say(e) }\ntry { say({x: 1 for x in [1]}) } catch e { say(e) }", ["dictionary keys must be strings"] * 2),
    # match
    ('func f(x) {\n    match x {\n        case 1 { return "one" }\n        case 2, 3 { return "few" }\n        case "a" { return "text" }\n        else { return "other" }\n    }\n}\n'
     'say(f(1), f(3), f("a"), f(true), f([]))', ["one few text other other"]),
    ('let match = 3\nmatch match { case 3 { say("yes") } }\nmatch (match + 1) { case 4 { say("four") } }\nmatch = 5\nsay(match)', ["yes", "four", "5"]),
    ('for x in range(4) { match x { case 1 { continue } case 3 { break } } say(x) }', ["0", "2"]),
    ('match [1, 2] { case [1] { say("no") } case [1, 2] { say("list") } }\nmatch 5 { case 1 { say("no") } }', ["list"]),
    # finally
    ('try { say("a") } catch { say("b") } finally { say("c") }', ["a", "c"]),
    ('try { fail("x") } catch e { say(e) } finally { say("c") }', ["x", "c"]),
    ('func f() { try { return "r" } finally { say("last") } }\nsay(f())', ["last", "r"]),
    ('func f() { try { fail("x") } finally { say("last") } }\ntry { f() } catch e { say("got", e) }', ["last", "got x"]),
    ('func f() { try { fail("x") } catch { fail("y") } finally { say("last") } }\ntry { f() } catch e { say("got", e) }', ["last", "got y"]),
    ('for i in range(3) { try { if i == 1 { continue } say(i) } finally { say("f", i) } }', ["0", "f 0", "f 1", "2", "f 2"]),
    ('while true { try { break } finally { for i in range(3) { if i == 1 { break } say(i) } } }\nsay("end")', ["0", "end"]),
    # **
    ("say(2 ** 10, -2 ** 2, 2 ** 3 ** 2, 2 ** -1, 9 ** 0.5, 1.5 ** 3, 0 ** 0, (-2) ** 3, 2 * 3 ** 2)", ["1024 -4 512 0.5 3 3.375 1 -8 18"]),
    ("say(2 ** 100, 10 ** 21, 1.1 ** 77, 3 ** 50, 2 ** 53)", ["1.2676506002282294e+30 1e+21 1540.1", "717897987691852600000000 9007199254740992"]),
    ("for f in [() => 0 ** -1, () => (-8) ** 0.5, () => 10 ** 400, () => 'a' ** 2, () => 10.5 ** 999.5] { try { f() } catch e { say(e) } }",
     ["division by zero", "a number below 0 can only have a whole number after **", "this number is too big", "** needs two numbers", "this number is too big"]),
    # Sets
    ("let s = {3, 1, 3, 1.0, true}\nsay(s, len(s), 1 in s, 2 in s, [1] in s, set(), set([]) == set(), {1, 2} == {2, 1}, {1} == [1])",
     ["{3, 1, true} 3 true false false set() true true false"]),
    ('let s = set("hello")\ns.add("x")\ns.add("h")\ns.discard("zz")\ns.remove("l")\nsay(s, sorted(s), list(s)[0])\ntry { s.remove("q") } catch e { say(e) }',
     ['{"h", "e", "o", "x"} ["e", "h", "o", "x"] h', "set.remove(x): x not in set"]),
    ("let a, b = {1, 2, 3}, {3, 4}\nsay(a.union(b), a.intersection(b), a.difference([1]), {1}.issubset(a), a.issuperset({9}))\na.update([7])\nlet c = a.copy()\na.clear()\nsay(a, c)",
     ["{1, 2, 3, 4} {3} {2, 3} true false", "set() {1, 2, 3, 7}"]),
    ("let s = {1, 2}\nfor x in s { s.add(x + 10) }\nsay(s, [x * 2 for x in s])\nif set() { say('no') } else { say('empty') }", ["{1, 2, 11, 12} [2, 4, 22, 24]", "empty"]),
    ("func f(s: set) { return len(s) }\nsay(f({1}))\ntry { f([1]) } catch e { say(e) }\ntry { set([[1]]) } catch e { say(e) }\ntry { {1}[0] } catch e { say(e) }",
     ["1", "'s' has to be a set, but it got list", "a set can only have numbers, text, true, false and null in it", "[ ] needs a list, a string or a dictionary"]),
    # assert
    ("""func f(x) { assert x > 1 assert x in [2, "3"], "not " + str(x) return "good" }
for x in [2, 1, 5] { try { say(f(x)) } catch e { say(e) } }
for go in [() => check([1], "a"), () => check("5", 5)] { try { go() } catch e { say(e) } }
let count = [0]
func next() { count[0] += 1 return count[0] }
try { assert next() == 5 } catch e { say(e, count) }
try { assert [] or null } catch e { say(e) }
func check(a, b) { assert a == b }""",
     ["good", "this should be true, but the left side is 1 and the right side is 1", "not 5", 'this should be true, but the left side is [1] and the right side is "a"',
      'this should be true, but the left side is "5" and the right side is 5', "this should be true, but the left side is 1 and the right side is 5 [1]", "this should be true, but it isn't"]),
    ("func set(x) { return 'mine' }\nsay(set(1), {1, 2})", ["mine {1, 2}"]),
]
SAME[[w for _, w in SAME].index(["1.2676506002282294e+30 1e+21 1540.1", "717897987691852600000000 9007199254740992"])] = (
    "say(2 ** 100, 10 ** 21, 3 ** 50, 2 ** 53)", ["1.2676506002282294e+30 1e+21 7.178979876918526e+23 9007199254740992"])  # fmt: skip


def program(code, side):
    word = {"backend": "print(", "frontend": "show("}[side]
    return f"func {side}() {{\n{code.replace('say(', word).replace(f'.{word}', '.say(').replace(f'func {word}', 'func say(')}\n}}"


@pytest.mark.parametrize("code, wanted", SAME)
def test_in_python(code, wanted, tmp_path):
    (tmp_path / "p.naga").write_text(program(code, "backend"), encoding="utf-8", newline="\n")
    environment = {**os.environ, "PYTHONIOENCODING": "utf-8"}  # Windows has another one for output that isn't in a terminal
    done = subprocess.run([sys.executable, "-m", "naga", str(tmp_path / "p.naga")], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", env=environment)
    assert (done.stdout.splitlines(), done.stderr) == (wanted, "")


@needs_node
@pytest.mark.parametrize("code, wanted", SAME)
def test_on_the_page(code, wanted):
    assert shown(program(code, "frontend")) == wanted


@needs_go
def test_in_the_native_version(naga, tmp_path):  # noqa: F811
    for code, wanted in SAME:
        (tmp_path / "a.naga").write_text(program(code, "backend"), encoding="utf-8")
        out, err = run(naga, "a.naga", folder=tmp_path)
        assert (out.splitlines(), err) == (wanted, ""), code


# (code, line, part of the message)
MISTAKES = [
    ("func f(a=1, b) { }", 1, "'b' needs a value after = too"),
    ("func f(a=b, b=1) { }", 1, "'b' doesn't exist here"),
    ("func f(a, b=1) { }\nf()", 2, "'f' needs 1 to 2 arguments, but got 0"),
    ("func f(a, b=1) { }\nf(1, 2, 3)", 2, "'f' needs 1 to 2 arguments, but got 3"),
    ("func f(a, b=1) { }\nf(b=1)", 2, "'f' needs a value for 'a' too"),
    ("func f(a, b=1) { }\nf(1, c=2)", 2, "'f' doesn't have 'c'. It has a, b."),
    ("func f(a, b=1) { }\nf(1, a=2)", 2, "'a' already has a value"),
    ("func f(a) { }\nf(a=1, a=2)", 2, "there twice"),
    ("let f = x => x\nf(x=1)", 2, "only a func's own name knows"),
    ("len(x=1)", 1, "'len' doesn't have names for its values"),
    ("sorted([1], by=1)", 1, "'sorted' doesn't have 'by'. It has key and reverse."),
    ("max(1, 2, key=1)", 1, "'max' with key= needs one list"),
    ("let f = x => { x }", 1, "only one value fits after =>"),
    ("let f = x => y", 1, "'y' doesn't exist here"),
    ("let f = x => x\nlet g = (a, a) => 1", 2, "'a' was already created"),
    ('let x = 1\nprint(f"{x:.2}")', 2, "put an f at the end"),
    ('let x = 1\nprint(f"{x:abc}")', 2, "':abc' isn't a format"),
    ('let x = 1\nprint(f"{x:}")', 2, "':' isn't a format"),
    ('let x = 1\nprint(f"{x:.99f}")', 2, "15 digits at most"),
    ('let x = 1\nprint(f"{x:0,}")', 2, "fills up a number to a width"),
    ("let a = {name: 1}", 1, "dictionary keys need quotes, like \"name\". Found 'name'."),
    ("let a = {in: 1}", 1, "dictionary keys need quotes"),
    ("let a = {max: 1}", 1, "dictionary keys need quotes"),
    ("let a = {1: 1}", 1, "dictionary keys are always text"),
    ("let name = 'a'\nlet a = {name: name}", 2, 'write "name": name'),
    ("let a = {1, 2: 3}", 1, "A dictionary has one for every key"),
    ("let a = {x for x in [1]}", 1, "make a list and turn it into one"),
    ("match 1 { }", 1, "a match needs at least one case"),
    ("match 1 { print(1) }", 1, "a match only has 'case' and 'else' in it"),
    ("match 1 { case _ { } }", 1, "write 'else' instead of 'case _'"),
    ("match 1 { else { } case 1 { } }", 1, "has to be the last one"),
    ("let x = 1\nswitch (x) { case 1: }", 2, "use 'match' instead of 'switch'"),
    ("enum Colour { red }", 1, "use a class or a dictionary instead of 'enum'"),
    ("try { } print(1)", 1, "expected 'catch' after the try block"),
    ("func f() { try { } finally { return 1 } }", 1, "'return' can't be used in finally"),
    ("while true { try { } finally { break } }", 1, "'break' can't leave a finally block"),
]


@pytest.mark.parametrize("code, line, message", MISTAKES)
def test_mistakes(code, line, message):
    with pytest.raises(NagaError) as found:
        compile_source(code)
    assert message in str(found.value), found.value
    assert found.value.line == line


@needs_go
def test_the_same_mistakes(naga, tmp_path):  # noqa: F811
    for code, line, _ in MISTAKES:
        with pytest.raises(NagaError) as found:
            compile_source(code)
        (tmp_path / "a.naga").write_text(code, encoding="utf-8")
        _, err = run(naga, "a.naga", folder=tmp_path, NAGA_ERRORS="short")
        assert "naga explain N" in run(naga, "a.naga", folder=tmp_path, NAGA_ERRORS="")[1], code
        assert err.strip() == f"error on line {line}: {found.value.message}", code
