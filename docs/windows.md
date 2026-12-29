---
title: Windows
description: Turn a Naga program into an app with its own window
---

# Make an app with a window

This page is about the window itself. To fill it with tables, charts and forms, see [Build an app](ui.md).

```naga
import naga window
import python platform

func backend() {
    func computer() { return platform.system() + " " + platform.release() }
}

func frontend() {
    window.title("About this computer")
    window.size(500, 300)
    show(computer())
}
```

Save it as `about.naga`, and build it:

```
naga build about.naga
```

You get one file, like `build/about.exe`. Double-click it, and it opens in its own window, without tabs, an address bar or a terminal. Closing the window stops the program.

To try it without building, use `naga about.naga --window`.

## Which part does what

| Part | Runs in | Can use |
|---|---|---|
| `func frontend()` | the window, as JavaScript | npm packages, and everything a browser can do |
| `func backend()` | Naga's own engine, with Python's rules | Python packages, files, the internet and AI |

You write both in Naga. When you need something that already exists, `import js` brings it from JavaScript, and `import python` brings it from Python.

## The window library

| Function | Where | Does |
|---|---|---|
| `window.title(name)` | frontend | changes the text at the top |
| `window.size(width, height)` | frontend | changes the size, but not in a browser tab |
| `window.close()` | frontend | closes the window, and with it the program |

## What's inside the file

- Naga's engine, your source code and your npm packages. Your code can be read by whoever has the file, so don't put passwords in it.
- **On Windows, also Python**, if you use a Python package: Python itself, the packages in `naga_env`, and the `.py` files next to your program that it imports. That adds about 12 MB, and more for big packages: about 70 MB for pandas and matplotlib. The packages' own tests stay out. The first start is slower, because it unpacks Python into the user's cache folder.
- On Mac and Linux, Python isn't inside. The other computer needs it, with the same packages.
- Other files, like pictures that your `.py` files open, aren't inside. Put them next to the program.

`naga build --no-python` leaves Python out.

## Good to know

- Edge or Chrome draws the window. Windows has Edge already. On Mac and Linux, one of them (or Chromium) has to be installed.
- The window is slower to open than Naga itself, because a browser has to start: expect a second or more.
- The window takes about 130 MB of memory, and Naga itself about 10 MB.
- Variables made with `saved let`, and the tables of a [database](libraries.md#database), are kept next to the program, so put it in a folder where it can write, not in Program Files. It can only be open once at a time.
- A program works on the same kind of computer as yours, so a Windows one is made on Windows.
- To use a built program as a normal website, start it with a port: `about.exe --port 8000`. See [Go online](online.md).
- Windows may warn people about a program from the internet that isn't signed.
