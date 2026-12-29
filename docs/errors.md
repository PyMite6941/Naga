---
title: Errors
description: How Naga shows mistakes, and the commands that find and fix them
---

# Errors

Everyone makes mistakes, so a big part of a language is how it tells you about them. Naga's errors work like the ones from Rust: they show the exact spot, say what's wrong, and say how to fix it.

## Before your program runs

```
error[N201]: 'nmaes' doesn't exist here
 --> app.naga:5:16
   |
 5 |         return nmaes[number]
   |                ^^^^^ did you mean 'names'?
   |
   fix: write it like this
 5 |         return names[number]
   |                ~~~~~

error[N401]: 'find' needs 1 argument, but got 0
  --> app.naga:15:14
    |
  4 |     func find(number: num) {
    |          ---- made here
...
 15 |         show(find())
    |              ^^^^^^ this gives it 0
    |

app.naga has 2 errors.
To learn more: naga explain N201
```

- `app.naga:5:16` is line 5, the 16th character. In many terminals you can click on it.
- `^^^` is under the mistake, and `---` under other places that have to do with it.
- You see all the mistakes that Naga can find, not only the first one.
- A program with a mistake never starts, so nothing happens halfway.

## While it runs

Some mistakes only show up with real values. Then you also get what was in the variables on that line, and how the program got there:

```
error: key not found: pie
 --> shop.naga:5, in total
   |
 5 |     for thing in order { sum += prices[thing] }
   |                                 ^^^^^^^^^^^^^
   |
   thing = "pie"
   order = ["tea", "pie"]
   sum = 3
   prices = {"tea": 3, "cake": 5}
   called from shop.naga:10, in backend  print(total(["tea", "pie"]))
```

For an app with a page, this is in the terminal. The page itself only says `Error: key not found: pie (line 17)`.

- A variable with a name like `password` or `key` is shown as `(hidden)`.
- Visitors never see your code or your variables. With `--online`, the terminal doesn't show variables either.
- `try { } catch problem { }` still gets only the message. [Learn](learn.md#12-when-things-go-wrong) has an example.

## Commands

| Command | Does |
|---|---|
| `naga check` | finds mistakes without running anything. It also warns about things that are never used, or never run |
| `naga fix` | repairs what has only one right answer, like `===`, `&&`, `;`, `True` or `def` |
| `naga explain N201` | explains a mistake, with a wrong and a right example. Without a code, it lists all of them |
| `naga check --json app.naga` | gives the mistakes to an editor or another program |
| `naga test` | runs your [tests](tools.md#tests), and shows what isn't true |

[In VS Code](tools.md#your-editor), you see the mistakes in the file itself, and one click fixes the clear ones.

`naga fix` never guesses. A misspelled name is only shown, because Naga can't be sure what you meant.

## If you know another language

Naga knows what you probably meant:

| You write | Naga says |
|---|---|
| `===`, `&&`, `!x`, `x++` | use `==`, `and`, `not`, `+= 1` |
| `const`, `var`, `function`, `def` | use `let` or `func` |
| `None`, `True`, `undefined` | use `null`, `true` |
| `xs.length`, `xs.push(1)` | use `len(x)`, `.append(x)` |
| `if x = 1 {` | use `==` |
| `import numpy as np` | say where it comes from: `import python numpy` |
| `import x from "y"` | `import js "y" as x` |
| `func main() { }` | call it `func frontend()` or `func backend()` |
