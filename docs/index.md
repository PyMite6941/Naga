---
title: Naga
---

# One language for the whole web app

JavaScript's braces, Python's logic. The page, the server and the AI can all live in one file.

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

`guess` runs in the browser. `mood` runs on the server, where your AI key stays. Naga writes the request between them.

## Start

You need [Python](https://python.org) 3.10 or newer, and nothing else.

```
pip install git+https://github.com/PyMite6941/Naga
naga hello.naga
```

Then [learn Naga in 10 minutes](learn.md). If you know Python or JavaScript, you can already read most of it.

## What you get

- **Both worlds of packages.** [PyPI and npm](packages.md) in the same file, in one environment folder.
- **Libraries with both halves.** One import can bring its page part and its server part. [AI, accounts, files and internet](libraries.md) come with Naga.
- **One answer everywhere.** Python and JavaScript disagree about `[]`, `-1 % 5` and more. Naga gives the same answer on the page and on the server.
- **Errors that help.** Type `&&`, `const` or `None`, and Naga tells you its word for it.
- **Your old code.** Naga [converts Python and JavaScript](convert.md) files.
- **A shell.** Type `naga` on its own and try things one line at a time.

## How fast is it?

Compiling is close to instant. Starting is not as fast as a compiled language, because Naga runs on Python and has to start it first.

| | Best time |
|---|---|
| Compile a 38 line app | 1 ms |
| Compile 2,000 lines | 80 ms |
| Start a small Rust program | 10 ms |
| Start Node.js | 65 ms |
| Start Python | 105 ms |
| Start a Naga program | 170 ms |

Measured on one busy Windows laptop with Python 3.13, so yours will be different. Naga keeps the compiled program, and only compiles again when a file changes.
