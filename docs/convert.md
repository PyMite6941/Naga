---
title: Convert
description: Turn Python and JavaScript files into Naga
---

# Convert your old code

```
naga convert homework.py
naga convert script.js
```

This writes a `.naga` file next to the old one, which isn't changed. Converting is the one command that needs [Python](https://python.org).

- A Python script becomes a terminal program.
- A JavaScript file becomes a page.
- Comments come along.

## What you can count on

Naga never changes what your code does without telling you. Every line is either converted, converted with a **note** about what's different, or **refused** with its line number. If anything is refused, nothing is saved.

Each feature is tested by running a program before and after, and comparing the answers.

## What works

| | Python | JavaScript |
|---|---|---|
| Functions, loops, if | yes | yes |
| Default and named arguments | yes | defaults |
| Named arguments for packages, like `indent=2` | yes | - |
| Colours for the terminal, like `\033[31m` | yes, as `\[red]` | - |
| Comprehensions, `a if b else c` | yes | `b ? a : c` |
| `max`, `sorted`, `enumerate`, `input` and so on | yes | - |
| `map`, `filter`, `reduce` and friends | - | yes |
| f-strings, template text | yes | yes |
| `try`, `raise`, `throw`, `assert` | yes, with one `except` | yes |
| Shared variables, `global` | yes | yes |
| Packages | yes | yes, with `import name from` |
| `switch` | - | yes, if every case ends with `break` or `return` |

## What doesn't work yet

Classes, `with`, `lambda`, `match` with patterns, functions inside functions, `yield`, regular expressions written like `/this/`, and unpacking with `...`.
