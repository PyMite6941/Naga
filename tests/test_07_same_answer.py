# Every expression here runs as a server fn and as a client fn. Both have to give the expected answer
import json

from naga.compile import compile_source
from tests.tools import call_client, call_server, needs_node, shown

ERROR = object()
CASES = [
    ("2 + 3 * 4", 14), ("(2 + 3) * 4", 20), ("10 - 3 - 2", 5), ("-2 * 3", -6),
    ("4 / 2", 2), ("str(4 / 2)", "2"), ("7 // 2", 3), ("-7 // 2", -4), ("1 // 0.1", 9), ("7.5 // -2", -4),
    ("-1 % 5", 4), ("5 % -3", -1), ("7 % 3", 1), ("-7.5 % 2", 0.5), ("6 % -3", 0), ("str(-6 % 3)", "0"),
    ("1 / 0", ERROR), ("1 % 0", ERROR), ("1 // 0", ERROR),
    # + and *
    ("'a' + 'b'", "ab"), ("'a' + 1", ERROR), ("1 + true", ERROR), ("[1] + [2]", [1, 2]), ("[1] + 'a'", ERROR),
    ("'ab' * 3", "ababab"), ("2 * [1, [2]]", [1, [2], 1, [2]]), ("'a' * -1", ""), ("'a' * 1.5", ERROR), ("null * 2", ERROR),
    ("-'a'", ERROR), ("-true", ERROR), ("[] - 1", ERROR),
    # What counts as true
    ("not []", True), ("not {}", True), ("not ''", True), ("not 0", True), ("not null", True),
    ("not [0]", False), ("not {'a': 0}", False), ("not '0'", False), ("not -0.0", True),
    ("[] or 'empty'", "empty"), ("0 and 1 / 0", 0), ("1 or 1 / 0", 1), ("1 and 2 and 3", 3), ("null or 0 or []", []),
    ("(1 or 2) and (0 or 5)", 5), ("not (1 and 0)", True),
    # Equal, order and in
    ("true == 1", False), ("1 == 1.0", True), ("'1' == 1", False), ("null == false", False), ("null == null", True),
    ("[1, {'a': [2]}] == [1, {'a': [2]}]", True), ("[1] == [true]", False), ("{'a': 1} != {'a': 2}", True),
    ("{'a': 1, 'b': 2} == {'b': 2, 'a': 1}", True), ("[] == {}", False),
    ("1 < 2", True), ("'a' < 'b'", True), ("'Z' < 'a'", True), ("'ab' < 'b'", True), ("'a' < 'ab'", True),
    ("'🎉' > '\uffee'", True), ("2 <= 2", True), ("'a' >= 'b'", False), ("1 < 'a'", ERROR), ("[1] < [2]", ERROR),
    ("2 in [1, 2]", True), ("[1] in [[1]]", True), ("true in [1]", False), ("'b' in 'abc'", True), ("'a' in {'a': 1}", True),
    ("1 in {'1': 1}", False), ("3 not in [1, 2]", True), ("1 in 'a1'", ERROR), ("1 in 5", ERROR),
    # Lists, text and dictionaries
    ("[1, 2, 3][0]", 1), ("[1, 2, 3][-1]", 3), ("[1, 2, 3][3]", ERROR), ("[1, 2, 3][-4]", ERROR), ("[1][0.5]", ERROR),
    ("[1, 2][4 / 4]", 2), ("'abc'[1]", "b"), ("'🎉x'[1]", "x"), ("'🎉'[-1]", "🎉"), ("[1]['0']", ERROR), ("5[0]", ERROR),
    ("{'a': 1}['a']", 1), ("{'a': 1}['b']", ERROR), ("{'1': 1}[1]", ERROR), ("{}['toString']", ERROR),
    ("{'__proto__': 1}['__proto__']", 1), ("null[0]", ERROR),
    ("[1, 2, 3][1:]", [2, 3]), ("[1, 2, 3][:-1]", [1, 2]), ("'🎉abc'[1:3]", "ab"), ("[1, 2][5:]", []), ("[1, 2][:]", [1, 2]),
    ("{}[1:]", ERROR), ("[1]['a':]", ERROR),
    ("len('🎉')", 1), ("len([1, 2])", 2), ("len({'a': 1})", 1), ("len(5)", ERROR), ("len(null)", ERROR),
    ("range(3)", [0, 1, 2]), ("range(1, 4)", [1, 2, 3]), ("range(5, 0, -2)", [5, 3, 1]), ("range(1, 2, 0)", ERROR), ("range(1.5)", ERROR),
    # Text
    ("str(true)", "true"), ("str(null)", "null"), ("str(1.5)", "1.5"), ("str(0.1 + 0.2)", "0.30000000000000004"),
    ("str(100000000000000000000.0 * 1)", ERROR), ("str(1000000 * 1000000 * 1000000.0 * 1000000)", "1e+24"),
    ("str(1000000.0 * 1000000 * 1000000)", "1000000000000000000"), ("str(1 / 1000000)", "0.000001"), ("str(1 / 10000000)", "1e-7"),
    ("str(-1.5 / 10000000000)", "-1.5e-10"), ("str(-0.0)", "0"), ("str(123.456)", "123.456"),
    ("str([1, 'a', null, {'k': [true]}])", '[1, "a", null, {"k": [true]}]'), ("str('a')", "a"), ("str(['é\"'])", '["é\\""]'),
]  # fmt: skip

PROGRAMS = {
    "loops": (
        "let t = 0\nfor i in range(10) { if i == 2 { continue } if i > 5 { break } t += i }\nwhile t < 20 { t = t * 2 }\nreturn t",
        26,
    ),
    "dictionary": ("let d = {}\nd['b'] = 1\nd['a'] = 2\nd['b'] += 5\nlet keys = []\nfor k in d { push(keys, k) }\nreturn [d, keys]",
                   [{"b": 6, "a": 2}, ["b", "a"]]),
    "text loop": ("let out = []\nfor c in '🎉a' { push(out, c) }\nreturn out", ["🎉", "a"]),
    "set last": ("let a = [1, 2]\na[-1] = 9\nreturn a", [1, 9]),
    "set too far": ("let a = [1]\na[1] = 9", ERROR),
    "+= shares the list": ("let a = [1]\nlet b = a\nb += [2]\nreturn a", [1, 2]),
    "+ makes a new list": ("let a = [1]\nlet b = a\nb = b + [2]\nreturn a", [1]),
    "no return": ("let a = 1", None),
    "elif": ("let a = 2\nif a == 1 { return 'one' } elif a == 2 { return 'two' } else { return 'many' }", "two"),
    "loop over a number": ("for i in 5 { }", ERROR),
    "proto key": ("let d = {}\nd['__proto__'] = 1\nreturn len(d)", 1),
    "class_ and await": ("let class = 1\nlet await = 2\nlet None_ = 3\nreturn class + await + None_", 6),
}  # fmt: skip


@needs_node
def test_same_answer_on_both_sides():
    bodies = [(source, f"return {source}", answer) for source, answer in CASES]
    bodies += [(name, body, answer) for name, (body, answer) in PROGRAMS.items()]
    # One case can't compile at all, because its number is too big to be safe
    bodies = [case for case in bodies if not case[0].startswith("str(1" + "0" * 20)]
    lines = ["client fn main() { }"]
    for i, (_, body, _) in enumerate(bodies):
        lines += [f"server fn s{i}() {{\n{body}\n}}", f"client fn c{i}() {{\n{body}\n}}"]
    server, client = compile_source("\n".join(lines))
    left = call_server(server, [(f"s{i}", []) for i in range(len(bodies))])
    right = call_client(client, [(f"c{i}", []) for i in range(len(bodies))])
    wrong = []
    for (name, _, answer), a, b in zip(bodies, left, right):
        # The messages have to match too, because users see them
        good = a[0] == b[0] == "error" and a[1] == b[1] if answer is ERROR else a == b == ["ok", answer]
        good = good and (answer is ERROR or json.dumps(a[1]) == json.dumps(b[1]) or a[1] == b[1])
        if not good:
            wrong.append((name, a, b))
    assert not wrong, "\n".join(map(str, wrong))


@needs_node
def test_changing_the_page():
    source = """import js "js:globals" as web
client fn main() { web.document.body.title = "hi" web.document.body.title += "!" show(web.document.body.title) let d = {} d.a = 1 }"""
    assert shown(source) == ["hi!", 'Error: use ["a"] to change a dictionary']


@needs_node
def test_show():
    source = "client fn main() { show(2 + 3 * 4) show('<b>hi</b>') show([1.0, null]) 1 / 0 show('never') }"
    assert shown(source) == ["14", "<b>hi</b>", "[1, null]", "Error: division by zero"]
