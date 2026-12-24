import http.client
import json
import socket
import subprocess
import sys

import pytest

from naga.compile import compile_source
from tests.tools import client_script, needs_node, node

SOURCE = """import python statistics
server func average(scores) { return statistics.mean(scores) }
server func broken() { return 1 / 0 }
server func hidden() { return "secret" }
server func odd() { return statistics }
func backend() { } func frontend() {
    show("Average: " + str(average([1, 2, 6])))
    let list = [1]
    show(list)
    button("Go", go, "clicked")
    let box = input("Name")
    show(value(box))
    broken()
}
client func go(message) { show(message) odd() }
"""


@pytest.fixture(scope="module")
def port(tmp_path_factory):
    folder = tmp_path_factory.mktemp("build")
    server, client = compile_source(SOURCE)
    (folder / "server.py").write_text(server, encoding="utf-8")
    (folder / "client.js").write_text(client, encoding="utf-8")
    command = [sys.executable, "-u", str(folder / "server.py"), "0"]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    yield int(process.stdout.readline().split("127.0.0.1:")[1].split()[0])
    process.kill()
    process.wait()


def ask(port, method="POST", path="/call/average", body="[[2, 4]]", **headers):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {name.replace("_", "-"): value for name, value in headers.items()}
    connection.request(method, path, body, {"Content-Type": "application/json", **headers})
    reply = connection.getresponse()
    return reply.status, reply.read().decode()


def test_a_call(port):
    assert ask(port) == (200, '{"result": 3}')


@pytest.mark.parametrize(
    "status, options",
    [
        (404, {"path": "/call/hidden", "body": "[]"}),
        (404, {"path": "/call/__import__", "body": "[]"}),
        (404, {"path": "average"}),
        (415, {"Content_Type": "text/plain"}),
        (400, {"body": "nope"}),
        (400, {"body": "[]"}),
        (400, {"body": '{"scores": 1}'}),
        (400, {"body": "[" * 20_000}),
        (403, {"Host": "evil.example"}),
        (413, {"Content_Length": "99999999"}),
        (500, {"path": "/call/broken", "body": "[]"}),
        (500, {"path": "/call/odd", "body": "[]"}),
        (404, {"method": "GET", "path": "/server.py"}),
        (404, {"method": "GET", "path": "/../server.py"}),
    ],
    ids=range(14),
)
def test_bad_requests(port, status, options):
    answer = ask(port, **options)
    assert answer[0] == status
    assert "error" in json.loads(answer[1])


def test_a_port_in_use_is_an_error(port, tmp_path):
    (tmp_path / "server.py").write_text(compile_source(SOURCE)[0], encoding="utf-8")
    command = [sys.executable, str(tmp_path / "server.py"), str(port)]
    done = subprocess.run(command, capture_output=True, text=True, timeout=20)
    assert done.returncode == 1 and "already used" in done.stderr


def test_page(port):
    assert "/client.js" in ask(port, "GET", "/")[1]


@needs_node
def test_the_whole_program(port):
    after = f"""
    const _fetch = fetch;
    globalThis.fetch = (path, options) => _fetch("http://127.0.0.1:{port}" + path, options);
    await frontend_().catch(_report);
    const before = _lines();
    await document.body.all().find(x => x.tag === "button").events.click();
    console.log(JSON.stringify([before, _lines().slice(before.length)]));"""
    before, clicked = node(client_script(compile_source(SOURCE)[1], after))
    assert before == ["Average: 3", "[1]", "", "Error: division by zero"]
    assert clicked[0] == "clicked"
    assert "can be sent to the client" in clicked[1]


def raw(port, data):
    with socket.create_connection(("127.0.0.1", port), timeout=10) as connection:
        connection.sendall(data)
        answer = b""
        while part := connection.recv(65536):
            answer += part
    return answer


@pytest.mark.parametrize(
    "status, data",
    [
        (400, b"nonsense\r\n\r\n"),
        (400, b"GET / HTTP/1.1\r\nHost: localhost\r\nHost: evil\r\n\r\n"),
        (400, b"POST /call/average HTTP/1.1\r\nHost: localhost\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n"),
        (400, b"GET / HTTP/1.1\r\nHost : localhost\r\n\r\n"),
        (403, b"GET / HTTP/1.1\r\n\r\n"),
        (405, b"PUT / HTTP/1.1\r\nHost: localhost\r\n\r\n"),
        (413, b"GET / HTTP/1.1\r\nA: " + b"a" * 50_000 + b"\r\n\r\n"),
        (413, b"POST /call/average HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n\r\n"),
        (413, b"POST /call/average HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\nContent-Length: -5\r\n\r\n"),
    ],
    ids=range(9),
)
def test_odd_requests(port, status, data):
    assert raw(port, data).startswith(f"HTTP/1.1 {status} ".encode())


def test_a_slow_visitor_does_not_block_others(port):
    with socket.create_connection(("127.0.0.1", port)) as connection:
        connection.sendall(b"GET / HT")
        test_a_call(port)


def test_a_request_can_arrive_in_pieces(port):
    with socket.create_connection(("127.0.0.1", port), timeout=10) as connection:
        head = b"POST /call/average HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\nContent-Length: 8\r\n\r\n"
        for part in (head[:30], head[30:], b"[[2,", b" 4]]"):
            connection.sendall(part)
        assert b'{"result": 3}' in connection.recv(65536) + connection.recv(65536)


def test_online(tmp_path):
    (tmp_path / "server.py").write_text(compile_source(SOURCE)[0], encoding="utf-8")
    command = [sys.executable, "-u", str(tmp_path / "server.py"), "0", "example.com"]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try:
        port = int(process.stdout.readline().split("127.0.0.1:")[1].split()[0])
        assert ask(port, Host="example.com")[0] == 200
        assert ask(port, Host="other.com")[0] == 403
        # Only the last address was written by the hosting company, so a made-up one doesn't help
        answers = [ask(port, Host="example.com", X_Forwarded_For=f"{i}, 9.9.9.9")[0] for i in range(150)]
        assert 200 in answers and answers[-1] == 429
        assert ask(port, Host="example.com", X_Forwarded_For="8.8.8.8")[0] == 200
    finally:
        process.kill()
        process.wait()
