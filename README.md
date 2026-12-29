<p align="center"><img src="docs/logo.svg" width="130" alt="Naga logo: two snakes facing each other as curly braces"></p>

# Naga

**One language for the whole web app. JavaScript's braces, Python's logic.**

The page, the server and the AI can live in one `.naga` file, with packages from both PyPI and npm.

```naga
import naga ai

func backend() {
    func mood(text: str) {
        return ai.pick(text, ["happy", "sad", "angry"])
    }
}

func frontend() {
    let box = input("How was your day?")
    button("Guess my mood", guess, box)

    func guess(box) {
        show("You sound " + mood(value(box)))
    }
}
```

`guess` runs in the browser. `mood` runs in Python on the server, where your AI key stays. The page just calls it, like any other func. No routes, no `fetch`, no JSON.

**[Why Naga?](https://pymite6941.github.io/Naga/why.html)** The same live app takes 62 lines with Flask and JavaScript, and 10 with Naga.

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
| `naga new myapp` | makes a folder with everything to start an app |
| `naga run`, `naga run --window` | runs the program in this folder |
| `naga` | opens the shell, to try things one line at a time |
| `naga app.naga` | compiles and runs any program right away |
| `naga watch` | the same, and starts it again each time you save |
| `naga test` | runs the tests in your program |
| `naga editor` | puts the Naga plugin in VS Code |
| `naga check`, `naga fix` | finds mistakes without running anything, and repairs the clear ones |
| `naga build` | makes one file that runs by itself, as a window if it has a page |
| `naga setup` | installs `naga`, and shows which extras you have |
| `naga env` | makes one folder for Python and npm packages |
| `naga add python requests`, `naga add js three` | adds a package |
| `naga convert app.py` | turns Python or JavaScript (`.js`) into Naga |

Already have Naga? [What's new, and how to update](https://pymite6941.github.io/Naga/changes.html)

## An app in three commands

```
naga new myapp
cd myapp
naga run --window
```

<img src="docs/images/spending.png" width="720" alt="A spending app with two numbers, a form and a bar chart">

It's made of objects, like in Java: `self.table.rows = newest` changes the table on the screen. [How it works](https://pymite6941.github.io/Naga/ui.html)

## What makes it nice

- **Classes on both sides.** An object can go from the page to the server and back, and still has its functions. Windows, tables and charts are objects too.
- **HTML in the code.** `show(<p>Hi {name}</p>)` works as it is, and `"\[red]Stop\[\red]"` gives text a colour, on a page and in the terminal.
- **Data science.** The backend can give back a pandas table or a matplotlib picture, and the page shows it. Start with `naga new mydata data`.
- **Apps with a window.** `naga build app.naga` makes one file that opens in a window of its own. JavaScript draws the window, and Python packages work behind it. On Windows, Python itself is inside the file.
- **Private AI apps.** Write `private` at the top, and Naga refuses to send anything to another computer. The AI runs on yours, and [`examples/ask.naga`](examples/ask.naga) answers questions about your own notes in about 40 lines.
- **AI that fits the language.** Answers appear word by word with `for piece in ai.stream(question) { }`, and `ai.data(text, {"shop": "str", "total": "num"})` gives you values instead of text.
- **Live variables.** Change a `live let` on the server, and every open page shows it by itself. Only what changed is sent. A `saved let` is still there tomorrow. `every 5 { }` runs work in the background.
- **More pages.** `func frontend("/about") { }` is another page, and every address is exactly one page. [`examples/shop.naga`](examples/shop.naga) has two.
- **Something for each visitor.** `private live let cart = []` gives everyone a cart of their own, without cookies or sessions to write.
- **A database that's just there.** `database.table("notes")` has `add`, `find`, `change` and `delete`, and keeps everything in a file.
- **Tests in the same file.** `test "adds" { assert add(1, 2) == 3 }`, and `naga test` runs them. [Tests, watching and VS Code](https://pymite6941.github.io/Naga/tools.html)
- **Libraries with both halves.** `import naga ai` brings the chat box *and* the server code behind it. `accounts` does the same for logging in.
- **The same answer on both sides.** Python and JavaScript disagree on `[]`, `-1 % 5` and more. Naga gives one answer, and the tests run every rule in both.
- **Light.** A waiting program uses about 10 MB of memory and no measurable processor time.
- **Starts almost instantly.** Compiling and starting a small program takes about 20 ms, where starting Python or Node.js takes about 60 to 80.
- **Short when it can be.** `print(f"Hi {name}")` is a whole program. So are `[x * 2 for x in xs]`, `1 if x else 2` and `a, b = b, a`, if you know Python.
- **Two parts, one file.** `func frontend()` is the page and `func backend()` is the server. The page calls the server like any other func.
- **Errors that help.** Every mistake at once, with the exact spot, "did you mean 'name'?", a fix, and `naga explain N201` to learn more. `naga fix` repairs the clear ones by itself. [How they look](https://pymite6941.github.io/Naga/errors.html)
- **Converts your old code.** The converter is tested by running programs before and after, and comparing the answers.

## How is it different from...

- **Jython?** Jython runs Python on *Java's* virtual machine. It has nothing to do with JavaScript or web pages. Naga is its own language, and has nothing to do with Java.
- **[Jac](https://github.com/jaseci-labs/jac)?** The closest relative: also one language for server and browser with AI features, using PyPI and npm. Jac is a large language. Naga is small on purpose, for learning and small apps, with no dependencies.
- **[wgpu's Naga](https://github.com/gfx-rs/wgpu)?** A shader translator for Rust that happens to share the name. Not related.

## Still young

Nobody outside the project has checked its security. Read [Go online](https://pymite6941.github.io/Naga/online.html) before you put a program on the internet. The [rulebook](COMPILER.md) has the exact rules and what's next.

## Help out

```
git clone https://github.com/PyMite6941/Naga
cd Naga
go build -o naga.exe ./cmd/naga
pip install -e . pytest
python -m pytest
```

The native version is written in Go, in `cmd/naga`. The Python version in `naga/` follows the same rules, holds the converters, and is there to check the native one against. Some tests need [Go](https://go.dev) or [Node.js](https://nodejs.org), and are skipped without them. MIT licence.
