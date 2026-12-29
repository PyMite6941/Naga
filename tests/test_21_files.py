# import "shapes.naga" as shapes is a file of yours, and import naga math is a library
import pytest

from naga.compile import compile_source
from naga.errors import NagaError
from tests.test_11_native import END, naga, needs_go, run  # noqa: F401
from tests.tools import load_server


@pytest.fixture
def folder(tmp_path):
    files = {
        "math.naga": 'server func area(r) { return "mine" }',
        "shapes.naga": 'import naga math\nimport "parts/lines.naga" as lines\nserver func area(r) { return math.round(r * r * 3.14) + lines.one() }',
        "parts/lines.naga": 'import "../more.naga" as more\nimport "shapes.naga" as own\nserver func one() { return more.one() + own.zero() }',
        "parts/shapes.naga": "server func zero() { return 0 }",
        "parts/my-file.naga": "server func f() { return 7 }",
        "more.naga": "server func one() { return 1 }",
        "bad.naga": "server func one() { return x }",
        "round.naga": 'import "circle.naga"\nserver func a() { }',
        "circle.naga": 'import "round.naga"\nserver func a() { }',
        "naga_env/libraries/more.naga": 'import "helper.naga"\nserver func one() { return helper.two() }',
        "naga_env/libraries/helper.naga": "server func two() { return 2 }",
        "naga_env/libraries/json.naga": "server func write(x) { return 'not mine' }",
    }
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


WORKS = [
    ('import "math.naga" as mine\nimport naga math\nprint(mine.area(1), math.round(2.6))', "mine 3"),
    ('import "math.naga"\nprint(math.area(1))', "mine"),
    ("import naga math\nprint(math.floor(2.5))", "2"),
    ('import "shapes.naga" as shapes\nprint(shapes.area(2))', "14"),
    ('import "./shapes.naga"\nimport "parts/shapes.naga" as small\nprint(shapes.area(2), small.zero())', "14 0"),
    ('import "more.naga" as file\nimport naga more\nprint(file.one(), more.one())', "1 2"),
    ('import naga more\nimport "more.naga" as file\nprint(file.one(), more.one())', "1 2"),
    ('import "parts/my-file.naga" as f\nprint(f.f())', "7"),
    ("import naga json\nprint(json.write([1]))", "[1]"),
]


def test_works(folder, capsys):
    for source, wanted in WORKS:
        load_server(compile_source(source, folder)[0])["backend_"]()
        assert capsys.readouterr().out == wanted + "\n", source


@needs_go
def test_works_in_the_native_version(naga, folder):  # noqa: F811
    for i, (source, wanted) in enumerate(WORKS):
        (folder / "app.naga").write_text(source, encoding="utf-8")
        assert run(naga, "app.naga", folder=folder) == (wanted + "\n", ""), source
        if i in (0, 4, 6):  # the files go into a built program
            run(naga, "build", "app.naga", "--out", "other/app" + END, folder=folder)
            assert run(str(folder / "other" / ("app" + END)), folder=folder / "other") == (wanted + "\n", ""), source


MISTAKES = [
    ("import naga shapes", "'shapes' is a file of yours, not a library. Write it like this: import \"shapes.naga\" as shapes"),
    ("import naga nothing", "there is no library called 'nothing'. Naga has accounts"),
    ('import "nothing.naga"', "can't find 'nothing.naga'."),
    ('import "Shapes.naga" as s', "can't find 'Shapes.naga'."),
    ('import "../other.naga" as s', "isn't in the program's folder"),
    ('import "/other.naga" as s', "isn't in the program's folder"),
    (r'import "parts\\lines.naga" as s', 'write / between folders, on Windows too: "parts/lines.naga".'),
    ('import "parts/my-file.naga"', 'add a short name: import "parts/my-file.naga" as my_file'),
    ('import "if.naga"', 'add a short name: import "if.naga" as mine'),
    ('import "helper.py"', "say where they come from: import python helper."),
    ('import "confetti"', 'say where they come from: import js "confetti" as name.'),
    ('import naga "shapes.naga"', "a file of yours is imported without 'naga'"),
    ('import shapes from "shapes.naga"', 'write it like this: import "shapes.naga" as shapes.'),
    ('import "bad.naga"', "in bad.naga, error on line 1: 'x' doesn't exist here."),
    ('import "round.naga"', "in round.naga, error on line 1: in circle.naga, error on line 1: 'round.naga' ends up importing itself."),
    ('import "shapes.naga"\nshapes.nope()', "'shapes' doesn't have 'nope'. It has area."),
    ("import 5", "expected 'python', 'js', 'naga' or a file in quotes after import."),
]


def test_mistakes(folder):
    for source, message in MISTAKES:
        with pytest.raises(NagaError) as found:
            compile_source(source, folder)
        assert message in str(found.value), source


@needs_go
def test_the_same_mistakes(naga, folder):  # noqa: F811
    for source, _ in MISTAKES:
        with pytest.raises(NagaError) as found:
            compile_source(source, folder)
        (folder / "app.naga").write_text(source, encoding="utf-8")
        assert run(naga, "app.naga", folder=folder, NAGA_ERRORS="short")[1] == str(found.value) + "\n"
        if ": in " not in str(found.value):  # that one is about the other file
            assert "naga explain N" in run(naga, "app.naga", folder=folder, NAGA_ERRORS="")[1], source


@needs_go
def test_a_program_named_like_a_library(naga, folder):  # noqa: F811
    (folder / "math.naga").write_text("import naga math\nprint(math.floor(2.5))", encoding="utf-8")
    assert run(naga, "math.naga", folder=folder) == ("2\n", "")
    (folder / "self.naga").write_text('import "self.naga" as me\nprint(1)', encoding="utf-8")
    assert "ends up importing itself" in run(naga, "self.naga", folder=folder)[1]


@needs_go
def test_naga_fix_changes_the_import(naga, folder):  # noqa: F811
    (folder / "app.naga").write_text("import naga shapes as s\nimport naga more\nprint(s.area(2), more.one())", encoding="utf-8")
    run(naga, "fix", "app.naga", folder=folder)
    assert (folder / "app.naga").read_text(encoding="utf-8") == 'import "shapes.naga" as s\nimport naga more\nprint(s.area(2), more.one())'
