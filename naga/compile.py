# Runs every step on some Naga source
import os

from naga.checker import check
from naga.errors import NagaError
from naga.link import Linker, read
from naga.write_js import write_js
from naga.write_python import write_python


def compile_source(source, folder=".", packages=(), linker=None):
    linker = linker or Linker(folder)
    try:
        tree = check(linker.program(source))
        return write_python(tree), write_js(tree, packages)
    except RecursionError:
        raise NagaError(1, "this program is nested too deeply. Split it into smaller functions.") from None


def compile_file(path, packages=()):
    """Gives back server.py, client.js, and every source file that was read."""
    data, text = read(path)
    linker = Linker(os.path.dirname(os.path.abspath(path)), os.path.basename(path))
    server, client = compile_source(text, packages=packages, linker=linker)
    return server, client, [(os.path.abspath(path), data), *linker.sources]
