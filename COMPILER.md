# The Naga rulebook

How the language and its compiler work. If the code and this file disagree, decide which is right and fix the other.
Change this file first when you change the language.

```
app.naga
    |
  lexer.py          text   -> tokens
  parser.py         tokens -> tree
  checker.py        finds mistakes in the tree
    |
    +-- write_python.py + runtime/helpers.py, server.py -> build/server.py   (every server fn)
    +-- write_js.py     + runtime/helpers.js, page.js   -> build/client.js   (every client fn)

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
| `name` | a letter or `_`, then letters, digits or `_` |
| `keyword` | `import python js as server client fn let return if elif else while for in break continue and or not true false null` |
| `symbol` | `== != <= >= += -= *= /= // + - * / % < > = ( ) { } [ ] , . :` |
| comment | `#` to the end of the line (thrown away) |

## Grammar

`*` means zero or more, `?` means optional, `|` means or. Lists can end with an extra comma.

```
program    = (import | function)*
import     = "import" "python" name ("." name)* ("as" name)?
           | "import" "js" str "as" name
function   = ("server" | "client") "fn" name "(" names? ")" block
block      = "{" statement* "}"

statement  = "let" name "=" expr
           | "return" expr?
           | "if" expr block (("elif" | "else" "if") expr block)* ("else" block)?
           | "while" expr block
           | "for" name "in" expr block
           | "break" | "continue"
           | target ("=" | "+=" | "-=" | "*=" | "/=") expr
           | expr
target     = name | expr "[" expr "]" | expr "." word

expr       = or
or         = and ("or" and)*
and        = not ("and" not)*
not        = "not" not | compare
compare    = add (("==" | "!=" | "<" | ">" | "<=" | ">=" | "in" | "not" "in") add)?
add        = multiply (("+" | "-") multiply)*
multiply   = minus (("*" | "/" | "//" | "%") minus)*
minus      = "-" minus | postfix
postfix    = atom ( "(" values? ")" | "[" expr "]" | "[" expr? ":" expr? "]" | "." word )*
atom       = num | str | "true" | "false" | "null" | name
           | "(" expr ")" | "[" values? "]" | "{" pairs? "}"
pairs      = str ":" expr ("," str ":" expr)*
```

**The new line rule.** There are no semicolons. A symbol that continues an expression has to be on the same line as
what came before it, unless it's inside `( )`, `[ ]` or a dictionary. So `let a = b` followed by `(c)` on the next line
is two statements. The value after `return` starts on the same line.

## The tree

Every node is a tuple: its kind, its line, then its parts.

| Node | Parts |
|---|---|
| `program` | imports, functions |
| `import_python`, `import_js` | package, name |
| `fn` | side, name, parameters, body |
| `let` | name, value |
| `assign` | target, value |
| `return` | value or None |
| `if` | condition, yes, no (a list, or None) |
| `while` | condition, body |
| `for` | name, list, body |
| `expr` | value |
| `break`, `continue`, `null` | nothing |
| `num`, `str`, `name`, `bool` | value |
| `list`, `dict` | items, or (key, value) pairs |
| `bin` | symbol, left, right (also `and`, `or`, `in`, and `+=` inside an `assign`) |
| `not`, `neg` | value |
| `call` | function, arguments |
| `index` | box, key |
| `slice` | box, start or None, stop or None |
| `attr` | box, name |

## Names

- `let` creates a variable until the end of its block. It can't reuse a name that is still visible, including imports, functions and built-ins.
- Every name gets `_` added in the output (`class` becomes `class_`), so it can't clash with a Python or JavaScript word.
- `import js "js:globals" as web` gives the browser's own functions, like `import python builtins` does for Python's.
- npm packages come from esm.sh. Fix a version with `"pkg@1.2.3"`, so an update can't break the program.

## Server and client

| Code in | Python import | JS import | server fn | client fn |
|---|---|---|---|---|
| `server fn` | yes | **error** | yes | **error** |
| `client fn` | **error** | yes | yes, over the network | yes |

- Every program needs a `client fn main()` with no parameters.
- Only numbers, strings, `true`/`false`, `null`, lists and dictionaries can cross the network. They are copied.
- Functions can be passed around inside their own side.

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

**Limits**

- Whole numbers above 9,007,199,254,740,991 lose accuracy in JavaScript.
- Dictionary keys are always strings. In the browser, keys that look like whole numbers come first.
- Things that come from packages follow their own rules: `.name` and `+` do whatever that package does.

# Security

- The server looks names up in a fixed table, which only has the server fns that a client fn calls.
- It only accepts `application/json`, requests up to 1 MB, and its own address as the host.
- It only listens on `127.0.0.1`, until stage 9 is done.
- The page uses `textContent`, never `innerHTML`, so text can't run as code.

# The converter

Both converters turn the other language's tree into a Naga tree. The hard part is that Python and JavaScript can do
things in the middle of an expression that Naga only does as statements. `convert/common.py` solves that once for both:

1. **Lifting.** `x = a if b else c` needs an `if` statement first. Lowering an expression can add statements before the one it's in.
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
- [ ] 9. Types: `server fn add(a: num, b: num) -> num`, checked when compiling and again when a request arrives. Before going online: logins and HTTPS too.
- [ ] 10. `try`, text like `f"{name}"`, several files, an editor plugin, `naga watch`, "did you mean...?"
