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

Each part has its own names, so both can have a `total`. The frontend only sees the backend's funcs and its [live variables](#9-live-variables).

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
| A value if you leave it out | `def f(a, b=1):` | `function f(a, b = 1) {` | `func f(a, b=1) {` |
| Give a value by name | `f(1, b=2)` | | `f(1, b=2)` |
| A small function | `lambda x: x * 2` | `x => x * 2` | `x => x * 2` |
| Two digits | `f"{x:.2f}"` | `x.toFixed(2)` | `f"{x:.2f}"` |
| Pick from many | `match x:` `case 1:` | `switch (x) {` `case 1:` | `match x {` `case 1 { }` |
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
| A variable as the key | `{key: 1}` | `{[key]: 1}` | `{key: 1}` |
| Set | `{1, 2}` | `new Set([1, 2])` | `{1, 2}` |
| To the power of | `2 ** 8` | `2 ** 8` | `2 ** 8` |
| Read from it | `d["a"]` | `d.a` | `d["a"]` |
| Divide and round down | `7 // 2` | `Math.floor(7 / 2)` | `7 // 2` |
| Sort by something | `sorted(xs, key=age)` | `xs.sort((a, b) => a.age - b.age)` | `sorted(xs, key=age)` |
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
- `f"Age: {age}"` works, and so do the most used formats: `{price:.2f}`, `{big:,}`, `{part:.0%}` and `{name:>10}`.
- `func add(x, to=[])` makes a new list each time. In Python, all calls share one.
- Instead of `lambda x: x * 2`, write `x => x * 2`.
- `max`, `sum`, `sorted`, `enumerate`, `zip` and more [are built in](#15-all-the-built-in-functions). Text, lists and dictionaries have the functions you know, like `.split()`, `.append()` and `.items()`, on the page too.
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
  - `{name: 1}` uses what's *in* `name` as the key. For a key called name, write `{"name": 1}`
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

## 6. Funcs that are nice to call

An input with a value after `=` can be left out. Values can also be given by name, in any order:

```naga
func greet(name, word="Hello", loud=false) {
    let text = f"{word} {name}!"
    return text.upper() if loud else text
}

print(greet("Ana"))
print(greet("Bo", loud=true))
print(greet(word="Bye", name="Cy"))
```

`x => x * 2` is a small func without a name. It takes `x` and gives back `x * 2`. That's handy when something wants a func:

```naga
let people = [{"name": "Ana", "age": 31}, {"name": "Bo", "age": 7}]

let youngest = min(people, key=p => p["age"])
print(youngest["name"])

for p in sorted(people, key=p => p["age"], reverse=true) {
    print(f"{p['name']:<8}{p['age']:>3}")
}
```

`key` says what to sort by: here, the age of each person. In the last line, `:<8` fills up the name to 8 characters, and `:>3` puts the age on the right of 3.

### match, and always tidying up

`match` picks one of many. `finally` runs at the end, whether it worked or not:

```naga
func kind(day) {
    match day {
        case "sat", "sun" { return "weekend" }
        case "fri" { return "almost" }
        else { return "work" }
    }
}

try {
    print(kind("sun"))
} catch problem {
    print("Oh no: " + problem)
} finally {
    print("done")
}
```

There's no `break` at the end of a case, because only one case runs.

## 7. Buttons and boxes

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

## 8. Variables that funcs share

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

A variable in the frontend is new for every visitor. One in the backend is shared by all of them, and starts again when the program does. The other part can't see it, so give it back from a func, like `visit` does. Use a [database](libraries.md#database) for things that have to last.

### One for each visitor

Write `private` in front, and every visitor has their own. This is how a shopping cart works:

```naga
func backend() {
    private live let cart = []

    func add(thing: str) { cart.append(thing) }
}

func frontend() {
    button("Add tea", add, "Tea")
    live { show(f"In your cart: {len(cart)}") }
}
```

Open it in two different browsers, and each one has a cart of its own. A visitor is one browser, not a person: it's remembered with a cookie, until it stays away for 24 hours or the program stops. For people who log in, use [accounts](libraries.md#accounts).

`private let` works for things that the page shouldn't show, and `private live let` for things that it should. (`private` alone on a line means [something else](ai.md): then nothing leaves your computer.)

## 9. Live variables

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

Only what changed is sent. If someone adds one message to a chat with 5,000 of them, every page gets that one message, and not the whole list again.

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

## 10. More pages

Give `frontend` an address, and it's another page:

```naga
func backend() {
    live let visits = 0

    func visit() { visits += 1 }
}

func frontend() {
    visit()
    <h1>Home</h1>
    <a href="/about">About us</a>
}

func frontend("/about") {
    <h1>About us</h1>
    live { show(f"Our home page was opened {visits} times") }
    <a href="/">Home</a>
}
```

- `func frontend()` without an address is the first page, `/`. Every program with pages needs that one.
- **Every address is one page.** Two pages with `"/about"` is a mistake, and Naga shows you where the other one is.
- An address has small letters, digits, `-` and `_`, like `"/shop/new-books"`. If someone types `/About` or `/about/`, they still get to `/about`.
- All pages share one backend. Each page has its own names, so both can have a func called `draw`. Something for every page goes outside the parts, like `client func menu() { }`.
- Going to another page starts that page from the beginning. So what has to stay, like a cart, goes in the backend.

[shop.naga](https://github.com/PyMite6941/Naga/blob/main/examples/shop.naga) has two pages and a cart.

## 11. Classes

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

## 12. When things go wrong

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

`n: num` is a **type**. Anything else gives an error. The types are `num`, `str`, `bool`, `list`, `dict` and `set`, and you can leave them out.

## 13. Test your code

A test says what should be true. Write it next to your code, and run all of them with `naga test`:

```naga
func price(amount, each) {
    if amount >= 10 { return amount * each * 0.9 }
    return amount * each
}

print(price(3, 2))

test "10 or more is cheaper" {
    assert price(3, 2) == 6
    assert price(10, 2) == 18
}
```

`assert` does nothing if it's true. If it isn't, it shows you both sides. [Test, watch and your editor](tools.md) has more.

## 14. Try things in the shell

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

## 15. All the built-in functions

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
| `max(list)`, `min(list)`, `max(a, b)` | both | the biggest or smallest. `max(people, key=age)` asks the func `age` about each one |
| `sum(list)` | both | adds numbers |
| `sorted(x)`, `reversed(x)`, `list(x)` | both | a new list. `sorted(x, key=func, reverse=true)` sorts by what the func gives back |
| `set(x)` | both | a set: every value once. `set()` is an empty one |
| `enumerate(x)`, `zip(a, b)` | both | pairs for a loop: `for i, name in enumerate(names) { }` |
| `any(list)`, `all(list)` | both | is one of them true, are all of them? |

You can still use the last eight rows as names of your own, like `let sum = 0`.

## 16. Give it to someone

```
naga build hello.naga
```

This makes one file in the `build` folder, with everything in it. Whoever gets it doesn't need Naga. A program with a page opens as a [window](windows.md) of its own. It works on the same kind of computer as yours: a Windows one makes programs for Windows. Your source code is inside, so don't put passwords in it.

## Next

- [Test, watch and your editor](tools.md): make changes quicker, and find mistakes sooner
- [Tags and colours](tags.md): HTML inside Naga
- [Data science](data.md) with pandas and matplotlib
- [Build an app](ui.md) with tables, charts and tabs
- [Libraries](libraries.md): AI, accounts, a database, files and internet
- [Packages](packages.md): everything on PyPI and npm
- [Convert](convert.md) your old Python and JavaScript
- [Go online](online.md)
