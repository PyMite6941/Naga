---
title: Test, watch and your editor
description: Tests for your program, seeing a change as soon as you save it, and Naga in VS Code
---

# Test, watch and your editor

Three things that make writing a program easier. All of them come with Naga.

## Watch

```
naga watch
```

This runs the program in your folder, like `naga run`. When you save a file, it starts again, and the page in your browser shows the new version by itself.

- It also looks at the files you import, your `.py` files and `.env`.
- If you save a mistake, you see it in the terminal, and the version from before stays open. Fix it, save, and it goes on.
- Each start is a new one, so normal variables begin again. A `saved let` and a [database](libraries.md#database) keep what's in them.
- `naga watch app.naga --port 8000` watches another program, or uses another port.
- A program for the terminal just runs again each time.

Stop it with Ctrl+C.

## Tests

A test is a piece of code that checks another piece of code. You write down once what should be true, and then you can check it again after every change:

```naga
func backend() {
    let cart = []

    func add(thing: str) {
        if thing == "" { fail("what do you want to add?") }
        cart.append(thing)
    }
    func amount() { return len(cart) }
}

func frontend() {
    add("Tea")
    show(amount())
}

test "adding things" {
    add("Tea")
    add("Honey")
    assert amount() == 2
}

test "nothing isn't a thing" {
    let problem = ""
    try { add("") } catch message { problem = message }
    assert problem == "what do you want to add?"
    assert amount() == 0, "the cart should still be empty"
}
```

Run them:

```
naga test
```

```
ok    adding things
ok    nothing isn't a thing

2 tests went well
```

If something isn't true, Naga shows the line and what was on both sides. Say `amount` had a mistake in it:

```
wrong adding things
error: this should be true, but the left side is 3 and the right side is 2
```

### How to write one

- `test "what it checks" { }` goes outside the parts, or directly in `func backend()`. It can use everything in the backend, but not the page.
- `assert something` has to be true. `assert something, "text"` lets you say what went wrong in your own words.
- **Every test starts with a new program.** In the second test above, the cart is empty again. So the order never matters, and one test can't break another.
- Your real data is safe. Tables, accounts and `saved let` are empty or have their first values in a test, and nothing is kept. Files that you write yourself with `files` are real ones, though.
- In `func backend()`, only the `let` lines run before a test. The rest, and `every`, don't.
- Tests in [files you import](packages.md#your-own-files) run too.
- Tests are never part of the program that you run or build.
- `naga test` ends with exit code 1 if something is wrong, so GitHub Actions and other tools can use it.

**A good way to start:** each time you find a mistake in your program, first write a test that shows it. Then repair it. The test makes sure that it never comes back.

## Your editor

```
naga editor
```

This puts the Naga plugin in VS Code. It also finds Cursor, VSCodium and VS Code Insiders. You get:

- **Colours** for Naga code.
- **Mistakes** at the exact spot, each time you open or save a file.
- **Fixes.** Click the light bulb on a mistake, or press Ctrl+. (that's a point).
- **Buttons** at the top right, to run, watch or test the program.

If Naga can't find your editor:

1. Run `naga editor --out naga.vsix`. That makes one file.
2. In VS Code, press Ctrl+Shift+P and choose "Extensions: Install from VSIX".
3. Pick the file.

After you install a newer version of Naga, run `naga editor` again, so the plugin is just as new.

**Another editor?** `naga check --json app.naga` gives every mistake with its line, column and fix, for any program that can read JSON. The plugin itself is small, and in [editors/vscode](https://github.com/PyMite6941/Naga/tree/main/editors/vscode).
