"""Command line.

naga run FILE        compile, then start the server
naga build FILE      compile into build/
naga convert FILE    turn a .py or .js file into a .naga file
naga tokens FILE     print what the lexer makes
naga tree FILE       print what the parser makes
"""
import argparse
import subprocess
import sys
from pathlib import Path
from pprint import pprint

from naga.compile import compile_source
from naga.convert import ConvertError, convert
from naga.errors import NagaError
from naga.lexer import lex
from naga.parser import parse


def main(argv=None):
    parser = argparse.ArgumentParser(prog="naga", description="Compile, run and convert .naga files")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, about in [
        ("run", "compile, then start the server"),
        ("build", "compile into a folder"),
        ("convert", "turn a .py or .js file into a .naga file"),
        ("tokens", "print what the lexer makes"),
        ("tree", "print what the parser makes"),
    ]:
        command = commands.add_parser(name, help=about)
        command.add_argument("file", type=Path)
        if name in ("run", "build"):
            command.add_argument("--out", type=Path, default=Path("build"), help="output folder (default: build)")
        if name == "run":
            command.add_argument("--port", type=int, default=8000)
        if name == "convert":
            command.add_argument("--out", type=Path, help="output file (default: the same name ending in .naga)")
            command.add_argument("--force", action="store_true", help="replace the output file if it exists")
    args = parser.parse_args(argv)

    # A Windows console that can't show a character should print an escape, not crash
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")

    try:
        # utf-8-sig also accepts files saved by Notepad with a BOM
        source = args.file.read_text(encoding="utf-8-sig")
        return COMMANDS[args.command](args, source)
    except (OSError, UnicodeDecodeError) as problem:
        print(f"can't use {args.file}: {problem}", file=sys.stderr)
    except (NagaError, ConvertError) as problem:
        print(problem, file=sys.stderr)
    return 1


def show_tokens(args, source):
    for token in lex(source):
        print(f"{token.line:>4}  {token.kind:<8} {token.text!r}")
    return 0


def show_tree(args, source):
    pprint(parse(lex(source)))
    return 0


def build(args, source):
    server, client = compile_source(source)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "server.py").write_text(server, encoding="utf-8", newline="\n")
    (args.out / "client.js").write_text(client, encoding="utf-8", newline="\n")
    print(f"wrote {args.out / 'server.py'} and {args.out / 'client.js'}")
    return 0


def run(args, source):
    build(args, source)
    try:
        return subprocess.call([sys.executable, str(args.out / "server.py"), str(args.port)])
    except KeyboardInterrupt:
        return 0


def convert_file(args, source):
    out = args.out or args.file.with_suffix(".naga")
    if out.exists() and not args.force:
        print(f"{out} already exists. Use --force to replace it.", file=sys.stderr)
        return 1
    text, notes = convert(source, args.file.suffix.lower())
    out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {out}")
    for note in notes:
        print(f"note: {note}")
    return 0


COMMANDS = {"run": run, "build": build, "convert": convert_file, "tokens": show_tokens, "tree": show_tree}
