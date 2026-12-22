
function _element(tag, text, parent = document.body) {
    const element = document.createElement(tag);
    element.textContent = text; // never innerHTML, so text can't run as code
    parent.append(element);
    return element;
}
function _show(x) {
    _element("p", _str(x));
    return null;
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
    document.body.replaceChildren();
    return null;
}

async function _call_server(name, values) {
    const body = JSON.stringify(values.map(_sendable));
    let answer;
    try {
        const reply = await fetch("/call/" + name, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body,
        });
        answer = await reply.json();
    } catch {
        throw new Error("can't reach the server");
    }
    if ("error" in answer) throw new Error(answer.error);
    return answer.result;
}
