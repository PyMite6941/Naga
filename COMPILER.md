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
    +-- write_python.py + runtime/helpers.py, server.py -> build/app/server.py   (func backend)
    +-- write_js.py     + runtime/helpers.js, page.js   -> build/app/client.js   (func frontend)

app.py -> Python's ast  -> convert/from_python.py --+
app.js -> js_parser.py  -> convert/from_js.py    ---+--> tree -> format.py -> app.naga
```

The Python version stops at the first mistake and gives its line. The native one finds as many as it can: see [Mistakes](#mistakes).

# The language

## Tokens

| Kind | Looks like |
|---|---|
| `num` | `12`, `3.5` (a minus sign is a separate token) |
| `str` | `"text"` or `'text'`, with `\"` `\'` `\\` `\n` `\t` allowed inside |
| `open`, `str`, `shut` | text with values: `f"a {x}"`, `f'a {x}'` or `` `a ${x}` ``. Between the open and the shut are its pieces, and `{` value `}` |
| `name` | a letter or `_`, then letters, digits or `_` |
| `keyword` | `import python js as server client func fn let return yield if elif else while for in break continue try catch and or not true false null` |
| `symbol` | `=> == != <= >= += -= *= /= // ** + - * / % < > = ( ) { } [ ] , . :` |
| `format` | what's after the `:` in `f"{x:.2f}"`: `.2f` |
| `tag`, `attr`, `tagend`, `words`, `close` | the parts of `<p class="a">text</p>`: `p`, `class`, `>` or `/>`, `text`, `p` |
| comment | `#` to the end of the line (thrown away, but the converters keep them) |

**Text with values.** In `f" "`, `{{` and `}}` are normal braces. Text in `` ` ` `` can have more than one line, and `` \` `` and `\$`
are allowed. The parser turns `f"hi {name}"` into `"hi " + str(name)`, so nothing after it knows the difference.
`{x:.2f}` becomes `.format(x, ".2f")`.

**Colours.** `\[red]` and `\[\red]` in a text become what a terminal understands (`ESC[31m` and `ESC[39m`), so from
there on it's normal text that can be joined, sent and saved. Closing goes back to the colour around it, if that's in the
same text. `markup.py` and `markup.go` have the names. `print` leaves the codes out when nobody is looking at a terminal,
and the page turns them into `<span>`s with a style from its own fixed list.

**Formats** are a part of Python's: `[[fill] < > ^] [+] [0] [width] [,] [.digits] [f d %]`. The lexer only finds where one ends, and the
parser checks it, so a wrong one is a mistake while compiling. Numbers go to the right and everything else to the left, like in Python.
`.2` without an `f` means something surprising in Python, so it's refused. There are 15 digits at most, and `-0.00` is written as `0.00`.

**Tags.** A `<` with a letter right after it starts a tag, unless there's a value in front of it on the same line, because then it compares:
`a <b`. Inside `( )` and `[ ]`, the line doesn't matter. From there until the tag is closed, the lexer reads text, and only `{ }` has Naga code in it.

- Every tag has to be closed. The lexer checks that, so the parser doesn't have to.
- New lines and the spaces around them become one space, or nothing at the start and end, like in JSX.
- `&lt; &gt; &amp; &quot; &apos; &nbsp;` are the only entities. The text of `<style>` is kept as it is.

## Grammar

`*` means zero or more, `?` means optional, `|` means or. Lists can end with an extra comma.

```
program    = ("private" | import | shared | every | function | class | test | part | statement)*
part       = "func" ("backend" "(" | "frontend" "(" str?) ")" "{" (import | inside | statement)* "}"   (str is an address)
inside     = lets "let" name "=" expr | "every" num block | method | class | test
lets       = "live" | "saved" | "private" | "private" "live"
test       = "test" str block
import     = "import" "python" name ("." name)* ("as" name)?
           | "import" "js" str "as" name
           | "import" "naga" name ("as" name)?
           | "import" str ("as" name)?      (a path that ends in .naga)
shared     = ("server" | "client" | lets) "let" name "=" expr
every      = ("server" | "client")? "every" num block
function   = ("server" | "client")? "func" name "(" parameters? ")" block
class      = ("server" | "client")? "class" name ("extends" name ("." name)?)? "{" (field | method)* "}"
field      = "let" name ("=" expr)?
method     = "func" name "(" parameters? ")" block
parameters = parameter ("," parameter)*
parameter  = name (":" type)? ("=" expr)?
type       = "num" | "str" | "bool" | "list" | "dict" | "set"
block      = "{" statement* "}"

statement  = "let" names "=" several
           | "return" several?
           | "yield" expr
           | "if" expr block (("elif" | "else" "if") expr block)* ("else" block)?
           | "while" expr block
           | "for" names "in" expr block
           | "try" block ("catch" name? block)? ("finally" block)?   (at least one of the two)
           | "match" expr "{" ("case" expr ("," expr)* block)+ ("else" block)? "}"
           | "break" | "continue"
           | "assert" expr ("," expr)?
           | target ("=" | "+=" | "-=" | "*=" | "/=") expr
           | target ("," target)+ "=" several
           | expr
names      = name ("," name)*
several    = expr ("," expr)*
target     = name | expr "[" expr "]" | expr "." word

expr       = or ("if" or "else" expr)? | small
small      = (name | "(" (name ("," name)*)? ")") "=>" expr
or         = and ("or" and)*
and        = not ("and" not)*
not        = "not" not | compare
compare    = add (("==" | "!=" | "<" | ">" | "<=" | ">=" | "in" | "not" "in") add)?
add        = multiply (("+" | "-") multiply)*
multiply   = minus (("*" | "/" | "//" | "%") minus)*
minus      = "-" minus | power
power      = postfix ("**" minus)?
postfix    = atom ( "(" arguments? ")" | "[" expr "]" | "[" expr? ":" expr? "]" | "." word )*
atom       = num | str | "true" | "false" | "null" | name
           | "(" expr ")" | "[" values? "]" | "{" pairs? "}" | "{" values "}" | tag | text
           | "[" expr "for" names "in" or ("if" or)? "]"
           | "{" expr ":" expr "for" names "in" or ("if" or)? "}"
text       = open (str | "{" expr format? "}")* shut
arguments  = values | (values ",")? name "=" expr ("," name "=" expr)*
tag        = "<" what attribute* ("/>" | ">" (words | "{" expr "}" | tag)* "</" what ">")
attribute  = word ("=" (str | "{" expr "}"))?
pairs      = expr ":" expr ("," expr ":" expr)*
```

**The new line rule.** There are no semicolons. A symbol that continues an expression has to be on the same line as
what came before it, unless it's inside `( )`, `[ ]` or a dictionary. So `let a = b` followed by `(c)` on the next line
is two statements. The value after `return` starts on the same line. `n += 1 if n > 5 { break }` is two statements as well,
because `if` only belongs to the value when `else` comes after the condition.

`fn` is another way to write `func`. A tag that's a statement on its own is shown: `<p>hi</p>` means `show(<p>hi</p>)`.

**Code outside functions** becomes `frontend` or `backend`, in the order it's written. If the program has one of those, it's a mistake,
because then it goes inside.

**A `func` or `every` without a side** runs where the only part runs. With two parts it's a mistake. With none, the program has a page if something in it is
a `client`, or if this code uses `show`, `button`, `value`, `clear`, a tag, a live block, a js import or the `ui` or `window` library.
Otherwise it's a terminal program. A library has to say the side.

**`match`** becomes a hidden `let match.1 = value`, and one `if` with `==` for each case. `match`, `case`, `finally` and `=>` don't take
any names away: `match` is only special at the start of a line with a value and a `{` after it.

**`assert a == b`** becomes a hidden `let` for each side, and an `if` with a `fail` that says what both sides are. Without a comparison, or
with a message of its own (`assert ready, "not ready"`), it's only the `if`. `assert` is only special in front of a value, when nothing has that name.

**Sorting with a key.** `sorted(people, key=age, reverse=true)` becomes `.sorted_by(people, age, true)`, and `max` and `min` work the same way.

**More than one name.** `let a, b = pair` becomes a hidden `let parts.1 = .parts(pair, 2)`, and one `let` for each name. A loop and
`a, b = b, a` work the same way. The values are all worked out before anything changes. A wrong amount is an error.

## The tree

Every node is a tuple: its kind, its line, then its parts.

| Node | Parts |
|---|---|
| `program` | imports, functions, shared variables, classes |
| `import_python`, `import_js`, `import_naga` | package, name. A package that ends in `.naga` is a file |
| `shared` | side (`server`, `client`, `live`, `saved`, `private` or `private live`), name, value |
| `fn` | side, name, parameters, body. The parts are called `frontend` and `backend` |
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
| `try` | body, name or None, what to do after an error (or None), what to do at the end (or None) |
| `default` | name, value (goes at the start of the function, before the `type` of the same name) |
| `missing` | nothing (a value that a call left out, when a later one is there) |
| `type` | name, type (goes at the start of the function) |
| `expr` | value |
| `break`, `continue`, `null` | nothing |
| `num`, `str`, `name`, `bool` | value |
| `list`, `dict` | items, or (key, value) pairs. A key is a text, or a node if it's worked out |
| `small` | names, the names around it that it uses (from the checker), value |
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

A program with more pages has one tree with everything in it for the server, and `pages` has a tree for each address. Tests are functions
called `test.1`, `test.2` and so on, in a list of their own (`tests`), so no writer ever sees them.

## Names

- `let` creates a variable until the end of its block. It can't reuse a name that is still visible, including imports, functions and built-ins.
- `max min sum abs round sorted reversed enumerate zip int float list any all set` are built-ins that a program can also use as its own names. The parser knows what exists at each place, and writes `.max` in the tree when the built-in is meant. They can only be called.
- Every name gets `_` added in the output (`class` becomes `class_`), so it can't clash with a Python or JavaScript word.
- `import js "js:globals" as web` gives the browser's own functions, like `import python builtins` does for Python's.
- npm packages come from esm.sh. Fix a version with `"pkg@1.2.3"`, so an update can't break the program.

## Values and funcs

- **First values.** `func greet(name, word="Hi")`. The value after `=` is worked out at each call that needs it, so `to=[]` is a new list every time. It can use the inputs before it. After the first input with one, all of them need one.
- **By name.** `greet("Ana", word="Yo")` works for the program's own funcs, classes and methods. The checker puts the values in their place, so the writers never see the names. For a method (`dog.say(word="Yo")`) that happens while running, because only then it's known what the box is. Values are worked out in the order of the inputs.
- A left-out value travels over the network as `{"naga missing": true}` if a later one is there. The server refuses that for an input that has no first value.
- **Small funcs.** `x => x * 2` is a value. Only an expression fits after `=>`. It remembers the values of the variables around it **as they are when it's made**, which is what people expect in a loop. It can't change them. Shared variables of the part are read when it runs.
- A small func needs exactly its amount of values. On the page extra ones are dropped, because browsers and npm packages often give more than you ask for.
- A method that replaces another one has to work for every call that the other one works for.
- **`finally`** runs after the `try` and the `catch`, also when something is returned or goes wrong in them. `return`, `yield`, and a `break` or `continue` that leaves it are refused, because they'd hide a mistake.
- **`**`** with a whole number multiplies again and again, in the same order on both sides, so the answers are the same to the last digit. An answer that's too big is an error. In the Python version, whole numbers above 2**53 become normal numbers here, like they are on the page.
- **Sets** keep their order. Only numbers, text, true, false and null fit in, and `1` and `true` are different, like with `==`. A loop goes over a copy, so the set can change in it. They have Python's functions, but not `|` and `&`. On the network a set is `{"naga set": [1, 2]}`.
- **Keys.** `{name: 1}` uses what's in `name`. If there's no such variable, the mistake says that the quotes are missing, because that's how people who know JavaScript write a normal key. `{name: name}` is refused for the same reason.

## The frontend and the backend

`func frontend() { }` is everything on the page, and `func backend() { }` everything on the server.

- **A program with a page and a server part has to have both.** With only one of them it's a page, or a terminal program. Code outside functions is only for programs with one side.
- Statements in `backend` run once, before the page can be opened. Statements in `frontend` run each time the page is opened. Nothing can call them, and they have no parameters.
- A `let` directly in a part that one of its funcs uses becomes a shared variable of that side. It's `null` until its line runs. Any other `let` stays inside the part.
- `func`, `class`, `every`, `live let` and `saved let` go directly in a part, not deeper. In the tree they have the side `server` or `client`.
- Outside the parts, `server func`, `client func`, `server let`, `client let`, `server every` and so on mean the same. Naga's own libraries are written that way. In a part, those words are a mistake.
- **A func of the backend is also a value in the frontend.** `button("Go", save)`, `onclick={save}` and `xs.map(save)` call it over the network. In the output that's `_backend("save", 1)`, or `_backend("save", 1, 2)` for one or two values, which is the same function each time. A func with `yield` can't be one.
- **Each part has its own names.** The checker has a view for each side. A name is only taken if this side could see it: its own things, what both sides share, live variables, and for the frontend the backend's funcs.
- A class outside both parts works on both sides.
- `main` is an ordinary name. A program that only has a `main` gets a hint, because in other languages it would start there.
- An import goes at the top of the file or directly in a part. In a part, `import python` only works in the backend, and `import js` only in the frontend.
- A library can have the parts too, but only with funcs, classes, imports and variables in them.

## Pages

- `func frontend() { }` is the page at `/`. `func frontend("/about") { }` is another one. There's always one at `/`, because that's where people arrive.
- **One page has one address, and one address has one page.** The same address twice is a mistake. An address is only small letters, digits, `-`, `_` and `/`, without a `/` at the end, so there's one way to write it. The server sends `/About` and `/about/` on to `/about`. Naga keeps `/live`, `/call`, `/packages` and `/watch`.
- Every page is checked and written as a program of its own, with the same backend. So two pages can use the same names, and neither sees the other's. What's outside the parts (`client func`, a class, an import) and every `import naga` belongs to all of them.
- Each page has its own JavaScript file (`client.about.js`). Going to another page loads it, so the variables of a page are gone. What has to stay goes in the backend.
- `tree.pages()` (Go) and `Tree.pages` (Python) give the tree of each page.

| Code in | Python import | JS import | funcs in the backend | funcs in the frontend |
|---|---|---|---|---|
| the backend | yes | **error** | yes | **error** |
| the frontend | **error** | yes | yes, over the network | yes |

- A shared variable belongs to its side. A `client let` can't call the backend.
- Types are checked each time the function is called, so the backend also checks what visitors send.
- Only numbers, strings, `true`/`false`, `null`, lists, dictionaries and objects of a class for both sides can cross the network. They are copied.
- Functions can be passed around inside their own side.

## Classes

- `class`, `extends`, `self` and `super` are only special in these places. They still work as names elsewhere.
- A class in a part stays on that side. Outside them, a class works on both, so it can only use its own values, the built-in functions that work on both sides, and other classes for both sides.
- `Dog(...)` makes an object. Without `init`, the values fill the fields in order, with the fields of the class above first. With `init`, each field gets its first value or `null`, and then `init` runs. First values are worked out again for each object.
- Every field is written at the top of the class. `self.typo` is a mistake while compiling, and `dog.typo` an error while running.
- `super.name(...)` calls the class above the one that it's written in. A method that replaces another one has to take the same values, except `init`.
- `dog.say` without `( )` is a function that remembers its object, so it can be given to `button`.
- Objects are always true. Two objects are only equal if they're the same one. `str(dog)` is `Dog {"name": "Rex"}`, and objects inside it are only a name, because objects often know each other.
- A class can't be used as a value, and `yield` doesn't work in one.
- On the network and in a saved file, an object is `{"naga class": "Dog", "name": "Rex"}`. When it comes in, its fields are filled without `init`, extra ones are dropped and missing ones get their first value. An unknown class stays a dictionary. A visitor can send any values, so the backend has to check them.
- Python packages can't get Naga's objects.

## Objects on the page

- An object with a `draw` method can be given to `show`. It gets one `<div>`, which has the names of its classes as its CSS classes.
- Every change to a field, and to a list or dictionary with `push`, `[ ] =` or `+=`, asks for one redraw, a moment later. So do the end of a button's func, an `every`, and new live values.
- Then each object on the page is compared with how it looked the last time: its fields, everything inside those, the live variables and every shared variable of the page. It's only drawn if something is different.
- `draw` can't change its own object, call the backend, or have a live block.
- What's typed, the focus and the cursor's place are moved to the new elements.
- `.append()`, `.sort()` and the other functions that change a list or dictionary are noticed too.
- `naga/library/ui.naga` is written in Naga with these rules.

## Tags

- `<p>...</p>` is a value: a new element of the page. So it only works in client code. It has nothing to do with `show`, which puts it somewhere.
- Text and numbers in `{ }` become text, elements are moved there, objects with `draw` are drawn there, and lists are taken apart. `null`, `true` and `false` are nothing.
- An attribute that's `false` or `null` is left out, and `true` is empty. `value`, `checked` and `selected` are also set as properties.
- `onclick={f(x)}` runs `f(x)` at each click, and `onclick={f}` runs `f()`. A button is off while its func runs. A form never loads the page again.
- A name with a capital letter or a dot is a class. The attributes fill its fields, or go to `init` by name. What's inside goes to `add`, one at a time.

## Live

- A `live let` belongs to the server. The frontend can read it, but changing it there is a mistake.
- `live block` is a statement in the frontend. It runs again each time a live variable changes, so it can't have `return` or another live block in it, or call the backend.
- `every` becomes a function called `every.1`, `every.2` and so on. The dot means that no program can call it. It waits first, runs, and then waits again, so it never runs twice at the same time.
- `live` and `every` are only special in these places. They still work as names.
- Only live variables that the page uses are sent. After some code has run, the server compares their JSON, and sends the ones that changed over `/live` (server-sent events), at most 10 times a second. While no code runs, it does nothing. Only values that Python keeps are checked 10 times a second, because Python can change them by itself. The answer of a call has what changed too, so a visitor always sees their own change.
- **Versions.** One number goes up at each change, and every value remembers the number of its last one. The page says which number it has (`Naga-Since` with a call, `since` or `Last-Event-ID` with `/live`), and gets what's newer. An older message can't undo a newer one. Without a number, it gets everything.
- A message is `{"version": 7, "values": {"votes": {"version": 7, "value": 3}}}`.
- **Big values.** Above 2,000 characters a value is sent as `"text"`, its JSON. After that, only the part between the same start and the same end is sent: `{"version": 9, "from": 7, "start": 120, "end": 4000, "text": "..."}`. The server keeps the last 5 texts for this. A page that doesn't have number 7 anymore asks for everything again.
- In the page they're frozen, so changing a list inside one is a mistake and not a change that nobody else sees.

## For one visitor

- Every visitor has their own value of a `private let`. With `private live let`, their pages can show it too. The first value is worked out when that visitor needs it for the first time.
- A visitor is a browser. It gets a cookie with a random number of 128 bits together with the page. JavaScript can't read it (`HttpOnly`), and other websites can't use it for calls (`SameSite=Lax`).
- `func backend()` itself, `every`, and the first value of any other variable run without a visitor, so using one there is a mistake. If a func does it for them, it's an error while running.
- The server forgets a visitor after 24 hours without a request, and the one who was away the longest when there are 10,000. Nothing is written to a file, so `saved` doesn't go with it. For people who log in there's `accounts` and `database`.
- `private` alone on a line is still about the whole program. See [Private](#private).

## Saved

- A `saved let` is a live let that's also kept in `app.saved.json`, next to the program. What's in the file wins over the first value in the code.
- It's written after each call to the backend, each `every`, and at the end, if something changed. An `every` that runs more often than each 5 seconds waits for those 5 seconds. The file is written next to the old one first, so a crash can't leave half a file.
- A file that can't be read stops the program, and is never replaced. Variables that this program doesn't know stay in the file.
- Only one copy of a program with saved variables can be open. Two would overwrite each other.

## Yield

- A func in the backend with `yield` can only be called as the list of a `for`, on both sides. So it's never a value, and nobody can forget to use it up.
- In the native version, the loop's body is a Go function that `yield` calls. In Python it's a normal generator. A mistake in the loop's body isn't a mistake in the function, so a `try` in the function can't catch it.
- `return` ends it, and can't have a value. `frontend`, `backend` and `every` can't use `yield`.
- Over the network, each value is a line of JSON: `{"value": 1}`. The last line has no value, and has `error` or the newest `live` values if there are any. A missing last line is an error. When the visitor leaves, the next `yield` ends the function, and an answer from an AI is stopped right away.

## Private

`private` means that the program can't send anything to another computer. It's checked in three places:

1. **Before it runs.** No `import python`, no `import js`, and no `internet` library, also in your own libraries. In the frontend, only names from a fixed list, and names in the program's own classes, can come after a dot, because `box.ownerDocument` would lead to the whole browser.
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
pattern, goes to JavaScript's own, so `xs.map(double)` works there. The list functions that take a func (`_lists` in `helpers.js`) wait for each answer, because Naga's funcs on the page can wait for the backend.

`round` goes to the even number when it's exactly in the middle, like in Python: `round(2.5)` is 2. `int` and `float` don't take
`true`, and `sum` only adds numbers.

**Limits**

- Whole numbers above 9,007,199,254,740,991 lose accuracy in JavaScript.
- Dictionary keys are always strings. In the browser, keys that look like whole numbers come first.
- Things that come from packages follow their own rules: `.name` and `+` do whatever that package does.

**Packages compare in their own way.** `column > 5` gives a whole column if the package says so. Only `if`, `and`, `or`, `not`
and `in` need true or false.

**Named values** (`sep=";"`) are handed on when the box in `box.name(...)` comes from a Python package. JavaScript's own functions don't have them.

# Libraries

A **library** and a **file** are written differently, so one can never be mistaken for the other:

- `import naga ai` looks in `naga/library`, and then in `naga_env/libraries`. It never looks next to the program. If there's only a file with that name, the mistake says how to import it, and `naga fix` writes it.
- `import "shapes.naga" as shapes` is a file. Its path starts at the folder of the file that the import is in, and can't leave the program's folder. Capital letters have to be right on every computer.

Both work the same after that, and both are called libraries here:

- `link.py` puts the library's name in front of everything in it, so `ask` becomes `ai.ask`. A dot can't be typed in a name, so nothing clashes. In the output it's `_ai__ask_`. A file gets its name from the file, and a number if that's taken: `shapes2.area`.
- Every library is checked on its own first, so a mistake in it is reported there.
- Only the parts that a program uses are added. This also keeps the other funcs of the backend off the network.
- A library's variable with the same name as something in the program gets a dot at its end (`numbers.`), so they never clash.
- Names that start with `_` are private.
- `data`, `database`, `files`, `internet`, `search`, `system` and `time` can't be called from the frontend, because a visitor could change what they're given.
- `naga/library` is written in Naga. If a library needs something Naga can't do, improve Naga.
- **`database`** keeps a table in `name.table`. Every line is a change: `[id, row]`, or `[id, null]` for a row that's gone, and `["next", id]` so an id is never used twice. When the table is opened, half a line at the end is dropped (the program stopped while writing it), and the file is written again if most of it is old. Rows are never changed in place, only replaced, so a loop over them stays right.

# Running the Python version

`naga app.naga` compiles into `build/app`, and keeps the finished program in `build/app/cache`. The cache holds the
contents of every file that was read, and is only used if they're all the same. `main.py` imports as little as
possible, because most of the time to start a small program is imports. `runtime/server.py` has its own small HTTP server for the same reason.

`naga_env` has a normal `venv` and normal `node_modules`. The npm packages are packed by esbuild into `naga_env/web`, and a
page loads them from `/packages/`. A package that isn't there comes from esm.sh.

The shell (`shell.py`) uses the same steps on one statement at a time, with every `let` as one in the backend.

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

## Tests

`naga test` compiles the program with its tests, and then the files it imports. Each test gets a program that just started, so the order never matters:

- Variables have their first values, also the saved ones. From `func backend()`, only the `let` lines run. The rest could wait for input or never stop.
- `database` and `accounts` use an empty folder that's gone afterwards. Other files are the real ones.
- `every` doesn't start. The test counts as a visitor, so it can use `private let`.
- Tests are checked in every program, also by the Python version, but only the native version runs them.

## Watching

`naga watch` compiles, starts the program as another process, and looks every 0.2 seconds if the program, a file it imports, `.env` or a `.py` file next to it changed. With a mistake, the older version stays open. The page listens to `/watch`, and loads itself again when another program answers there.

## The editor

`editors/vscode` is a plugin without any packages. It runs `naga check --json` when a file is opened or saved, so the mistakes are always the same as in the terminal. `naga editor` makes a `.vsix` (a zip) from the files inside `naga`, and gives it to VS Code.

## Setup

`naga setup` copies itself to `%LOCALAPPDATA%\Programs\Naga` or `~/.local/bin`, and adds that folder to the user's own PATH. It never needs an administrator. `install.ps1` and `install.sh` download the newest release, check it against `checksums.txt`, and run it.

# Mistakes

`problems.go`, `explain.go` and `trace.go` in `cmd/naga` do what isn't in the Python version. Both versions still agree on the first mistake, and `tests/fuzz_native.py` checks that.

- **Places.** Every token knows where it starts and how long it is. That's packed into the same number as the line (`spot`), so nodes didn't get bigger. `near` and `span` never move a mistake to another line.
- **More than one.** The lexer corrects habits from other languages (`===`, `&&`, `;`) and goes on. The parser skips to the next statement, and still reads the block if only its first line was wrong. The checker goes on after every statement, and says each unknown name once. A program with mistakes never runs, and the checker only starts if the parser found none.
- **Every message** says what's wrong in its first sentence, and how to fix it in the rest. The drawing takes it apart there.
- **Codes.** `explain.go` has a table from words in a message to a code. A test makes sure that every message in the source has a code, that every wrong example gives its own code, and that every right example is fine.
- **Fixes.** `naga fix` only makes the ones that are certain. A misspelled name is only a guess, so it's shown and not changed.
- **Warnings** (never used, never runs) are only in `naga check` and `naga build`.
- **While running**, each statement and each step that can fail notes its place in its frame. `attempt` copies those when something fails, so it costs nothing until then. The terminal shows the line, the variables on it and the calls. Values whose names sound like passwords or keys are hidden, and with `--online` no values are shown at all. Visitors and `catch` only get the message.
- **On the page**, `naga app.naga` also sends which line of the JavaScript is from which line of the program, so a mistake there says `(line 12)`. Built and online programs don't.
- `NAGA_ERRORS=short` gives `error on line 4: ...` for the first one. `naga check --json` is for editors.

# Security

- The server looks names up in a fixed table, which only has the funcs of the backend that the frontend uses by name.
- It only accepts `application/json`, requests up to 1 MB, and its own address as the host.
- It only listens on `127.0.0.1`, unless `--online` gives it a web address. Then it also limits each visitor to 120 requests a minute.
- Anything unclear in a request is refused, like two `Host` lines or a missing length. Each request has 30 seconds.
- HTTPS is left to the hosting company or a server like Caddy.
- Files are only served from a fixed list of names.
- The cookie of a visitor only counts if it looks like one of ours, and it only leads to variables in memory. It's not a login.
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
- [x] 16. `func frontend()` and `func backend()`, and mistakes with their exact spot, suggestions, codes, `naga check`, `naga fix` and `naga explain`
- [x] 17. First values and names for inputs, small funcs, sorting with a key, formats, `match`, `finally`, `**` and sets
- [x] 18. Importing files apart from libraries, pages with their own address, variables for each visitor, `database`, and live values that only send what changed
- [x] 19. `test` and `assert`, `naga test`, `naga watch` and the VS Code plugin
- [ ] 20. Classes in the converters, types for return values, a place to share libraries, turning programs into machine code
