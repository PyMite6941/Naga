# Turns Python or JavaScript source into Naga source
#
# source -> its own tree (Python's ast, or js_parser.py) -> Naga tree -> format.py -> Naga text
#
# Anything Naga can't do is reported with its line number. It is never quietly dropped
from naga.checker import check
from naga.convert.common import ConvertError
from naga.convert.from_js import convert_js
from naga.convert.from_python import convert_python
from naga.errors import NagaError
from naga.format import write_naga
from naga.lexer import lex
from naga.parser import parse


def convert(source, kind):
    # kind is a file ending like ".py". Returns the Naga text and a list of notes
    if kind in (".py", ".pyw"):
        tree, notes = convert_python(source)
    elif kind in (".js", ".mjs"):
        tree, notes = convert_js(source)
    else:
        raise ConvertError([(0, f"only .py and .js files can be converted, not '{kind}'.")])
    text = write_naga(tree)
    try:
        check(parse(lex(text)))
    except NagaError as problem:
        # The converter should never write a broken program, so say so instead of saving it
        raise ConvertError([(0, f"the converted program has a mistake, so it wasn't saved: {problem}")]) from None
    return text, notes


__all__ = ["ConvertError", "convert"]
