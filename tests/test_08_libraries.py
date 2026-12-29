import json

import pytest

from naga.compile import compile_source
from naga.errors import NagaError
from tests.tools import call_client, call_server, client_script, load_server, needs_node, node, shown

MAIN = "\nfunc backend() { }"


def fails(source, *words, folder="."):
    with pytest.raises(NagaError) as caught:
        compile_source(source, folder)
    for word in words:
        assert word in str(caught.value), str(caught.value)


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "shapes.naga").write_text(
        """import "sizes.naga" as s
import python math
server let count = 0
client let _seen = []
server func area(r: num) { count += 1 return _square(r) * math.floor(s.pi()) }
server func _square(x) { return x * x }
server func unused() { return "secret" }
server func how_many() { return count }
client func draw(r) { push(_seen, r) show(len(_seen)) }
""",
        encoding="utf-8",
    )
    (tmp_path / "sizes.naga").write_text("server func pi() { return 3.14 }", encoding="utf-8")
    return tmp_path


def test_your_own_library(folder):
    source = "import 'shapes.naga'\nserver func f() { shapes.area(1) return [shapes.area(2), shapes.how_many()] }" + MAIN
    assert call_server(compile_source(source, folder)[0], [("f", [])]) == [["ok", [12, 2]]]


@needs_node
def test_a_library_with_a_page(folder):
    source = "import 'shapes.naga' as x\nfunc frontend() { x.draw(1) x.draw(1) }"
    text = compile_source(source, folder)[1]
    assert "secret" not in text
    assert call_client(text, [("frontend", [])]) == [["ok", None]]


def test_only_what_is_used_is_included(folder):
    source = "import 'shapes.naga'\nfunc frontend() { show(shapes.area(2)) }"
    server = compile_source(source, folder)[0]
    assert "secret" not in server
    assert '"shapes.area"' in server and '"shapes._square"' not in server


@pytest.mark.parametrize(
    "source, words",
    [
        ("import naga nothing" + MAIN, ["line 1", "no library", "accounts, ai, data, database, files, internet, json, math, random, search, system, time, ui, window"]),
        ("import 'shapes.naga'\nfunc backend() { shapes.nope() }", ["line 2", "doesn't have 'nope'", "area"]),
        ("import 'shapes.naga'\nfunc backend() { shapes._square(1) }", ["line 2", "doesn't have '_square'"]),
        ("import 'shapes.naga'\nfunc backend() { print(shapes) }", ["line 2", "is a library"]),
        ("import 'shapes.naga'\nfunc backend() { shapes.area() }", ["line 2", "needs 1 argument"]),
        ("import 'shapes.naga'\nfunc backend() { shapes.draw(1) }", ["line 2", "in the frontend"]),
        ("import 'shapes.naga'\nfunc backend() { let shapes = 1 }", ["line 2", "already"]),
        ("import 'shapes.naga'\nserver func f(shapes) { }" + MAIN, ["line 2", "already"]),
        ("import naga files\nfunc frontend() { files.read('a') }", ["line 2", "visitor"]),
        ("import 'broken.naga'" + MAIN, ["line 1", "broken.naga", "line 2"]),
        ("import 'hides.naga'" + MAIN, ["hides.naga", "line 2", "already"]),
        ("import 'loop.naga'" + MAIN, ["importing itself"]),
    ],
)
def test_mistakes(folder, source, words):
    (folder / "broken.naga").write_text("server func a() { }\nserver func b() { x }", encoding="utf-8")
    (folder / "hides.naga").write_text("server func a() { }\nserver func b() { let a = 1 return a }", encoding="utf-8")
    (folder / "loop.naga").write_text("import 'loop.naga'\nserver func a() { }", encoding="utf-8")
    fails(source, *words, folder=folder)


@pytest.mark.parametrize("name", ["accounts", "ai", "data", "files", "internet", "json", "math", "random", "search", "system", "time", "window"])
def test_naga_libraries_have_no_mistakes(name):
    compile_source(f"import naga {name}{MAIN}")


def test_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    source = """import naga files
server func f() {
    files.write("a.txt", "é\\n")
    files.append("a.txt", "b")
    files.save("b.json", {"x": [1]})
    let result = [files.read("a.txt"), files.load("b.json", 0), files.load("c.json", 0), files.names(".")]
    files.delete("a.txt")
    push(result, files.exists("a.txt"))
    return result
}"""
    answer = call_server(compile_source(source + MAIN)[0], [("f", [])])
    assert answer == [["ok", ["é\nb", {"x": [1]}, 0, ["a.txt", "b.json"], False]]]


def test_internet_only_opens_web_addresses():
    source = "import naga internet\nserver func f() { return internet.get('file:///etc/passwd') }"
    assert "https://" in call_server(compile_source(source + MAIN)[0], [("f", [])])[0][1]


# AI


def ai(monkeypatch, answer, lines=(), **settings):
    for name in ("ANTHROPIC_API_KEY", "GROQ_API_KEY", "NAGA_AI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    source = """import naga ai
server func ask(q) { return ai.ask_as("Be nice", q) }
server func pick(q) { return ai.pick(q, ["Happy", "sad"]) }
server func facts(q, shape) { return ai.data(q, shape) }
server func warm() { ai.warm_up() }
server func stream(q) { let all = [] for x in ai.stream(q) { push(all, x) } return all }
"""
    space = load_server(compile_source(source + MAIN)[0])
    sent = []

    def note(address, headers, body):
        _, _, host, path = address.split("/", 3)
        sent.append((host, "/" + path, headers, body and json.loads(body)))
        return "/" + path

    def fetch(address, headers, body):
        path = note(address, headers, body)
        return [200, json.dumps(answer(path) if callable(answer) else answer)]

    def give_lines(address, headers, body):
        note(address, headers, body)
        yield from lines

    space["_ai___fetch_"] = fetch
    space["_ai___lines_"] = give_lines
    return space, sent


def test_claude(monkeypatch):
    answer = {"stop_reason": "end_turn", "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "hi"}]}
    space, sent = ai(monkeypatch, answer, ANTHROPIC_API_KEY="k", GROQ_API_KEY="g")
    assert space["ask_"]("q") == "hi"
    host, path, headers, body = sent[0]
    assert (host, path, headers["x-api-key"]) == ("api.anthropic.com", "/v1/messages", "k")
    assert body["system"] == "Be nice" and body["messages"] == [{"role": "user", "content": "q"}] and not body["stream"]
    answer["stop_reason"] = "refusal"
    with pytest.raises(RuntimeError, match="declined"):
        space["ask_"]("q")


def test_data(monkeypatch):
    answer = {"stop_reason": "end_turn", "content": [{"type": "text", "text": '{"a": 1, "b": null, "c": ["x"]}'}]}
    space, sent = ai(monkeypatch, answer, ANTHROPIC_API_KEY="k")
    shape = {"a": "num", "b": "str?", "c": ["str"]}
    assert space["facts_"]("q", shape) == {"a": 1, "b": None, "c": ["x"]}
    settings = sent[0][3]["output_config"]
    assert settings["effort"] == "low" and settings["format"]["schema"] == {
        "type": "object", "required": ["a", "b", "c"], "additionalProperties": False,
        "properties": {"a": {"type": "number"}, "b": {"anyOf": [{"type": "string"}, {"type": "null"}]}, "c": {"type": "array", "items": {"type": "string"}}},
    }  # fmt: skip
    for wrong in ('{"a": 1}', '{"a": "1", "b": null, "c": []}', '{"a": true, "b": null, "c": []}', '{"a": 1, "b": null, "c": [2]}', "no", "[]"):
        answer["content"][0]["text"] = wrong
        with pytest.raises(RuntimeError, match="right shape"):
            space["facts_"]("q", shape)
    answer["content"][0]["text"] = '{"answer": [1, 2]}'
    assert space["facts_"]("q", ["num"]) == [1, 2]
    answer["stop_reason"] = "schema_enforcement_failed"
    with pytest.raises(RuntimeError, match="right shape"):
        space["facts_"]("q", ["num"])
    for shape in ("text", [], {}, 5, ["num", "str"]):
        with pytest.raises(RuntimeError, match="a shape is made of"):
            space["facts_"]("q", shape)


def data_lines(*items):
    return ["200", *(line for item in items for line in ("event: x", "data: " + json.dumps(item)))]


def test_claude_in_pieces(monkeypatch):
    start = [{"type": "message_start"}, {"type": "content_block_delta", "delta": {"type": "signature_delta", "signature": "x"}}]
    words = [{"type": "content_block_delta", "delta": {"type": "text_delta", "text": x}} for x in ("he", "llo")]
    end = {"type": "message_delta", "delta": {"stop_reason": "end_turn"}}
    space, sent = ai(monkeypatch, None, data_lines(*start, *words, end, {"type": "message_stop"}), ANTHROPIC_API_KEY="k")
    assert space["stream_"]("q") == ["he", "llo"] and sent[0][3]["stream"] is True
    end["delta"]["stop_reason"] = "refusal"
    count = len(sent)
    space["warm_"]()
    assert len(sent) == count
    space, _ = ai(monkeypatch, None, data_lines(*words, end), ANTHROPIC_API_KEY="k")
    with pytest.raises(RuntimeError, match="declined"):
        space["stream_"]("q")
    space, _ = ai(monkeypatch, None, data_lines(words[0], {"type": "error", "error": {"message": "secret"}}), ANTHROPIC_API_KEY="k")
    with pytest.raises(RuntimeError, match="stopped halfway"):
        space["stream_"]("q")
    space, _ = ai(monkeypatch, None, ["401", "the key abc", "is wrong"], ANTHROPIC_API_KEY="k")
    with pytest.raises(RuntimeError, match="didn't accept the key"):
        space["stream_"]("q")


def test_groq(monkeypatch):
    space, sent = ai(monkeypatch, {"choices": [{"message": {"content": '{"choice": "happy"}'}}]}, GROQ_API_KEY="g")
    assert space["pick_"]("yay") == "Happy"
    assert sent[0][0] == "api.groq.com" and sent[0][3]["messages"][0]["role"] == "system"
    assert sent[0][3]["response_format"]["json_schema"]["schema"]["properties"]["choice"]["enum"] == ["Happy", "sad"]
    space, _ = ai(monkeypatch, {"choices": [{"message": {"content": "no idea"}}]}, GROQ_API_KEY="g")
    with pytest.raises(RuntimeError, match="didn't pick"):
        space["pick_"]("q")
    lines = data_lines({"choices": [{"delta": {"role": "assistant"}}]}, {"choices": [{"delta": {"content": "a"}}]}, {"choices": []})
    space, _ = ai(monkeypatch, None, [*lines, "data: [DONE]"], GROQ_API_KEY="g")
    assert space["stream_"]("q") == ["a"]


def test_ollama(monkeypatch):
    models = [{"name": "custom", "size": 2e9, "details": {"parent_model": "small"}}, {"name": "nomic-embed", "size": 1e8},
              {"name": "vectors", "size": 1e8, "capabilities": ["embedding"]}, {"name": "tiny", "size": 5e8}, {"name": "huge", "size": 4e10},
              {"name": "small", "size": 2e9, "capabilities": ["completion", "thinking"]}]  # fmt: skip
    running = []

    def answer(path):
        return {"message": {"content": "?"}, "models": running if path == "/api/ps" else models}

    space, sent = ai(monkeypatch, answer)
    assert space["ask_"]("q") == "?" and space["ask_"]("q") == "?"
    assert [path for _, path, _, _ in sent] == ["/api/tags", "/api/ps", "/api/chat", "/api/chat"]
    assert sent[2][3]["model"] == "small" and sent[2][3]["think"] is False
    space["warm_"]()
    assert sent[-1][1] == "/api/chat" and sent[-1][3]["messages"] == [] and sent[-1][3]["keep_alive"] == "2m"
    running.append({"name": "huge"})
    space, sent = ai(monkeypatch, answer)
    space["ask_"]("q")
    assert sent[2][3]["model"] == "huge" and "think" not in sent[2][3]
    space, _ = ai(monkeypatch, answer, NAGA_AI_MODEL="other")
    with pytest.raises(RuntimeError, match="ollama pull other"):
        space["ask_"]("q")
    space, _ = ai(monkeypatch, None, ["200", '{"message": {"content": "a"}}', '{"message": {"content": ""}, "done": true}'])
    space["_ai___chosen_"] = models[0]
    assert space["stream_"]("q") == ["a"]


def test_a_wrong_key_is_not_shown_to_visitors(monkeypatch):
    space = load_server(compile_source("import naga ai\nserver func f() { return ai.ask('') }" + MAIN)[0])
    space["_ai___fetch_"] = lambda *values: [401, "the key abc is wrong"]
    with pytest.raises(RuntimeError) as caught:
        space["_ai___send_"]("https://x/", {}, {})
    assert "key" in str(caught.value) and "abc" not in str(caught.value)


@needs_node
def test_chat_box_shows_an_error():
    # There's no server in this test, so the chat has to say so instead of stopping
    source = "import naga ai\nfunc frontend() { ai.chat('Be nice') }"
    text = compile_source(source)[1]
    messages = """
    globalThis.fetch = () => { throw new Error("no") };
    const box = new Element("input"), messages = [];
    box.value = "hi";
    await _ai___say_("", box, messages);
    console.log(JSON.stringify([box.value, messages, _lines()]));"""
    assert node(client_script(text, messages)) == ["", [], ["You: hi", "Error: can't reach the server"]]


# Accounts


def test_accounts(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    source = """import naga accounts
server func join(n, p) { return accounts.sign_up(n, p) }
server func enter(n, p) { return accounts.log_in(n, p) }
server func who(t) { return accounts.who(t) }
server func leave(t) { accounts.log_out(t) }"""
    text = compile_source(source + MAIN)[0]
    space = load_server(text)
    token = space["join_"](" Ana ", "correct horse")
    assert space["who_"](token) == "ana"
    assert b"correct horse" not in (tmp_path / "accounts.json").read_bytes()
    assert token.encode() not in (tmp_path / "accounts.json").read_bytes()
    again = space["enter_"]("ANA", "correct horse")
    space["leave_"](token)
    assert space["who_"](again) == "ana"
    answers = call_server(text, [
        ("who", [token]), ("who", [""]), ("who", [None]), ("join", ["ana", "12345678"]), ("join", ["bob", "short"]),
        ("join", ["", "12345678"]), ("enter", ["bob", "whatever 1"]),
    ])  # fmt: skip
    wanted = ["log in first", "log in first", "has to be a str", "taken", "8 to 200", "1 to 50", "wrong name or password"]
    for (kind, message), word in zip(answers, wanted):
        assert kind == "error" and word in message


def test_guessing_passwords_is_stopped(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    source = "import naga accounts\nserver func enter(n, p) { return accounts.log_in(n, p) }"
    space = load_server(compile_source(source + MAIN)[0])
    # The real one is slow on purpose
    space["_accounts___scramble_"] = lambda password, salt: "no"
    messages = [call(space) for _ in range(11)]
    assert messages[9] == "wrong name or password" and "too many" in messages[10]


def call(space):
    with pytest.raises(RuntimeError) as caught:
        space["enter_"]("ana", "guess")
    return str(caught.value)


# try, shared variables and types


@needs_node
def test_shared_variables_and_try_on_a_page():
    source = """client let count = [] or 1
client let names = {"a": count and 2}
func frontend() {
    count += 1
    names["b"] = count
    show(names)
    try { fail("no " + str(count)) } catch problem { show(problem) }
    try { show([1][5]) } catch { show("caught") }
    for i in range(3) { try { if i == 1 { continue } show(i) } catch { } }
}"""
    assert shown(source) == ['{"a": 2, "b": 2}', "no 2", "caught", "0", "2"]


@needs_node
@pytest.mark.parametrize("kind", ["num", "str", "bool", "list", "dict"])
def test_types_match_on_both_sides(kind):
    values = [1, 1.5, "a", True, None, [], {}]
    source = f"server func a(x: {kind}) {{ return x }}\nclient func b(x: {kind}) {{ return x }}\nfunc backend() {{ }} func frontend() {{ }}"
    server, client = compile_source(source)
    answers = call_server(server, [("a", [x]) for x in values])
    assert answers == call_client(client, [("b", [x]) for x in values])
    assert sum(answer[0] == "ok" for answer in answers) == (2 if kind == "num" else 1)


@pytest.mark.parametrize(
    "source, words",
    [
        ("server let a = b\nserver let b = 1" + MAIN, ["line 1", "'b' doesn't exist"]),
        ("server let a = 1\nfunc backend() { } func frontend() { show(a) }", ["line 2", "belongs to the backend"]),
        ("server let a = 1\nfunc backend() { let a = 2 }", ["line 2", "already"]),
        ("server func f() { return 1 }\nclient let a = f()\nfunc backend() { } func frontend() { }", ["line 2", "can't call"]),
        ("server func f(a: int) { }" + MAIN, ["line 1", "'int' isn't a type"]),
        ("func backend() { try { } }", ["line 1", "catch"]),
        ("func backend() { try { } except { } }", ["line 1", "catch"]),
    ],
)
def test_more_mistakes(source, words):
    fails(source, *words)


def test_small_libraries():
    source = """import naga json
import naga math
import naga random
import naga time
server func numbers() {
    return [math.floor(-2.5), math.ceil(2.1), math.round(2.5), math.abs(-3), math.min([3, 1]), math.max([3, 1]), math.sum([1, 2]), math.sqrt(9), math.power(2, 3)]
}
server func others() {
    return [json.read(json.write({"a": [1, null]})), len(random.mixed([1, 2, 3])), random.pick([5]), random.number(2, 2), len(time.date()), len(time.clock())]
}
server func no_root() { return math.sqrt(-1) }
server func bad() { return json.read("{") }"""
    answers = call_server(compile_source(source + MAIN)[0], [(name, []) for name in ("numbers", "others", "no_root", "bad")])
    assert answers == [["ok", [-3, 3, 3, 3, 1, 3, 3, 3, 8]], ["ok", [{"a": [1, None]}, 3, 5, 2, 10, 5]],
                       ["error", "that has no answer"], ["error", "that isn't JSON"]]
