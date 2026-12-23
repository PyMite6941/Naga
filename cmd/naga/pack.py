# Finds what a built program needs from Python, for naga build. Runs with the program's own Python.
# Gets the program's folder and the names it imports. Prints JSON: {"files": [[name in the bundle, real path]], "modules": ...}
import importlib.util
import json
import modulefinder
import os
import sys
import sysconfig

folder, names = sys.argv[1], sys.argv[2:]
sys.path[:] = [path for path in sys.path if path]
base = sys.base_prefix
packages = sysconfig.get_path("purelib")
own = sys.prefix != sys.base_prefix  # is there an environment?


def stop(message):
    print(json.dumps({"error": message}))
    sys.exit()


def inside(path, place):
    path, place = (os.path.normcase(os.path.realpath(x)) for x in (path, place))
    return path.startswith(place + os.sep)


# The program's own .py files, found without running them
finder = modulefinder.ModuleFinder([folder])
top = {name.split(".")[0] for name in names}
for name in names:
    first = name.split(".")[0]
    if first in sys.stdlib_module_names:
        continue
    spec = importlib.util.find_spec(first)
    if spec is None:
        try:
            finder.import_hook(name)
        except ImportError:
            stop(f"Python can't find '{name}'. Add it with: naga add python {first}")
        except SyntaxError as problem:
            stop(f"{first}.py has a mistake: {problem}")
        continue
    places = [spec.origin] if spec.origin else list(spec.submodule_search_locations or [])
    if not own or not all(inside(place, packages) for place in places):
        stop(f"'{first}' is installed for your whole computer, and not for this program. Add it with: naga add python {first}")
modules = [
    [os.path.relpath(module.__file__, folder).replace(os.sep, "/"), module.__file__]
    for module in finder.modules.values()
    if module.__file__ and inside(module.__file__, folder)
]

files = []


def add(source, target, skip=()):
    for place, folders, found in os.walk(source):
        start = os.path.relpath(place, source).replace(os.sep, "/")
        start = target if start == "." else f"{target}/{start}"
        folders[:] = sorted(x for x in folders if x != "__pycache__" and f"{start}/{x}" not in skip)
        for name in sorted(found):
            if not name.endswith((".pyc", ".pdb", ".lib")) and f"{start}/{name}" not in skip:
                files.append([f"{start}/{name}", os.path.join(place, name)])


# Windows and tests for Python itself are big, and a Naga program has its own page
skip = {f"Lib/{x}" for x in ("site-packages", "test", "idlelib", "ensurepip", "turtledemo", "lib2to3", "pydoc_data")}
window = top & {"tkinter", "turtle"}
if not window:
    skip |= {"Lib/tkinter", "Lib/turtle.py", "DLLs/_tkinter.pyd", "DLLs/tcl86t.dll", "DLLs/tk86t.dll"}
if not os.path.isfile(os.path.join(base, "python.exe")) or not os.path.isfile(os.path.join(base, "Lib", "os.py")):
    stop(f"this Python can't be copied into a program: {base}. Get the normal one from https://python.org")
for name in sorted(os.listdir(base)):
    if name.lower() in ("python.exe", "license.txt") or name.lower().endswith(".dll"):
        files.append([name, os.path.join(base, name)])
add(os.path.join(base, "Lib"), "Lib", skip)
add(os.path.join(base, "DLLs"), "DLLs", skip)
if window:
    add(os.path.join(base, "tcl"), "tcl")
if own:
    add(packages, "Lib/site-packages", {"Lib/site-packages/pip"})
print(json.dumps({"files": files, "modules": sorted(modules)}))
