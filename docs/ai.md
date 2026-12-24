---
title: Private AI apps
description: Make an AI app that runs on your own computer and can't send your files anywhere
---

# Private AI apps

Most AI apps send what you write to a company. Naga can make one that doesn't, in one short file.

```naga
private
import naga ai

func frontend() {
    ai.chat("You are a friendly helper. Keep it short.")
}
```

1. Install [Ollama](https://ollama.com), which runs AI models on your computer. Then get a model: `ollama pull llama3.2`
2. Save the program as `chat.naga`, and run `naga chat.naga --window`
3. `naga build chat.naga` turns it into an app you can give to someone. They need Ollama and a model too.

## What private does

Write `private` at the top of the program. From then on:

- Naga won't start a program that uses a Python package, an npm package or the `internet` library, because those could go online by themselves. It tells you the line.
- `ai` only uses Ollama on this computer, even if there's a key for Claude or Groq. It skips the Ollama models that really run at a company.
- The server refuses to talk to any other computer, and the page can only talk to the server.
- It can't be put online.

**What it can't promise:** the window is drawn by Edge or Chrome, and the AI is run by Ollama. Those are other people's programs with their own settings. If your folder is synced by something like OneDrive, that still happens. And nobody outside the project has checked Naga's security yet.

## Ask your own files

This one answers questions about the `.txt` and `.md` files in a folder called `notes`:

```naga
private
import naga ai
import naga search

func backend() {
    func answer(question: str) {
        let found = search.find("notes", question)
        for piece in ai.stream_from(found, question) { yield piece }
    }
}

func frontend() {
    let box = input("Question")
    button("Ask", go, box)

    func go(box) {
        let line = show("...")
        let all = ""
        for piece in answer(value(box)) {
            all += piece
            line.textContent = all
        }
    }
}
```

`search.find` picks the parts of your files that fit the question. The AI only reads those, so it's quick, and it works with a small model. The answer appears word by word.

[examples/ask.naga](https://github.com/PyMite6941/Naga/blob/main/examples/ask.naga) also remembers your last questions.

## Get values, not just text

`ai.data` finds facts in a text. You say which shape you want, with the same type names as in the rest of Naga:

```naga
import naga ai

func backend() {
    let receipt = "Cafe Luna. 2 coffees 6.50, cake 4.00. Total 10.50"
    let facts = ai.data(receipt, {"shop": "str", "total": "num", "tip": "num?", "items": [{"name": "str", "price": "num"}]})
    print(facts["shop"])
    print(facts["total"] * 2)
}
```

- `"str"`, `"num"` and `"bool"` are values. A `?` means that it can be missing, and then you get `null`.
- `["str"]` is a list of them, and `{"name": "str"}` is a dictionary.

Naga checks the answer, so `facts["total"]` is always a number. It can still be the *wrong* number, because AI makes mistakes. Small models make more of them.

## Keep it light

- The model is by far the heaviest part: a small one takes 2 to 4 GB of memory. Naga asks Ollama to free it 2 minutes after the last question.
- Loading the model can take 10 seconds or more. Put `ai.warm_up()` at the end of `frontend`, and it loads while you're still typing.
- Naga itself takes about 10 MB, and does nothing while nothing happens. The window takes about 130 MB.
- `NAGA_AI_MODEL=llama3.2` in a file called `.env` picks the model. A smaller one is quicker, and a bigger one is smarter.
