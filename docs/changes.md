---
title: What's new
description: What changed in each version of Naga, and how to update
---

# What's new

To update, run the same command that installed Naga. It replaces the old version, and doesn't touch your programs.

**Windows** (in PowerShell)

```
irm https://raw.githubusercontent.com/PyMite6941/Naga/main/install.ps1 | iex
```

**Mac and Linux**

```
curl -fsSL https://raw.githubusercontent.com/PyMite6941/Naga/main/install.sh | sh
```

`naga --version` says which one you have.

## 0.9.0

Bigger apps: more pages, a cart for every visitor, a database, and tools that help while you write.

### Change this in your old programs

**A file of your own is imported with quotes now.** A name without quotes is always a library, so the two can't be mixed up anymore.

| Before | Now |
|---|---|
| `import naga shapes` | `import "shapes.naga" as shapes` |

You don't have to do it by hand: `naga fix app.naga` rewrites the line. Programs that only import Naga's own libraries, like `import naga ai`, stay as they are. [More about files](packages.md#your-own-files)

### New for apps

- **[More pages](learn.md#10-more-pages).** `func frontend("/about") { }` is a page with its own address. Every address is exactly one page.
- **[Something for each visitor](learn.md#one-for-each-visitor).** `private live let cart = []` gives everyone a cart of their own.
- **[A database](libraries.md#database).** `import naga database` keeps tables in a file, with nothing to install.
- **[Live variables](learn.md#9-live-variables) are lighter.** A page only gets what changed, and not the whole list again.

### New tools

- **[`naga test`](tools.md#tests)** runs the tests that you write next to your code: `test "adds" { assert add(1, 2) == 3 }`.
- **[`naga watch`](tools.md#watch)** starts your program again each time you save, and the page follows.
- **[`naga editor`](tools.md#your-editor)** puts Naga in VS Code: colours, mistakes at the exact spot, one-click fixes, and buttons to run and test.

### New in the language

- **[Funcs that are nice to call](learn.md#6-funcs-that-are-nice-to-call):** first values, inputs by name (`greet("Ana", word="Yo")`), and small funcs like `x => x * 2`.
- **Sorting with a key:** `sorted(people, key=p => p["age"])`. It works for `max` and `min` too.
- **Numbers that look right:** `f"{price:.2f}"`.
- **[`match` and `finally`](learn.md#match-and-always-tidying-up)**, `**` for powers, and sets like `{1, 2, 3}`.

The [example shop](https://github.com/PyMite6941/Naga/blob/main/examples/shop.naga) uses pages, live variables and a cart in about 40 lines.

## 0.8.0

- `func frontend() { }` and `func backend() { }` are the two parts of a program.
- [Mistakes](errors.md) show the exact spot, all at once, with a fix and a code to learn more.
- `naga check`, `naga fix` and `naga explain`.

Older versions are on [GitHub](https://github.com/PyMite6941/Naga/releases).
