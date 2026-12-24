# The Naga rulebook

How the language and its compiler work. If the code and this file disagree, decide which is right and fix the other.
Change this file first when you change the language.

```
app.naga
    |
  lexer.py          text   -> tokens
  parser.py         tokens -> tree
  link.py           adds the libraries it imports
  checker.py        finds mistakes in the tree
    |
    +-- write_python.py + runtime/helpers.py, server.py -> build/app/server.py   (every server fn)
    +-- write_js.py     + runtime/helpers.js, page.js   -> build/app/client.js   (every client fn)

app.py -> Python's ast  -> convert/from_python.py --+
app.js -> js_parser.py  -> convert/from_js.py    ---+--> tree -> format.py -> app.naga
```

The compiler only uses Python's standard library. It stops at the first mistake and gives its line.

# The language

## Tokens

| Kind | Looks like |
|---|---|
| `num` | `12`, `3.5` (a minus sign is a separate token) |
| `str` | `"text"` or `'text'`, with `\"` `\'` `\\` `\n` `\t` allowed inside |
| `open`, `str`, `shut` | text with values: `f"a {x}"`, `f'a {x}'` or `` `a ${x}` ``. Between the open and the shut are its pieces, and `{` value `}` |
| `name` | a letter or `_`, then letters, digits or `_` |
| `keyword` | `import python js as server client fn let return yield if elif else while for in break continue try catch and or not true false null` |
| `symbol` | `== != <= >= += -= *= /= // + - * / % < > = ( ) { } [ ] , . :` |
| `tag`, `attr`, `tagend`, `words`, `close` | the parts of `<p class="a">text</p>`: `p`, `class`, `>` or `/>`, `text`, `p` |
| comment | `#` to the end of the line (thrown away, but the converters keep them) |

**Text with values.** In `f" "`, `{{` and `}}` are normal braces. Text in `` ` ` `` can have more than one line, and `` \` `` and `\$`
are allowed. The parser turns `f"hi {name}"` into `"hi " + str(name)`, so nothing after it knows the difference. A format like `{x:.2f}`
is refused, with a hint to use `round`.

**Colours.** `\[red]` and `\[\red]` in a text become what a terminal understands (`ESC[31m` and `ESC[39m`), so from
there on it's normal text that can be joined, sent and saved. Closing goes back to the colour around it, if that's in the
same text. `markup.py` and `markup.go` have the names. `print` leaves the codes out when nobody is looking at a terminal,
and the page turns them into `<span>`s with a style from its own fixed list.

**Tags.** A `<` with a letter right after it starts a tag, unless there's a value in front of it, because then it compares:
`a <b`. From there until the tag is closed, the lexer reads text, and only `{ }` has Naga code in it.

- Every tag has to be closed. The lexer checks that, so the parser doesn't have to.
- New lines and the spaces around them become one space, or nothing at the start and end, like in JSX.
- `&lt; &gt; &amp; &quot; &apos; &nbsp;` are the only entities. The text of `<style>` is kept as it is.

## Grammar

`*` means zero or more, `?` means optional, `|` means or. Lists can end with an extra comma.

```
program    = ("private" | import | shared | every | function | class | statement)*
import     = "import" "python" name ("." name)* ("as" name)?
           | "import" "js" str "as" name
           | "import" "naga" name ("as" name)?
shared     = ("server" | "client" | "live" | "saved") "let" name "=" expr
every      = ("server" | "client")? "every" num block
function   = ("server" | "client")? "fn" name "(" parameters? ")" block
class      = ("server" | "client")? "class" name ("extends" name ("." name)?)? "{" (field | method)* "}"
field      = "let" name ("=" expr)?
method     = "fn" name "(" parameters? ")" block
parameters = name (":" type)? ("," name (":" type)?)*
type       = "num" | "str" | "bool" | "list" | "dict"
block      = "{" statement* "}"

statement  = "let" names "=" several
           | "return" several?
           | "yield" expr
           | "if" expr block (("elif" | "else" "if") expr block)* ("else" block)?
           | "while" expr block
           | "for" names "in" expr block
           | "try" block "catch" name? block
           | "break" | "continue"
           | target ("=" | "+=" | "-=" | "*=" | "/=") expr
           | target ("," target)+ "=" several
           | expr
names      = name ("," name)*
several    = expr ("," expr)*
target     = name | expr "[" expr "]" | expr "." word

expr       = or ("if" or "else" expr)?
or         = and ("or" and)*
and        = not ("and" not)*
not        = "not" not | compare
compare    = add (("==" | "!=" | "<" | ">" | "<=" | ">=" | "in" | "not" "in") add)?
add        = multiply (("+" | "-") multiply)*
multiply   = minus (("*" | "/" | "//" | "%") minus)*
minus      = "-" minus | postfix
postfix    = atom ( "(" arguments? ")" | "[" expr "]" | "[" expr? ":" expr? "]" | "." word )*
atom       = num | str | "true" | "false" | "null" | name
           | "(" expr ")" | "[" values? "]" | "{" pairs? "}" | tag | text
           | "[" expr "for" names "in" or ("if" or)? "]"
text       = open (str | "{" expr "}")* shut
arguments  = values | (values ",")? name "=" expr ("," name "=" expr)*
tag        = "<" what attribute* ("/>" | ">" (words | "{" expr "}" | tag)* "</" what ">")
attribute  = word ("=" (str | "{" expr "}"))?
pairs      = str ":" expr ("," str ":" expr)*
```

**The new line rule.** There are no semicolons. A symbol that continues an expression has to be on the same line as
what came before it, unless it's inside `( )`, `[ ]` or a dictionary. So `let a = b` followed by `(c)` on the next line
is two statements. The value after `return` starts on the same line. `n += 1 if n > 5 { break }` is two statements as well,
because `if` only belongs to the value when `else` comes after the condition.

**Code outside functions** becomes `main`, in the order it's written. If the program has a `main`, it's a mistake (only `main()` is
fine). A `let` out there that a function uses becomes a shared variable, and gets its value when that line runs. Any other one
belongs to `main`.

**A `fn` or `every` without a side** runs where `main` runs. Without a `main` that says so, the program has a page if something in it is
a `client`, or if this code uses `show`, `button`, `value`, `clear`, a tag, a live block, a js import or the `ui` or `window` library.
Otherwise it's a terminal program. A library has to write the side.

**More than one name.** `let a, b = pair` becomes a hidden `let parts.1 = .parts(pair, 2)`, and one `let` for each name. A loop and
`a, b = b, a` work the same way. The values are all worked out before anything changes. A wrong amount is an error.

## The tree

Every node is a tuple: its kind, its line, then its parts.

| Node | Parts |
|---|---|
| `program` | imports, functions, shared variables, classes |
| `import_python`, `import_js`, `import_naga` | package, name |
| `shared` | side, name, value |
| `fn` | side, name, parameters, body |
| `class` | side (`both` without a word), name, what it extends or None, fields, methods |
| `field` | name, value or None |
| `let` | name, value |
| `assign` | target, value |
| `return` | value or None |
| `yield` | value |
| `private` | nothing (it's in the list of imports) |
| `if` | condition, yes, no (a list, or None) |
| `while` | condition, body |
| `for` | name, list, body |
| `try` | body, name or None, what to do after an error |
| `type` | name, type (goes at the start of the function) |
| `expr` | value |
| `break`, `continue`, `null` | nothing |
| `num`, `str`, `name`, `bool` | value |
| `list`, `dict` | items, or (key, value) pairs |
| `bin` | symbol, left, right (also `and`, `or`, `in`, and `+=` inside an `assign`) |
| `not`, `neg` | value |
| `call` | function, arguments |
| `named` | name, value (the last arguments of a call, and the attributes of a tag) |
| `tag` | name (or a `name` or `attr` node for a class), attributes, what's inside it |
| `pick` | condition, yes, no (`yes if condition else no`) |
| `comp` | value, names (one text, with spaces), list, condition or None |
| `handler` | a function, or a call that runs later (the value of `onclick` and the others) |
| `index` | box, key |
| `slice` | box, start or None, stop or None |
| `attr` | box, name |
| `mine` | value (only in private programs: checks that it's one of the program's own objects) |

## Names

- `let` creates a variable until the end of its block. It can't reuse a name that is still visible, including imports, functions and built-ins.
- `max min sum abs round sorted reversed enumerate zip int float list any all` are built-ins that a program can also use as its own names. The parser knows what exists at each place, and writes `.max` in the tree when the built-in is meant. They can only be called.
- Every name gets `_` added in the output (`class` becomes `class_`), so it can't clash with a Python or JavaScript word.
- `import js "js:globals" as web` gives the browser's own functions, like `import python builtins` does for Python's.
- npm packages come from esm.sh. Fix a version with `"pkg@1.2.3"`, so an update can't break the program.

## Server and client

| Code in | Python import | JS import | server fn | client fn |
|---|---|---|---|---|
| `server fn` | yes | **error** | yes | **error** |
| `client fn` | **error** | yes | yes, over the network | yes |

- Every program has a `main` with no parameters, written or made from the code outside functions. A `client fn main()` makes a page, and a `server fn main()` makes a terminal program.
- A `let` outside a function belongs to its side. It can only use the ones above it, and a `client let` can't call the server.
- Types are checked each time the function is called, so a server fn also checks what visitors send.
- Only numbers, strings, `true`/`false`, `null`, lists, dictionaries and objects of a class for both sides can cross the network. They are copied.
- Functions can be passed around inside their own side.

## Classes

- `class`, `extends`, `self` and `super` are only special in these places. They still work as names elsewhere.
- `server class` and `client class` stay on their side. Without a word, a class works on both, so it can only use its own values, the built-in functions that work on both sides, and other classes for both sides.
- `Dog(...)` makes an object. Without `init`, the values fill the fields in order, with the fields of the class above first. With `init`, each field gets its first value or `null`, and then `init` runs. First values are worked out again for each object.
- Every field is written at the top of the class. `self.typo` is a mistake while compiling, and `dog.typo` an error while running.
- `super.name(...)` calls the class above the one that it's written in. A method that replaces another one needs the same number of values, except `init`.
- `dog.say` without `( )` is a function that remembers its object, so it can be given to `button`.
- Objects are always true. Two objects are only equal if they're the same one. `str(dog)` is `Dog {"name": "Rex"}`, and objects inside it are only a name, because objects often know each other.
- A class can't be used as a value, and `yield` doesn't work in one.
- On the network and in a saved file, an object is `{"naga class": "Dog", "name": "Rex"}`. When it comes in, its fields are filled without `init`, extra ones are dropped and missing ones get their first value. An unknown class stays a dictionary. A visitor can send any values, so a server fn has to check them.
- Python packages can't get Naga's objects.

## Objects on the page

- An object with a `draw` method can be given to `show`. It gets one `<div>`, which has the names of its classes as its CSS classes.
- Every change to a field, and to a list or dictionary with `push`, `[ ] =` or `+=`, asks for one redraw, a moment later. So do the end of a button's fn, an `every`, and new live values.
- Then each object on the page is compared with how it looked the last time: its fields, everything inside those, the live variables and every `client let`. It's only drawn if something is different.
- `draw` can't change its own object, call a server fn, or have a live block.
- What's typed, the focus and the cursor's place are moved to the new elements.
- `.append()`, `.sort()` and the other functions that change a list or dictionary are noticed too.
- `naga/library/ui.naga` is written in Naga with these rules.

## Tags

- `<p>...</p>` is a value: a new element of the page. So it only works in client code. It has nothing to do with `show`, which puts it somewhere.
- Text and numbers in `{ }` become text, elements are moved there, objects with `draw` are drawn there, and lists are taken apart. `null`, `true` and `false` are nothing.
- An attribute that's `false` or `null` is left out, and `true` is empty. `value`, `checked` and `selected` are also set as properties.
- `onclick={f(x)}` runs `f(x)` at each click, and `onclick={f}` runs `f()`. A button is off while its fn runs. A form never loads the page again.
- A name with a capital letter or a dot is a class. The attributes fill its fields, or go to `init` by name. What's inside goes to `add`, one at a time.

## Live

- A `live let` belongs to the server. A client fn can read it, but a client fn that changes it is a mistake.
- `live block` is a statement in a client fn. It runs again each time a live variable changes, so it can't have `return` or another live block in it, or call a server fn.
- `every` becomes a function called `every.1`, `every.2` and so on. The dot means that no program can call it. It waits first, runs, and then waits again, so it never runs twice at the same time.
- `live` and `every` are only special in these places. They still work as names.
- Only live variables that a client fn uses are sent. After some code has run, the server compares their JSON, and sends it over `/live` (server-sent events) if it changed, at most 10 times a second. While no code runs, it does nothing. Only values that Python keeps are checked 10 times a second, because Python can change them by itself. The answer of a call has the newest values too, so a visitor always sees their own change.
- Each message has a version that only goes up, so an older message can't undo a newer one.
- In the page they're frozen, so changing a list inside one is a mistake and not a change that nobody else sees.

## Saved

- A `saved let` is a live let that's also kept in `app.saved.json`, next to the program. What's in the file wins over the first value in the code.
- It's written after each server fn, each `every`, and at the end, if something changed. An `every` that runs more often than each 5 seconds waits for those 5 seconds. The file is written next to the old one first, so a crash can't leave half a file.
- A file that can't be read stops the program, and is never replaced. Variables that this program doesn't know stay in the file.
- Only one copy of a program with saved variables can be open. Two would overwrite each other.

## Yield

- A server fn with `yield` can only be called as the list of a `for`, on both sides. So it's never a value, and nobody can forget to use it up.
- In the native version, the loop's body is a Go function that `yield` calls. In Python it's a normal generator. A mistake in the loop's body isn't a mistake in the function, so a `try` in the function can't catch it.
- `return` ends it, and can't have a value. `main` and `every` can't use `yield`.
- Over the network, each value is a line of JSON: `{"value": 1}`. The last line has no value, and has `error` or the newest `live` values if there are any. A missing last line is an error. When the visitor leaves, the next `yield` ends the function, and an answer from an AI is stopped right away.

## Private

`private` means that the program can't send anything to another computer. It's checked in three places:

1. **Before it runs.** No `import python`, no `import js`, and no `internet` library, also in your own libraries. In a client fn, only names from a fixed list, and names in the program's own classes, can come after a dot, because `box.ownerDocument` would lead to the whole browser.
2. **On the server.** Requests only go to this computer. They don't use a proxy, and don't follow a redirect. Paths like `\\computer\folder` are refused. `ai` ignores keys, only uses Ollama, and skips Ollama's models that run at a company. `--online` is refused.
3. **On the page.** The browser gets a `Content-Security-Policy` that only allows this program's own address.

What it can't promise: Ollama and the browser are other people's programs, and a folder that's synced (like OneDrive) sends its files by itself. The Python version refuses to run private programs, because it only does the first of the three.

# Python's logic on both sides

Where Python and JavaScript disagree, Naga does what Python does. The two exceptions are in bold.

| Code | Python | JavaScript | Naga |
|---|---|---|---|
| `if []` | false | true | false |
| `[] or "x"` | `"x"` | `[]` | `"x"` |
| `-1 % 5` | `4` | `-1` | `4` |
| `list[-1]` | last item | `undefined` | last item |
| `list[99]` | error | `undefined` | error |
| `"a" + 1` | error | `"a1"` | error |
| `1 / 0` | error | `Infinity` | error |
| `[1] == [1]` | true | false | true |
| `len("🎉")` | 1 | 2 | 1 |
| `[1] + [2]` | `[1, 2]` | `"12"` | `[1, 2]` |
| `str(4 / 2)` | `2.0` | `2` | **`2`** |
| `true == 1` | true | false | **`false`** |

`a + b` becomes `_add(a, b)` on both sides. `helpers.py` and `helpers.js` have to match, including the error messages:
`tests/test_07_same_answer.py` runs every rule in both.

Text, lists and dictionaries have Python's functions on both sides: `.upper()`, `.split(",")`, `.append(x)`, `.sort()`, `.items()`.
On the page, `_run` in `helpers.js` looks there first. A name that Python doesn't have, or a call that's given a JavaScript function or
pattern, goes to JavaScript's own, so `xs.map(double)` works there.

`round` goes to the even number when it's exactly in the middle, like in Python: `round(2.5)` is 2. `int` and `float` don't take
`true`, and `sum` only adds numbers.

**Limits**

- Whole numbers above 9,007,199,254,740,991 lose accuracy in JavaScript.
- Dictionary keys are always strings. In the browser, keys that look like whole numbers come first.
- Things that come from packages follow their own rules: `.name` and `+` do whatever that package does.

**Packages compare in their own way.** `column > 5` gives a whole column if the package says so. Only `if`, `and`, `or`, `not`
and `in` need true or false.

**Named values** (`sep=";"`) only work in calls like `box.name(...)` in server code, on something from a Python package. That's
checked while running, because only then it's known what the box is.

# Libraries

`import naga ai` looks for `ai.naga` next to the program, then in `naga_env/libraries`, then in `naga/library`.

- `link.py` puts the library's name in front of everything in it, so `ask` becomes `ai.ask`. A dot can't be typed in a name, so nothing clashes. In the output it's `_ai__ask_`.
- Every library is checked on its own first, so a mistake in it is reported there.
- Only the parts that a program uses are added. This also keeps the other server fns off the network.
- A library's variable with the same name as something in the program gets a dot at its end (`numbers.`), so they never clash.
- Names that start with `_` are private.
- `data`, `files`, `internet`, `search`, `system` and `time` can't be called from a client fn, because a visitor could change what they're given.
- `naga/library` is written in Naga. If a library needs something Naga can't do, improve Naga.

# Running the Python version

`naga app.naga` compiles into `build/app`, and keeps the finished program in `build/app/cache`. The cache holds the
contents of every file that was read, and is only used if they're all the same. `main.py` imports as little as
possible, because most of the time to start a small program is imports. `runtime/server.py` has its own small HTTP server for the same reason.

`naga_env` has a normal `venv` and normal `node_modules`. The npm packages are packed by esbuild into `naga_env/web`, and a
page loads them from `/packages/`. A package that isn't there comes from esm.sh.

The shell (`shell.py`) uses the same steps on one statement at a time, with every `let` as a `server let`.

# The native version

`cmd/naga` is written in Go. It does every step itself, so it needs neither Python nor Node.js:

```
app.naga -> tokens -> tree -> link -> check -> small Go functions that call each other -> run
                                            -> JavaScript for the page
```

- `run.go` turns every piece of code into one Go function once, and then only calls them. There's no file to write or load, so `naga app.naga` is compiled again each time.
- `naga build` copies the `naga` program, and adds your source and libraries to the end. When it starts, it looks there first. It isn't machine code made from your program.
- The Python version stays, as a second opinion. The tests and `tests/fuzz_native.py` run the same programs in both.

Where the two versions differ:

- Numbers are the page's numbers. Python's whole numbers can be longer than 16 digits, and the native ones lose accuracy there, like in JavaScript.
- Text, lists and dictionaries have Python's most used methods, listed in `methods.go`. Others give an error.
- Only one thread runs Naga code at a time. It takes turns in long loops, and while waiting for files, the internet or Python.

## Python packages

`import python` starts Python next to the program, and talks to it over a connection that only this computer can reach, with a secret word. `bridge.py` explains the messages. Naga keeps a handle for everything that isn't a plain value, and Python does all the work on it with the rules in `helpers.py`.

- A list that nothing in Python holds on to is copied over. Any other list stays in Python, so changing it changes the real one.
- A list that's given to Python is copied, and what the function changed is copied back when it's done.
- Whole numbers that are too long for the page stay in Python, so they stay exact.

- Tables, columns, arrays and pictures become normal values when they're sent to the page, with `_plain` in `helpers.py`. It looks at what a thing can do, so Naga doesn't need the packages.
- matplotlib doesn't open windows in a program with a page (`MPLBACKEND=Agg`).

## Windows

A built program with a page starts its server on a free port, and opens Edge or Chrome with `--app` and a profile folder of its own. That makes the browser stay until its window is closed, and then the program stops. `--port`, `--online` or `PORT` make it a normal server instead. On Windows, `naga build` changes one number in the `.exe` so that no terminal opens.

## Python inside a built program

Only on Windows for now, where Python can be moved to another folder. `pack.py` lists the files: Python without its tests, the environment's packages, and the program's own `.py` files, found without running them. Tests of packages stay out, and what Python already compiled goes in, marked so that Python doesn't compare it with the dates of the unpacked files. They're put in front of the program's JSON as a zip. The first `import python` unpacks it into the cache folder, under a name made from what's in it, and later starts use that. This Python runs with `-I`, so files and settings on that computer can't change it.

## New projects

`naga new myapp kind` copies `naga/new/kind` into a new folder, with a `naga.json`, a README and a `.gitignore`, and starts a git repository unless it's already in one. It never replaces a file. `naga run` and `naga build` without a file use `app.naga`, or the only `.naga` file in the folder. The Python version has the second part, but not `naga new`.

## Setup

`naga setup` copies itself to `%LOCALAPPDATA%\Programs\Naga` or `~/.local/bin`, and adds that folder to the user's own PATH. It never needs an administrator. `install.ps1` and `install.sh` download the newest release, check it against `checksums.txt`, and run it.

# Security

- The server looks names up in a fixed table, which only has the server fns that a client fn calls.
- It only accepts `application/json`, requests up to 1 MB, and its own address as the host.
- It only listens on `127.0.0.1`, unless `--online` gives it a web address. Then it also limits each visitor to 120 requests a minute.
- Anything unclear in a request is refused, like two `Host` lines or a missing length. Each request has 30 seconds.
- HTTPS is left to the hosting company or a server like Caddy.
- Files are only served from a fixed list of names.
- npm install scripts are turned off, and package names are checked before they reach `pip` or `npm`.
- The page never uses `innerHTML`, so text can't run as code. That's also true for everything in the `{ }` of a tag.
- Tags can't be a `<script>` or have `srcdoc`, and an address can't start with `javascript:`. In a private program, tags and attributes that open an address are refused.

# The converter

Both converters turn the other language's tree into a Naga tree. The hard part is that Python and JavaScript can do
things in the middle of an expression that Naga only does as statements. `convert/common.py` solves that once for both:

1. **Lifting.** `i++` in the middle of a line needs a statement of its own first. Lowering an expression can add statements before the one it's in.
2. **Order.** If a later part of an expression needs statements first, the earlier parts are stored in variables, so everything still runs in the same order and only once.
3. **Placing `let`.** Python variables and `var` belong to a whole function, and Naga's belong to a block. `place` finds the smallest block that holds every use, without losing values between rounds of a loop.
4. **Names.** Names that are Naga words, or that would hide another name, get a number added.

Rules for the converter:

- Never change the meaning without saying so. Differences that can't be avoided become notes, with line numbers.
- Report everything that can't be converted, with line numbers, and save nothing.
- Every new feature gets a sample in `tests/test_convert.py`, which runs it before and after and compares.

# Rules for the code

1. Add a test with every new feature.
2. Keep the steps separate. The writers never check for mistakes, and the parser never writes output.
3. Every mistake a user can make gets a line number and says how to fix it. A Python crash report from the compiler is always a bug.
4. Keep the output readable.

# Stages

- [x] 1. Lexer
- [x] 2. Parser
- [x] 3. Python writer
- [x] 4. JavaScript writer
- [x] 5. Checker
- [x] 6. Connecting the two sides
- [x] 7. The same answer on both sides
- [x] 8. Buttons, boxes and functions as values
- [x] Converting from Python and JavaScript
- [x] 9. Types, `try`, shared variables, libraries, the shell, environments, going online
- [x] 10. The native version, `naga build` and `naga setup`
- [x] 11. Live variables, `every`, windows, and Python inside built programs
- [x] 12. Private AI apps: `yield`, `saved let`, `private`, `search`, AI answers in pieces and as data
- [x] 13. Classes, objects that draw themselves, the `ui` library and `naga new`
- [x] 14. Tags, colours in text, named values for packages, and data science
- [x] 15. Everyday things: code outside functions, `f"{name}"`, `1 if x else 2`, lists with `for`, more than one name, 14 more built-ins, and Python's functions on the page
- [ ] 16. Classes in the converters, types for return values, an editor plugin, `naga watch`, "did you mean...?", a place to share libraries, turning programs into machine code
