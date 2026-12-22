<p align="center"><img src="docs/logo.svg" width="130" alt="Naga logo: two snakes facing each other as curly braces"></p>

# Naga

**One language for the whole web app. JavaScript's braces, Python's logic.**

The page, the server and the AI can live in one `.naga` file, with packages from both PyPI and npm.

```naga
import naga ai

server fn mood(text: str) {
    return ai.pick(text, ["happy", "sad", "angry"])
}

client fn main() {
    let box = input("How was your day?")
    button("Guess my mood", guess, box)
}

client fn guess(box) {
    show("You sound " + mood(value(box)))
}
```

`guess` runs in the browser. `mood` runs in Python on the server, where your AI key stays. Naga writes the request between them.

**[Read the docs](https://pymite6941.github.io/Naga/)**, or [learn Naga in 10 minutes](https://pymite6941.github.io/Naga/learn.html) with Python and JavaScript side by side.

## Install

Needs Python 3.10 or newer, and nothing else.

```
pip install git+https://github.com/PyMite6941/Naga
naga hello.naga
```

| Command | Does |
|---|---|
| `naga` | opens the shell, to try things one line at a time |
| `naga app.naga` | runs a program |
| `naga env` | makes one folder with a Python `venv` and `node_modules` in it |
| `naga add python requests`, `naga add js three` | adds a package |
| `naga convert app.py` | turns Python or JavaScript (`.js`) into Naga |
| `naga build app.naga` | writes plain `server.py` and `client.js` files |

## What makes it nice

- **Libraries with both halves.** `import naga ai` brings the chat box *and* the server code behind it. `accounts` does the same for logging in.
- **The same answer on both sides.** Python and JavaScript disagree on `[]`, `-1 % 5` and more. Naga gives one answer, and the tests run every rule in both.
- **Compiles almost instantly.** About 1 ms for a small app and 80 ms for 2,000 lines, and only when a file changed.
- **Errors that help.** Type `&&`, `const`, `def` or `None` and Naga tells you its word for it.
- **Converts your old code.** The converter is tested by running programs before and after, and comparing the answers.

## How is it different from...

- **Jython?** Jython runs Python on *Java's* virtual machine. It has nothing to do with JavaScript or web pages. Naga is its own language, and has nothing to do with Java.
- **[Jac](https://github.com/jaseci-labs/jac)?** The closest relative: also one language for server and browser with AI features, using PyPI and npm. Jac is a large language. Naga is small on purpose, for learning and small apps, with no dependencies.
- **[wgpu's Naga](https://github.com/gfx-rs/wgpu)?** A shader translator for Rust that happens to share the name. Not related.

## Still young

There are no classes, and nobody outside the project has checked its security. Read [Go online](https://pymite6941.github.io/Naga/online.html) before you put a program on the internet. The [rulebook](COMPILER.md) has the exact rules and what's next.

## Help out

```
git clone https://github.com/PyMite6941/Naga
cd Naga
pip install -e . pytest
python -m pytest
```

Some tests need [Node.js](https://nodejs.org) and are skipped without it. MIT licence.
