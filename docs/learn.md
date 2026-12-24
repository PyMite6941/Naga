---
title: Learn
description: Learn Naga in 10 minutes, with Python and JavaScript side by side
---

# Learn Naga in 10 minutes

Naga has the braces of JavaScript and the logic of Python. If you know either one, you can already read most of it.

## 1. Your first program

Save this as `hello.naga`:

```naga
let name = "Ana"
show(f"Hello {name}!")
```

Run `naga hello.naga` and open the address it prints. `show` puts something on a page. With `print` instead, it's a program for the terminal:

```naga
let name = input("What's your name? ")
print(f"Hello {name}!")
```

For a small program, that's all there is: the code runs from top to bottom, and `func` makes a function.

```naga
func double(x) { return x * 2 }

for i in range(3) { print(i, double(i)) }
```

## 2. The frontend and the backend

This is the one new idea in Naga. A web app has two parts, and you write each one in its own block:

- **`func frontend() { }`** runs in the browser. It can show things on the page, and use npm packages.
- **`func backend() { }`** runs on the server. It can use files, passwords, AI and Python packages.

A program with a page *and* a server needs both. The frontend can call any func in the backend, like any other function. Naga sends the request and waits for the answer.

```naga
import python random

func backend() {
    func roll(sides) {
        return random.randint(1, sides)
    }
}

func frontend() {
    show("You rolled " + str(roll(6)))
}
```

You don't write routes, `fetch`, JSON or `await`. A backend func also works as a value, so `button("Roll", roll, 6)` runs it on the server at each click.

Each part has its own names, so both can have a `total`. The frontend only sees the backend's funcs and its [live variables](#8-live-variables).

What happens when:

1. The code in `backend` runs once, from top to bottom, when the program starts.
2. The code in `frontend` runs each time someone opens the page.
3. The funcs inside them only run when something calls them.

A program with only one part is fine too. Only a `frontend` is a page, and only a `backend` is a program for the terminal. Without either, like in step 1, Naga sees which one it is by what the code uses.

## 3. What you already know

| | Python | JavaScript | Naga |
|---|---|---|---|
| Make a variable | `x = 1` | `let x = 1` | `let x = 1` |
| Change it | `x += 1` | `x += 1` | `x += 1` |
| Function | `def add(a, b):` | `function add(a, b) {` | `func add(a, b) {` |
| Text with values | `f"Hi {name}"` | `` `Hi ${name}` `` | both work |
| If | `if x > 1:` | `if (x > 1) {` | `if x > 1 {` |
| Else if | `elif` | `else if` | `elif` or `else if` |
| Loop over a list | `for x in xs:` | `for (const x of xs) {` | `for x in xs {` |
| Count | `for i in range(5):` | `for (let i = 0; i < 5; i++) {` | `for i in range(5) {` |
| Not, and, or | `not a and b` | `!a && b` | `not a and b` |
| Equal | `==` | `===` | `==` |
| True, false, nothing | `True` `False` `None` | `true` `false` `null` | `true` `false` `null` |
| One or the other | `1 if x else 2` | `x ? 1 : 2` | `1 if x else 2` |
| Change every item | `[x * 2 for x in xs]` | `xs.map(x => x * 2)` | `[x * 2 for x in xs]` |
| Keep some items | `[x for x in xs if x > 1]` | `xs.filter(x => x > 1)` | `[x for x in xs if x > 1]` |
| Keys and values | `for k, v in d.items():` | `for (const [k, v] of Object.entries(d)) {` | `for k, v in d.items() {` |
| Swap | `a, b = b, a` | `[a, b] = [b, a]` | `a, b = b, a` |
| Text to number | `int("4")` | `Number("4")` | `int("4")` |
| Add to a list | `xs.append(1)` | `xs.push(1)` | `xs.append(1)` or `push(xs, 1)` |
| Length | `len(xs)` | `xs.length` | `len(xs)` |
| Last item | `xs[-1]` | `xs[xs.length - 1]` | `xs[-1]` |
| Part of a list | `xs[1:3]` | `xs.slice(1, 3)` | `xs[1:3]` |
| Is it in there? | `x in xs` | `xs.includes(x)` | `x in xs` |
| Dictionary | `{"a": 1}` | `{a: 1}` | `{"a": 1}` |
| Read from it | `d["a"]` | `d.a` | `d["a"]` |
| Divide and round down | `7 // 2` | `Math.floor(7 / 2)` | `7 // 2` |
| Catch an error | `try:` `except Exception as e:` | `try {` `} catch (e) {` | `try {` `} catch e {` |
| Make an error | `raise ValueError("no")` | `throw new Error("no")` | `fail("no")` |
| Comment | `# hi` | `// hi` | `# hi` |

If you type the old way by habit, the error tells you the Naga way:

```
error on line 3: use 'and' instead of '&&'.
```

## 4. Coming from Python

- Blocks use `{ }`. Indentation is up to you.
- New variables need `let`, and they only exist inside their own block.
- `f"Age: {age}"` works. For fewer digits, write `{round(age, 2)}` instead of `{age:.2f}`.
- `max`, `sum`, `sorted`, `enumerate`, `zip` and more [are built in](#12-all-the-built-in-functions). Text, lists and dictionaries have the functions you know, like `.split()`, `.append()` and `.items()`, on the page too.
- Python packages work in the backend: `import python math`. So do the rest of Python's own functions:

```naga
import python builtins

func backend() {
    func in_binary(n) {
        return builtins.bin(n)
    }
}

func frontend() {
    show(in_binary(10))
}
```

## 5. Coming from JavaScript

- No `( )` around conditions, and no semicolons.
- Naga follows Python where the two disagree:
  - `[]` and `{}` count as **false**
  - `-1 % 5` is `4`
  - `==` is strict, and compares what's inside lists and dictionaries
  - `"a" + 1` is an error. Use `str(1)`
  - `xs[99]` is an error, not `undefined`
- Lists and text have Python's functions: `.append(x)`, `.upper()`, `len(xs)`. `.sort()` puts numbers in order of size.
- No `async` or `await`. Naga always waits for you.
- npm packages work in the frontend: `import js "canvas-confetti" as confetti`. So do the browser's own functions:

```naga
import js "js:globals" as web

func frontend() {
    show(web.Math.max(3, 9))
    web.document.title = "My page"
}
```

## 6. Buttons and boxes

```naga
func frontend() {
    let box = input("Your name")
    button("Say hi", greet, box)

    func greet(box) {
        show("Hi " + value(box) + "!")
    }
}
```

Anything after the function's name in `button` is given to that function when it's clicked.
[todo.naga](https://github.com/PyMite6941/Naga/blob/main/examples/todo.naga) is a full app: a to-do list that saves on the server.

HTML works too, right in the code, and so do colours in text:

```naga
func frontend() {
    let name = "Ann"
    <p>Hi <b>{name}</b>! <button onclick={bye(name)}>Leave</button></p>

    func bye(name) { show("\[red]Bye " + name + "\[\red]") }
}
```

[Tags and colours](tags.md) has the rest.

## 7. Variables that funcs share

A `let` directly in `backend` or `frontend` can be used by every func in that part.

```naga
func backend() {
    let visits = 0

    func visit() {
        visits += 1
        return visits
    }
}

func frontend() {
    show("Visit number " + str(visit()))
}
```

A variable in the frontend is new for every visitor. One in the backend is shared by all of them, and starts again when the program does. The other part can't see it, so give it back from a func, like `visit` does. Use [files](libraries.md#files) for things that have to last.

## 8. Live variables

This is something neither Python nor JavaScript has. A `live let` is kept on the server, and every open page sees it change by itself:

```naga
func backend() {
    live let votes = 0
    live let seconds = 0

    every 1 { seconds += 1 }

    func vote() { votes += 1 }
}

func frontend() {
    button("Vote", vote_now)
    live {
        show("Votes: " + str(votes))
        show("Open for " + str(seconds) + " seconds")
    }

    func vote_now() { vote() }
}
```

- `live let` makes the variable. Only the backend can change it, and the page reads it like any other variable.
- `live { }` is a part of the page that's drawn again each time a live variable changes. Without it, `show` runs once.
- `saved let` is a live variable that's still there after you stop the program. It's kept in a file next to it, like `app.saved.json`.
- `every 5 { }` runs again and again, 5 seconds after it was last done. In the backend it's work in the background, and in the frontend it's work in the page.

Everyone who opens the page can read the live variables that the page uses, so keep secrets in a normal `let`. Put boxes from `input` outside `live { }`, or they're emptied each time it's drawn.

### One value at a time

`yield` gives back a value and then goes on, so the page can use each one as soon as it's there:

```naga
import naga time

func backend() {
    func count(to: num) {
        for i in range(to) {
            yield i
            time.sleep(1)
        }
    }
}

func frontend() {
    let line = show("Ready?")
    for number in count(5) { line.textContent = str(number) }
}
```

A function with `yield` only works in a `for` loop. When the loop stops early, or the visitor leaves, the function stops too. `show` gives back the line it made, so you can change its text later.

## 9. Classes

```naga
class Cat {
    let name
    let lives = 9

    func say() { return self.name + " has " + str(self.lives) + " lives" }
}

func frontend() {
    let cat = Cat("Tom")
    cat.lives -= 1
    show(cat.say())
}
```

[Objects](objects.md) has the rest: `init`, `extends`, objects that go to the server and back, and objects that draw themselves.

## 10. When things go wrong

```naga
func backend() {
    func half(n: num) {
        if n < 0 { fail("only positive numbers") }
        return n / 2
    }
}

func frontend() {
    try {
        show(half(-4))
    } catch problem {
        show("Sorry: " + problem)
    }
}
```

`fail` stops with a message, and `catch` gets that message as text, even from the server.

When nothing catches a mistake, Naga shows the line, what was in the variables and how the program got there. `naga check` finds many mistakes before you run anything. [Errors](errors.md) has more.

`n: num` is a **type**. Anything else gives an error. The types are `num`, `str`, `bool`, `list` and `dict`, and you can leave them out.

## 11. Try things in the shell

Type `naga` on its own:

```
naga> let name = "Ana"
naga> "Hi " + name
"Hi Ana"
naga> func double(x) { return x * 2 }
naga> double(21)
42
```

It's for the backend, because there's no page. `help` shows what it can do.

## 12. All the built-in functions

| Name | Where | Does |
|---|---|---|
| `show(x, ...)` | frontend | adds text, or an object that draws itself, to the page |
| `button(text, func, values...)` | frontend | adds a button that runs a func |
| `input(label)` | frontend | adds a text box |
| `input(question)` | terminal | asks in the terminal, and gives back the answer |
| `value(box)` | frontend | reads a text box |
| `clear()` | frontend | empties the page |
| `fail(message)` | both | stops with an error |
| `print(x, ...)` | backend | prints in the terminal |
| `len(x)` | both | length of text, a list or a dictionary |
| `str(x)` | both | turns anything into text |
| `range(n)`, `range(start, stop, step)` | both | a list of numbers |
| `push(list, x)` | both | adds to the end of a list |
| `int(x)`, `float(x)` | both | text to a number. `int` also cuts off the part behind the point |
| `round(x)`, `round(x, digits)`, `abs(x)` | both | like in Python, so `round(2.5)` is 2 and `round(1234, -2)` is 1200 |
| `max(list)`, `min(list)`, `max(a, b)` | both | the biggest or smallest |
| `sum(list)` | both | adds numbers |
| `sorted(x)`, `reversed(x)`, `list(x)` | both | a new list |
| `enumerate(x)`, `zip(a, b)` | both | pairs for a loop: `for i, name in enumerate(names) { }` |
| `any(list)`, `all(list)` | both | is one of them true, are all of them? |

You can still use the last seven rows as names of your own, like `let sum = 0`.

## 13. Give it to someone

```
naga build hello.naga
```

This makes one file in the `build` folder, with everything in it. Whoever gets it doesn't need Naga. A program with a page opens as a [window](windows.md) of its own. It works on the same kind of computer as yours: a Windows one makes programs for Windows. Your source code is inside, so don't put passwords in it.

## Next

- [Tags and colours](tags.md): HTML inside Naga
- [Data science](data.md) with pandas and matplotlib
- [Build an app](ui.md) with tables, charts and tabs
- [Libraries](libraries.md): AI, accounts, files and internet
- [Packages](packages.md): everything on PyPI and npm
- [Convert](convert.md) your old Python and JavaScript
- [Go online](online.md)
