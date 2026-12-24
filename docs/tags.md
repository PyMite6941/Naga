---
title: Tags and colours
description: Write HTML inside Naga, and give text a colour
---

# Tags and colours

## Tags

In the frontend, HTML is a value. `{ }` puts anything from Naga in it.

```naga
func frontend() {
    let name = "Ana"
    <h1>Hello {name}</h1>
}
```

A tag on a line of its own is shown right there. Anywhere else it's a value, so a func can return it, and `show` can show it:

```naga
func frontend() {
    class Counter {
        let clicks = 0

        func add(amount) { self.clicks += amount }

        func draw() {
            show(
                <div class="counter">
                    <style>.counter { border: 1px solid teal; padding: 1rem }</style>
                    <h2>{self.clicks} clicks</h2>
                    <button onclick={self.add(1)}>Add one</button>
                    <button onclick={self.add(10)}>Add ten</button>
                </div>
            )
        }
    }

    show(Counter())
}
```

If you know React, you know this already. The differences:

- It's `class` and `onclick`, like in HTML.
- `onclick={self.add(1)}` runs when someone clicks, not before. `onclick={save}` works too, if `save` needs no values.
- There's nothing to install and no extra step.

| Write | What happens |
|---|---|
| `<p>Hi {name}</p>` | text with a value in it |
| `<ul>{items}</ul>` | a list puts every item there |
| `<p>{note}</p>` | nothing if `note` is `null`, `true` or `false` |
| `<input disabled={busy}/>` | `false` and `null` leave the attribute out |
| `<br/>` | every tag needs an end, so a single one gets a `/` |
| `&lt;` `&gt;` `&amp;` `&nbsp;` | the characters `<`, `>`, `&` and a space that stays |
| `<!-- hi -->` | a comment |
| `<svg>...</svg>` | drawings work too |

A new line in the code is only a space on the page, like in HTML. Use `<br/>` for a line break.

### A list of things

```naga
func frontend() {
    let rows = []
    for name in ["Ann", "Bo"] { push(rows, <li>{name}</li>) }
    show(<ul>{rows}</ul>)
}
```

### Your objects as tags

A tag that starts with a capital letter, or has a dot, makes an object. Its attributes are the object's values, and what's inside goes to its `add`.

```naga
import naga ui

func frontend() {
    let window = <ui.Window title="Numbers">
        <ui.Row>
            <ui.Number label="Apples" value={3}/>
            <ui.Number label="Pears" value={5} note="\[green]two more\[\green]"/>
        </ui.Row>
        <ui.Card title="About"><p>Two kinds of <b>fruit</b>.</p></ui.Card>
    </ui.Window>
    window.open()
}
```

### It's safe with text from other people

- What's in `{ }` is always text, never HTML. So nobody can put code on your page by typing it into a box.
- There's no `<script>`, an address can't start with `javascript:`, and `onclick="text"` is a mistake.
- A `private` program can't have links or anything else that opens another address.

## Colours

Colours work in any text, on the page and in the terminal.

```naga
func backend() {
    print("\[green]Saved\[\green] 3 files")
    print("\[red]\[bold]Stop!\[\bold] That didn't work\[\red]")
}
```

- `\[red]` starts it and `\[\red]` ends it. The last one that was opened is closed first.
- There are `red`, `green`, `yellow`, `blue`, `purple`, `cyan`, `orange`, `pink`, `gray`, `white` and `black`.
- `\[#ff8800]` is any other colour. `bold`, `italic` and `underline` work the same way.
- On a page, the named ones get a bit lighter in dark mode, so they stay easy to read.
- `\n` is a line break, as always. Only inside tags it's `<br/>`.
- In a file, or for another program, `print` leaves the colours out.
- A normal `[` doesn't need anything in front of it: `"[red]"` is just text.
- The colours are part of the text, so `len` counts them too.
