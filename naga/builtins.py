# The built-in functions: where each one works, and how many arguments it takes
BOTH = ("server", "client")

# Where a program starts. Everything inside func frontend() runs on the page, and everything inside func backend() on the server
START = {"frontend": "client", "backend": "server"}
PLACES = {"client": "the frontend", "server": "the backend"}

BUILTINS = {
    "len": (BOTH, 1, 1),
    "str": (BOTH, 1, 1),
    "range": (BOTH, 1, 3),
    "push": (BOTH, 2, 2),
    "fail": (BOTH, 1, 1),
    "print": (("server",), 0, 99),
    "show": (("client",), 1, 99),
    "button": (("client",), 2, 9),
    "input": (BOTH, 0, 1),
    "value": (("client",), 1, 1),
    "clear": (("client",), 0, 0),
}

# A program can use these names for its own things too. The parser puts a . in front when the built-in one is meant
SPARE = {
    "max": (BOTH, 1, 99), "min": (BOTH, 1, 99), "sum": (BOTH, 1, 1), "abs": (BOTH, 1, 1), "round": (BOTH, 1, 2),
    "sorted": (BOTH, 1, 1), "reversed": (BOTH, 1, 1), "enumerate": (BOTH, 1, 2), "zip": (BOTH, 2, 9),
    "int": (BOTH, 1, 1), "float": (BOTH, 1, 1), "list": (BOTH, 1, 1), "any": (BOTH, 1, 1), "all": (BOTH, 1, 1),
    "set": (BOTH, 0, 1),
}  # fmt: skip
BUILTINS |= {f".{name}": rule for name, rule in SPARE.items()}
# Only the parser writes these. parts takes a value apart: let a, b = pair. format is f"{x:.2f}", and dict_of is {a: b for a, b in pairs}.
# The others are sorted, max and min with key= or reverse=. Those call a func, so the page has to wait for them
BUILTINS |= {".parts": (BOTH, 2, 2), ".format": (BOTH, 2, 2), ".dict_of": (BOTH, 1, 1), ".sorted_by": (BOTH, 3, 3), ".max_by": (BOTH, 2, 2), ".min_by": (BOTH, 2, 2)}
# What a built-in is called in helpers.py and helpers.js, if it isn't its own name with a _ in front
HELPER = {".set": "_set_of"}
WAITS = (".sorted_by", ".max_by", ".min_by")

# import js "js:globals" gives the browser's own functions, like python's builtins module
JS_GLOBALS = "js:globals"
