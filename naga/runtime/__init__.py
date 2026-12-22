# Stage 7: helper code added to both outputs, so both sides give the same answer
# Keep helpers.py and helpers.js matching: every rule lives in both
import os


def _load(name):
    with open(os.path.join(os.path.dirname(__file__), name), encoding="utf-8") as file:
        return file.read()


PYTHON = _load("helpers.py")
PYTHON_SERVER = _load("server.py").replace("@ICON@", _load("icon.svg"))
JAVASCRIPT = _load("helpers.js")
JAVASCRIPT_PAGE = _load("page.js")
