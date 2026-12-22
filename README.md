# Naga

**One language for the whole web app. JavaScript's braces, Python's logic.**

One `.naga` file holds the server and the page, and can use packages from both PyPI and npm.

```naga
import python statistics
import js "canvas-confetti" as confetti

server fn analyze(scores) {
    return {"average": statistics.mean(scores)}
}

client fn main() {
    let result = analyze([82, 91, 67, 78])
    show("Average: " + str(result["average"]))
    if result["average"] >= 70 { confetti() }
}
```

`analyze` runs in Python on the server. `main` runs in the browser. Naga writes the request between them.

**New here? [Learn Naga in 10 minutes](LEARN.md)**, with Python and JavaScript side by side.

## Install

Needs Python 3.10 or newer, and nothing else.

```
pip install git+https://github.com/PyMite6941/Naga
naga run hello.naga
```

| Command | Does |
|---|---|
| `naga run app.naga` | compiles and starts it at http://127.0.0.1:8000 |
| `naga build app.naga` | writes `build/server.py` and `build/client.js` |
| `naga convert app.py` | turns Python or JavaScript (`.js`) into Naga |

## What makes it nice

- **The same answer on both sides.** Python and JavaScript disagree on `[]`, `-1 % 5`, `4 / 2` as text and more. Naga gives one answer, Python's wherever it can, and the tests run every rule in both.
- **Errors that help.** Type `&&`, `const`, `def` or `None` and Naga tells you its word for it.
- **Converts your old code.** The converter is tested by running programs before and after, and comparing the answers.
- **Readable output.** Naga writes plain Python and JavaScript you can open and read.

## How is it different from...

- **Jython?** Jython runs Python on *Java's* virtual machine. It has nothing to do with JavaScript or web pages. Naga is its own language, and has nothing to do with Java.
- **[Jac](https://github.com/jaseci-labs/jac)?** The closest relative: also one language for server and browser, using PyPI and npm. Jac is a large language with AI features and native code. Naga is small on purpose, for learning and small apps, with no dependencies.
- **[wgpu's Naga](https://github.com/gfx-rs/wgpu)?** A shader translator for Rust that happens to share the name. Not related.

## Not ready for the internet yet

Naga is young. The server only listens on your own computer, because it has no logins or HTTPS. Classes, `try`, types and programs in several files aren't there yet either. See the [rulebook](COMPILER.md) for the exact rules and what's next.

## Help out

```
git clone https://github.com/PyMite6941/Naga
cd Naga
pip install -e . pytest
python -m pytest
```

Some tests need [Node.js](https://nodejs.org) and are skipped without it. MIT licence.
