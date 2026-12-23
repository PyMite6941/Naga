
let _parent = null; // where a live block puts things, or null for the page itself
function _element(tag, text, parent = _parent ?? document.body) {
    const element = document.createElement(tag);
    element.textContent = text; // never innerHTML, so text can't run as code
    parent.append(element);
    return element;
}
function _show(x) {
    return _element("p", _str(x)); // so the program can change it later
}
function _report(error) {
    console.error(error);
    _element("p", "Error: " + (error?.message ?? error)).className = "error";
}
function _button(text, run, ...values) {
    if (typeof run !== "function") throw new Error("button needs a client fn, like button(\"Go\", save)");
    const button = _element("button", _str(text));
    // Off while it runs, so a double click can't do the work twice
    button.addEventListener("click", async () => {
        button.disabled = true;
        try {
            await run(...values);
        } catch (error) {
            _report(error);
        }
        button.disabled = false;
    });
    return null;
}
function _input(text) {
    const label = _element("label", _str(text) + " ");
    return _element("input", "", label);
}
function _value(box) {
    if (typeof box?.value !== "string") throw new Error("value needs a box made by input");
    return box.value;
}
function _clear() {
    if (_parent === null) _blocks = [];
    (_parent ?? document.body).replaceChildren();
    return null;
}

async function _ask_server(name, values) {
    if (_parent !== null) throw new Error("a live block can't call a server fn, because it runs again and again. Use a live let instead.");
    const body = JSON.stringify(values.map(_sendable));
    try {
        return await fetch("/call/" + name, { method: "POST", headers: { "Content-Type": "application/json" }, body });
    } catch {
        _no_server();
    }
}
function _no_server() {
    throw new Error("can't reach the server");
}
async function _call_server(name, values) {
    const reply = await _ask_server(name, values);
    const answer = await reply.json().catch(_no_server);
    if ("live" in answer) await _use_live(answer.live);
    if ("error" in answer) throw new Error(answer.error);
    return answer.result;
}
// For a server fn with yield. Every line of the answer is JSON, and the last one has no value in it
async function* _stream_server(name, values) {
    const reader = (await _ask_server(name, values)).body.getReader();
    const decoder = new TextDecoder();
    let text = "";
    try {
        while (true) {
            const { done, value } = await reader.read().catch(_no_server);
            text += done ? "\n" : decoder.decode(value, { stream: true });
            const lines = text.split("\n");
            text = lines.pop();
            for (const line of lines) {
                if (line === "") _no_server(); // it stopped halfway
                const news = JSON.parse(line);
                if ("live" in news) await _use_live(news.live);
                if ("error" in news) throw new Error(news.error);
                if (!("value" in news)) return;
                yield news.value;
            }
        }
    } finally {
        reader.cancel().catch(() => {}); // tells the server when the loop stopped early
    }
}

// Live variables. The server sends their values each time one changes, and then every live block runs again
let _live = {}, _live_version = -1, _blocks = [];
const _live_get = name => _live[name];
function _freeze(x) {
    if (typeof x === "object" && x !== null) Object.values(Object.freeze(x)).forEach(_freeze);
    return x;
}
async function _use_live(news) {
    // An older message can arrive after a newer one
    if (news.version <= _live_version) return;
    _live_version = news.version;
    _live = _freeze(news.values);
    for (const run of [..._blocks]) await run();
}
function _start_live() {
    return new Promise((resolve, reject) => {
        const source = new EventSource("/live");
        source.onmessage = event => _use_live(JSON.parse(event.data)).then(resolve);
        // It connects again by itself, unless the server said no
        source.onerror = () => source.readyState === EventSource.CLOSED && reject(new Error("can't reach the server"));
    });
}
async function _live_block(body) {
    if (_parent !== null) throw new Error("a live block can't be inside another one.");
    const box = _element("div", "");
    const run = async () => {
        const made = document.createElement("div");
        _parent = made;
        try {
            await body();
        } catch (error) {
            _report(error);
        } finally {
            _parent = null;
        }
        box.replaceChildren(made);
    };
    _blocks.push(run);
    await run();
}
async function _every(seconds, run) {
    while (true) {
        await new Promise(resolve => setTimeout(resolve, seconds * 1000));
        await run();
    }
}
