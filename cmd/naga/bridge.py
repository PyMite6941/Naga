# Runs next to a native Naga program, only when that program imports a Python package.
# Naga sends one request at a time on a connection, and gets one answer. See "Python packages" in COMPILER.md
#
# Text, numbers, true, false and null travel as JSON. Everything else is a list that starts with its kind:
#   ["l", number, items], ["d", number, pairs]   a list or dictionary. The number is its place in this message
#   ["s", number, items]                         a set
#   ["r", number]                                one that was already in this message
#   ["o", id]   something that stays here        ["f", id]   a Naga function        ["n", "nan"]   an odd number
import importlib
import importlib.util
import json
import os
import socket
import struct
import sys
import threading

HELP = {}
exec(compile(SOURCE, "helpers.py", "exec"), HELP)
BIGGEST = 2**53

kept = {}  # id -> [thing, how many times Naga has it]
known = {}  # id(thing) -> its id
lock = threading.Lock()
here = threading.local()
functions = {}


def keep(x):
    with lock:
        key = known.get(id(x))
        if key is None:
            keep.last += 1
            key = known[id(x)] = keep.last
            kept[key] = [x, 0]
        kept[key][1] += 1
        return key


keep.last = 0


def forget(keys):
    with lock:
        for key in keys:
            kept[key][1] -= 1
            if kept[key][1] == 0:
                known.pop(id(kept.pop(key)[0]))


class Function:
    # A Naga function that was given to a Python package
    def __init__(self, key):
        self.key = key

    def __call__(self, *values):
        line = getattr(here, "line", None)
        if line is None:
            raise RuntimeError("a Naga function can't be called after the program has moved on")
        message = Message()
        line.send({"f": self.key, "v": [message.pack(x, 0) for x in values]})
        answer = line.serve(True)
        if "e" in answer:
            raise RuntimeError(answer["e"])
        return Message().unpack(answer["v"])


class Message:
    def __init__(self):
        self.boxes = []  # (list or dictionary, what was in it before)
        self.places = {}

    def unpack(self, x):
        if type(x) is not list:
            return x
        kind, value = x[0], x[1]
        if kind == "o":
            return kept[value][0]
        if kind == "r":
            return self.boxes[value][0]
        if kind == "n":
            return float(value)
        if kind == "f":
            return functions.setdefault(value, Function(value))
        box = [] if kind == "l" else {} if kind == "d" else HELP["_Set"]()
        before = []
        self.places[id(box)] = len(self.boxes)
        self.boxes.append((box, before))
        if kind == "s":
            for item in x[2]:
                box.add(item)
            before.extend(box)
        elif kind == "l":
            box.extend(map(self.unpack, x[2]))
            before.extend(box)
        else:
            for key, item in x[2]:
                box[key] = self.unpack(item)
            before.extend(box.items())
        return box

    def pack(self, x, most):
        # most is how many times a list can be in use if nothing in Python holds on to it.
        # Those are copied to Naga. The others stay here, so changing them changes the real one
        kind = type(x)
        if x is None or kind is bool or kind is str:
            return x
        if kind is int and -BIGGEST <= x <= BIGGEST:
            return x
        if kind is float:
            return x if x - x == 0 else ["n", str(x)]
        if kind is Function:
            return ["f", x.key]
        if kind is list or kind is dict:
            place = self.places.get(id(x))
            if place is not None:
                return ["r", place]
            if sys.getrefcount(x) <= most:
                if kind is list:
                    return ["l", -1, [self.pack(item, IN_LIST) for item in x]]
                if all(type(key) is str for key in x):
                    return self.pairs(x)
        if kind is HELP["_Set"]:
            # These are always copied. Only Naga's own code makes them, so nothing in Python holds on to one
            place = self.places.get(id(x))
            return ["r", place] if place is not None else ["s", -1, [self.pack(item, 0) for item in x]]
        return ["o", keep(x)]

    def pairs(self, x):
        values = list(x.values())
        packed = [self.pack(item, IN_DICT) for item in values]
        return ["d", -1, list(map(list, zip(x, packed)))]

    def changes(self):
        # What Python changed in the lists and dictionaries it was given
        result = []
        for place, (box, before) in enumerate(self.boxes):
            if type(box) is list:
                if len(box) != len(before) or any(a is not b for a, b in zip(box, before)):
                    values = list(box)
                    result.append([place, ["l", -1, [self.pack(item, IN_DICT) for item in values]]])
            elif type(box) is not dict:
                if list(box) != before:
                    result.append([place, ["s", -1, [self.pack(item, 0) for item in box]]])
            else:
                now = list(box.items())
                if len(now) != len(before) or any(a[0] != b[0] or a[1] is not b[1] for a, b in zip(now, before)):
                    del now
                    if not all(type(key) is str for key in box):
                        raise TypeError("dictionary keys must be strings")
                    result.append([place, self.pairs(box)])
        return result


class Counter(Message):
    # Finds out what sys.getrefcount says about a list that nothing else uses
    def pack(self, x, most):
        kind = type(x)
        return sys.getrefcount(x)


def measure():
    counter = Counter()
    in_list = [counter.pack(item, 0) for item in [[]]][0]
    values = list({"a": []}.values())
    return in_list, [counter.pack(item, 0) for item in values][0]


IN_LIST, IN_DICT = measure()


def kind_of(x):
    kinds = {int: "num", float: "num", str: "str", bool: "bool", list: "list", dict: "dict", type(None): "null"}
    return kinds.get(type(x), "something else")


def as_index(x):
    return int(x) if HELP["_whole"](x) else x


def as_json(x):
    try:
        return json.dumps(x, allow_nan=False, default=HELP["_pack"])
    except (TypeError, ValueError, RecursionError):
        return None


def next_item(steps):
    for x in steps:
        return [x]
    return []


# The packages that people know by another name than the one on PyPI
ON_PYPI = {"PIL": "pillow", "cv2": "opencv-python", "sklearn": "scikit-learn", "bs4": "beautifulsoup4", "yaml": "pyyaml", "dotenv": "python-dotenv"}


def load(name):
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as problem:
        missing = (problem.name or name).split(".")[0]
        if importlib.util.find_spec(missing):
            raise ImportError(f"the Python package {missing} doesn't have {problem.name}") from None
        raise ImportError(f"there is no Python package called '{missing}' here. Add it with: naga add python {ON_PYPI.get(missing, missing)}") from None


WORK = {
    "import": load,
    "help": lambda name, *a: HELP[name](*a),
    "call": lambda name, function, *a: function(*a),
    "method": lambda name, box, *a: getattr(box, name)(*a),
    "named": lambda name, box, named, *a: getattr(box, name)(*a, **named),
    "attr": lambda name, box: getattr(box, name),
    "setattr": lambda name, box, value: setattr(box, name, value),
    "true": lambda name, x: bool(x),
    "iter": lambda name, x: iter(HELP["_iter"](x)),
    "next": lambda name, steps: next_item(steps),
    "kind": lambda name, x: kind_of(x),
    "index": lambda name, x: as_index(x),
    "json": lambda name, x: as_json(x),
}


class Line:
    def __init__(self, connection):
        self.connection = connection

    def read(self, size):
        data = b""
        while len(data) < size:
            try:
                part = self.connection.recv(min(size - len(data), 1 << 20))
            except OSError:
                part = b""
            if not part:
                os._exit(0)  # the Naga program has stopped
            data += part
        return data

    def receive(self):
        return json.loads(self.read(struct.unpack(">I", self.read(4))[0]))

    def send(self, message):
        data = json.dumps(message).encode()
        self.connection.sendall(struct.pack(">I", len(data)) + data)

    def serve(self, one=False):
        # one is for waiting until a Naga function is done. It can ask for more in the meantime
        while True:
            request = self.receive()
            if "op" not in request:
                return request
            self.send(self.answer(request))

    def answer(self, request):
        message = Message()
        try:
            values = [message.unpack(x) for x in request["a"]]
            forget(request["x"])
            box = [WORK[request["op"]](request["name"], *values)]
            answer = {"v": [message.pack(item, IN_LIST) for item in box][0]}
            changes = message.changes()
            if changes:
                answer["w"] = changes
            return answer
        except SystemExit as problem:
            code = problem.code
            if code is not None and type(code) is not int:
                print(code, file=sys.stderr)
                code = 1
            return {"exit": code or 0}
        except KeyboardInterrupt:
            return {"exit": 130}
        except Exception as problem:
            try:
                return {"e": HELP["_message"](problem), "w": message.changes()}
            except Exception:
                return {"e": HELP["_message"](problem)}
        finally:
            for stream in (sys.stdout, sys.stderr):
                try:
                    stream.flush()
                except (OSError, ValueError, AttributeError):
                    pass


def visitor(connection, token):
    line = Line(connection)
    connection.settimeout(10)
    if line.read(len(token)) != token:
        connection.close()
        return
    connection.settimeout(None)
    here.line = line
    line.serve()


def listen(server, token):
    while True:
        connection = server.accept()[0]
        connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        threading.Thread(target=visitor, args=(connection, token), daemon=True).start()


def start(connection, token, words, folder):
    sys.argv = words
    # Last, so a file next to the program can't replace one of Python's own modules
    sys.path[:] = [path for path in sys.path if path] + [folder]
    connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    server = socket.create_server(("127.0.0.1", 0))
    threading.Thread(target=listen, args=(server, token.encode()), daemon=True).start()
    here.line = Line(connection)
    here.line.send({"port": server.getsockname()[1]})
    here.line.serve()
