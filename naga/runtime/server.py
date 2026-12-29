

# A small web server. Python's own takes longer to load than a whole Naga program
import _socket
import _thread
import os as _os
import time as _time

_ICON = b"""@ICON@"""
_PAGE = b"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>Naga</title>
<link rel="icon" type="image/svg+xml" href="/icon.svg">
<style>
:root { color-scheme: light dark }
body { font: 1rem/1.5 system-ui, sans-serif; max-width: 40rem; margin: 2rem auto; padding: 0 1rem }
button, input { font: inherit; padding: .3rem .7rem }
label { display: block; margin: .5rem 0 }
p { white-space: pre-wrap }
.error { color: light-dark(#b00020, #ff8a9a) }
</style>
<body></body>
<script type="module" src="/client.js"></script>
</html>
"""
_FOLDER = _os.path.dirname(_os.path.abspath(__file__))
_CANNOT_SEND = "only numbers, strings, true/false, null, lists and dictionaries can be sent to the client"
_MAX_HEAD = 32_000
_MAX_REQUEST = 1_000_000
_MAX_SECONDS = 30
_MAX_CONNECTIONS = 200
_CALLS_PER_MINUTE = 120  # for each visitor, when online
_STATUS = {200: "OK", 400: "Bad Request", 403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed",
           413: "Content Too Large", 415: "Unsupported Media Type", 429: "Too Many Requests",
           500: "Internal Server Error", 503: "Service Unavailable"}
_hosts = ["127.0.0.1", "localhost"]
_online = False
_visits = {}
_connections = []


class _Refuse(Exception):
    pass


_live_lock = _thread.allocate_lock()
_live_last = [int(_time.time() * 1000), ""]  # the version goes up each time a value changes


def _live_now():
    with _live_lock:
        while True:
            try:
                text = _json().dumps({name: read() for name, read in _live.items()}, allow_nan=False, default=_pack)
                break
            except _Local as problem:
                raise _Refuse(500, problem.args[0]) from None
            except RuntimeError:
                continue  # another visitor changed it while we were reading
            except (TypeError, ValueError):
                raise _Refuse(500, "a live let can only have numbers, strings, true/false, null, lists and dictionaries") from None
        if text != _live_last[1]:
            _live_last[:] = _live_last[0] + 1, text
        return f'{{"version": {_live_last[0]}, "values": {text}}}'


def _stream(connection):
    # Stays open, and sends the live values whenever they change
    now = _live_now()
    connection.settimeout(_MAX_SECONDS)
    connection.sendall(
        b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream; charset=utf-8\r\nX-Content-Type-Options: nosniff\r\n"
        b"Cache-Control: no-cache\r\nX-Accel-Buffering: no\r\nConnection: close\r\n\r\n"
    )
    sent, quiet = None, 0
    while True:
        if now != sent:
            connection.sendall(f"data: {now}\n\n".encode())
            sent, quiet = now, 0
        elif quiet > 150:
            connection.sendall(b":\n\n")  # finds out if the visitor left
            quiet = 0
        _time.sleep(0.1)
        quiet += 1
        now = _live_now()


def _send_values(connection, values):
    # For a function with yield. Every line is JSON, and the last one has no value in it
    json = _json()
    connection.settimeout(_MAX_SECONDS)
    connection.sendall(
        b"HTTP/1.1 200 OK\r\nContent-Type: application/x-ndjson; charset=utf-8\r\nX-Content-Type-Options: nosniff\r\n"
        b"X-Frame-Options: DENY\r\nReferrer-Policy: no-referrer\r\nCache-Control: no-cache\r\nConnection: close\r\n\r\n"
    )
    def pieces():
        try:
            for value in values:
                try:
                    yield json.dumps({"value": value}, allow_nan=False, default=_pack)
                except (TypeError, ValueError, RecursionError):
                    raise RuntimeError(_CANNOT_SEND) from None
            _keep()
            yield f'{{"live": {_live_now()}}}' if _live else "{}"
        except _Refuse as problem:
            yield json.dumps({"error": problem.args[1]})
        except Exception as problem:
            print(f"error in the backend: {type(problem).__name__}: {problem}", file=_sys.stderr, flush=True)
            yield json.dumps({"error": _message(problem)})

    try:
        for line in pieces():
            connection.sendall(line.encode() + b"\n")
    finally:
        values.close()  # stops it when the visitor left early


def _json():
    # Loaded after the server has started, because it's slow
    import json

    return json


def _receive(connection, size, end):
    connection.settimeout(max(0.01, end - _time.monotonic()))
    data = connection.recv(size)
    if not data:
        raise ConnectionError
    return data


def _read_head(connection, end):
    data = b""
    while b"\r\n\r\n" not in data:
        if len(data) > _MAX_HEAD:
            raise _Refuse(413, "the request is too big")
        data += _receive(connection, 8192, end)
    head, body = data.split(b"\r\n\r\n", 1)
    first, *lines = head.decode("latin-1").split("\r\n")
    parts = first.split(" ")
    if len(parts) != 3 or not parts[2].startswith("HTTP/1."):
        raise _Refuse(400, "that isn't a web request")
    headers = {}
    for line in lines:
        name, colon, value = line.partition(":")
        name = name.lower()
        # Anything unclear is refused, because guessing is how servers get tricked
        if not colon or not name or name != name.strip() or name in headers and name in ("host", "content-length"):
            raise _Refuse(400, "that isn't a web request")
        headers[name] = value.strip()
    if "transfer-encoding" in headers:
        raise _Refuse(400, "send a Content-Length")
    return parts[0], parts[1], headers, body


def _call(connection, path, headers, body, end):
    if headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise _Refuse(415, "send application/json")
    # The name is only ever looked up in this table
    found = _functions.get(path.removeprefix("/call/")) if path.startswith("/call/") else None
    if found is None:
        raise _Refuse(404, "no such server function")
    length = headers.get("content-length", "")
    if not (length.isascii() and length.isdigit()) or len(length) > 9 or int(length) > _MAX_REQUEST:
        raise _Refuse(413, "the request is too big")
    while len(body) < int(length):
        body += _receive(connection, 65536, end)
    function, least, most = found
    json = _json()
    try:
        values = json.loads(body[: int(length)])
    except (ValueError, RecursionError):
        raise _Refuse(400, "that isn't JSON") from None
    if type(values) is not list or not least <= len(values) <= most:
        raise _Refuse(400, f"this function needs {_amount(least, most).replace('argument', 'value')}")
    try:
        if b'"naga ' in body:
            left_out = {"naga missing": True}
            if left_out in values[:least]:
                raise _Refuse(400, "this function needs that value")
            values = [_missing if x == left_out else _unpack(x) for x in values]
        result = function(*values)
    except _Refuse:
        raise
    except Exception as problem:
        print(f"error in the backend: {type(problem).__name__}: {problem}", file=_sys.stderr, flush=True)
        raise _Refuse(500, _message(problem)) from None
    if hasattr(result, "send") and hasattr(result, "gi_frame"):
        return result
    try:
        _keep()
        text = json.dumps({"result": result}, allow_nan=False, default=_pack)
        return (f'{text[:-1]}, "live": {_live_now()}}}' if _live else text).encode()
    except _Local as problem:
        raise _Refuse(500, problem.args[0]) from None
    except (TypeError, ValueError, RecursionError):
        raise _Refuse(500, _CANNOT_SEND) from None


def _file(path):
    if path == "/":
        return "text/html", _PAGE
    if path == "/icon.svg":
        return "image/svg+xml", _ICON
    if path == "/client.js":
        with open(_os.path.join(_FOLDER, "client.js"), "rb") as file:
            return "text/javascript", file.read()
    folder = _os.path.join(_FOLDER, "packages")
    name = path.removeprefix("/packages/")
    if path.startswith("/packages/") and _os.path.isdir(folder) and name in _os.listdir(folder):
        with open(_os.path.join(folder, name), "rb") as file:
            return "text/javascript", file.read()
    raise _Refuse(404, "not found")


def _check_visitor(address, headers):
    # Stops another website pointing its own address at this server
    if headers.get("host", "").rsplit(":", 1)[0].lower() not in _hosts:
        raise _Refuse(403, "wrong host")
    if _online:
        # The hosting company's server adds the visitor's address at the end
        visitor = headers.get("x-forwarded-for", address).split(",")[-1].strip()
        minute = int(_time.monotonic() // 60)
        if _visits.get("minute") != minute:
            _visits.clear()
            _visits["minute"] = minute
        _visits[visitor] = _visits.get(visitor, 0) + 1
        if _visits[visitor] > _CALLS_PER_MINUTE:
            raise _Refuse(429, "too many requests. Wait a minute")


def _answer(connection, address):
    status, kind, body = 200, "application/json", b""
    end = _time.monotonic() + _MAX_SECONDS
    try:
        try:
            if len(_connections) > _MAX_CONNECTIONS:
                raise _Refuse(503, "the server is busy")
            method, path, headers, body = _read_head(connection, end)
            if method == "GET":
                _check_visitor(address, {"host": headers.get("host", "")} if not _online else headers)
                if path == "/live" and _live:
                    return _stream(connection)
                kind, body = _file(path)
            elif method == "POST":
                _check_visitor(address, headers)
                body = _call(connection, path, headers, body, end)
                if type(body) is not bytes:
                    return _send_values(connection, body)
            else:
                raise _Refuse(405, "use GET or POST")
        except _Refuse as problem:
            status, message = problem.args
            body = _json().dumps({"error": message}).encode()
        head = (
            f"HTTP/1.1 {status} {_STATUS[status]}\r\nContent-Type: {kind}; charset=utf-8\r\n"
            f"Content-Length: {len(body)}\r\nX-Content-Type-Options: nosniff\r\nX-Frame-Options: DENY\r\n"
            "Referrer-Policy: no-referrer\r\nCache-Control: no-cache\r\nConnection: close\r\n\r\n"
        )
        connection.settimeout(_MAX_SECONDS)
        connection.sendall(head.encode() + body)
        # Closing while the browser is still sending would lose the answer
        connection.shutdown(_socket.SHUT_WR)
        connection.settimeout(1)
        for _ in range(64):
            if not connection.recv(65536):
                break
    except OSError:
        pass  # the visitor left
    finally:
        connection.close()
        _connections.pop()


def _start(port, hosts=()):
    global _online
    _online = bool(hosts)
    _hosts.extend(host.lower() for host in hosts)
    server = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
    # Windows would let two programs share one port, and requests could reach the wrong one
    if _sys.platform != "win32":
        server.setsockopt(_socket.SOL_SOCKET, _socket.SO_REUSEADDR, 1)
    try:
        server.bind(("0.0.0.0" if _online else "127.0.0.1", port))
    except OSError:
        _sys.exit(f"port {port} is already used. Stop the other program, or pick another: --port {port + 1}")
    if _begin:
        _run_main(_begin)
    server.listen(128)
    print(f"running at http://127.0.0.1:{server.getsockname()[1]} (Ctrl+C to stop)", flush=True)
    _thread.start_new_thread(_json, ())
    for seconds, run in _timers:
        _every(seconds, run)
    # Waking up now and then lets Ctrl+C work on Windows
    server.settimeout(0.5)
    try:
        while True:
            try:
                number, address = server._accept()
            except TimeoutError:
                continue
            except OSError:
                continue  # the visitor left before we answered
            _connections.append(None)
            _thread.start_new_thread(_answer, (_socket.socket(fileno=number), address[0]))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    # server.py [port] [web address...]. A web address puts it online
    _start(int(_sys.argv[1]) if len(_sys.argv) > 1 else int(_os.environ.get("PORT", 8000)), _sys.argv[2:])
