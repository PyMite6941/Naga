# CLAUDE.md: Naga

An open source language: one `.naga` file becomes a Python server and a JavaScript page.
JavaScript's braces, Python's logic. It has to stay easy for people who know either one.

- `COMPILER.md` is the rulebook. Change it first when the language changes. `docs/` is the website for users (GitHub Pages builds it from Markdown).
- Claude writes the code in this project. Matt asked for that on 2026-12-22, after first planning to write it himself.
- A program's structure is `func frontend() { }` and `func backend() { }`. Matt requires that, so every example, template and doc uses it, and `func` instead of `fn`.
- Mistakes should be as good as Rust's: exact spot, how to fix it, a code in `cmd/naga/explain.go`. See "Mistakes" in COMPILER.md.
- `cmd/naga/` (Go, standard library only) is the `naga` people use. `naga/` is the Python version: it's the reference that the native one is checked against, and it holds the converters. It only uses the Python 3.10+ standard library.
- `runtime/helpers.py`, `runtime/helpers.js` and `cmd/naga/values.go` must match, messages included. Change the parser, checker or JavaScript writer in both versions. `python -m tests.fuzz_native` finds differences.
- A library function that needs the computer has a Go version in `cmd/naga/natives.go`.
- `editors/vscode/` is the VS Code plugin. It has no packages, and gets its mistakes from `naga check --json`. Its colours need every new word of the language.
- `naga/library/` is written in Naga: libraries that hold server and page code together.
- `main.py` and the generated server stay quick to start. Import slow modules only where they're used, and measure.
- Mistakes in a user's program raise `NagaError(line, message)`, and the message says how to fix it.
- The converter never changes meaning silently: convert it, add a note, or refuse with a line number.
- Run `python -m pytest` after every change. The tests that need Node or Go are skipped without them.
- If `docs/DEVLOG.md` exists (it's gitignored), read it first and add to it.
