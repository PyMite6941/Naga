# Runs every step on some Naga source
import os

from naga.checker import check
from naga.errors import NagaError
from naga.link import Linker, read
from naga.write_js import write_js
from naga.write_python import write_python


def compile_source(source, folder=".", packages=(), linker=None):
    """Gives back server.py, and the client.js of the first page."""
    server, clients = compile_pages(source, folder, packages, linker)
    return server, clients["/"]


def compile_pages(source, folder=".", packages=(), linker=None):
    """Gives back server.py, and address -> client.js."""
    linker = linker or Linker(folder)
    try:
        tree = linker.program(source)
        pages = tree.pages or {"/": tree}
        for page in pages.values():
            check(page)
        if tree.tests:
            check(tree.tests)
        return write_python(tree), {address: write_js(page, packages) for address, page in pages.items()}
    except RecursionError:
        raise NagaError(1, "this program is nested too deeply. Split it into smaller functions.") from None


def compile_file(path, packages=()):
    """Gives back server.py, address -> client.js, and every source file that was read."""
    data, text = read(path)
    linker = Linker(os.path.dirname(os.path.abspath(path)), os.path.basename(path))
    server, clients = compile_pages(text, packages=packages, linker=linker)
    return server, clients, [(os.path.abspath(path), data), *linker.sources]
