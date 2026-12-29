# Runs each sample in its own language, converts it to Naga, runs that, and compares the answers
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from naga.compile import compile_source
from naga.convert import ConvertError, convert
from tests.tools import call_client, call_server, needs_node, node, shown

# (name, source, function, arguments)
PYTHON = [
    ("fizzbuzz", """
def f(n):
    out = []
    for i in range(1, n + 1):
        if i % 15 == 0: out.append("FizzBuzz")
        elif i % 3 == 0: out.append("Fizz")
        elif i % 5 == 0: out.append("Buzz")
        else: out.append(str(i))
    return out
""", [16]),
    ("branches make a variable", "def f(a):\n    if a > 1:\n        size = 'big'\n    else:\n        size = 'small'\n    return size", [2]),
    ("variable kept between rounds", """
def f(xs):
    for x in xs:
        if x == 1:
            seen = x
        if x == 2:
            return seen
""", [[1, 5, 2]]),
    ("loop variable after the loop", "def f():\n    for i in range(3):\n        pass\n    return i", []),
    ("same loop variable twice", "def f():\n    t = 0\n    for i in range(3):\n        t += i\n    for i in range(4):\n        t += i\n    return t", []),
    ("nested loops with one name", "def f():\n    out = []\n    for i in range(2):\n        for i in range(5, 7):\n            out.append(i)\n        out.append(i)\n    return out", []),
    ("swap", "def f(a, b):\n    a, b = b, a\n    return [a, b]", [1, 2]),
    ("fibonacci", "def f(n):\n    a, b = 0, 1\n    while b < n:\n        a, b = b, a + b\n    return a", [100]),
    ("comprehensions", "def f(xs):\n    return [[x * y for y in range(x) if y] for x in xs if x > 1]", [[1, 2, 3, 4]]),
    ("dict comprehension", "def f(xs):\n    return {k: len(k) for k in xs}", [["a", "bcd"]]),
    ("items", "def f(d):\n    out = []\n    for k, v in d.items():\n        out.append(k * v)\n    return out", [{"a": 2, "b": 3}]),
    ("enumerate and zip", "def f(xs):\n    return [i * x for i, x in enumerate(xs)] + [a - b for a, b in zip(xs, xs[1:])]", [[5, 3, 1]]),
    ("sum of a generator", "def f(xs):\n    return sum(x * x for x in xs) + max(xs)", [[1, 2, 3]]),
    ("finally", "def f(x):\n    out = []\n    for i in range(3):\n        try:\n            if i == x: continue\n            if i == 2: return out\n            out.append(1 // i)\n"
     "        except ZeroDivisionError:\n            out.append('zero')\n        finally:\n            made = i * 10\n            out.append(made)\n", [1]),
    ("only finally", "def f(x):\n    out = [x]\n    try:\n        out.append(2)\n    finally:\n        out.append(3)\n    return out", [1]),
    ("choose", "def f(x):\n    return 'yes' if x else 'no'", [[]]),
    ("only one side runs", "def f(xs):\n    return xs[0] if xs else None", [[]]),
    ("choose inside and", "def f(xs):\n    return len(xs) > 0 and (xs[0] if xs[0] > 1 else -1)", [[]]),
    ("choose inside while", "def f(n):\n    c = 0\n    while (n if c < 3 else 0):\n        c += 1\n    return c", [5]),
    ("continue in that while", "def f(n):\n    c = 0\n    while (n if c < 5 else 0):\n        c += 1\n        if c % 2: continue\n        n += 1\n    return n", [5]),
    ("or gives a value", "def f(a):\n    return a or 'default'", [""]),
    ("chained compare", "def f(a):\n    return 1 < a < 5, 1 < a <= 3", [4]),
    ("slices", "def f(s):\n    return [s[1:], s[:-1], s[::-1], s[-1], s[1:4:2]]", ["hello"]),
    ("slice assignment", "def f(a):\n    a[1:2] = [7, 8]\n    del a[0]\n    return a", [[1, 2, 3]]),
    ("other operators", "def f(a):\n    return [a ** 2, a & 3, a | 8, a ^ 1, a << 2, a >> 1, ~a, -a // 2, -a % 4]", [6]),
    ("precedence", "def f(a, b):\n    return [(a + b) * -(a - (b - 1)), not (a and b), (a or b) and 3, a - (b - a)]", [5, 3]),
    ("f-string", "def f(a, b):\n    return f'{a}: {b:.2f} {a!r} {{}}'", ["x", 1.5]),
    ("format width", "def f(a, w):\n    return f'[{a:>{w}}]'", ["x", 5]),
    ("defaults and named arguments", "def g(a, b=2, *, c='z'):\n    return [a, b, c]\ndef f():\n    return [g(1), g(1, c='y'), g(b=5, a=1)]", []),
    ("constants", "LIMIT = 3\nNAME = 'n'\ndef f(a):\n    return a > LIMIT, NAME", [4]),
    ("naga words as names", "def f(let, value):\n    fn = let + value\n    show = fn * 2\n    str_ = show\n    return str_", [1, 2]),
    ("imports", "import math\nfrom statistics import mean as average\nimport os.path as p\ndef f(xs):\n    return [average(xs), math.floor(2.5), p.basename('a/b')]", [[1, 3]]),
    ("local named like an import", "def f(operator, builtins):\n    return [operator ** 2, sum(builtins)]", [3, [1]]),
    ("list += shares", "def g(xs, ys):\n    xs += ys\ndef f():\n    a = [1]\n    g(a, [2])\n    return a", []),
    ("+= runs the key once", "def g(log):\n    log.append(1)\n    return 0\ndef f():\n    log = []\n    a = [5]\n    a[g(log)] += 2\n    return [a, log]", []),
    ("order is kept", "def g(log, x):\n    log.append(x)\n    return x\ndef f():\n    log = []\n    r = [g(log, 1), [g(log, y) for y in [2, 3]], g(log, 4)]\n    return [r, log]", []),
    ("in and is", "def f(a):\n    return ['a' in a, 'z' not in a, a is None, a is not None]", ["abc"]),
    ("attributes", "import types\ndef f():\n    a = types.SimpleNamespace()\n    a.b = 1\n    a.b += 2\n    return a.b", []),
    ("functions as values", "def g(x):\n    return -x\ndef f(xs):\n    return list(map(g, xs))", [[1, 2]]),
    ("sets", "def f(xs):\n    return sorted({x % 3 for x in xs} | {7})", [[1, 2, 3, 4]]),
    ("recursion", "def f(n):\n    return 1 if n < 2 else n * f(n - 1)", [10]),
    ("nested data", "def f():\n    d = {'a': [1, {'b': 2}]}\n    d['a'][1]['b'] += 5\n    d['c'] = d['a'][0]\n    return d", []),
    ("bubble sort", """
def f(xs):
    n = len(xs)
    for i in range(n):
        swapped = False
        for j in range(n - i - 1):
            if xs[j] > xs[j + 1]:
                xs[j], xs[j + 1] = xs[j + 1], xs[j]
                swapped = True
        if not swapped:
            break
    return xs
""", [[5, 2, 9, 1]]),
    ("text", 'def f():\n    """Notes"""\n    return "tab\\t\\"q\\" \\\\ \\n é 🎉"', []),
    ("shared variables", "total = 0\nlog = [1, {'a': 2}]\ndef add(n):\n    global total\n    total += n\n    log.append(n)\ndef f():\n    add(2)\n    add(3)\n    total = 'mine'\n    return [total, get(), log]\ndef get():\n    return total", []),
    ("try", "def g(x):\n    if x > 2:\n        raise ValueError('too big')\n    return x\ndef f():\n    out = []\n    for i in range(5):\n        try:\n            y = g(i)\n            if i == 1: continue\n        except ValueError as e:\n            out.append(f'{e}!')\n            continue\n        else:\n            out.append(y)\n        out.append('end')\n    return out", []),
    ("raise again", "def g():\n    try:\n        raise KeyError\n    except Exception:\n        raise\ndef f():\n    try:\n        g()\n    except Exception:\n        return 'caught'", []),
    ("assert", "def f():\n    assert 1 < 2, 'no'\n    try:\n        assert 1 > 2, 'yes' + '!'\n    except AssertionError as e:\n        return str(e)", []),
    ("return in try", "def f():\n    for i in [1, 2]:\n        try:\n            return i\n        except Exception:\n            pass", []),
    ("built-ins", "def f(xs):\n    return [max(xs), min(xs[0], [1]), sorted(xs)[0], round(2.5), abs(-1), any(x > 2 for x in xs[0]), all(xs), list('ab'), sum(x > 1 for x in xs[0])]", [[[1, 3], [0]]]),
    ("own max", "def max(a):\n    return 'mine'\ndef f(xs):\n    list = max(xs)\n    return [list, min(xs)]", [[2, 1]]),
    ("pairs in a list", "def f(d):\n    return [k * v for k, v in d.items() if v > 1] + [a for a, b in zip([1], [2])]", [{"a": 2, "b": 1}]),
    ("int of true", "def f(xs):\n    return int(xs[0] > 1) + int('3') + float('2.5')", [[5]]),
    ("numbers", "def f():\n    return [1e3, 1.5e-7, 0x10, 1_000, .5, 1e15]", []),
]  # fmt: skip

JAVASCRIPT = [
    ("fizzbuzz", """
function f(n) {
    const out = [];
    for (let i = 1; i <= n; i++) {
        if (i % 15 === 0) out.push("FizzBuzz");
        else if (i % 3 === 0) out.push("Fizz");
        else if (i % 5 === 0) out.push("Buzz")
        else out.push(String(i));
    }
    return out;
}""", [16]),
    ("shared variables", "let total = 0\nconst log = [1, {a: 2}]\nvar later\nfunction add(n) { total += n; log.push(n); later = n }\nfunction f() { add(2); add(3); const total = 'mine'; return [total, get(), log, later] }\nfunction get() { return total }", []),
    ("try", "function g(x) { if (x > 2) throw new Error('too big'); return x }\nfunction f() { const out = []; for (let i = 0; i * i < 20; i++) { try { const y = g(i); if (i === 1) continue; out.push(y) } catch (e) { out.push(e.message + '!'); continue } out.push('end') } return out }", []),
    ("throw again", "function g() { try { throw new Error('a') } catch (e) { throw e } }\nfunction f() { try { g() } catch (e) { return e.message } }", []),
    ("arrow functions", "const g = x => x * 2;\nconst f = async (a, b = 3) => { const c = await g(a); return c + b }", [4, 3]),
    ("missing arguments", "function g(a, b) { return b === undefined ? 'none' : b }\nfunction f() { return [g(1), g(1, 2)] }", []),
    ("map filter reduce", "function f(xs) { return xs.map((x, i) => x * i).filter(x => x % 2 === 0).reduce((a, b) => a + b, 10) }", [[1, 2, 3, 4]]),
    ("some every find", "function f(xs) { return [xs.some(x => x > 2), xs.every(x => x > 2), xs.find(x => x > 1)] }", [[1, 2, 3]]),
    ("map with a named function", "function g(x) { return -x }\nfunction f(xs) { return xs.map(g) }", [[1, 2]]),
    ("callback uses outside", "function f(xs, n) { const add = 1; return xs.map(x => { const y = x * n; return y + add }) }", [[1, 2], 3]),
    ("forEach", "function f(xs) { let t = 0; xs.forEach((x, i) => { t += x * i }); return t }", [[5, 6, 7]]),
    ("shadowing", "function f() { let x = 1; { let x = 2; x++ } if (true) { let x = 5 } for (let i = 0; i < 2; i++) { let x = i } return x }", []),
    ("callback shadows", "function f(x) { return [x].map(x => x + 1).concat([x]) }", [1]),
    ("two for loops", "function f() { let t = 0; for (let i = 0; i < 3; i++) t += i; for (let i = 5; i > 0; i -= 2) t += i; for (let i = 3; i >= 0; i--) t += i; return t }", []),
    ("changing the counter", "function f() { let out = []; for (let i = 0; i < 9; i++) { if (i === 2) i += 3; out.push(i) } return out }", []),
    ("continue in for", "function f(n) { let t = 0; for (let i = 0; i * i < n; i++) { if (i % 2) { continue } t += i } return t }", [50]),
    ("growing list", "function f(xs) { for (let i = 0; i < xs.length; i++) { if (xs[i] > 0) xs.push(xs[i] - 1) } return xs }", [[2]]),
    ("length loop", "function f(xs) { let t = 0; for (let i = 0; i < xs.length; i++) { t += xs[i] } return t }", [[1, 2, 3]]),
    ("empty countdown", "function f(xs) { const out = []; for (let i = xs.length - 1; i >= 0; i--) out.push(xs[i]); return out }", [[1, 2, 3]]),
    ("var", "function f(a) { if (a) { var x = 1 } else { x = 2 } for (var i = 0; i < 3; i++) { } return [x, i] }", [False]),
    ("do while", "function f() { let i = 0; do { i++ } while (i < 5); return i }", []),
    ("++ inside", "function f() { let i = 0; const a = [i++, i++, ++i, i]; a[i--] = 9; let b = i; return [a, b, i] }", []),
    ("assign inside", "function f() { let a, b; a = b = 3; return [a, b] }", []),
    ("+= on a key", "function f() { const o = { a: { n: 1 } }; o.a.n += 2; o.a['m'] = 5; o.z = o.a.n; return o }", []),
    ("template", "function f(a) { return `${a} is ${1 + 2}${a}\\n` + a + 1 }", ["x"]),
    ("text and numbers", "function f(n) { return 'n = ' + n + 1 + (n + 1) }", [5]),
    ("choose and logic", "function f(a, b) { return [a ? 1 : 2, a || 'x', b && b.length, a ?? 'n', !a] }", [None, "hey"]),
    ("only one side runs", "function f(o) { return o !== null && o.x > 1 ? o.x : -1 }", [None]),
    ("switch", """
function f(xs) {
    const out = []
    for (const x of xs) {
        switch (x) {
            case 1: case 2: out.push('low'); break
            case 'a': { out.push('text'); break }
            case 9: continue
            default: out.push('other')
        }
        out.push('-')
    }
    return out
}""", [[1, 2, "a", 9, 7]]),
    ("return in switch", "function f(x) { switch (x) { case 1: return 'one'; default: return 'many' } }", [1]),
    ("finally", "function f(x) { const out = []; for (const i of [0, 1, 2]) { try { if (i === x) continue; if (i === 2) throw new Error('two'); out.push(i) } "
     "catch (e) { out.push('oops') } finally { const n = i * 2; out.push(n) } } try { return out } finally { out.push('end') } }", [1]),
    ("for in", "function f(o) { const out = []; for (const k in o) out.push(k); return out }", [{"b": 1, "a": 2}]),
    ("browser functions", "function f(x) { return [Math.max(1, x), Math.floor(2.7), JSON.stringify({a: [x]}), parseInt('12px'), x ** 2, Object.keys({q: 1}), +'3'] }", [5]),
    ("new", "function f() { const m = new Map(); m.set('a', 1); return [m.get('a'), new Date(0).toISOString()] }", []),
    ("delete and in", "function f(o) { delete o.a; return ['a' in o, 'b' in o] }", [{"a": 1, "b": 2}]),
    ("no semicolons", "function f() {\n  let a = 1\n  let b = 2\n  const c = [a, b]\n  a++\n  b--\n  return c\n}", []),
    ("return on its own", "function f() { return\n5 }", []),
    ("constants", "const LIMIT = 3, NEG = -1\nfunction f(a) { return [a > LIMIT, NEG] }", [4]),
    ("words", "function f(fn, value) { const show = fn + value; const $x = show; const and = $x; return and }", [1, 2]),
    ("numbers", "function f() { return [0xff, 1e3, .5, 1_000, 5., 1.5e-7, 0b11] }", []),
    ("text", r"function f() { return 'it\'s \u00e9 \x41 \u{1F389} \ud83c\udf89 \t' + \"\\\" }".replace(r'\"', '"').replace('"\\"', '"\\\\"'), []),
    ("regrouping", "function f(a, b) { return [(a - (b - 1)) * -(a + b), !(a && b), a - (b - a)] }", [5, 3]),
    ("same names as Python", "function f(s, xs) { const list = 1; return [s.split(''), s.split('b', 1), s.replace('b', '-'), s.split('').reverse().join(''), xs.sort(), xs.reverse(), xs.pop(), xs, list] }", ["abcb", [3, 1, 2]]),
    ("comments", "/* top */ function f() { // hi\n return 1 /* a / b */ / 2 }", []),
]  # fmt: skip


@pytest.mark.parametrize("name, source, arguments", PYTHON, ids=[case[0] for case in PYTHON])
def test_python(name, source, arguments):
    space = {}
    exec(source, space)
    wanted = json.loads(json.dumps(space["f"](*json.loads(json.dumps(arguments)))))
    text, _ = convert(source, ".py")
    assert call_server(compile_source(text)[0], [("backend", []), ("f", arguments)])[1:] == [["ok", wanted]], text


@needs_node
def test_javascript():
    # All in one go, because starting Node is slow
    originals = []
    for _, source, arguments in JAVASCRIPT:
        originals.append(f"await (async () => {{ {source}\nreturn await f(...{json.dumps(arguments)}) }})()")
    wanted = node(f"console.log(JSON.stringify([{', '.join(originals)}].map(x => x === undefined ? null : x)))")

    def run(case):
        _, source, arguments = case
        try:
            text, _ = convert(source, ".js")
            return text, call_client(compile_source(text)[1], [("frontend", []), ("f", arguments)])[1:]
        except ConvertError as problem:
            return "", str(problem)

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(run, JAVASCRIPT))
    wrong = []
    for (name, _, _), answer, (text, result) in zip(JAVASCRIPT, wanted, results):
        if result != [["ok", answer]]:
            wrong.append(f"{name}: wanted {answer}, got {result}\n{text}")
    assert not wrong, "\n".join(wrong)


def test_python_script_becomes_a_program(capsys):
    source = "import sys\ncount = 2\nfor i in range(count):\n    print('hi', i)\nif __name__ == '__main__':\n    print(count)\n"
    text, _ = convert(source, ".py")
    assert "func backend()" in text
    call_server(compile_source(text)[0], [("backend", [])])
    assert capsys.readouterr().out == "hi 0\nhi 1\n2\n"


@needs_node
def test_javascript_script_becomes_a_program():
    source = "const names = ['a', 'b']\nfor (const n of names) console.log(n, 1)\nconsole.log(`${names.length}`)"
    assert shown(convert(source, ".js")[0]) == ["a 1", "b 1", "2"]
    source = "import confetti from 'canvas-confetti'\nfunction main() { console.log('x') }\nmain()"
    text = convert(source, ".js")[0]
    assert 'import js "canvas-confetti" as confetti' in text
    assert text.count("main") == 0 and "func frontend()" in text


@needs_node
def test_callbacks_that_run_later():
    source = "document.body.addEventListener('click', () => console.log('clicked'))\nfunction later() { }\nsetTimeout(later, 1)"
    text, _ = convert(source, ".js")
    assert "func callback()" in text
    compile_source(text)


@pytest.mark.parametrize(
    "kind, source, line, hint",
    [
        (".py", "x = 1\nclass A: pass", 2, "classes"),
        (".py", "def f():\n    try: pass\n    finally: return 1", 3, "inside finally"),
        (".py", "try: a = 1\nexcept ValueError: a = 2\nexcept KeyError: a = 3", 1, "single except"),
        (".py", "try: a = 1\nexcept OSError as e:\n    print(e.errno)", 3, "only the text"),
        (".py", "def f():\n    raise SystemExit(1)", 2, "sys.exit"),
        (".py", "raise 2", 1, "only raise"),
        (".js", "function f() { try { g() } finally { return 1 } }", 1, "inside finally"),
        (".js", "try { f() } catch (e) { g(e.stack) }", 1, "only the message"),
        (".js", "throw 5", 1, "only throw"),
        (".py", "def f(*a): pass", 1, "*args"),
        (".py", "def f(x):\n    return sorted(x, key=len)", 2, "key="),
        (".py", "def f(x):\n    return lambda: x", 2, "lambda"),
        (".py", "n = 0\ndef f():\n    return n + m", 3, "'m' doesn't exist"),
        (".py", "d = {1: 2}", 1, "text in quotes"),
        (".py", "\nprint(1e20)", 2, "too big"),
        (".py", "def f(:", 1, "valid Python"),
        (".py", "a, *b = [1, 2]", 1, "unpacking"),
        (".js", "class A { }", 1, "classes"),
        (".js", "const {a} = b", 1, "unpack"),
        (".js", "f(...a)", 1, "..."),
        (".js", "\nx = /ab+/.test(y)", 2, "regular"),
        (".js", "function f(xs) { return xs.sort((a, b) => a - b) }", 1, "sort"),
        (".js", "function f(x) { setTimeout(() => g(x), 5) }", 1, "outside it"),
        (".js", "import { a } from 'b'", 1, "import name"),
        (".js", "import a from './b.js'", 1, "npm"),
        (".js", "a?.b", 1, "?."),
        (".js", "\nf()++", 2, "only a variable"),
        (".js", "++-x", 1, "only a variable"),
        (".js", "function () { }", 1, "needs a name"),
        (".js", "a.$b", 1, "'$b'"),
        (".py", "\u00e9 = {}\n\u00e9.\u00e9()", 2, "can't use"),
        (".js", "a | b", 1, "|"),
        (".js", "function f() {", 1, "never closed"),
        (".js", "'abc", 1, "can't read"),
    ],
)
def test_what_cannot_be_converted(kind, source, line, hint):
    with pytest.raises(ConvertError) as caught:
        convert(source, kind)
    assert any(found == line and hint in message for found, message in caught.value.problems), str(caught.value)


def test_every_problem_is_reported_at_once():
    with pytest.raises(ConvertError) as caught:
        convert("def f():\n    raise 1\n    raise 2\ndef g(**k): pass", ".py")
    assert [line for line, _ in caught.value.problems] == [2, 3, 4]


def test_notes_say_what_is_different():
    notes = convert("function f(a) { if (a) { return a % 2 } }", ".js")[1]
    assert any("[] and {}" in note for note in notes) and any("-1 % 5" in note for note in notes)


def test_comments_are_kept():
    text = convert("# top\nimport math\n# one\ndef f():\n    \"\"\"Doc\"\"\"\n    x = 1  # two\n    return x\n    # three\n# four\nf()\n# five", ".py")[0]
    assert text.index("# top") < text.index("import") < text.index("# one") < text.index("# Doc") < text.index("func f")
    assert text.index("# two") < text.index("let x") < text.index("# three") < text.index("}") < text.index("# four") < text.index("# five")
    text = convert("/* top\n * more */\nfunction f() {\n // one\n return 1 // two\n}\nf()\n// three", ".js")[0]
    assert text.index("# top") < text.index("# more") < text.index("# one") < text.index("# two") < text.index("return")
    assert text.endswith("# three\n")


def test_a_main_function_stays_main():
    text = convert("def main():\n    print(1)\nif __name__ == '__main__':\n    main()", ".py")[0]
    assert text == "func backend() {\n    print(1)\n}\n"


def test_converted_code_reads_well():
    source = "name = input('Name? ')\nages = [int(x) for x in ['1', '2'] if x]\nprint('hi', name, max(ages), 'old' if ages else 'new')"
    text = convert(source, ".py")[0]
    for part in ('let name = input("Name? ")', "for x in", 'print("hi", name, max(ages), "old" if ages else "new")'):
        assert part in text, text
