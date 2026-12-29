# Runs compiled Naga in Python and in Node, without a browser
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from naga.compile import compile_source

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="needs Node.js")

# Just enough of a web page for the client code
PAGE = """
class Element {
    constructor(tag) { this.tag = tag; this.children = []; this.events = {}; this.style = new Map(); this.textContent = ""; if (tag === "input") this.value = ""; }
    append(child) { this.children.push(child); }
    replaceChildren(...children) { this.children = children; }
    addEventListener(name, run) { this.events[name] = run; }
    all() { return [this, ...this.children.flatMap(child => child.all())]; }
}
globalThis.document = { body: new Element("body"), createElement: tag => new Element(tag) };
const _lines = () => document.body.all().filter(x => x.tag === "p").map(x => x.textContent);
console.error = () => {};
globalThis.location = { pathname: "/" };
"""


def load_server(text):
    space = {"__name__": "naga_test", "__file__": __file__}
    exec(compile(text, "server.py", "exec"), space)
    return space


def node(script):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "test.mjs"
        path.write_text(script, encoding="utf-8")
        done = subprocess.run([NODE, str(path)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.splitlines()[-1])


def client_script(text, after):
    # Leaves out the last line, which starts main
    return PAGE + text.replace("\nfrontend_().catch(_report);", "").replace("\n_start_live().then(frontend_)", "\nPromise.resolve()") + after


def call_client(text, calls):
    # calls is [(function, arguments)]. Gives ["ok", value] or ["error", message] for each
    after = f"""
    const _results = [];
    for (const [name, values] of {json.dumps(calls)}) {{
        try {{ _results.push(["ok", _sendable(await eval(name + "_")(...values))]); }}
        catch (error) {{ _results.push(["error", error.message]); }}
    }}
    console.log(JSON.stringify(_results));"""
    return node(client_script(text, after))


def call_server(text, calls):
    space = load_server(text)
    results = []
    for name, values in calls:
        try:
            results.append(["ok", json.loads(json.dumps(space[name + "_"](*values), default=space["_pack"]))])
        except Exception as problem:
            results.append(["error", str(problem)])
    return results


def shown(source):
    # What a program with only client code writes on the page
    text = compile_source(source)[1]
    after = "\nawait frontend_().catch(_report);\nconsole.log(JSON.stringify(_lines()));"
    return node(client_script(text, after))
