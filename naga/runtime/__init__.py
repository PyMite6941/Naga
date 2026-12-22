# Stage 7: helper code added to both outputs, so both sides give the same answer
# Keep helpers.py and helpers.js matching: every rule lives in both
from pathlib import Path


def _load(name):
    return (Path(__file__).parent / name).read_text(encoding="utf-8")


PYTHON = _load("helpers.py")
PYTHON_SERVER = _load("server.py")
JAVASCRIPT = _load("helpers.js")
JAVASCRIPT_PAGE = _load("page.js")
