
let _parent = null; // where a live block puts things, or null for the page itself
function _element(tag, text, parent = _parent ?? document.body) {
    const element = document.createElement(tag);
    if (text.includes("\x1b")) _paint(element, text);
    else element.textContent = text; // never innerHTML, so text can't run as code
    parent.append(element);
    return element;
}
// Text can have colours in it, written like \[red] in Naga. It's never read as HTML, so it can't run as code
const _colours = {
    31: "light-dark(#c62828, #ff7b72)", 32: "light-dark(#1a7f37, #56d364)", 33: "light-dark(#8a6100, #e3b341)", 34: "light-dark(#0b5cd5, #79c0ff)",
    35: "light-dark(#7b3fd1, #d2a8ff)", 36: "light-dark(#0b7285, #56d4dd)", 90: "light-dark(#666666, #9c9c9c)", 97: "#ffffff", 30: "#000000",
    "38;5;208": "light-dark(#b34700, #ffa657)", "38;5;213": "light-dark(#bf2a7a, #ff9bce)",
};
function _paint(element, text) {
    if (!text.includes("\x1b")) {
        element.append(text);
        return;
    }
    const style = {};
    text.split(/\x1b\[([\d;]*)m/).forEach((part, i) => {
        if (i % 2 === 0) {
            if (part === "") return;
            const piece = document.createElement("span");
            piece.append(part);
            Object.assign(piece.style, style);
            element.append(piece);
        } else if (part === "1" || part === "22") style.fontWeight = part === "1" ? "bold" : "";
        else if (part === "3" || part === "23") style.fontStyle = part === "3" ? "italic" : "";
        else if (part === "4" || part === "24") style.textDecoration = part === "4" ? "underline" : "";
        else if (part === "0" || part === "") for (const word of Object.keys(style)) style[word] = "";
        else if (part.startsWith("38;2;")) style.color = `rgb(${part.slice(5).replaceAll(";", " ")})`;
        else style.color = _colours[part] ?? "";
    });
}

// <tags> in the code
const _svg = new Set(("svg g path circle rect line polyline polygon ellipse text tspan textPath defs linearGradient radialGradient stop "
    + "clipPath mask pattern marker use symbol foreignObject").split(" "));
function _tag(name, given, children) {
    const element = _svg.has(name) ? document.createElementNS("http://www.w3.org/2000/svg", name) : document.createElement(name);
    for (const word of Object.keys(given)) {
        if (/^on/i.test(word)) _listen(element, word.slice(2).toLowerCase(), given[word]);
        else _put_attribute(element, word, given[word]);
    }
    // What show makes keeps its \n. In tags a new line is <br/>, like in HTML
    if (name === "p" && !element.style.whiteSpace) element.style.whiteSpace = "normal";
    _put_children(element, children);
    // These are about what's in it now, so they come after the <option>s
    for (const word of ["value", "checked", "selected"]) if (Object.hasOwn(given, word) && word in element) element[word] = given[word] ?? "";
    return element;
}
function _put_attribute(element, word, x) {
    if (x === false || x === null) return;
    const text = x === true ? "" : _str(x).replace(/\x1b\[[\d;]*m/g, ""); // no place for colours here
    const plain = text.replace(/[\x00-\x20]/g, "").toLowerCase();
    if (/^(href|xlink:href|src|action|formaction|data)$/i.test(word) && plain.startsWith("javascript:")) {
        throw new Error(`${word} can't start with javascript: because that could run code from someone's text`);
    }
    element.setAttribute(word, text);
}
function _listen(element, event, run) {
    if (typeof run !== "function") throw new Error(`on${event} needs a func`);
    if (run._least) throw new Error(`${_called(run)} needs ${_amount(run._least, run._most, "value")}, so write on${event}={...} with ( ) after its name`);
    const once = event === "click" && element.tagName === "BUTTON";
    element.addEventListener(event, async news => {
        if (event === "submit") news.preventDefault(); // or the browser would load the page again
        if (once) element.disabled = true; // so a double click can't do the work twice
        try {
            await run();
        } catch (error) {
            _report(error);
        }
        if (once) element.disabled = false;
        _touch();
    });
}
function _put_children(element, children) {
    for (const x of children) {
        if (x === null || typeof x === "boolean") continue;
        if (Array.isArray(x) || _is_set(x)) _put_children(element, x);
        else if (_foreign(x) && typeof x.nodeType === "number") element.append(x);
        else if (_own(x) && typeof x.draw === "function") {
            const before = _parent;
            _parent = element;
            _place_object(x);
            _parent = before;
        } else _paint(element, _str(x));
    }
}
// A tag that makes an object of a class. names is what its init wants
async function _tagged(made, names, given, children) {
    let x;
    if (names === null) await made._fill(x = new made(), given);
    else x = await _new(made, names.map(name => given[name]));
    for (const child of children.flat(Infinity)) if (child !== null && typeof child !== "boolean") await x.add(child);
    return x;
}

function _show(...given) {
    const x = given.length === 1 ? given[0] : given.map(_str).join(" ");
    if (_foreign(x) && typeof x.nodeType === "number") {
        (_parent ?? document.body).append(x);
        return x;
    }
    if (_own(x) && typeof x.draw === "function") return _place_object(x);
    return _element("p", _str(x)); // so the program can change it later
}

// Objects with a draw function. Each one has a box on the page, and is drawn again when something it holds changes
let _page_lets = () => [];
let _drawing = null, _waiting = false;
const _boxes = new WeakMap(), _placed = new Set();
function _place_object(x) {
    if (!_boxes.has(x)) {
        const names = [];
        for (let made = x.constructor; made._name; made = Object.getPrototypeOf(made)) names.push(made._name.replace(".", "-"));
        const box = _element("div", "");
        box.className = names.join(" ");
        _boxes.set(x, { box, seen: null });
    }
    const { box } = _boxes.get(x);
    (_parent ?? document.body).append(box);
    _placed.add(x);
    _touch();
    return box;
}
function _changing(x) {
    if (x === _drawing) throw new Error("draw can't change the object, because every change draws it again. Do it in another func.");
}
// Many changes right after each other are drawn once
function _touch() {
    if (_waiting || _placed.size === 0) return;
    _waiting = true;
    setTimeout(() => _draw_changed().catch(_report).finally(() => { _waiting = false; }), 0);
}
async function _draw_changed() {
    // Drawing one can add others, and this loop reaches those too
    for (const x of _placed) {
        const view = _boxes.get(x);
        if (!view.box.isConnected) continue;
        const now = _look(x);
        if (now !== view.seen) {
            view.seen = now;
            await _draw(x, view.box);
        }
    }
    for (const x of _placed) if (!_boxes.get(x).box.isConnected) _placed.delete(x);
}
// Text that's different when something the object holds is different
const _numbers_of = new WeakMap();
let _last_number = 0;
function _number_of(x) {
    if (!_numbers_of.has(x)) _numbers_of.set(x, ++_last_number);
    return _numbers_of.get(x);
}
function _look(x) {
    const met = new Set();
    try {
        return JSON.stringify([_live_changes, _page_lets(), x], (key, value) => {
            if (_num(value) && !Number.isFinite(value)) return String(value);
            if (_is_set(value)) return ["set", ...value];
            if (typeof value !== "object" && typeof value !== "function" || value === null || Array.isArray(value) || _dict(value)) return value;
            if (!_own(value) || met.has(value)) return "#" + _number_of(value);
            met.add(value);
            return { ...value, "": _number_of(value) };
        });
    } catch {
        return null; // a list that holds itself
    }
}
async function _draw(x, box) {
    // Text that someone is typing, and the place they're at, have to survive this
    const old = _controls(box), at = old.indexOf(document.activeElement);
    const made = document.createElement("div"), before = _parent;
    _parent = made;
    _drawing = x;
    try {
        await x.draw();
    } catch (error) {
        _report(error);
    } finally {
        _parent = before;
        _drawing = null;
    }
    const now = _controls(made);
    box.replaceChildren(...made.childNodes);
    now.forEach((control, i) => {
        const older = old[i];
        const given = _state(control);
        if (older && older !== control && older.type === control.type && _label(older) === _label(control)) {
            if (_given.get(older) === given && _state(older) !== given) _state(control, _state(older));
        }
        if (older !== control) _given.set(control, given);
    });
    if (at >= 0 && now[at] && _label(now[at]) === _label(old[at])) {
        now[at].focus();
        if (old[at] !== now[at] && _text(old[at].value) && typeof old[at].selectionStart === "number") {
            now[at].setSelectionRange(old[at].selectionStart, old[at].selectionEnd);
        }
    }
}
const _given = new WeakMap(); // what a control had in it before anyone used it
const _controls = box => [...(box.querySelectorAll?.("input, select, textarea, button") ?? [])];
const _label = control => control.labels?.[0]?.firstChild?.textContent ?? control.textContent;
function _state(control, value) {
    const name = control.type === "checkbox" || control.type === "radio" ? "checked" : "value";
    return value === undefined ? control[name] : (control[name] = value);
}
let _places = []; // [line here, line in the .naga file]
function _line_of(error) {
    for (const found of String(error?.stack ?? "").matchAll(/client\.js:(\d+)/g)) {
        const place = _places.filter(([here]) => here <= found[1]).pop();
        if (place && found[1] < _places.at(-1)[0] + 50) return ` (line ${place[1]})`;
    }
    return "";
}
function _report(error) {
    console.error(error);
    _element("p", "Error: " + (error?.message ?? error) + _line_of(error)).className = "error";
}
function _button(text, run, ...values) {
    if (typeof run !== "function") throw new Error("button needs a func, like button(\"Go\", save)");
    if (values.length < run._least || values.length > run._most) {
        throw new Error(`${_called(run)} needs ${_amount(run._least, run._most, "value")}, but this button gives it ${values.length}`);
    }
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
        _touch();
    });
    return button;
}
function _input(text = "") {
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
    if (_drawing !== null) throw new Error("draw can't call the backend, because it runs again and again. Call it in another func, and keep the answer in a variable of the class.");
    if (_parent !== null) throw new Error("a live block can't call the backend, because it runs again and again. Use a live let instead.");
    const body = JSON.stringify(values.map(x => (x === undefined ? { "naga missing": true } : _sendable(x))));
    try {
        const headers = { "Content-Type": "application/json" };
        // The server only sends the live values that changed after what this page has
        if (_source !== null) Object.assign(headers, { "Naga-Page": location.pathname, "Naga-Since": String(_live_version) });
        return await fetch("/call/" + name, { method: "POST", headers, body });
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
    return _receive(answer.result);
}
// A func in the backend as a value, like in button("Go", save). It's the same one each time, so it can be compared
const _backends = new Map();
function _backend(name, least, most = least) {
    if (!_backends.has(name)) {
        const run = async (...values) => _call_server(name, values.slice(0, most));
        _backends.set(name, Object.assign(run, { _least: least, _most: most, _word: name }));
    }
    return _backends.get(name);
}
// For a func in the backend with yield. Every line of the answer is JSON, and the last one has no value in it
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
                yield await _receive(news.value);
            }
        }
    } finally {
        reader.cancel().catch(() => {}); // tells the server when the loop stopped early
    }
}

// Live variables. The server sends the ones that changed, and then every live block runs again
let _live = {}, _live_version = 0, _live_changes = 0, _source = null, _blocks = [];
const _known = new Map(); // name -> the version of its value, and the last texts of a big one
const _live_get = name => _live[name];
function _freeze(x) {
    if (typeof x === "object" && x !== null) Object.values(Object.freeze(x)).forEach(_freeze); // objects too
    return x;
}
async function _use_live(news) {
    const fresh = [];
    for (const [name, item] of Object.entries(news.values)) {
        if (!_known.has(name)) _known.set(name, { version: 0, texts: new Map() });
        const known = _known.get(name);
        let text = item.text;
        if ("from" in item) {
            // Only the middle of a big value changed. The rest is the same as in an older one
            const old = known.texts.get(item.from);
            if (old === undefined && item.version > known.version) return _start_live(0);
            if (old === undefined) continue;
            text = old.slice(0, item.start) + text + old.slice(old.length - item.end);
        }
        if (text !== undefined) {
            known.texts.set(item.version, text);
            if (known.texts.size > 5) known.texts.delete(known.texts.keys().next().value);
        }
        if (item.version <= known.version) continue; // an older message can arrive after a newer one
        known.version = item.version;
        fresh.push([name, known, item.version, text === undefined ? item.value : JSON.parse(text)]);
    }
    _live_version = Math.max(_live_version, news.version);
    let changed = false;
    for (const [name, known, version, sent] of fresh) {
        const value = _freeze(await _receive(sent));
        if (known.version !== version) continue;
        _live = { ..._live, [name]: value };
        changed = true;
    }
    if (!changed) return;
    _live_changes++;
    _touch();
    for (const run of [..._blocks]) await run();
}
function _start_live(since = _live_version) {
    _source?.close();
    return new Promise((resolve, reject) => {
        const source = (_source = new EventSource(`/live?page=${location.pathname}&since=${since}`));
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
        _touch();
    }
}
