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

**Windows** (in PowerShell)

```
irm https://raw.githubusercontent.com/PyMite6941/Naga/main/install.ps1 | iex
```

**Mac and Linux**

```
curl -fsSL https://raw.githubusercontent.com/PyMite6941/Naga/main/install.sh | sh
```

One file, no Python or Node.js needed. Then:

```
naga hello.naga
```

| Command | Does |
|---|---|
| `naga` | opens the shell, to try things one line at a time |
| `naga app.naga` | compiles and runs a program right away |
| `naga app.naga --window` | the same, in a window of its own |
| `naga build app.naga` | makes one file that runs by itself, as a window if it has a page |
| `naga setup` | installs `naga`, and shows which extras you have |
| `naga env` | makes one folder for Python and npm packages |
| `naga add python requests`, `naga add js three` | adds a package |
| `naga convert app.py` | turns Python or JavaScript (`.js`) into Naga |

## What makes it nice

- **Apps with a window.** `naga build app.naga` makes one file that opens in a window of its own. JavaScript draws the window, and Python packages work behind it. On Windows, Python itself is inside the file.
- **Private AI apps.** Write `private` at the top, and Naga refuses to send anything to another computer. The AI runs on yours, and [`examples/ask.naga`](examples/ask.naga) answers questions about your own notes in about 40 lines.
- **AI that fits the language.** Answers appear word by word with `for piece in ai.stream(question) { }`, and `ai.data(text, {"shop": "str", "total": "num"})` gives you values instead of text.
- **Live variables.** Change a `live let` on the server, and every open page shows it by itself. A `saved let` is still there tomorrow. `every 5 { }` runs work in the background.
- **Libraries with both halves.** `import naga ai` brings the chat box *and* the server code behind it. `accounts` does the same for logging in.
- **The same answer on both sides.** Python and JavaScript disagree on `[]`, `-1 % 5` and more. Naga gives one answer, and the tests run every rule in both.
- **Light.** A waiting program uses about 10 MB of memory and no measurable processor time.
- **Starts almost instantly.** Compiling and starting a small program takes about 20 ms, where starting Python or Node.js takes about 60 to 80.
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
go build -o naga.exe ./cmd/naga
pip install -e . pytest
python -m pytest
```

The native version is written in Go, in `cmd/naga`. The Python version in `naga/` follows the same rules, holds the converters, and is there to check the native one against. Some tests need [Go](https://go.dev) or [Node.js](https://nodejs.org), and are skipped without them. MIT licence.
