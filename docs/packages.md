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

func backend() {
    func status(url: str) {
        return requests.get(url).status_code
    }
}

func frontend() {
    show(status("https://example.com"))
    confetti()
}
```

## Every kind of import

| Write | Gives you | Works in |
|---|---|---|
| `import python math` | a Python module or package | the backend |
| `import python os.path as paths` | a module inside a package. It needs a short name | the backend |
| `import python helper` | your own `helper.py`, next to the program | the backend |
| `import js "canvas-confetti" as confetti` | an npm package. It always needs a name | the frontend |
| `import js "js:globals" as web` | the browser's own functions, like `web.Math` | the frontend |
| `import naga files` | a [library that comes with Naga](libraries.md), or one you put in `naga_env/libraries` | depends on the library |
| `import "greet.naga" as greet` | a [file of yours](#your-own-files) | both |

A name without quotes after `naga` is always a library, and a name in quotes that ends in `.naga` is always your own file. So your file can be called `math.naga`, and `import naga math` still gives you Naga's math.

An import goes at the top of the file, or directly in the part that uses it:

```naga
func backend() {
    import python math

    func root(x: num) { return math.sqrt(x) }
}

func frontend() {
    import js "js:globals" as web

    <p>{root(web.Math.max(9, 4))}</p>
}
```

## Your own files

When a program gets long, move a part of it into another file. Say this is `shapes.naga`:

```naga
func backend() {
    func area(width, height) { return width * height }
}
```

A program next to it uses it like this:

```
import "shapes.naga" as shapes

print(shapes.area(3, 4))
```

- You can leave out `as shapes`. Then the file's own name is used.
- The path starts at the folder of the file that the import is in: `import "parts/menu.naga"` is a file in the folder `parts`.
- The file has to be in the program's folder, or in a folder inside it. Then `naga build` always finds everything.
- Capital letters have to match, so a program from Windows works on Linux too.

[Your own library](libraries.md#your-own-library) says what can be in such a file.

If a Python package isn't there, Naga says how to get it: `Add it with: naga add python pillow`.

## Named values

Many Python functions have named values. They come after the others, like in Python:

```naga
import python json

func backend() {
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
