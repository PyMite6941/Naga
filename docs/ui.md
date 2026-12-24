---
title: Build an app
description: Windows, tables, charts and forms as objects, and one command to start
---

# Build an app from objects

![A spending app with two numbers, a form and a bar chart](images/spending.png)

This is what you get from one command:

```
naga new myapp
cd myapp
naga run --window
```

`naga new` makes a folder with a program that works, some data to try it with, a README and a git repository (if you have git). Change `app.naga`, and run it again.

| Command | Makes |
|---|---|
| `naga new myapp` | a window with a form, a chart, a table and data that's kept |
| `naga new myapp ai` | a private AI that answers questions about your notes. Needs [Ollama](https://ollama.com) |
| `naga new myapp python` | a window whose numbers come from a normal `.py` file. Needs Python |
| `naga new myapp terminal` | a program without a page |
| `naga new .` | the same, in the folder you're in |

In that folder, `naga run` and `naga build` know which file you mean.

## Everything is an object

If you've used Java's Swing, this will feel familiar. Make the parts, put them in a window, and open it:

```naga
import naga ui

func frontend() {
    class Shop extends ui.Window {
        let total = ui.Number("Sold")
        let table = ui.Table()
        let what = ui.Input("What")
        let sold = []

        func init() {
            super.init("My shop")
            self.add(self.total)
            self.add(self.what)
            self.add(ui.Button("Sell", self.sell))
            self.add(self.table)
        }

        func sell() {
            push(self.sold, {"thing": self.what.value(), "price": 3})
            self.total.value = len(self.sold)
            self.table.rows = self.sold
            self.what.put("")
        }
    }

    let shop = Shop()
    shop.open()
}
```

To change what's on the screen, change the object: `self.total.value = 5`. JavaScript draws it again by itself.

You don't need a class for something small:

```naga
import naga ui

func frontend() {
    let window = ui.Window("Tea")
    window.add(ui.BarChart("Cups", {"Green": 3, "Black": 5}))
    window.open()
}
```

## Who does what

- **JavaScript** draws the window, and runs your `client` code.
- **Python's libraries** can prepare the data: `import python statistics`, your own `.py` file, or [a package from PyPI](packages.md).
- **Naga** connects them. You never write a request, HTML or CSS.

```naga
import naga files
import naga ui
import python statistics

func backend() {
    func summary() {
        let result = []
        for quake in files.rows("data/earthquakes.csv") { push(result, quake["size"]) }
        return {"middle": statistics.median(result), "all": len(result)}
    }
}

func frontend() {
    let window = ui.Window("Earthquakes")
    let sizes = summary()
    window.add(ui.Number("Middle size", sizes["middle"], "of " + str(sizes["all"])))
    window.open()
}
```

## A bigger example, with real data

![A month of earthquakes, with numbers, a line chart and a bar chart](images/earthquakes.png)

[quakes.naga](https://github.com/PyMite6941/Naga/blob/main/examples/quakes.naga) shows 488 real earthquakes from the [U.S. Geological Survey](https://earthquake.usgs.gov/earthquakes/feed/) (public domain, a copy from 23 December 2026). Everything changes while you type. It's about 100 lines, and works in the dark too:

![The table of the same app in dark mode, searching for Japan](images/earthquakes-dark.png)

## All the objects

Each of them also works as a [tag](tags.md): `<ui.Card title="Today">{table}</ui.Card>`.

**They hold other things.** `add` gives back what you added, so you can keep it in a variable.

| Object | Does |
|---|---|
| `ui.Window(title)` | the whole page. `open()`, `close()`, `size(width, height)` |
| `ui.Row()` | next to each other, or below each other on a small screen |
| `ui.Column()` | below each other |
| `ui.Card(title)` | a box with a border |
| `ui.Tabs()` | `add(name, thing)` makes a tab, `pick(0)` opens the first one |

All of them except `Tabs` also have `empty()`, which takes everything out.

**They show something.**

| Object | Change |
|---|---|
| `ui.Title(text)`, `ui.Text(text)` | `text` |
| `ui.Number(label, value, note)` | `value`, `note` |
| `ui.Progress(part, label)` | `part`, from 0 to 1 |
| `ui.Table(rows)` | `rows`, a list of dictionaries or objects. Also `columns`, a list of the ones to show, and `picked`, a func that gets the row someone clicks on |
| `ui.BarChart(title, rows)` | `rows`, a list like for a table, or a dictionary like `{"Tea": 3}` |
| `ui.Picture(source, about)` | `source`: a file next to the program, an address, or a [matplotlib picture](data.md). `about` says what's on it |
| `ui.LineChart(title, rows)` | `rows`. Point at the line, or use the arrow keys, to see each value |

A table sorts when you click on a column's name, and starts with 50 rows and a button for the rest. In a chart, the first column has the names, and each other column with numbers gets its own colour, up to 8. Every chart has its numbers in a table below it, for people who can't see the chart.

**People use them.** All of them have `value()`, `put(x)`, and `changed`, a func that runs when someone changes it.

| Object | `value()` gives |
|---|---|
| `ui.Input(label)`, `ui.Area(label)` | text. `Area` has more lines |
| `ui.NumberInput(label)` | a number, or `null` when it's empty |
| `ui.Choice(label, options)` | the chosen text. `offer(options)` replaces the options |
| `ui.Check(label)` | `true` or `false` |
| `ui.Slider(label, least, most)` | a number |
| `ui.Button(text, save)` | (no value) runs the func `save`. `off = true` turns it off |

## Make your own

Extend one of these, or write a [class with a `draw`](objects.md#objects-that-draw-themselves):

```naga
import naga ui

func frontend() {
    class Stars extends ui.Card {
        let amount = 0

        func draw() {
            super.draw()
            let text = ""
            for i in range(5) { if i < self.amount { text += "★" } else { text += "☆" } }
            show(text)
            button("More", self.more)
        }

        func more() { self.amount = (self.amount + 1) % 6 }
    }

    show(Stars("How was it?"))
}
```

## Give it to someone

`naga build` makes one file that opens as its own [window](windows.md). Files like `data/spending.csv` aren't inside, so put them next to it.
