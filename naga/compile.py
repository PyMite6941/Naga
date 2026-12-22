# Runs every step on some Naga source
from naga.checker import check
from naga.errors import NagaError
from naga.lexer import lex
from naga.parser import parse
from naga.write_js import write_js
from naga.write_python import write_python


def compile_source(source):
    try:
        tree = check(parse(lex(source)))
        return write_python(tree), write_js(tree)
    except RecursionError:
        raise NagaError(1, "this program is nested too deeply. Split it into smaller functions.") from None
