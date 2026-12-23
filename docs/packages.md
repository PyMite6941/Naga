---
title: Packages
description: Python and npm packages in one environment folder
---

# Packages

One command makes one folder for both worlds.

```
naga env
naga add python requests
naga add js canvas-confetti
```

```
naga.json          what your program needs, with exact versions
naga_env/
    venv/          a normal Python virtual environment, made when you add a Python package
    node_modules/  normal npm packages
    web/           each npm package, packed into one file for the page
    libraries/     Naga libraries you downloaded
```

Then import them. Nothing needs to be activated:

```naga
import python requests
import js "canvas-confetti" as confetti

server fn status(url: str) {
    return requests.get(url).status_code
}

client fn main() {
    show(status("https://example.com"))
    confetti()
}
```

## Named values

Many Python functions have named values. They come after the others, like in Python:

```naga
import python json

server fn main() {
    print(json.dumps({"b": 1, "a": 2}, indent=4, sort_keys=true))
}
```

Only functions from Python packages have these, called with a dot. For your own functions, give the values in order.

pandas, numpy and matplotlib have [a page of their own](data.md).

## Sharing a project

Share `naga.json`, not `naga_env`. Whoever gets it runs `naga install`, and has the same packages.

## Good to know

- `naga add python requests==2.32.0` and `naga add js three@0.170.0` pick a version.
- Naga itself doesn't need Python or Node.js. Python packages need [Python](https://python.org) every time the program runs. npm packages need [Node.js](https://nodejs.org) only while you add them.
- A program with a Python package starts slower, because Python has to start too.
- A Python function gets a copy of a list or dictionary. If it changes it, your list changes too, but only until the function is done.
- npm's install scripts are turned off, because they let any package run code on your computer. A few packages need them and won't work.
- Without an environment, npm packages come from [esm.sh](https://esm.sh) when the page opens. That's handy for trying things, but add them before you go online.
- `naga.json` fixes the version of each package you added, but not of the packages *they* use.
- If [uv](https://docs.astral.sh/uv/) is installed, Naga uses it for Python packages, because it's faster.
