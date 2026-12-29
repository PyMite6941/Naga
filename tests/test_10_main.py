import json
import os
import subprocess
import sys

import pytest

from naga import env
from naga.main import Stop, main, prepare, read_settings


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["naga"])
    monkeypatch.setattr(sys, "path", list(sys.path))
    return tmp_path


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_a_terminal_program(folder, capsys):
    write(folder / "a.naga", "import python sys\nfunc backend() { print(sys.argv[1:]) }")
    assert main(["a.naga", "x", "--port", "1", "--", "--force"]) == 0
    assert capsys.readouterr().out == '["x", "--force"]\n'


def test_an_error_in_a_terminal_program(folder):
    write(folder / "a.naga", "func backend() { fail('oh no') }")
    with pytest.raises(SystemExit, match="error: oh no"):
        main(["a.naga"])


def test_changes_are_noticed(folder, capsys):
    def run():
        main(["run", "a.naga"])
        return capsys.readouterr().out.strip()

    write(folder / "a.naga", "import naga lib\nfunc backend() { print(lib.f()) }")
    write(folder / "naga_env/libraries/lib.naga", "server func f() { return 1 }")
    assert (run(), run()) == ("1", "1")
    write(folder / "naga_env/libraries/lib.naga", "server func f() { return 2 }")
    assert run() == "2"
    # A file next to the program is something else than a library
    write(folder / "lib.naga", "server func f() { return 3 }")
    assert run() == "2"
    write(folder / "a.naga", "import 'lib.naga'\nfunc backend() { print(lib.f()) }")
    assert run() == "3"
    write(folder / "lib.naga", "server func f() { return 5 }")
    assert run() == "5"
    write(folder / "a.naga", "func backend() { print(4) }")
    assert run() == "4"


def test_a_broken_cache_is_ignored(folder, capsys):
    write(folder / "a.naga", "func backend() { print(4) }")
    main(["a.naga"])
    (folder / "build/a/cache").write_bytes(b"nonsense")
    assert main(["a.naga"]) == 0


def test_settings_come_from_env_file(folder, monkeypatch):
    monkeypatch.setenv("NAGA_B", "real")
    monkeypatch.delenv("NAGA_A", raising=False)
    write(folder / ".env", "# note\nNAGA_A = 'x=y'\nNAGA_B=file\nnonsense\n")
    read_settings(".")
    assert (os.environ["NAGA_A"], os.environ["NAGA_B"]) == ("x=y", "real")
    monkeypatch.delenv("NAGA_A")


@pytest.mark.parametrize(
    "words, message",
    [
        (["nope"], "no command called 'nope'"),
        (["convert"], "which file"),
        (["nope.naga"], "can't find nope.naga"),
        (["a.naga", "--port", "x"], "needs a number"),
        (["a.naga", "--port"], "needs a value"),
        (["build", "a.naga", "b"], "didn't expect 'b'"),
        (["add", "python"], "say where"),
        (["add", "rust", "x"], "say where"),
        (["add", "python", "--index-url=x"], "isn't a package name"),
        (["add", "python", "git+https://x"], "isn't a package name"),
        (["add", "js", "a;b"], "isn't a package name"),
        (["add", "js", "../a"], "isn't a package name"),
        (["install"], "no naga.json"),
        (["env", "x"], "didn't expect"),
    ],
)
def test_mistakes(folder, capsys, words, message):
    write(folder / "a.naga", "func backend() { }")
    assert main(words) == 1
    assert message in capsys.readouterr().err
    assert not (folder / "naga_env").exists()


@pytest.mark.parametrize("text", ["{", "[]", '{"python": []}', '{"python": {"a": 1}}', '{"js": {"a": "1 --evil"}}'])
def test_a_broken_naga_json(folder, text):
    write(folder / "naga.json", text)
    with pytest.raises(Stop, match="mistake"):
        env.read_needs()


def test_npm_packages_from_the_environment(folder):
    write(folder / "naga_env/web/packages.txt", "@a/b\n@a/b@1.2.0\n")
    write(folder / "naga_env/web/@a__b.js", "export default 1")
    lines = 'import js "@a/b" as x\nimport js "@a/b@1.2.0" as y\nimport js "@a/b@2.0.0" as z\n'
    write(folder / "a.naga", lines + "func frontend() { }")
    out = prepare("a.naga")[2]
    text = (folder / "build/a/client.js").read_text(encoding="utf-8")
    assert text.count('from "/packages/@a__b.js"') == 2 and 'from "https://esm.sh/@a/b@2.0.0"' in text
    assert os.path.exists(os.path.join(out, "packages", "@a__b.js"))


def test_an_environment(folder, capsys):
    """Makes a real one, but only with what Python comes with, so no internet is needed."""
    assert main(["env"]) == 0
    assert json.loads((folder / "naga.json").read_text()) == {"js": {}, "python": {}}
    assert (folder / "naga_env/.gitignore").exists() and os.path.exists(env.venv_python())
    packages = subprocess.run(
        [env.venv_python(), "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"], capture_output=True, text=True
    )
    write(folder / packages.stdout.strip() / "only_here.py", "x = 'found it'")
    write(folder / "a.naga", "import python only_here\nfunc backend() { print(only_here.x) }")
    capsys.readouterr()
    assert main(["a.naga"]) == 0
    assert capsys.readouterr().out == "found it\n"
    config = folder / "naga_env/venv/pyvenv.cfg"
    config.write_text(config.read_text().replace("version", "version = 3.1.0\nold"))
    assert main(["a.naga"]) == 1
    assert "naga install" in capsys.readouterr().err
