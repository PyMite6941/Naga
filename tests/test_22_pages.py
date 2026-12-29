# Pages with their own address, variables of one visitor, and sending only what changed
import http.client
import json
import os
import subprocess
import sys

import pytest

from naga.compile import compile_pages, compile_source
from naga.errors import NagaError
from tests.test_11_native import naga as naga  # the fixture that builds the native version
from tests.test_11_native import needs_go, run, serve
from tests.tools import client_script, needs_node, node

SHOP = """
func backend() {
    private live let cart = []
    private let visits = 10
    let mine = 1
    live let sold = 0
    live let big = [0] * 3000
    func add(thing) { push(cart, thing) visits += 1 sold += 1 return visits }
    func more() { for thing in cart { yield thing } push(cart, "é") }
    func change(i, x) { big[i] = x }
    func hidden() { return mine }
}
func frontend() {
    let word = "Shop"
    func title() { return word }
    show(title(), add("a"))
    for x in more() { show(x) }
    live { show(cart, len(big)) }
    change(1, 2)
}
func frontend("/about") {
    let word = "About"
    func title() { return word }
    show(title())
    live { show("sold", sold) }
}
func frontend("/shop/new-books") { show("Books") }
"""


@pytest.fixture(scope="module", params=["python", pytest.param("native", marks=needs_go)])
def port(request, tmp_path_factory):
    folder = tmp_path_factory.mktemp("pages")
    (folder / "shop.naga").write_text(SHOP, encoding="utf-8")
    if request.param == "native":
        process, port = serve(request.getfixturevalue("naga"), folder, "shop.naga", "--port", "0")
    else:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        subprocess.run([sys.executable, "-m", "naga", "build", str(folder / "shop.naga")], cwd=root, check=True, stdout=subprocess.DEVNULL)
        process, port = serve(sys.executable, folder / "build" / "shop", "-u", "server.py", "0")
    yield port
    process.kill()
    process.wait()


class Browser:
    """Remembers its cookie, like a real one."""

    def __init__(self, port, path="/"):
        self.port, self.path, self.cookie, self.since = port, path, "", 0
        reply = self.ask("GET", path)
        self.said = reply.getheader("Set-Cookie") or ""
        self.cookie, self.text = self.said.split(";")[0], reply.read().decode()

    def ask(self, method, path, body=None, **headers):
        self.connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {name.replace("_", "-"): value for name, value in headers.items()}
        self.connection.request(method, path, body, headers | ({"Cookie": self.cookie} if self.cookie else {}))
        return self.connection.getresponse()

    def call(self, name, *values, **headers):
        reply = self.ask("POST", "/call/" + name, json.dumps(values), Content_Type="application/json", Naga_Page=self.path, Naga_Since=str(self.since), **headers)
        return reply.read().decode()

    def live(self, since=0, **headers):
        reply = self.ask("GET", f"/live?page={self.path}&since={since}", **headers)
        assert reply.status == 200
        return reply


def news(reply):
    number = None
    while True:
        line = reply.readline().decode()
        if line.startswith("id: "):
            number = int(line[4:])
        if line.startswith("data: "):
            message = json.loads(line[6:])
            assert message["version"] == number
            return message


def test_every_page_has_one_address(port):
    scripts = {}
    for path, name in {"/": "client.js", "/about": "client.about.js", "/shop/new-books": "client.shop.new-books.js"}.items():
        browser = Browser(port, path)
        assert f'src="/{name}"' in browser.text
        scripts[path] = browser.ask("GET", "/" + name).read().decode()
    assert '"About"' in scripts["/about"] and '"About"' not in scripts["/"] and '"Books"' not in scripts["/about"]
    browser = Browser(port)
    for wrong, right in {"/about/": "/about", "/About": "/about", "/SHOP/new-books/": "/shop/new-books"}.items():
        reply = browser.ask("GET", wrong)
        assert (reply.status, reply.getheader("Location")) == (302, right)
    for path in ("/shop", "/nope", "/client.nope.js", "/client.shop.js", "//example.com/"):
        assert browser.ask("GET", path).status == 404, path
    assert browser.ask("GET", "/live?page=/nope").status == 404


def test_a_page_only_gets_its_own_live_values(port):
    assert set(news(Browser(port, "/").live())["values"]) == {"cart", "big"}
    assert set(news(Browser(port, "/about").live())["values"]) == {"sold"}


def test_every_visitor_has_their_own(port):
    ana, ben = Browser(port), Browser(port)
    assert ana.cookie != ben.cookie and "HttpOnly" in ana.said and "SameSite=Lax" in ana.said and "Secure" not in ana.said
    assert json.loads(ana.call("add", "tea"))["result"] == 11
    assert json.loads(ana.call("add", "milk"))["result"] == 12
    assert json.loads(ben.call("add", "rice"))["result"] == 11
    for browser, wanted in ((ana, ["tea", "milk"]), (ben, ["rice"])):
        stream = browser.live()
        assert news(stream)["values"]["cart"]["value"] == wanted
        lines = browser.call("more").splitlines()
        assert [json.loads(line).get("value") for line in lines[:-1]] == wanted
        assert news(stream)["values"]["cart"]["value"] == [*wanted, "é"]
    # The same browser again
    assert Browser.ask(ana, "GET", "/").getheader("Set-Cookie").startswith(ana.cookie)
    # Without a cookie nobody knows whose cart it is
    nobody = Browser(port)
    nobody.cookie = ""
    assert "every visitor has their own" in json.loads(nobody.call("add", "x"))["error"]
    nobody.cookie = "naga_visitor=../../x"
    assert "every visitor has their own" in json.loads(nobody.call("add", "x"))["error"]


def test_only_what_changed(port):
    browser = Browser(port)
    stream = browser.live()
    first = news(stream)
    text = first["values"]["big"]["text"]
    assert json.loads(text) == [0] * 3000
    browser.since = first["version"]
    answer = browser.call("change", 1500, "é x")
    now = json.loads(answer)["live"]
    change = now["values"]["big"]
    assert list(now["values"]) == ["big"] and len(answer) < 250 and change["from"] == first["values"]["big"]["version"]
    text = text[: change["start"]] + change["text"] + text[len(text) - change["end"] :]
    assert json.loads(text) == [0] * 1500 + ["é x"] + [0] * 1499
    assert news(stream) == now
    # Nothing new
    browser.since = now["version"]
    assert browser.call("change", 1500, "é x") == '{"result": null}'
    # A browser that lost the connection says what it got last
    assert news(browser.live(Last_Event_ID=str(first["version"]))) == now
    assert news(browser.live(now["version"]))["values"] == {}
    # Someone new gets everything
    assert "text" in news(Browser(port).live())["values"]["big"]
    browser.call("change", 1500, 0)


@needs_node
def test_the_page_puts_changes_together():
    page = client_script(compile_source(SHOP)[1], """
        const sources = [];
        globalThis.EventSource = class { constructor(address) { this.address = address; sources.push(this); } close() { this.closed = true; } };
        const started = _start_live();
        const say = message => sources.at(-1).onmessage({ data: JSON.stringify(message) });
        say({ version: 5, values: { big: { version: 4, text: "[1, 2, 3]" }, cart: { version: 5, value: ["a"] } } });
        await started;
        const seen = [_live];
        await _use_live({ version: 6, values: { big: { version: 6, from: 4, start: 4, end: 4, text: "9" } } });
        seen.push(_live);
        // The stream is behind, and uses the older text. Then it's up to date again
        await _use_live({ version: 7, values: { big: { version: 7, from: 4, start: 1, end: 1, text: "" } } });
        await _use_live({ version: 6, values: { big: { version: 6, from: 4, start: 4, end: 4, text: "9" } } });
        seen.push(_live, _live_version);
        // This page never had that one, so it asks for everything
        const again = _use_live({ version: 9, values: { big: { version: 9, from: 8, start: 1, end: 1, text: "7" } } });
        say({ version: 9, values: { big: { version: 9, text: "[7]" }, cart: { version: 5, value: ["a"] } } });
        await again;
        seen.push(_live, sources.map(one => [one.address, one.closed ?? false]));
        console.log(JSON.stringify(seen));""")  # fmt: skip
    assert node(page) == [
        {"big": [1, 2, 3], "cart": ["a"]}, {"big": [1, 9, 3], "cart": ["a"]}, {"big": [], "cart": ["a"]}, 7, {"big": [7], "cart": ["a"]},
        [["/live?page=/&since=0", True], ["/live?page=/&since=0", False]],
    ]  # fmt: skip


BACK = "func backend() { private let a = 1 private live let b = 2 func f() { return a } }\n"
MISTAKES = [
    ('func frontend() { }\nfunc frontend("/a") { }\nfunc frontend("/a") { }', 3, "already on line 2. One address is one page"),
    ('func frontend("/") { }\nfunc frontend() { }', 2, "already has a func frontend()"),
    ('func frontend("/a") { }', 1, "no first page"),
    ('func frontend("a") { }', 1, 'like "/a"'),
    ('func frontend("/a/") { }', 1, 'at the end of an address: "/a"'),
    ('func frontend("//") { }', 1, 'address: "/"'),
    ('func frontend("/About") { }', 1, 'small letters: "/about"'),
    ('func frontend("/a b") { }', 1, "can only have letters"),
    ('func frontend("/a//b") { }', 1, "can only have letters"),
    ('func frontend("/../b") { }', 1, "can only have letters"),
    ('func frontend("/live/x") { }', 1, "Naga uses /live itself"),
    ("func frontend(about) { }", 1, 'func frontend("/about")'),
    ('func backend("/about") { }', 1, "can't have parameters"),
    ('func frontend() { let a = 1 func f() { show(a) } }\nfunc frontend("/b") { show(a) }', 2, "'a' doesn't exist"),
    ('func frontend() { }\nfunc frontend("/b") {\nshow(1)\nnope() }', 4, "nope"),
    ("func backend() { private let a = 1\na = 2 }\nfunc frontend() { }", 2, "nobody is visiting"),
    ("func backend() { private let a = 1\nevery 2 { print(a) } }\nfunc frontend() { }", 2, "nobody is visiting"),
    ("func backend() { private let a = 1\nlive let b = a }\nfunc frontend() { }", 2, "nobody is visiting"),
    ("func backend() { private let a = 1 }", 1, "has no page"),
    ("func frontend() { private let a = 1 }", 1, "belongs to the backend"),
    ("func backend() { private saved let a = 1 }", 1, "can't be saved"),
    ("func backend() { private live a = 1 }", 1, "'let'"),
    (BACK + "func frontend() { show(b)\nshow(a) }", 3, "write: private live let a"),
    (BACK + "func frontend() { b = 3 }", 2, "only the backend can change it"),
]


@pytest.mark.parametrize("code, line, hint", MISTAKES)
def test_mistakes(code, line, hint):
    with pytest.raises(NagaError) as caught:
        compile_source(code)
    assert caught.value.line == line and hint in str(caught.value), str(caught.value)


@needs_go
def test_both_versions_agree(naga, tmp_path):  # noqa: F811
    (tmp_path / "shop.naga").write_text(SHOP, encoding="utf-8")
    pages = compile_pages(SHOP)[1]
    assert list(pages) == ["/", "/about", "/shop/new-books"]
    assert run(naga, "js", "shop.naga", folder=tmp_path) == ("\n".join(f"// The page at {address}\n{text}" for address, text in pages.items()), "")
    for code, line, _ in MISTAKES:
        with pytest.raises(NagaError) as caught:
            compile_source(code)
        (tmp_path / "wrong.naga").write_text(code, encoding="utf-8")
        found = json.loads(run(naga, "check", "--json", "wrong.naga", folder=tmp_path)[0])
        assert (found[0]["line"], found[0]["message"]) == (line, str(caught.value).split(": ", 1)[1]) and found[0]["code"], code


@needs_go
def test_one_mistake_in_the_backend_is_said_once(naga, tmp_path):  # noqa: F811
    (tmp_path / "a.naga").write_text('func backend() { func f() { nope() } }\nfunc frontend() { }\nfunc frontend("/a") { oops() }', encoding="utf-8")
    found = json.loads(run(naga, "check", "--json", "a.naga", folder=tmp_path)[0])
    assert [one["line"] for one in found] == [1, 3]
