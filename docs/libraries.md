---
title: Libraries
description: AI, accounts, a database, files, internet and more for Naga, and how to write your own
---

# Libraries

A Naga library can hold backend and frontend code together. That's the part neither PyPI nor npm can do: `import naga ai` gives you a chat box for the page *and* the server code that talks to the AI.

Only the parts you use end up in your program. A library's server functions can't be reached from the internet unless your page really calls them.

## ai

```naga
import naga ai

func frontend() {
    ai.chat("You are a friendly helper. Keep it short.")
}
```

That's a whole chat app.

| Function | Where | Does |
|---|---|---|
| `ai.chat(instructions)` | frontend | puts a chat on the page |
| `ai.stream(question)` | both | gives the answer piece by piece, for a `for` loop |
| `ai.stream_as(instructions, question)` | both | the same, and tells the AI how to behave |
| `ai.stream_from(texts, question)` | both | the same, but answers from your own texts |
| `ai.data(text, shape)` | both | finds facts in a text, as values you can use |
| `ai.ask(question)` | both | gives back the answer as text |
| `ai.ask_as(instructions, question)` | both | the same, and tells the AI how to behave |
| `ai.ask_from(texts, question)` | both | answers from your own texts |
| `ai.warm_up()` | both | loads an Ollama model early, so the first answer comes sooner |
| `ai.pick(text, choices)` | both | gives back the choice that fits the text |

[Private AI apps](ai.md) shows how to use them.

It uses the first AI it finds:

1. **Claude**, if `ANTHROPIC_API_KEY` is set
2. **Groq**, if `GROQ_API_KEY` is set
3. **[Ollama](https://ollama.com)** running on your computer, which is free and needs no key

Put the key in a file called `.env` next to your program, and never share that file:

```
GROQ_API_KEY=your-key-here
```

`NAGA_AI_MODEL` picks another model. Without it, Naga takes the Ollama model that's already in memory, or the biggest one that fits a normal laptop (up to 3 GB). It asks Ollama to free that memory 2 minutes after the last question. With Claude, if a request is declined for safety reasons, Naga lets the API try another Claude model.

**Before you go online:** anyone who opens a page with `ai.chat` or `ai.ask` on it can use your AI and spend your money, and can change the instructions too. Put the call in your own func in the backend, and check who is asking with `accounts.who`.

## ui

Windows, tables, charts and forms, as objects. Only for the page. [Build an app](ui.md) shows all of them.

```naga
import naga ui

func frontend() {
    let window = ui.Window("Tea")
    window.add(ui.Table([{"kind": "Green", "price": 3}, {"kind": "Black", "price": 2}]))
    window.open()
}
```

## search

Finds the parts of your own files that fit a question. It doesn't need an AI.

| Function | Where | Does |
|---|---|---|
| `search.find(folder, question)` | backend | gives back the 5 best parts, as `{"file": name, "text": text}` |

It reads every `.txt` and `.md` file in the folder and the folders in it, each time you ask, so nothing has to be prepared. It looks for the same words, not the same meaning: "dog" finds "dogs", but not "puppy". It works best for languages that put spaces between words.

## database

Tables that stay when the program stops. There's nothing to install, and no SQL to learn. Only for the backend.

```naga
import naga database

func backend() {
    let notes = database.table("notes")

    func add(text: str) { notes.add({"text": text, "done": false}) }
    func finish(id: num) { notes.change(id, {"done": true}) }
    func open_ones() { return notes.find(note => not note["done"]) }
}

func frontend() {
    add("Buy tea")
    for note in open_ones() { show(note["text"]) }
}
```

Every row is a dictionary, and gets a number as its `id`: 1, 2, 3. An id is never used again, also when its row is gone.

| Function | Does |
|---|---|
| `database.table(name)` | opens a table, or makes it |
| `table.add(row)` | adds a row, and gives back its id |
| `table.get(id)` | the row with this id, or `null` |
| `table.change(id, changes)` | changes some values of a row, and gives back the whole row |
| `table.delete(id)` | removes a row |
| `table.all()` | every row, the oldest first |
| `table.find(func)` | the rows for which the func is true, like `note => note["done"]` |
| `table.count()` | how many rows there are |

- **What you get is a copy.** Changing a row in your program doesn't change the table. Only `change` does.
- **Where it is.** The table `notes` is the file `notes.table`, next to your program. It's text, so you can read it. Don't change it while the program runs.
- **How it works.** Every change adds one line to the end of the file, and nothing that's already there is touched. So if the computer stops halfway, you lose the last line at most.
- **How big.** Every row is also in memory. That's fine for 100,000 rows or so. For more, or for programs that share their data, use a real database with a Python package, like `import python sqlite3`.
- Only one program at a time can use a table.

**Which one do I need?** A `saved let` is the easiest, for a few values that the page shows live. A table is for many things of the same kind that get added, changed and searched.

## accounts

Names and passwords, with a log in form.

```naga
import naga accounts

func backend() {
    func secret(token: str) {
        return "Only you can see this, " + accounts.who(token)
    }
}

func frontend() {
    accounts.start(home)

    func home(token) {
        show(secret(token))
        button("Log out", accounts.leave)
    }
}
```

`accounts.start` shows the form, then calls your function with a **token**, which proves who someone is. Give it to every func in the backend that's private, and check it there with `accounts.who`. Checking on the page isn't enough, because visitors can change the page.

| Function | Where | Does |
|---|---|---|
| `accounts.start(home)` | frontend | asks to log in or sign up, then calls `home(token)` |
| `accounts.leave()` | frontend | logs out |
| `accounts.who(token)` | both | gives the name, or stops with an error |
| `accounts.sign_up(name, password)` | both | makes an account and gives a token |
| `accounts.log_in(name, password)` | both | gives a token that lasts 30 days |
| `accounts.log_out(token)` | both | ends that token |

Everything is kept in `accounts.json`. Passwords and tokens are only stored scrambled, and 10 wrong passwords in 15 minutes locks a name for a while. There are no emails, so a forgotten password can't be reset yet.

## files

Only for the backend.

| Function | Does |
|---|---|
| `files.read(path)` | the text in a file |
| `files.write(path, text)` | replaces a file |
| `files.append(path, text)` | adds to the end |
| `files.rows(path)` | the rows of a `.csv` file, as dictionaries. Numbers become numbers, except ones like `007` |
| `files.load(path, other)` | a list or dictionary that was saved, or `other` if there's no file yet |
| `files.save(path, data)` | saves a list or dictionary |
| `files.exists(path)`, `files.names(folder)`, `files.delete(path)` | what they say |

## data

Only for the backend. It turns what Python's data packages make into values for Naga. [Data science](data.md) has examples.

| | |
|---|---|
| `data.rows(table)` | a pandas or polars table as a list of dictionaries, or a column as a list |
| `data.picture(figure)` | a matplotlib picture as text, for `ui.Picture` |

## internet

Only for the backend.

| Function | Does |
|---|---|
| `internet.get(url)` | the text of a page |
| `internet.get_json(url)` | the data a web service answers with |
| `internet.post_json(url, data)` | sends data, and gives back the answer |

## Small ones

| Function | Where | Does |
|---|---|---|
| `math.floor(x)`, `ceil`, `round`, `abs`, `sqrt`, `sin`, `cos`, `tan`, `log` | backend | what they say |
| `math.power(x, times)`, `math.pi()` | backend | |
| `math.min(list)`, `math.max(list)`, `math.sum(list)` | backend | |
| `random.number(1, 6)` | backend | a whole number, where both ends can come up |
| `random.pick(list)`, `random.mixed(list)` | backend | one thing, or a new list in another order |
| `time.now()` | backend | seconds since 1970 |
| `time.date()`, `time.clock()` | backend | text like `2026-12-31` and `18:30` |
| `time.sleep(seconds)` | backend | waits |
| `json.read(text)`, `json.write(data)` | backend | between text and lists or dictionaries |
| `system.words()` | backend | what was typed after the program's name |
| `system.ask(question)` | backend | asks in the terminal |
| `system.setting(name)` | backend | an environment variable, or a line from `.env` |

A page can call `math`, `random` and `json` too, but each call goes to the server and back. In the page, the browser's own `Math` is quicker:

```naga
import js "js:globals" as web

func frontend() {
    show(web.Math.max(1, 5))
}
```

## Write your own

Any `.naga` file is a library. Put `greet.naga` next to your program:

```naga
func backend() {
    let count = 0

    func _next() {
        count += 1
        return count
    }
}

func frontend() {
    func hello(name) {
        show("Hi " + name + ", you are visitor " + str(_next()))
    }
}
```

Then use it:

```
import "greet.naga" as greet

func frontend() {
    greet.hello("Ana")
}
```

- A library uses `func frontend()` and `func backend()` too, but it can't start anything. So there are only funcs, classes and variables in them.
- Names that start with `_` are private.
- Libraries can import packages and other libraries.
- The quotes say that it's a file of yours. The path starts at the folder of the program: `"parts/greet.naga"` works too.
- A library that you got from someone else goes in `naga_env/libraries`. That one is imported without quotes, like Naga's own: `import naga greet`.
