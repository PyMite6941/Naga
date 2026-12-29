import sys as _sys



class _Set:
    """A set that keeps its order, with 1 and true apart. That's how the page's sets work too."""

    __slots__ = ("items",)
    __hash__ = None

    def __init__(self, items=()):
        self.items = {}
        for x in items:
            self.items.setdefault(_in_set(x), x)

    def __iter__(self):
        return iter(list(self.items.values()))  # a copy, so it can change in a loop

    def __len__(self):
        return len(self.items)

    def __eq__(self, other):
        return type(other) is _Set and self.items.keys() == other.items.keys()

    def __contains__(self, x):
        return _simple(x) and _in_set(x) in self.items

    def __getattr__(self, name):
        raise AttributeError(f".{name} doesn't exist here")

    def add(self, x):
        self.items.setdefault(_in_set(x), x)

    def discard(self, x):
        if x in self:
            del self.items[_in_set(x)]

    def remove(self, x):
        if x not in self:
            raise ValueError("set.remove(x): x not in set")
        del self.items[_in_set(x)]

    def union(self, more):
        return _Set([*self, *_iter(more)])

    def intersection(self, other):
        both = _Set(_iter(other))
        return _Set(x for x in self if x in both)

    def difference(self, other):
        less = _Set(_iter(other))
        return _Set(x for x in self if x not in less)

    def issubset(self, other):
        return self.items.keys() <= _Set(_iter(other)).items.keys()

    def issuperset(self, other):
        return self.items.keys() >= _Set(_iter(other)).items.keys()

    def update(self, more):
        self.items = _Set([*self, *_iter(more)]).items

    def copy(self):
        return _Set(self)

    def clear(self):
        self.items = {}


def _simple(x):
    return type(x) in (int, float, str, bool, type(None))


def _in_set(x):
    if not _simple(x):
        raise TypeError("a set can only have numbers, text, true, false and null in it")
    return (x,) if type(x) is bool else x  # to Python, true and 1 are the same


_PLAIN = (int, float, str, bool, type(None), list, dict, _Set)
_missing = type("_Missing", (), {})()  # for a value that a call left out


class _Object:
    # What every class in a Naga program extends. __naga__ has the name, the side, and the first value of every variable
    __naga__ = ("", "both", {})

    def __init__(self, *given):
        self.__fill__({} if hasattr(self, "init") else {name: x for name, x in zip(self.__naga__[2], given) if x is not _missing})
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


def _amount(least, most):
    return f"{least} argument{'' if least == 1 else 's'}" if least == most else f"{least} to {most} arguments"


def _class(name, above, side, firsts, methods):
    def method(word, run, least, names):
        def call(self, *given, **named):
            if named:
                given = _arrange(word, names, least, given, named)
            if not least <= len(given) <= len(names):
                raise TypeError(f"'{word}' needs {_amount(least, len(names))}")
            return run(self, *given)

        return call

    inside = {word: method(word, *found) for word, found in methods.items()}
    made = type(name, (above,), {**inside, "__naga__": (name, side, {**above.__naga__[2], **firsts})})
    _classes[name] = made
    return made


def _arrange(word, names, least, given, named):
    for name in named:
        if name not in names:
            raise TypeError(f"'{word}' doesn't have '{name}'. It has {', '.join(names) or 'no values'}.")
        if names.index(name) < len(given):
            raise TypeError(f"'{name}' already has a value, because the values without a name are used first.")
    result = [*given]
    for name in names[len(given) : max(map(names.index, named)) + 1]:
        if name not in named and names.index(name) < least:
            raise TypeError(f"'{word}' needs a value for '{name}' too.")
        result.append(named.get(name, _missing))
    return result


def _small(amount, run):
    # x => x * 2
    def call(*given):
        if len(given) != amount:
            raise TypeError(f"this func needs {_amount(amount, amount)}")
        return run(*given)

    return call


# Objects cross the network, and are saved, as a dictionary with the name of their class in it
_MARK = "naga class"
_SET_MARK = "naga set"


def _pack(x, saving=False):
    if type(x) is _Set:
        return {_SET_MARK: [*x]}
    if not isinstance(x, _Object):
        return _plain(x)
    name, side, firsts = x.__naga__
    if side != "both" and not saving:
        raise _Local(f"'{name}' belongs to the {'frontend' if side == 'client' else 'backend'}, so its objects can't be sent. A class outside func frontend() and func backend() works on both sides.")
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
    # Only needed for text with "naga in it
    if type(x) is list:
        return [_unpack(item, saving) for item in x]
    if type(x) is not dict:
        return x
    x = {key: _unpack(value, saving) for key, value in x.items()}
    if len(x) == 1 and type(x.get(_SET_MARK)) is list:
        return _Set(x[_SET_MARK])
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


def _pow(a, b):
    if _own(a, b):
        return a**b
    if not (_num(a) and _num(b)):
        raise TypeError("** needs two numbers")
    if a == 0 and b < 0:
        raise ValueError("division by zero")
    result = 1
    if _whole(b):
        # Always in the same order, so the page gets exactly the same answer. Big numbers are the page's numbers too
        base, left = a, abs(int(b))
        while left:
            if left % 2:
                result = _page_number(result * base)
            left //= 2
            if left:
                base = _page_number(base * base)
        if b < 0:
            result = 1 / result if result else float("inf")
    elif a < 0:
        raise ValueError("a number below 0 can only have a whole number after **")
    else:
        try:
            result = float(a) ** b if b != 0.5 else __import__("math").sqrt(a)
        except OverflowError:
            result = float("inf")
    if result != result or abs(result) == float("inf"):
        raise ValueError("this number is too big")
    return result


def _page_number(x):
    return float(x) if type(x) is int and abs(x) > 2**53 else x


def _comparable(a, b):
    if not ((_num(a) and _num(b)) or (type(a) is str and type(b) is str) or _own(a, b)):
        raise TypeError("< and > need two numbers or two strings")


def _named(x):
    if type(x) is list:
        return _Sorter(x)
    if not (_foreign(x) or isinstance(x, _Object)):
        raise TypeError("values with a name only work for your own funcs, and functions from Python packages")
    return x


class _Sorter:
    # people.sort(key=age)
    def __init__(self, items):
        self.items = items

    def __getattr__(self, name):
        raise TypeError("values with a name only work for your own funcs, and functions from Python packages")

    def sort(self, *given, **named):
        for word in named:
            if word not in ("key", "reverse"):
                raise TypeError(f"'sort' doesn't have '{word}'. It has key and reverse.")
        if given:
            raise TypeError("'sort' needs 0 arguments")
        self.items[:] = _sorted_by(self.items, named.get("key"), named.get("reverse", False))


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


def _key(key):
    if type(key) is not str:
        raise TypeError("dictionary keys must be strings")
    return key


def _slice(box, start, stop):
    if not all(x is None or _whole(x) for x in (start, stop)):
        raise TypeError("[ : ] needs whole numbers")
    if type(box) in (dict, _Set) or _single(box):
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


def _parts(x, amount):
    # let a, b = pair
    if _single(x):
        raise TypeError(f"only a list can be split into {amount} names")
    parts = list(_iter(x))
    if len(parts) != amount:
        raise ValueError(f"there are {amount} names, but {len(parts)} value{'' if len(parts) == 1 else 's'}")
    return parts


def _apart(x, amount):
    return [_parts(item, amount) for item in _iter(x)]


# The other built-in functions. Things from packages go to Python's own


def _best(word, python, given, better):
    if len(given) == 1:
        if _foreign(given[0]):
            return python(given[0])
        if _single(given[0]):
            raise TypeError(f"{word} needs a list, or more than one value")
        given = list(_iter(given[0]))
    if not given:
        raise ValueError(f"{word} needs at least one value")
    best = given[0]
    for x in given[1:]:
        if better(x, best):
            best = x
    return best


def _max(*given):
    return _best("max", max, given, lambda x, best: _before(best, x))


def _min(*given):
    return _best("min", min, given, _before)


def _sum(x):
    if _foreign(x):
        return sum(x)
    total = 0
    for item in _iter(x):
        if not (_num(item) or _foreign(item)):
            raise TypeError("sum needs a list of numbers")
        total += item
    return total


def _abs(x):
    if _num(x) or _foreign(x):
        return abs(x)
    raise TypeError("abs needs a number")


def _round(x, digits=0):
    if not (_whole(digits) and -15 <= digits <= 15):
        raise ValueError("round needs a whole number from -15 to 15 for the digits")
    if _foreign(x):
        return round(x, int(digits))
    if not _num(x):
        raise TypeError("round needs a number")
    return round(x, int(digits)) + 0


def _before(a, b):
    # Like <, but lists work too: the first items that differ decide
    if type(a) is list and type(b) is list:
        for x, y in zip(a, b):
            if not _equal(x, y):
                return _before(x, y)
        return len(a) < len(b)
    return bool(_less(a, b))


def _sorted(x):
    items = list(_iter(x))
    if all(type(item) is str for item in items) or all(_num(item) for item in items) or _foreign(x):
        return sorted(items)
    import functools

    return sorted(items, key=functools.cmp_to_key(lambda a, b: -1 if _before(a, b) else int(_before(b, a))))


def _with_keys(x, key):
    items = list(_iter(x))
    if key is not None and not callable(key):
        raise TypeError("key needs a func")
    return items, items if key is None else [key(item) for item in items]


def _sorted_by(x, key, reverse):
    import functools

    items, keys = _with_keys(x, key)
    order = functools.cmp_to_key(lambda a, b: -1 if _before(a, b) else int(_before(b, a)))
    return [items[i] for i in sorted(range(len(items)), key=lambda i: order(keys[i]), reverse=bool(reverse))]


def _best_by(word, x, key, better):
    if _single(x):
        raise TypeError(f"{word} needs a list, or more than one value")
    items, keys = _with_keys(x, key)
    if not items:
        raise ValueError(f"{word} needs at least one value")
    best = 0
    for i in range(1, len(items)):
        if better(keys[i], keys[best]):
            best = i
    return items[best]


def _max_by(x, key):
    return _best_by("max", x, key, lambda x, best: _before(best, x))


def _min_by(x, key):
    return _best_by("min", x, key, _before)


def _reversed(x):
    return list(_iter(x))[::-1]


def _enumerate(x, start=0):
    if not _whole(start):
        raise TypeError("enumerate needs a whole number to start at")
    return [[i, item] for i, item in enumerate(_iter(x), int(start))]


def _zip(*lists):
    return [list(items) for items in zip(*map(_iter, lists))]


def _list(x):
    return list(_iter(x))


def _set_of(x=()):
    return _Set(_iter(x))


def _dict_of(pairs):
    return {_key(key): value for key, value in pairs}


def _any(x):
    return any(map(bool, _iter(x)))


def _all(x):
    return all(map(bool, _iter(x)))


def _int(x):
    if type(x) is str:
        import re

        if not re.fullmatch(r"[+-]?[0-9]+", x.strip()):
            raise ValueError(f"{_inside(x)} isn't a whole number")
        x = int(x.strip()) if len(x) < 300 else float("inf")
    elif _foreign(x):
        return int(x)
    elif not _num(x):
        raise TypeError("int needs text or a number")
    if x != x or abs(x) == float("inf"):
        raise ValueError("this number is too big for int")
    # Bigger ones aren't exact on the page either
    return int(x) if abs(x) < 2**53 else float(x)


def _float(x):
    if type(x) is str:
        import re

        if not re.fullmatch(r"[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?", x.strip()):
            raise ValueError(f"{_inside(x)} isn't a number")
        return float(x)
    if _foreign(x):
        return float(x)
    if not _num(x):
        raise TypeError("float needs text or a number")
    return x


def _input(question=""):
    text = _str(question)
    _sys.stdout.write(_painted(text) if "\x1b" in text else text)
    _sys.stdout.flush()
    line = _sys.stdin.readline()
    if not line:
        raise EOFError("there is nothing more to read")
    return line.rstrip("\r\n")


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
    if type(x) is _Set:
        return "{" + ", ".join(map(_inside, x)) + "}" if x else "set()"
    if isinstance(x, _Object):
        name, _, firsts = x.__naga__
        return name if short else f"{name} {_inside({field: getattr(x, field) for field in firsts}, True)}"
    return str(x)


def _fail(x):
    raise RuntimeError(_str(x))


def _kind(x):
    kinds = {int: "num", float: "num", str: "str", bool: "bool", list: "list", dict: "dict", _Set: "set", type(None): "null"}
    return x.__naga__[0] if isinstance(x, _Object) else kinds.get(type(x), "something else")


def _format(x, text):
    """f"{x:.2f}". The compiler already made sure that the format is right."""
    import re

    if _foreign(x):
        return format(x, text)
    found = re.fullmatch(r"(?:([^{}])?([<>^]))?(\+)?(0)?([1-9][0-9]*)?(,)?(?:\.([0-9]+))?([fd%])?", text)
    fill, align, plus, zero, width, comma, digits, kind = found.groups()
    result, width, digits = _str(x), int(width or 0), int(digits or 6)
    if _num(x):
        if kind == "d" and not _whole(x):
            raise ValueError(f"the format ':{text}' needs a whole number, but it got {result}")
        if kind:
            result = str(abs(int(x))) if kind == "d" else f"{abs(x * 100 if kind == '%' else x):.{digits}f}"
            result = {"inf": "Infinity", "nan": "NaN"}.get(result, result)
        else:
            result = _inside(abs(x))
        if comma and re.fullmatch(r"[0-9.]+", result):
            whole, dot, rest = result.partition(".")
            result = f"{int(whole):,}{dot}{rest}"
        result += "%" if kind == "%" else ""
        sign = "-" if x < 0 and re.search("[1-9I]", result) else plus or ""
        result = sign + (result.rjust(width - len(sign), "0") if zero else result)
    elif plus or zero or comma or kind:
        raise TypeError(f"the format ':{text}' needs a number, but it got {_kind(x)}")
    missing = max(width - len(result), 0)
    before = {"<": 0, ">": missing, "^": missing // 2}[align or (">" if _num(x) else "<")]
    return (fill or " ") * before + result + (fill or " ") * (missing - before)


def _need_type(x, kind, name):
    found = _kind(x)
    if found != kind:
        raise TypeError(f"'{name}' has to be a {kind}, but it got {found}")


# JavaScript's names, and what to write instead
_HABITS = {
    "push": ".append(x)", "length": "len(x)", "size": "len(x)", "toUpperCase": ".upper()", "toLowerCase": ".lower()", "trim": ".strip()",
    "includes": "in, like this: x in list", "indexOf": ".index(x)", "startsWith": ".startswith(x)", "endsWith": ".endswith(x)",
    "concat": "+", "slice": "[ ], like this: list[1:3]", "substring": "[ ], like this: text[1:3]", "shift": ".pop(0)",
    "unshift": ".insert(0, x)", "map": "a list like this: [x * 2 for x in list]", "filter": "a list like this: [x for x in list if x > 1]",
    "forEach": "a loop: for x in list { }",
}  # fmt: skip


def _message(error):
    if isinstance(error, AttributeError) and type(error.obj) in (str, list, dict) and error.name in _HABITS:
        return f".{error.name} doesn't exist here. Use {_HABITS[error.name]}"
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


# private let: every visitor has their own. The server says who's visiting, in _here
_here = __import__("_thread")._local()


class _NoVisitor(RuntimeError):
    pass


class _Mine:
    def __init__(self, firsts):
        self.__dict__["_firsts"] = firsts

    def _values(self, name):
        visitor = getattr(_here, "visitor", None)
        if visitor is None:
            word = name[1:-1].replace("__", ".", 1) if name[0] == "_" else name[:-1]
            raise _NoVisitor(f"every visitor has their own '{word}', and nobody is visiting here. Use it in a func that the page calls, and allow cookies in the browser.")
        return visitor.values

    def __getattr__(self, name):
        values = self._values(name)
        if name not in values:
            values.setdefault(name, self._firsts[name]())
        return values[name]

    def __setattr__(self, name, value):
        self._values(name)[name] = value


# saved let: what's still there the next time. _saved gives the values now
_saved = {}
_kept_text = None


def _saved_file():
    return globals().get("_saved_path", "saved.json")  # main.py puts it there


def _kept(name, first):
    import json

    try:
        with open(_saved_file(), encoding="utf-8") as file:
            text = file.read()
        old = json.loads(text)
        return (_unpack(old[name], True) if '"naga ' in text else old[name]) if name in old else first()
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


def _print(*given):
    text = " ".join(map(_str, given))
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
