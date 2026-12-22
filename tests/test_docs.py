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
