# Learn Naga in 10 minutes

Naga has the braces of JavaScript and the logic of Python. If you know either one, you can already read most of it.

## 1. Your first program

Save this as `hello.naga`:

```naga
client fn main() {
    show("Hello!")
}
```

Run `naga run hello.naga` and open the address it prints. `main` is where every program starts.

## 2. Two kinds of function

This is the one new idea in Naga.

- A **`client fn`** runs in the browser. It can show things on the page.
- A **`server fn`** runs in Python on the server. It can use files and Python packages.

A client fn can call a server fn like any other function. Naga sends the request and waits for the answer.

```naga
import python random

server fn roll(sides) {
    return random.randint(1, sides)
}

client fn main() {
    show("You rolled " + str(roll(6)))
}
```

You don't write routes, `fetch`, JSON or `await`.

## 3. What you already know

| | Python | JavaScript | Naga |
|---|---|---|---|
| Make a variable | `x = 1` | `let x = 1` | `let x = 1` |
| Change it | `x += 1` | `x += 1` | `x += 1` |
| Function | `def add(a, b):` | `function add(a, b) {` | `server fn add(a, b) {` |
| If | `if x > 1:` | `if (x > 1) {` | `if x > 1 {` |
| Else if | `elif` | `else if` | `elif` or `else if` |
| Loop over a list | `for x in xs:` | `for (const x of xs) {` | `for x in xs {` |
| Count | `for i in range(5):` | `for (let i = 0; i < 5; i++) {` | `for i in range(5) {` |
| Not, and, or | `not a and b` | `!a && b` | `not a and b` |
| Equal | `==` | `===` | `==` |
| True, false, nothing | `True` `False` `None` | `true` `false` `null` | `true` `false` `null` |
| Add to a list | `xs.append(1)` | `xs.push(1)` | `push(xs, 1)` |
| Length | `len(xs)` | `xs.length` | `len(xs)` |
| Last item | `xs[-1]` | `xs[xs.length - 1]` | `xs[-1]` |
| Part of a list | `xs[1:3]` | `xs.slice(1, 3)` | `xs[1:3]` |
| Is it in there? | `x in xs` | `xs.includes(x)` | `x in xs` |
| Dictionary | `{"a": 1}` | `{a: 1}` | `{"a": 1}` |
| Read from it | `d["a"]` | `d.a` | `d["a"]` |
| Divide and round down | `7 // 2` | `Math.floor(7 / 2)` | `7 // 2` |
| Comment | `# hi` | `// hi` | `# hi` |

If you type the old way by habit, the error tells you the Naga way:

```
error on line 3: use 'and' instead of '&&'.
```

## 4. Coming from Python

- Blocks use `{ }`. Indentation is up to you.
- New variables need `let`, and they only exist inside their own block.
- Join text with `+` and `str`: `"Age: " + str(age)`.
- Python packages work in a server fn: `import python math`. Python's own functions do too:

```naga
import python builtins

server fn biggest(scores) {
    return builtins.max(scores)
}

client fn main() {
    show(biggest([3, 9, 4]))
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
- No `async` or `await`. Naga always waits for you.
- npm packages work in a client fn: `import js "canvas-confetti" as confetti`. So do the browser's own functions:

```naga
import js "js:globals" as web

client fn main() {
    show(web.Math.max(3, 9))
    web.document.title = "My page"
}
```

## 6. Buttons and boxes

```naga
client fn main() {
    let box = input("Your name")
    button("Say hi", greet, box)
}

client fn greet(box) {
    show("Hi " + value(box) + "!")
}
```

Anything after the function's name in `button` is given to that function when it's clicked.
`examples/todo.naga` is a full app: a to-do list that saves on the server.

## 7. All the built-in functions

| Name | Where | Does |
|---|---|---|
| `show(x)` | client | adds text to the page |
| `button(text, fn, values...)` | client | adds a button that runs a client fn |
| `input(label)` | client | adds a text box |
| `value(box)` | client | reads a text box |
| `clear()` | client | empties the page |
| `print(x)` | server | prints in the terminal |
| `len(x)` | both | length of text, a list or a dictionary |
| `str(x)` | both | turns anything into text |
| `range(n)`, `range(start, stop, step)` | both | a list of numbers |
| `push(list, x)` | both | adds to the end of a list |

## 8. Bring your old code

```
naga convert homework.py
naga convert script.js
```

This writes a `.naga` file next to the old one, which isn't changed. Anything Naga can't do yet is
listed with its line number, and nothing is saved until the whole file can be converted. Notes tell
you where the new program could act differently.
