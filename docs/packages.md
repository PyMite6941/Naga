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
    venv/          a normal Python virtual environment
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

## Sharing a project

Share `naga.json`, not `naga_env`. Whoever gets it runs `naga install`, and has the same packages.

## Good to know

- `naga add python requests==2.32.0` and `naga add js three@0.170.0` pick a version.
- npm packages need [Node.js](https://nodejs.org). Naga itself doesn't.
- npm's install scripts are turned off, because they let any package run code on your computer. A few packages need them and won't work.
- Without an environment, npm packages come from [esm.sh](https://esm.sh) when the page opens. That's handy for trying things, but add them before you go online.
- `naga.json` fixes the version of each package you added, but not of the packages *they* use.
- If [uv](https://docs.astral.sh/uv/) is installed, Naga uses it for Python packages, because it's faster.
