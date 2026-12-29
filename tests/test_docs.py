# Every Naga program in the docs and examples has to compile
import re
from pathlib import Path

import pytest

from naga.compile import compile_source

ROOT = Path(__file__).parent.parent
PROGRAMS = [(path.name, path.read_text(encoding="utf-8")) for path in (ROOT / "examples").glob("*.naga")]
for path in [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]:
    if path.name != "DEVLOG.md":
        PROGRAMS += [(path.name, code) for code in re.findall(r"```naga\n(.*?)```", path.read_text(encoding="utf-8"), re.S)]


@pytest.mark.parametrize("name, source", PROGRAMS, ids=[name for name, _ in PROGRAMS])
def test_program(name, source):
    compile_source(source, ROOT / "examples")


def test_the_version_is_the_same_everywhere():
    from naga import __version__ as version

    assert f'const version = "{version}"' in (ROOT / "cmd/naga/main.go").read_text(encoding="utf-8")
    assert f'\nversion = "{version}"\n' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f'"version": "{version}"' in (ROOT / "editors/vscode/package.json").read_text(encoding="utf-8")
    # The release takes its notes from here
    assert f"\n## {version}\n" in (ROOT / "docs/changes.md").read_text(encoding="utf-8")


def test_links():
    names = {}
    for path in (ROOT / "docs").glob("*.md"):
        text = path.read_text(encoding="utf-8")
        titles = re.findall(r"^#+ (.*)", text, re.M)
        names[path.name] = text, {re.sub(r"[^\w\- ]", "", title.lower()).strip().replace(" ", "-") for title in titles}
    for name, (text, _) in names.items():
        for file, place in re.findall(r"\]\(([\w-]+\.md)?(?:#([\w-]+))?\)", text):
            assert (file or name) in names and (not place or place in names[file or name][1]), f"{name}: {file}#{place}"
