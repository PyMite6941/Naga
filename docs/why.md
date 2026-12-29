---
title: Why Naga
description: What Naga saves you, with the same app in Naga and in Flask with JavaScript
---

# Why Naga

**In Naga, the page uses the server's funcs like its own.** There's no API to design, and nothing to connect.

This is a whole app. Votes show up on every open page right away, and they're still there tomorrow:

```naga
func backend() {
    saved let votes = {"Tea": 0, "Coffee": 0}

    func vote(name: str) { votes[name] += 1 }
}

func frontend() {
    <h1>Tea or coffee?</h1>
    live {
        for name, amount in votes.items() { button(f"{name}: {amount}", vote, name) }
    }
}
```

Look at `button(..., vote, name)`. `vote` runs on the server, and the button is on the page. You only say its name.

## The same app without Naga

With Python (Flask) and JavaScript, the same app takes two files and 62 lines instead of 10, not counting empty ones. Both do the same: live votes, saved in a file, and wrong names are refused.

<details markdown="1">
<summary>server.py, 37 lines</summary>

```python
import json, os, queue, threading
from flask import Flask, Response, jsonify, request, send_file

app = Flask(__name__)
lock = threading.Lock()
watching = []
votes = {"Tea": 0, "Coffee": 0}
if os.path.exists("votes.json"):
    with open("votes.json") as file:
        votes = json.load(file)

@app.get("/")
def page():
    return send_file("index.html")

@app.post("/api/vote")
def vote():
    name = (request.get_json(silent=True) or {}).get("name")
    if not isinstance(name, str) or name not in votes:
        return jsonify(error="unknown name"), 400
    with lock:
        votes[name] += 1
        with open("votes.json", "w") as file:
            json.dump(votes, file)
        for one in watching:
            one.put(json.dumps(votes))
    return jsonify(ok=True)

@app.get("/api/live")
def live():
    mine = queue.Queue()
    mine.put(json.dumps(votes))
    watching.append(mine)
    def send():
        try:
            while True:
                yield f"data: {mine.get()}\n\n"
        finally:
            watching.remove(mine)
    return Response(send(), mimetype="text/event-stream")

app.run(threaded=True)
```

</details>

<details markdown="1">
<summary>index.html, 25 lines</summary>

```html
<!doctype html>
<meta charset="utf-8">
<title>Votes</title>
<h1>Tea or coffee?</h1>
<div id="votes"></div>
<script>
async function vote(name) {
    const reply = await fetch("/api/vote", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
    });
    if (!reply.ok) alert((await reply.json()).error);
}
new EventSource("/api/live").onmessage = event => {
    const box = document.querySelector("#votes");
    box.replaceChildren();
    for (const [name, amount] of Object.entries(JSON.parse(event.data))) {
        const button = document.createElement("button");
        button.textContent = `${name}: ${amount}`;
        button.onclick = () => vote(name);
        box.append(button);
    }
};
</script>
```

</details>

A library could make some of that shorter. But you'd still have two languages, and a connection between them to look after.

## What you don't write

| Without Naga | With Naga |
|---|---|
| a route, like `@app.post("/api/vote")` | `func vote(name: str) { }` |
| `fetch`, `await`, headers and JSON | `vote("Tea")` |
| checking what visitors send | the type: `name: str` |
| sending errors back, and showing them | `fail("...")` and `catch` |
| a connection for live updates | `live let` and `live { }` |
| saving to a file or database, for small apps | `saved let`, or `database.table("notes")` |
| cookies and sessions, to give each visitor their own cart | `private let` |
| a list of addresses with a file for each page | `func frontend("/about") { }` |
| turning objects into JSON and back | send the object. It still has its functions |
| starting two programs, and allowing them to talk (CORS) | `naga app.naga` |

## Use the backend like anything else

A func in the backend works wherever a func works:

```naga
func backend() {
    let items = ["Milk", "Bread"]

    func all() { return items }
    func add(name: str) { items.append(name) }
    func price(name: str) { return len(name) }
}

func frontend() {
    show(all())                         # call it
    button("Add tea", add, "Tea")       # give it to a button
    <button onclick={add("Jam")}>Add jam</button>
    show(all().map(price))              # use it for every item in a list
}
```

Only the funcs that your page really uses can be reached from outside. The rest of the backend stays private.

The two parts have their own names. A `name` in the frontend and a `name` in the backend have nothing to do with each other. The frontend only sees the backend's funcs and `live` variables.

## When something else is better

- **Big sites with many developers.** Naga is young, and the tools around it are small.
- **A lot of visitors at once.** A program runs on one computer, and one piece of Naga code runs at a time.
- **Heavy calculations.** Use a Python package for those, like numpy.
- **Other programs need your data too.** Then you want a real API with fixed addresses.
