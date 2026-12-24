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
    # Text with values
    ("f'a{1 + 1}b'", "a2b"), ("f'{[1, null]}{true}'", "[1, null]true"), ("f''", ""), ("f'{{}}'", "{}"), ("f'{{{1}}}'", "{1}"),
    ("`a${1}$ {2} \\` \\n`", "a1$ {2} ` \n"), ("`two\nlines`", "two\nlines"), ("f'{f\"{1}\" + \"}\"}'", "1}"),
    ("f\"{ {'a': 5}['a'] }\"", "5"), ("F'{1 if 0 else 2}'", "2"), ("`${`${1}`}`", "1"),
    # Choosing, and lists made in one go
    ("1 if 2 > 1 else 1 / 0", 1), ("1 / 0 if [] else 'no'", "no"), ("1 if false else 2 if false else 3", 3), ("(1 if true else 2) + 1", 2),
    ("[x * 2 for x in range(4) if x % 2]", [2, 6]), ("[c for c in 'a🎉']", ["a", "🎉"]), ("[a + b for a, b in [[1, 2], [3, 4]]]", [3, 7]),
    ("[k + str(v) for k, v in {'a': 1}.items()]", ["a1"]), ("[[y for y in range(x)] for x in range(3)]", [[], [0], [0, 1]]),
    ("[a for a, b in [[1, 2], [3]]]", ERROR), ("[a for a, b in [1]]", ERROR), ("[x for x in 5]", ERROR), ("[1 / x for x in [1, 0]]", ERROR),
    ("[x if x > 1 else 'small' for x in [1, 2]]", ["small", 2]), ("[1 for x in {}]", []),
    # The other built-in functions
    ("max([3, 9, 2])", 9), ("max(3, 9)", 9), ("max('b', 'a')", "b"), ("min('hey')", "e"), ("min([])", ERROR), ("max(1, 'a')", ERROR), ("max(5)", ERROR), ("max([[1, 3], [2]])", [2]), ("min([2, 'a'], [2, 'A'])", [2, "A"]),
    ("sum([1, 2.5])", 3.5), ("sum([])", 0), ("sum(['a'])", ERROR), ("sum([true])", ERROR), ("sum(5)", ERROR), ("abs(-2)", 2), ("abs('a')", ERROR), ("abs(null)", ERROR),
    ("round(2.5)", 2), ("round(3.5)", 4), ("round(-2.5)", -2), ("round(2.675, 2)", 2.67), ("round(0.125, 2)", 0.12), ("round(0.375, 2)", 0.38),
    ("round(1234.5678, 1)", 1234.6), ("round(5, 2)", 5), ("str(round(-0.2))", "0"), ("round(1.5, 0.5)", ERROR), ("round(1250, -2)", 1200), ("round(1350, -2)", 1400), ("round(-1250.5, -2)", -1300), ("str(round(-4, -1))", "0"), ("round(49.99, -2)", 0), ("round(9007199254740991, -3)", 9007199254741000), ("round(1, -16)", ERROR), ("round(1, 16)", ERROR), ("round('a')", ERROR),
    ("str(round(1000000.0 * 1000000 * 1000000 * 1000000))", "1e+24"), ("round(0.1 + 0.2, 15)", 0.3), ("round(1.005, 2)", 1), ("round(4503599627370495.5)", 4503599627370496),
    ("sorted([10, 9, 1])", [1, 9, 10]), ("sorted('bca')", ["a", "b", "c"]), ("sorted([[2, 'b'], [1, 'z'], [2, 'a']])", [[1, "z"], [2, "a"], [2, "b"]]),
    ("sorted([1, 'a'])", ERROR), ("sorted({'b': 1, 'a': 2})", ["a", "b"]), ("sorted([[1], [1, 0], []])", [[], [1], [1, 0]]), ("sorted(null)", ERROR),
    ("reversed([1, 2])", [2, 1]), ("reversed('ab')", ["b", "a"]), ("enumerate(['a', 'b'])", [[0, "a"], [1, "b"]]), ("enumerate('a', 1)", [[1, "a"]]),
    ("enumerate([1], 0.5)", ERROR), ("zip([1, 2, 3], 'ab')", [[1, "a"], [2, "b"]]), ("zip([1], [2], [3])", [[1, 2, 3]]), ("list('ab')", ["a", "b"]),
    ("list({'a': 1})", ["a"]), ("list(5)", ERROR), ("any([0, ''])", False), ("any([0, 1])", True), ("any([[]])", False), ("all([])", True), ("all([1, {}])", False),
    ("int('42')", 42), ("int(' -7\\n')", -7), ("int(-2.9)", -2), ("str(int(-0.5))", "0"), ("int('4.5')", ERROR), ("int('')", ERROR), ("int(null)", ERROR), ("int(true)", ERROR),
    ("int('1' * 400)", ERROR), ("int('9007199254740993')", 9007199254740992), ("float('1.50')", 1.5), ("float('.5')", 0.5), ("float('1e3')", 1000), ("float('abc')", ERROR), ("float('1_0')", ERROR),
    ("float(3)", 3), ("float([])", ERROR), ("int('٣')", ERROR),
    # JavaScript's names
    ("'🎉ab'.find('b')", 2), ("[10, 9].pop()", 9),
]  # fmt: skip

PROGRAMS = {
    "swap": ("let a, b = 1, 2\na, b = b, a\nreturn a, b", [2, 1]),
    "swap in a list": ("let xs = [1, 2, 3]\nxs[0], xs[2] = xs[2], xs[0]\nreturn xs", [3, 2, 1]),
    "take apart": ("let first, second = 'hi'\nreturn second + first", "ih"),
    "too few": ("let a, b = [1]", ERROR), "too many": ("let a, b = [1, 2, 3]", ERROR), "not a list": ("let a, b = 5", ERROR),
    "pairs": ("let out = []\nfor i, pair in enumerate({'a': 1}.items()) { let k, v = pair push(out, [i, k, v]) }\nreturn out", [[0, "a", 1]]),
    "if after a value": ("let n = 0 while true { n += 1 if n > 5 { break } } let m = n if m == 6 { m = 1 if n else 0 } return [n, m]", [6, 1]),
    "own max": ("let max = 5\nlet sum = [max]\nreturn sum", [5]),
    "names again": ("let a = [x for x in [1]] let b = [x for x in [2]] for x in [3] { push(a, x) } return a + b", [1, 3, 2]),
    "list in a loop": ("let out = [] for n in range(3) { push(out, [n * x for x in range(3)]) } return out", [[0, 0, 0], [0, 1, 2], [0, 2, 4]]),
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
    lines = ["func backend() { } func frontend() { }"]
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
func frontend() { web.document.body.title = "hi" web.document.body.title += "!" show(web.document.body.title) let d = {} d.a = 1 }"""
    assert shown(source) == ["hi!", 'Error: use ["a"] to change a dictionary']


@needs_node
def test_show():
    source = "func frontend() { show(2 + 3 * 4) show('<b>hi</b>') show([1.0, null]) 1 / 0 show('never') }"
    assert shown(source) == ["14", "<b>hi</b>", "[1, null]", "Error: division by zero"]
