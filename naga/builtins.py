# The built-in functions: where each one works, and how many arguments it takes
BOTH = ("server", "client")

BUILTINS = {
    "len": (BOTH, 1, 1),
    "str": (BOTH, 1, 1),
    "range": (BOTH, 1, 3),
    "push": (BOTH, 2, 2),
    "fail": (BOTH, 1, 1),
    "print": (("server",), 1, 1),
    "show": (("client",), 1, 1),
    "button": (("client",), 2, 9),
    "input": (("client",), 1, 1),
    "value": (("client",), 1, 1),
    "clear": (("client",), 0, 0),
}

# import js "js:globals" gives the browser's own functions, like python's builtins module
JS_GLOBALS = "js:globals"
