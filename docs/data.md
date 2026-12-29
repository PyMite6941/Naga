---
title: Data science
description: pandas, numpy and matplotlib in Naga, with the tables and pictures on a page
---

# Data science

Python's data packages work in `func backend()`, and the page shows what they found. It all fits in one file.

```
naga new mydata data
cd mydata
naga install
naga run --window
```

![A window with three numbers, a line chart, a matplotlib picture and a table](images/data.png)

That's the app you get: a month of real earthquakes. `naga install` gets pandas and matplotlib, so it needs Python and the internet once.

## The short version

```naga
import naga ui
import python pandas as pd

func backend() {
    let quakes = pd.read_csv("data/earthquakes.csv")

    func strong(least: num) {
        return quakes[quakes["size"] >= least].sort_values("size", ascending=false)
    }
}

func frontend() {
    show(ui.Table(strong(6)))
}
```

- `let quakes` in the backend reads the file once, when the program starts.
- `quakes["size"] >= least` compares a whole column, like in Python.
- `ascending=false` is a value given by name, like in Python. It works for Python packages and [for your own funcs](learn.md#6-funcs-that-are-nice-to-call).
- A table can be given back as it is. The page gets a list of dictionaries, one for each row, and `ui.Table` or a chart can show it.

## What the page gets

| From Python | On the page |
|---|---|
| a pandas or polars table | a list of dictionaries, one for each row |
| a pandas column | the same, with the column's name (or `value`) |
| a numpy array, a polars column | a list |
| one numpy number | a number |
| a date | text, like `2026-12-23` |
| a missing value (`NaN`) | `null` |
| a matplotlib figure | a picture, for `ui.Picture` or `<img src={...}/>` |

The row numbers of a pandas table stay behind. If the rows have names, like after `groupby`, they become the first column.

## Pictures

```naga
import naga ui
import python matplotlib.pyplot as plt

func backend() {
    func drawing() {
        let figure = plt.figure(figsize=[6, 3])
        figure.add_subplot().hist([1, 2, 2, 3, 3, 3, 4, 4, 5], bins=5)
        return figure
    }
}

func frontend() {
    show(ui.Picture(drawing(), "Most of the numbers are close to 3"))
}
```

The second value says what's on the picture, for people who can't see it.

`ui.LineChart` and `ui.BarChart` are lighter, follow dark mode, and show the numbers when you point at them. Use matplotlib for what they can't do.

## Use a table in Naga first

`data.rows(table)` gives you the list on the server, and `data.picture(figure)` the picture as text.

```naga
import naga data
import python pandas as pd

func backend() {
    let table = pd.DataFrame({"name": ["Ann", "Bo"], "age": [30, null]})
    for row in data.rows(table) {
        if row["age"] == null { print("\[red]" + row["name"] + " has no age\[\red]") } else { print(row["name"]) }
    }
}
```

## Good to know

- In an `if`, a whole column isn't true or false. Ask with `.any()` or `.all()`, like in Python.
- `and`, `or` and `not` don't work on whole columns. Use pandas' `query`: `table.query("size > 5 and depth < 10")`.
- There are no tuples. Where a package wants one, a list often works too.
- Loading pandas takes a few seconds the first time, and about one after that.
- Every answer is copied to the page, so send the rows someone looks at, and not a million.
- A program that is `private` can't use Python packages, because they could go online by themselves.
- On Windows, `naga build` puts Python and the packages in the file, so the person you send it to needs neither. With pandas and matplotlib that's about 80 MB. The first start took 25 seconds here, because it unpacks all of that, and later ones about 6. Put your data files next to the program.
