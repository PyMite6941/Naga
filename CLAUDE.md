# CLAUDE.md: Naga

An open source language: one `.naga` file becomes a Python server and a JavaScript page.
JavaScript's braces, Python's logic. It has to stay easy for people who know either one.

- `COMPILER.md` is the rulebook. Change it first when the language changes. `docs/` is the website for users (GitHub Pages builds it from Markdown).
- Claude writes the code in this project. Matt asked for that on 2026-12-22, after first planning to write it himself.
- `naga/` only uses the Python 3.10+ standard library.
- `runtime/helpers.py` and `runtime/helpers.js` must match, messages included.
- `naga/library/` is written in Naga: libraries that hold server and page code together.
- `main.py` and the generated server stay quick to start. Import slow modules only where they're used, and measure.
- Mistakes in a user's program raise `NagaError(line, message)`, and the message says how to fix it.
- The converter never changes meaning silently: convert it, add a note, or refuse with a line number.
- Run `python -m pytest` after every change. The tests that need Node are skipped without it.
- If `docs/DEVLOG.md` exists (it's gitignored), read it first and add to it.
