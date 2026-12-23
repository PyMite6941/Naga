import sys as _sys

_PLAIN = (int, float, str, bool, type(None), list, dict)


class _Object:
    # What every class in a Naga program extends. __naga__ has the name, the side, and the first value of every variable
    __naga__ = ("", "both", {})

    def __init__(self, *given):
        self.__fill__({} if hasattr(self, "init") else dict(zip(self.__naga__[2], given)))
        if hasattr(self, "init"):
            self.init(*given)

    def __fill__(self, given):
        for name, first in self.__naga__[2].items():
            self.__dict__[name] = given[name] if name in given else first and first()

    def __getattr__(self, name):
        raise AttributeError(f".{name} doesn't exist here")

    def __setattr__(self, name, value):
        if name not in self.__naga__[2]:
            raise AttributeError(f".{name} can't be changed here" if hasattr(self, name) else f".{name} doesn't exist here")
        self.__dict__[name] = value


_classes = {}


def _class(name, above, side, firsts, methods):
    def method(word, run, amount):
        def call(self, *given):
            if len(given) != amount:
                raise TypeError(f"'{word}' needs {amount} argument{'' if amount == 1 else 's'}")
            return run(self, *given)

        return call

    inside = {word: method(word, *found) for word, found in methods.items()}
    made = type(name, (above,), {**inside, "__naga__": (name, side, {**above.__naga__[2], **firsts})})
    _classes[name] = made
    return made


# Objects cross the network, and are saved, as a dictionary with the name of their class in it
_MARK = "naga class"


def _pack(x, saving=False):
    if not isinstance(x, _Object):
        return _plain(x)
    name, side, firsts = x.__naga__
    if side != "both" and not saving:
        raise _Local(f"'{name}' is a {side} class, so its objects can't be sent. Without the word '{side}', a class works on both sides.")
    return {_MARK: name, **{field: getattr(x, field) for field in firsts}}


def _plain(x):
    """Turns things from data packages into values that a page can use. Without packages: whatever has the right functions."""
    if hasattr(x, "gcf") or hasattr(x, "get_figure"):  # all of pyplot, or one part of a picture
        x = x.gcf() if hasattr(x, "gcf") else x.get_figure()
    if hasattr(x, "savefig"):
        return _picture(x)
    if hasattr(x, "to_json") and hasattr(x, "index"):  # pandas
        if hasattr(x, "to_frame"):
            x = x.to_frame("value" if x.name is None else str(x.name))
        # The numbers of the rows aren't data, unless they have a name
        if x.index.name is not None or x.index.dtype.kind not in "iu":
            x = x.reset_index()
        import json

        # Only the day, if every time is midnight
        days = {name: x[name].astype(str).where(x[name].notna(), None) for name, kind in x.dtypes.items() if kind.kind in "Mm"}
        x = x.assign(**{str(name): column for name, column in days.items()}) if days else x
        return json.loads(x.to_json(orient="records", double_precision=15))
    for name in ("to_dicts", "to_list", "tolist"):  # polars, then numpy
        if hasattr(x, name):
            return _no_odd(getattr(x, name)())
    if hasattr(x, "isoformat"):
        return str(x)
    raise TypeError


def _no_odd(x):
    # A missing number is NaN in Python packages, and null in Naga
    if type(x) is float and x - x != 0:
        return None
    if type(x) is list:
        return [_no_odd(item) for item in x]
    return {key: _no_odd(item) for key, item in x.items()} if type(x) is dict else x


def _picture(figure):
    import base64
    import io

    file = io.BytesIO()
    figure.savefig(file, format="png", dpi=150, bbox_inches="tight")
    if plots := _sys.modules.get("matplotlib.pyplot"):
        plots.close(figure)  # or it stays in memory until the program stops
    return "data:image/png;base64," + base64.b64encode(file.getvalue()).decode()


class _Local(RuntimeError):
    pass


def _unpack(x, saving=False):
    if not _classes:
        return x
    if type(x) is list:
        return [_unpack(item, saving) for item in x]
    if type(x) is not dict:
        return x
    x = {key: _unpack(value, saving) for key, value in x.items()}
    made = _classes.get(x.get(_MARK)) if type(x.get(_MARK)) is str else None
    if made is None or made.__naga__[1] != "both" and not saving:
        return x
    result = made.__new__(made)
    result.__fill__(x)
    return result


def _num(x):
    return type(x) in (int, float)


def _whole(x):
    return _num(x) and x == x and abs(x) != float("inf") and x == int(x)


def _own(a, b):
    # Things from python packages (arrays, dates...) follow their own rules
    return _foreign(a) or _foreign(b)


def _foreign(x):
    return type(x) not in _PLAIN and not isinstance(x, _Object)


def _single(x):
    # Something without anything inside that [ ] or for could give
    return type(x) in (int, float, bool, type(None)) or isinstance(x, _Object)


def _add(a, b):
    if (_num(a) and _num(b)) or (type(a) is type(b) and type(a) in (str, list)) or _own(a, b):
        return a + b
    if str in (type(a), type(b)):
        raise TypeError("+ can't join text and something else. Use str(x) first")
    raise TypeError("+ needs two numbers, two strings or two lists")


def _grow(a, b):
    # += adds to the same list instead of making a new one
    if type(a) is list and type(b) is list:
        a.extend(b)
        return a
    return _add(a, b)


def _sub(a, b):
    if (_num(a) and _num(b)) or _own(a, b):
        return a - b
    raise TypeError("- needs two numbers")


def _mul(a, b):
    if (_num(a) and _num(b)) or _own(a, b):
        return a * b
    if type(b) in (str, list):
        a, b = b, a
    if type(a) in (str, list) and _whole(b):
        return a * int(b)
    raise TypeError("* needs two numbers, or text or a list and a whole number")


def _div(a, b):
    if _own(a, b):
        return a / b
    if not (_num(a) and _num(b)):
        raise TypeError("/ needs two numbers")
    if b == 0:
        raise ValueError("division by zero")
    return a / b


def _mod(a, b):
    if _own(a, b):
        return a % b
    if not (_num(a) and _num(b)):
        raise TypeError("% needs two numbers")
    if b == 0:
        raise ValueError("division by zero")
    return a % b


def _floor(a, b):
    if _own(a, b):
        return a // b
    if not (_num(a) and _num(b)):
        raise TypeError("// needs two numbers")
    if b == 0:
        raise ValueError("division by zero")
    return a // b


def _neg(a):
    if _num(a) or _foreign(a):
        return -a
    raise TypeError("- needs a number")


def _comparable(a, b):
    if not ((_num(a) and _num(b)) or (type(a) is str and type(b) is str) or _own(a, b)):
        raise TypeError("< and > need two numbers or two strings")


def _named(x):
    if not _foreign(x):
        raise TypeError("values with a name only work for functions from Python packages")
    return x


def _verdict(x):
    # Comparing a whole column gives a column. Everything else gives true or false
    return bool(x) if type(x).__name__ in ("bool", "bool_") else x


def _less(a, b):
    _comparable(a, b)
    return _verdict(a < b)


def _more(a, b):
    _comparable(a, b)
    return _verdict(a > b)


def _less_eq(a, b):
    _comparable(a, b)
    return _verdict(a <= b)


def _more_eq(a, b):
    _comparable(a, b)
    return _verdict(a >= b)


def _eq(a, b):
    return _verdict(a == b) if _own(a, b) else _equal(a, b)


def _ne(a, b):
    return _verdict(a != b) if _own(a, b) else not _equal(a, b)


def _equal(a, b):
    if (_num(a) and _num(b)) or _own(a, b):
        return bool(a == b)
    if type(a) is not type(b):
        return False
    if type(a) is list:
        return len(a) == len(b) and all(_equal(x, y) for x, y in zip(a, b))
    if type(a) is dict:
        return a.keys() == b.keys() and all(_equal(a[key], b[key]) for key in a)
    return a == b


def _place(box, key):
    if _whole(key) and -len(box) <= key < len(box):
        return int(key)
    raise ValueError("index out of range")


def _get(box, key):
    if type(box) is dict:
        if type(key) is not str:
            raise TypeError("dictionary keys must be strings")
        if key in box:
            return box[key]
        raise ValueError(f"key not found: {key}")
    if type(box) in (list, str, tuple):
        return box[_place(box, key)]
    if not _foreign(box):
        raise TypeError("[ ] needs a list, a string or a dictionary")
    return box[key]


def _slice(box, start, stop):
    if not all(x is None or _whole(x) for x in (start, stop)):
        raise TypeError("[ : ] needs whole numbers")
    if type(box) is dict or _single(box):
        raise TypeError("[ : ] needs a list or a string")
    return box[None if start is None else int(start) : None if stop is None else int(stop)]


def _has(x, box):
    if type(box) in (list, tuple):
        return any(_equal(x, item) for item in box)
    if type(box) is str and type(x) is not str:
        raise TypeError("only text can be in a string")
    if type(box) is dict:
        return type(x) is str and x in box
    if _single(box):
        raise TypeError("in needs a list, a string or a dictionary")
    return bool(x in box)


def _set(box, key, value):
    if type(box) is dict:
        if type(key) is not str:
            raise TypeError("dictionary keys must be strings")
        box[key] = value
    elif type(box) is list:
        box[_place(box, key)] = value
    elif not _foreign(box):
        raise TypeError("only a list or a dictionary can be changed with [ ]")
    else:
        box[key] = value


def _iter(x):
    if type(x) is dict:
        return list(x)
    if _single(x):
        raise TypeError("for needs a list, a string or a dictionary")
    return x


def _steps(start, stop=None, step=1):
    if stop is None:
        start, stop = 0, start
    if not (_whole(start) and _whole(stop) and _whole(step)):
        raise TypeError("range needs whole numbers")
    if step == 0:
        raise ValueError("range can't move in steps of 0")
    return range(int(start), int(stop), int(step))


def _range(*numbers):
    return list(_steps(*numbers))


def _len(x):
    if _single(x):
        raise TypeError("len needs a list, a string or a dictionary")
    return len(x)


def _push(box, x):
    if type(box) is not list:
        raise TypeError("push needs a list")
    box.append(x)


def _number_text(x):
    # Writes numbers the way JavaScript does: 2 and not 2.0
    if type(x) is int:
        return str(x)
    if x != x:
        return "NaN"
    if abs(x) == float("inf"):
        return "Infinity" if x > 0 else "-Infinity"
    if x == 0:
        return "0"
    import decimal as _decimal

    _, digits, power = _decimal.Decimal(repr(abs(x))).as_tuple()
    text = "".join(map(str, digits)).lstrip("0")
    point = len(text) + power
    text = text.rstrip("0")
    if len(text) <= point <= 21:
        text += "0" * (point - len(text))
    elif 0 < point <= 21:
        text = text[:point] + "." + text[point:]
    elif -6 < point <= 0:
        text = "0." + "0" * -point + text
    else:
        sign = "+" if point > 0 else "-"
        text = text[0] + ("." + text[1:] if len(text) > 1 else "") + f"e{sign}{abs(point - 1)}"
    return "-" + text if x < 0 else text


def _str(x):
    return x if type(x) is str else _inside(x)


def _inside(x, short=False):
    # An object inside another one is only its name, because objects often know each other
    if type(x) is str:
        import json as _json

        return _json.dumps(x, ensure_ascii=False)
    if type(x) is bool:
        return "true" if x else "false"
    if x is None:
        return "null"
    if _num(x):
        return _number_text(x)
    if type(x) in (list, tuple):
        return "[" + ", ".join(_inside(item, short) for item in x) + "]"
    if type(x) is dict:
        return "{" + ", ".join(f"{_inside(key)}: {_inside(value, short)}" for key, value in x.items()) + "}"
    if isinstance(x, _Object):
        name, _, firsts = x.__naga__
        return name if short else f"{name} {_inside({field: getattr(x, field) for field in firsts}, True)}"
    return str(x)


def _fail(x):
    raise RuntimeError(_str(x))


def _need_type(x, kind, name):
    kinds = {int: "num", float: "num", str: "str", bool: "bool", list: "list", dict: "dict", type(None): "null"}
    found = x.__naga__[0] if isinstance(x, _Object) else kinds.get(type(x), "something else")
    if found != kind:
        raise TypeError(f"'{name}' has to be a {kind}, but it got {found}")


def _message(error):
    return str(error) or type(error).__name__


def _every(seconds, run):
    # Runs in the background until the program stops
    import _thread
    import time

    def work():
        while True:
            time.sleep(seconds)
            try:
                run()
                _keep()
            except Exception as error:
                print(f"error in 'every': {_message(error)}", file=_sys.stderr, flush=True)

    _thread.start_new_thread(work, ())


# saved let: what's still there the next time. _saved gives the values now
_saved = {}
_kept_text = None


def _saved_file():
    return globals().get("_saved_path", "saved.json")  # main.py puts it there


def _kept(name, first):
    import json

    try:
        with open(_saved_file(), encoding="utf-8") as file:
            old = json.load(file)
        return _unpack(old[name], True) if name in old else first()
    except FileNotFoundError:
        return first()
    except (ValueError, TypeError):
        _sys.exit(f"can't read {_saved_file()}, where the saved variables are. Repair it, or delete it to start again")


def _keep():
    global _kept_text
    if not _saved:
        return
    import json
    import os

    try:
        text = json.dumps({name: read() for name, read in _saved.items()}, ensure_ascii=False, allow_nan=False, default=lambda x: _pack(x, True))
    except (TypeError, ValueError):
        raise RuntimeError("only numbers, strings, true/false, null, lists and dictionaries can be sent to the client") from None
    if text != _kept_text:
        # Written next to it first, so a crash can't leave half a file
        with open(_saved_file() + ".new", "w", encoding="utf-8") as file:
            file.write(text)
        os.replace(_saved_file() + ".new", _saved_file())
        _kept_text = text


def _run_main(main):
    try:
        try:
            main()
        finally:
            _keep()
    except KeyboardInterrupt:
        pass
    except Exception as error:
        _sys.exit(f"error: {_message(error)}")


def _print(x):
    text = _str(x)
    print(_painted(text) if "\x1b" in text else text, flush=True)


def _painted(text):
    # Colours are only for people. A file or another program gets normal text
    import os
    import re

    if not _sys.stdout.isatty() or os.environ.get("NO_COLOR"):
        return re.sub(r"\x1b\[[0-9;]*m", "", text)
    if os.name == "nt":
        import ctypes

        # Old Windows terminals need to be told about colours
        kernel, mode = ctypes.windll.kernel32, ctypes.c_ulong()
        out = kernel.GetStdHandle(-11)
        if kernel.GetConsoleMode(out, ctypes.byref(mode)):
            kernel.SetConsoleMode(out, mode.value | 4)
    return text + "\x1b[0m"
