---
title: Naga
---

# One language for the whole web app

JavaScript's braces, Python's logic. The page, the server and the AI can all live in one file.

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

`guess` runs in the browser. `mood` runs on the server, where your AI key stays. The page just calls it, like any other func. There's no API to write: [the same app takes 62 lines with Flask and JavaScript, and 10 with Naga](why.md).

## Start

**Windows** (in PowerShell)

```
irm https://raw.githubusercontent.com/PyMite6941/Naga/main/install.ps1 | iex
```

**Mac and Linux**

```
curl -fsSL https://raw.githubusercontent.com/PyMite6941/Naga/main/install.sh | sh
```

This downloads one file and runs `naga setup`, which puts it in your own folder and adds it to your PATH. You don't need Python or Node.js. Or [download it yourself](https://github.com/PyMite6941/Naga/releases) and run `naga setup`. Windows may warn you about it, because it isn't signed.

Then save the program above as `hello.naga`, and run it:

```
naga hello.naga
```

`naga build hello.naga` turns it into one file that opens in its own window, on computers without Naga.

## Or start with an app

```
naga new myapp
cd myapp
naga run --window
```

![A spending app with two numbers, a form and a bar chart](images/spending.png)

That's the app you get, ready to change. [Build an app](ui.md) explains it.

Next, [learn Naga in 10 minutes](learn.md). If you know Python or JavaScript, you can already read most of it.

## What you get

**New in 0.9:** more pages, a cart for every visitor, a database, tests, and Naga in VS Code. [What's new, and how to update](changes.md)

- **Apps made of objects.** Windows, tables, charts and forms are [objects](ui.md), like in Java. Change `table.rows`, and the page changes. No HTML or CSS.
- **HTML in the code.** `show(<p>Hi {name}</p>)` works [as it is](tags.md), without React or anything to install. `"\[red]Stop\[\red]"` gives text a colour.
- **Data science.** [pandas, numpy and matplotlib](data.md) on the server, and their tables and pictures on the page.
- **Apps with a window.** `naga build` makes [one file that opens as its own window](windows.md): JavaScript draws it, and Python works behind it.
- **[Private AI apps](ai.md).** Write `private` at the top, and Naga refuses to send anything to another computer. The AI runs on yours.
- **Live variables.** Change a [`live let`](learn.md#9-live-variables) on the server, and every open page shows it by itself.
- **More pages, and a cart for every visitor.** `func frontend("/about")` is [another page](learn.md#10-more-pages), and `private live let cart = []` gives [each visitor their own](learn.md#one-for-each-visitor).
- **A database without setting one up.** [`database.table("notes")`](libraries.md#database) keeps your data in a file.
- **Both worlds of packages.** [PyPI and npm](packages.md) in the same file, in one environment folder.
- **Libraries with both halves.** One import can bring its page part and its server part. [AI, accounts, a database, files and more](libraries.md) come with Naga.
- **One answer everywhere.** Python and JavaScript disagree about `[]`, `-1 % 5` and more. Naga gives the same answer on the page and on the server.
- **Short when it can be.** `print(f"Hi {name}")` is a whole program. `func frontend()` and `func backend()` come in when it gets a page and a server.
- **[Errors that help](errors.md).** Naga points at the exact spot, says "did you mean 'name'?", shows every mistake at once, and `naga fix` repairs the clear ones.
- **[Tools that help](tools.md).** `naga test` runs your tests, `naga watch` shows a change as soon as you save it, and VS Code shows mistakes while you work.
- **Your old code.** Naga [converts Python and JavaScript](convert.md) files.
- **A shell.** Type `naga` on its own and try things one line at a time.

## How fast is it?

Naga is one native program. It compiles your code in memory and starts it right away.

| | Best | Usual |
|---|---|---|
| Start a small Rust program | 9 ms | 13 ms |
| **Compile and start a small Naga program** | **17 ms** | **23 ms** |
| **Compile and start 2,000 lines of Naga** | **23 ms** | **31 ms** |
| Start Python with an empty program | 59 ms | 80 ms |
| Start Node.js with an empty program | 59 ms | 75 ms |

Measured on one Windows laptop, 154 times each, so yours will be different. The Rust program was already compiled, which takes Rust about half a second.

While nothing happens, a program with open pages uses no measurable processor time, and about 10 MB of memory. A window adds a browser, which takes about 130 MB.

Heavy calculations are much slower than in Rust. Naga runs your code inside its own engine instead of turning it into machine code.
