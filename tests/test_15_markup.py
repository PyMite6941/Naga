# Colours in text, <tags> for the page, and data from Python packages
import sys

import pytest

from naga.compile import compile_source
from naga.errors import NagaError
from naga.lexer import lex
from tests.test_11_native import answers, needs_go, run
from tests.test_11_native import naga as naga  # the fixture that builds the native version
from tests.tools import PAGE, call_server, client_script, needs_node, node

MAIN = "\nfunc frontend() { }"

# Colours

COLOURS = [
    (r'"\[red]a\[\red]b"', "\x1b[31ma\x1b[39mb"),
    (r'"\[red]a\[blue]b\[\blue]c\[\red]"', "\x1b[31ma\x1b[34mb\x1b[31mc\x1b[39m"),
    (r'"\[red]\[bold]a\[\bold]b\[\red]"', "\x1b[31m\x1b[1ma\x1b[22mb\x1b[39m"),
    (r"'\[#ff8800]a\[\#ff8800]\[#0aF]b'", "\x1b[38;2;255;136;0ma\x1b[39m\x1b[38;2;0;170;255mb"),
    (r'"\[\red]the start is somewhere else"', "\x1b[39mthe start is somewhere else"),
    (r'"a\n\[italic]\"\\\[\italic]\t"', 'a\n\x1b[3m"\\\x1b[23m\t'),
    (r'"\\[red] [red]"', r"\[red] [red]"),
    (r'"\\\[red]"', "\\\x1b[31m"),
]


@pytest.mark.parametrize("source, text", COLOURS)
def test_colours_in_text(source, text):
    assert lex(source)[0].text == text


@pytest.mark.parametrize("source, message", [
    (r'"\[rad]a"', "there is no colour called 'rad'"),
    (r'"\[#12]a"', "there is no colour called '#12'"),
    (r'"\[red]\[bold]a\[\red]"', r"close \[bold] first, with \[\bold]."),
    (r'"\[red"', r"\[ starts a colour"),
    (r'"\[red]a', "never closed"),
])
def test_mistakes_in_colours(source, message):
    with pytest.raises(NagaError, match=".*") as problem:
        lex(source)
    assert message in str(problem.value)


def test_no_colours_in_a_file(naga, tmp_path):
    source = r'func backend() { let x = "\[red]a" + "b\[\red]" print(x) print(len(x)) }'
    (tmp_path / "p.naga").write_text(source, encoding="utf-8")
    assert run(naga, "p.naga", folder=tmp_path) == ("ab\n12\n", "")


# Tags

# A stand-in for the browser that writes everything it's given as HTML
DOM = PAGE + """
class Page extends Element {
    constructor(tag) { super(tag); this.tagName = tag.toUpperCase(); this.nodeType = 1; this.attributes = {}; this.style = {}; }
    append(...parts) { this.children = this.children.filter(x => typeof x === "string" || !parts.includes(x)).concat(parts); }
    get isConnected() { return true; }
    get childNodes() { return this.children; }
    querySelectorAll() { return []; }
    setAttribute(name, text) { this.attributes[name] = text; }
    all() { return [this, ...this.children.flatMap(x => typeof x === "string" ? [] : x.all())]; }
    get html() {
        const given = Object.entries(this.attributes).map(([name, text]) => ` ${name}="${text}"`).join("");
        const inside = this.children.map(x => typeof x === "string" ? x : x.html).join("") || this.textContent;
        const colour = this.style.color ? ` ${this.style.color.slice(0, 18)}` : "";
        return `<${this.tag}${given}${colour}>${inside}</${this.tag}>`;
    }
}
document.body = new Page("body");
document.createElement = tag => new Page(tag);
document.createElementNS = (space, tag) => new Page("svg:" + tag);
"""


def shown(source, after=""):
    """What's on the page after main."""
    text = compile_source(source)[1]
    script = client_script(text, f"await frontend_(); {after}\nconsole.log(JSON.stringify(document.body.children.map(x => x.html)));")
    return node(script.replace(PAGE, DOM))


TAGS = [
    ('<p class="a">Hi {name}!</p>', '<p class="a">Hi Ann!</p>'),
    ("<div>\n    <b>one</b>\n    two\n    three {1 + 1}\n</div>", "<div><b>one</b>two three 2</div>"),
    ("<p>a <b>b</b> c<br/>d</p>", "<p>a <b>b</b> c<br></br>d</p>"),
    ("<p>&lt;b&gt; &amp;amp; {'<b>'} <!-- not here --></p>", "<p><b> &amp; <b> </p>"),
    ("<ul>{[<li>1</li>, <li>2</li>]}{null}{false}{[]}</ul>", "<ul><li>1</li><li>2</li></ul>"),
    ('<input disabled checked={false} title={null} value="x" max={3}/>', '<input disabled="" value="x" max="3"></input>'),
    ("<style>a { color: red }</style>", "<style>a { color: red }</style>"),
    (r"<p>\[red]no\[\red]</p>", "<p><span light-dark(#c62828>no</span></p>"),
    ('<svg><path d="M0"/></svg>', '<svg:svg><svg:path d="M0"></svg:path></svg:svg>'),
    ("<p>{1 < 2 and {\"a\": \"}\"}[\"a\"]}</p>", "<p>}</p>"),
    ("<my-part data-x='1'></my-part>", '<my-part data-x="1"></my-part>'),
    ("<p>{<b>{<i>deep</i>}</b>}</p>", "<p><b><i>deep</i></b></p>"),
]


@needs_node
def test_tags():
    lines = "\n".join(f"show({tag})" for tag, _ in TAGS)
    found = shown(f'func frontend() {{\nlet name = "Ann"\n{lines}\n}}')
    assert found == [html for _, html in TAGS]


OBJECTS = r"""
client class Card {
    let title
    let note = "none"
    let parts = []
    func add(part) { push(self.parts, part) }
    func draw() { show(<div title={self.title}>{self.note}{self.parts}</div>) }
}
client class Big extends Card { func init(note, title) { self.title = title self.note = note } }
client class Clicks {
    let n = 0
    let box = <input/>
    func up(by) { self.n += by }
    func one() { self.up(1) }
    func draw() { show(<button onclick={self.up(self.n or 5)}>{self.n}</button>) show(<form onsubmit={self.one}>{self.box}</form>) }
}
func frontend() {
    show(<Card title="A"><b>x</b>{["y", null, <Card title="in"/>]}</Card>)
    show(<Big title="T" note="N"/>)
    show(Clicks())
}
"""


@needs_node
def test_objects_in_tags():
    click = """
    const find = tag => document.body.all().find(x => x.tag === tag);
    let stopped = 0;
    await new Promise(r => setTimeout(r, 30));
    await find("button").events.click({}); await new Promise(r => setTimeout(r, 30));
    await find("button").events.click({}); await new Promise(r => setTimeout(r, 30));
    await find("form").events.submit({ preventDefault() { stopped++; } }); await new Promise(r => setTimeout(r, 30));
    document.body.append("stopped " + stopped);
    document.body.children = document.body.children.map(x => typeof x === "string" ? { html: x } : x);"""
    found = "".join(shown(OBJECTS, click))
    assert '<div title="A">none<b>x</b>y' in found and '<div title="in">none</div>' in found
    assert '<div title="T">N</div>' in found and ">11</button>" in found and "stopped 1" in found


BAD_TAGS = [
    ("<p>a", "<p> is never closed. Add </p>, or write <p/>."),
    ("<p><b>a</p></b>", "</p> doesn't fit here, because <b> on line 3 is still open."),
    ("<br>", "<br> is never closed"),
    ("<p>a < b</p>", "write &lt; to show a <"),
    ("<p>{1</p>", "<p> is never closed"),
    ("<p>{", "<p> is never closed"),
    ("<script>x</script>", "there's no <script> in Naga"),
    ("<p a=1/>", 'write a="text" or a={value}.'),
    ('<p a="1/>', "this text is never closed"),
    ("<p ,/>", "',' doesn't fit inside <p>."),
    ("<p", "'}' doesn't fit inside <p>."),
    ("<style>a {", "<style> is never closed. Add </style>."),
    ("<p><!-- a</p>", "this comment is never closed"),
    ('<p a="1" a="2"/>', "a is in this tag twice."),
    ('<iframe srcdoc="x"/>', "srcdoc could run code"),
    ('<b onclick="x()"/>', "onclick needs a func"),
    ("<b onclick/>", "onclick needs a func"),
    ("<b onclick={two}/>", "'two' needs 1 value, so write onclick={two(x)}."),
    ("<Nope/>", "'Nope' isn't a class. Tags that aren't objects start with a small letter."),
    ("<two.three/>", "'two.three' isn't a class"),
    ("<Card.a.b/>", "can't be the name of a tag"),
    ("<Card/>", "'Card' needs title, like this: <Card title={...}>"),
    ('<Card title="a" x="b"/>', "'Card' doesn't have 'x'. It has: title."),
    ('<Card title="a">b</Card>', "'Card' can't have anything inside it"),
    ("<Card title={nope}/>", "'nope' doesn't exist here"),
    ("<p>" * 41, "nested too deeply"),
    ("two(z=1)", "'two' doesn't have 'z'"),
]
BAD_START = "client class Card { let title }\nfunc frontend() { let page = "
BAD_END = " }\nclient func two(x) { }"


@pytest.mark.parametrize("source, message", [
    ("func frontend() { show(<p", "<p> is never closed. Add a > at the end."),
    ("func frontend() { show(<p>{", "this '{' is never closed"),
])
def test_a_file_that_ends_in_a_tag(source, message):
    with pytest.raises(NagaError) as problem:
        compile_source(source)
    assert message in str(problem.value)


@pytest.mark.parametrize("tag, message", BAD_TAGS)
def test_mistakes_in_tags(tag, message):
    with pytest.raises(NagaError) as problem:
        compile_source(BAD_START.replace("{ let page", "{\nlet page") + tag + BAD_END)
    assert message in str(problem.value)


def test_tags_are_only_for_the_page():
    with pytest.raises(NagaError, match="only works in the frontend"):
        compile_source("func backend() { print(<p/>) }")


@pytest.mark.parametrize("tag", ['<a href="https://x.y">a</a>', '<mEta content="a"/>', "<iframe/>", '<button formaction="a"/>', '<svg><set to="a"/></svg>'])
def test_a_private_program_cant_leave_through_a_tag(tag):
    with pytest.raises(NagaError, match="could open another address"):
        compile_source(f"private\nfunc frontend() {{ show({tag}) }}")
    compile_source('private\nfunc frontend() { show(<p class="a">{<b title={1}/>}</p>) }')


@needs_node
def test_an_address_cant_run_code():
    source = "client func go(x) { show(<a href={x}>a</a>) return null }" + MAIN
    script = client_script(compile_source(source)[1], """
        const found = [];
        for (const x of ["javascript:alert(1)", " JavaScript:alert(1)", "java\\nscript:alert(1)", "\\x01javascript:x", "https://a.b/?javascript:"])
            try { await go_(x); found.push("ok"); } catch (error) { found.push("error"); }
        console.log(JSON.stringify(found));""")
    found = node(script.replace(PAGE, DOM))
    assert found == ["error"] * 4 + ["ok"]


def test_less_than_still_compares():
    source = "server func f(a, b) { let c = [1] return [a <b, c[0] <b, (a) <b, a<b and b >a] }\nfunc backend() { }"
    assert call_server(compile_source(source)[0], [("f", [1, 2])]) == [["ok", [True] * 4]]


def test_a_program_can_use_the_same_names_as_a_library():
    # columns, row and numbers are variables inside ui, and title is what ui.Window's init is given
    names = "server func numbers() { return 1 }\nlive let columns = numbers()\nclient class row { }\nclient func title() { }\nfunc backend() { }\n"
    client = compile_source("import naga ui\n" + names + 'func frontend() { show(<ui.Window title="a">{ui.Table([])}</ui.Window>) show(columns) }')[1]
    assert "let columns_ = _or" not in client and "let _columns__" in client and '["title"]' in client


# Data

FAKE = """
class Column:
    def __init__(self, items): self.items = items
    def __eq__(self, x): return Column([a == x for a in self.items])
    def __ne__(self, x): return Column([a != x for a in self.items])
    def __lt__(self, x): return Column([a < x for a in self.items])
    def __le__(self, x): return Column([a <= x for a in self.items])
    def __ge__(self, x): return Column([a >= x for a in self.items])
    def __bool__(self): raise ValueError("a column isn't true or false")
    def tolist(self): return self.items
    def pick(self, *a, sep=",", **more): return [list(a), sep, more]
def make(*a): return Column(list(a))
class Picture:
    def savefig(self, file, **more): file.write(b"png")
class Part:
    def get_figure(self): return Picture()
nan = float("nan")
"""
DATA = """import python fake
import naga data
server func a() { return fake.make(1, 5) < 3 }
server func b() { return [data.rows(fake.make(1, 5) == 5), data.rows(fake.make(1, 5) != 5), data.rows(3 >= fake.make(1, 5))] }
server func c() { return fake.make().pick(1, 2, sep=";", x=[1, null], y={"a": true}) }
server func d() { return fake.make(1, fake.nan) }
server func e() { return [fake.Picture(), data.picture(fake.Part())] }
server func f() { if fake.make(1) == 1 { return 1 } return 2 }
server func g() { return data.rows(5) }
server func h() { let box = {"a": 1} return box.get("a", b=2) }
server func j() { let list = [2, 1] list.sort(reverse=true) return list }
server func i() { return data.rows(fake.make(1, 5))[1] + 1 }
"""


def test_data_works_the_same(naga, tmp_path):
    (tmp_path / "fake.py").write_text(FAKE, encoding="utf-8")
    calls = [(name, []) for name in "abcdefghji"]
    right = answers(naga, tmp_path, DATA, calls)
    sys.path.insert(0, str(tmp_path))
    try:
        left = call_server(compile_source(DATA + "\nfunc backend() { }")[0], calls)
    finally:
        sys.path.pop(0)
        sys.modules.pop("fake", None)
    picture = "data:image/png;base64,cG5n"
    for results in (left, right):
        assert [answer for kind, answer in results[:5] if kind == "ok"] == [
            [True, False], [[False, True], [True, False], [True, False]], [[1, 2], ";", {"x": [1, None], "y": {"a": True}}],
            [1, None], [picture, picture],
        ], results  # fmt: skip
        assert results[5] == ["error", "a column isn't true or false"]
        assert [kind for kind, _ in results[6:]] == ["error", "error", "ok", "ok"]
        assert results[8][1] == [2, 1] and results[9][1] == 6


def test_pandas(naga, tmp_path):
    pytest.importorskip("pandas")
    source = """import python pandas as pd
server func a() { let t = pd.DataFrame({"n": [1, 2, null], "s": ["x", null, "z"]}) return t[t["n"] > 1] }
server func b() { return pd.DataFrame({"g": ["x", "y", "x"], "n": [1, 2, 3]}).groupby("g")["n"].sum() }
server func c() { return pd.DataFrame({"d": pd.to_datetime(["2026-01-02", null]), "n": [1, 2]}) }
server func d() { return pd.Series([1.5, null]).to_numpy() }
server func e() { return pd.DataFrame({"n": [1, 2]})["n"].max() }"""
    calls = [(name, []) for name in "abcde"]
    left = call_server(compile_source(source + "\nfunc backend() { }")[0], calls)
    assert left == [["ok", x] for x in (
        [{"n": 2.0, "s": None}], [{"g": "x", "n": 4}, {"g": "y", "n": 2}],
        [{"d": "2026-01-02", "n": 1}, {"d": None, "n": 2}], [1.5, None], 2,
    )]  # fmt: skip
    assert answers(naga, tmp_path, source, calls) == left


# Converting


def test_converting_colours_and_named_values():
    from naga.convert import convert

    text, _ = convert('import json\nprint("\\033[31mhi\\033[0m")\nprint(json.dumps([1], indent=2, sort_keys=True))\n', ".py")
    assert "\\[red]hi" in text and "json.dumps([1], indent=2, sort_keys=true)" in text
    compile_source(text)


@needs_go
def test_same_messages_and_javascript(naga, tmp_path):
    texts = [BAD_START.replace("{ let page", "{\nlet page") + tag + BAD_END for tag, _ in BAD_TAGS] + [OBJECTS]
    texts += [f"func frontend() {{ let name = 1\nshow({tag}) }}" for tag, _ in TAGS]
    texts += [f"func backend() {{ print({text}) }}" for text, _ in COLOURS]
    for text in texts:
        (tmp_path / "p.naga").write_text(text, encoding="utf-8", newline="\n")
        try:
            wanted = compile_source(text, tmp_path)[1], ""
        except NagaError as problem:
            wanted = "", f"{problem}\n"
        assert run(naga, "js", "p.naga", folder=tmp_path) == wanted, text
