

import http.server as _http
import pathlib as _pathlib
import sys as _sys

_PAGE = b"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>Naga</title>
<style>
body { font: 1rem/1.5 system-ui, sans-serif; max-width: 40rem; margin: 2rem auto; padding: 0 1rem }
label { display: block; margin: .5rem 0 }
.error { color: #b00020 }
</style>
<body></body>
<script type="module" src="/client.js"></script>
</html>
"""
_MAX_REQUEST = 1_000_000


class _Handler(_http.BaseHTTPRequestHandler):
    timeout = 30

    def _send(self, status, kind, body):
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _error(self, status, message):
        self.close_connection = True
        self._send(status, "application/json", _json.dumps({"error": message}).encode())

    def _is_local(self):
        # Stops another website pointing its own address at this computer
        return self.headers.get("Host", "").rsplit(":", 1)[0] in ("127.0.0.1", "localhost")

    def do_GET(self):
        if not self._is_local():
            self._error(403, "wrong host")
        elif self.path == "/":
            self._send(200, "text/html", _PAGE)
        elif self.path == "/client.js":
            self._send(200, "text/javascript", (_pathlib.Path(__file__).parent / "client.js").read_bytes())
        else:
            self._error(404, "not found")

    def do_POST(self):
        if not self._is_local():
            return self._error(403, "wrong host")
        if self.headers.get_content_type() != "application/json":
            return self._error(415, "send application/json")
        # The name is only ever looked up in this table
        found = _functions.get(self.path.removeprefix("/call/"))
        if found is None or not self.path.startswith("/call/"):
            return self._error(404, "no such server function")
        length = self.headers.get("Content-Length", "")
        if not (length.isascii() and length.isdigit()) or int(length) > _MAX_REQUEST:
            return self._error(413, "the request is too big")
        function, amount = found
        try:
            values = _json.loads(self.rfile.read(int(length)))
        except (ValueError, RecursionError):
            return self._error(400, "that isn't JSON")
        if type(values) is not list or len(values) != amount:
            return self._error(400, f"this function needs {amount} values")
        try:
            result = function(*values)
        except Exception as problem:
            print(f"error in a server fn: {type(problem).__name__}: {problem}", file=_sys.stderr, flush=True)
            return self._error(500, str(problem) or type(problem).__name__)
        try:
            body = _json.dumps({"result": result}, allow_nan=False).encode()
        except (TypeError, ValueError, RecursionError):
            message = "only numbers, strings, true/false, null, lists and dictionaries can be sent to the client"
            return self._error(500, message)
        self._send(200, "application/json", body)

    def log_message(self, *args):
        pass


class _Server(_http.ThreadingHTTPServer):
    # Windows would let two programs share one port, and requests could reach the wrong one
    allow_reuse_address = _sys.platform != "win32"


def _start(port):
    # Only this computer can connect. See stage 9 in COMPILER.md before changing that
    try:
        server = _Server(("127.0.0.1", port), _Handler)
    except OSError:
        _sys.exit(f"port {port} is already used. Stop the other program, or pick another: --port {port + 1}")
    print(f"running at http://127.0.0.1:{server.server_port} (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    _start(int(_sys.argv[1]) if len(_sys.argv) > 1 else 8000)
