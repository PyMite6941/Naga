# Environments: one folder that holds a program's Python packages and its npm packages
#
# naga.json            what the program needs, with exact versions. Share this one
# naga_env/            made from naga.json. Never share it, it can always be made again
#   venv/              an ordinary Python virtual environment
#   node_modules/      ordinary npm packages (package.json and package-lock.json are next to it)
#   web/               each npm package as one file that a page can load
#   libraries/         .naga libraries for this program
import json
import os
import re
import shutil
import subprocess
import sys

from naga.main import Stop

FOLDER = "naga_env"
PYTHON_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(\[[A-Za-z0-9,._-]+\])?(==[A-Za-z0-9.+!-]+)?", re.ASCII)
JS_NAME = re.compile(r"(@[a-z0-9~][a-z0-9._~-]*/)?[a-z0-9~][a-z0-9._~-]*(@[A-Za-z0-9.+-]+)?", re.ASCII)
WINDOWS = sys.platform == "win32"


def main(command, words):
    if command != "add" and words:
        raise Stop(f"didn't expect '{words[0]}'. Try: naga help")
    needs = read_needs()
    if command == "env":
        make()
        if not os.path.exists("naga.json"):
            write_needs(needs)
        print(f"made {FOLDER}. Add packages with: naga add python requests, or: naga add js three")
        return 0
    if command == "add":
        if len(words) < 2 or words[0] not in ("python", "js"):
            raise Stop("say where it comes from: naga add python requests, or: naga add js three")
        kind, names = words[0], words[1:]
        for name in names:
            if not (PYTHON_NAME if kind == "python" else JS_NAME).fullmatch(name):
                raise Stop(f"'{name}' isn't a package name. A version goes like this: requests==2.32.0, or three@0.170.0")
        make()
        # Everything is installed together, so the versions fit each other
        (add_python if kind == "python" else add_js)(needs, names)
        write_needs(needs)
        for name in names:
            print(f"added {name}")
        return 0
    if not os.path.exists("naga.json"):
        raise Stop("there is no naga.json here. Start with: naga env")
    make()
    if needs["python"]:
        add_python(needs, [])
    if needs["js"]:
        add_js(needs, [])
    print(f"{FOLDER} has everything in naga.json")
    return 0


def read_needs():
    try:
        with open("naga.json", encoding="utf-8-sig") as file:
            needs = json.load(file)
    except FileNotFoundError:
        return {"python": {}, "js": {}}
    except ValueError as problem:
        raise Stop(f"naga.json has a mistake: {problem}") from None
    for kind, pattern, join in (("python", PYTHON_NAME, "=="), ("js", JS_NAME, "@")):
        packages = needs.setdefault(kind, {}) if type(needs) is dict else None
        if type(packages) is not dict or not all(
            type(version) is str and pattern.fullmatch(name + join + version) for name, version in packages.items()
        ):
            raise Stop(f'naga.json has a mistake: "{kind}" needs to look like {{"name": "1.2.3"}}')
    return needs


def write_needs(needs):
    with open("naga.json", "w", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(needs, indent=4, sort_keys=True) + "\n")


def run(*command, folder=None):
    try:
        done = subprocess.run(command, cwd=folder, capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError as problem:
        raise Stop(f"can't start {command[0]}: {problem.strerror}") from None
    if done.returncode:
        raise Stop((done.stderr.strip() or done.stdout.strip())[-2000:])
    return done.stdout


def venv_python():
    return os.path.join(FOLDER, "venv", *(("Scripts", "python.exe") if WINDOWS else ("bin", "python")))


def make():
    os.makedirs(os.path.join(FOLDER, "libraries"), exist_ok=True)
    ignore = os.path.join(FOLDER, ".gitignore")
    if not os.path.exists(ignore):
        with open(ignore, "w", encoding="utf-8") as file:
            # Libraries are the one part that can't be downloaded again
            file.write("*\n!.gitignore\n!libraries/\n!libraries/**\n")
    if os.path.exists(venv_python()):
        from naga.main import check_version

        try:
            return check_version(os.path.join(FOLDER, "venv"))
        except Stop:
            print("making the environment again for this version of Python")
    print("making a Python environment...")
    venv = os.path.join(FOLDER, "venv")
    if shutil.which("uv"):
        run("uv", "venv", "--quiet", "--clear", "--python", sys.executable, venv)
    else:
        run(sys.executable, "-m", "venv", "--clear", venv)


# Python


def add_python(needs, names):
    # A new name replaces the version we had
    plain = {python_key(name) for name in names}
    wanted = [f"{name}=={version}" for name, version in needs["python"].items() if python_key(name) not in plain]
    print("getting the Python packages...")
    if shutil.which("uv"):
        run("uv", "pip", "install", "--quiet", "--python", venv_python(), *wanted, *names)
    else:
        run(venv_python(), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", *wanted, *names)
    code = "import sys, importlib.metadata as m\nfor name in sys.argv[1:]: print(m.version(name.split('[')[0]))"
    found = [name.split("==")[0] for name in names]
    versions = run(venv_python(), "-c", code, *found).split() if found else []
    needs["python"] = {name: version for name, version in needs["python"].items() if python_key(name) not in plain}
    needs["python"].update(zip(found, versions))


def python_key(name):
    # Scikit_Learn and scikit-learn are the same package
    return re.sub(r"[-_.]+", "-", re.split(r"==|\[", name)[0]).lower()


# npm


def npm(*words):
    program = shutil.which("npm")
    if program is None:
        raise Stop("npm packages need Node.js. Get it from https://nodejs.org")
    # Install scripts are off, because they run code from every package before you've used it
    return run(program, *words, "--ignore-scripts", "--no-audit", "--no-fund", "--loglevel=error", folder=FOLDER)


def js_name(name):
    return name[0] + name[1:].split("@")[0]


def add_js(needs, names):
    plain = {js_name(name) for name in names}
    wanted = [f"{name}@{version}" for name, version in needs["js"].items() if name not in plain]
    package = os.path.join(FOLDER, "package.json")
    if not os.path.exists(package):
        with open(package, "w", encoding="utf-8") as file:
            file.write('{"private": true}\n')
    print("getting the npm packages...")
    # esbuild turns each package into one file for the page
    npm("install", "--save-exact", "esbuild@^0.25", *wanted, *names)
    needs["js"] = {name: version for name, version in needs["js"].items() if name not in plain}
    for name in plain:
        with open(os.path.join(FOLDER, "node_modules", name, "package.json"), encoding="utf-8") as file:
            needs["js"][name] = json.load(file)["version"]
    bundle(needs["js"])


def bundle(packages):
    from naga.write_js import file_name

    # Built in a spare folder first, so a mistake leaves the old one working
    source, spare, web = (os.path.join(FOLDER, name) for name in ("entry", "web.new", "web"))
    for folder in (source, spare):
        shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder)
    for name in packages:
        with open(os.path.join(source, file_name(name)), "w", encoding="utf-8") as file:
            path = json.dumps(name)
            file.write(f"export * from {path};\nimport * as all from {path};\nexport default all.default ?? all;\n")
    esbuild = os.path.join("node_modules", "esbuild", "bin", "esbuild")
    # Splitting keeps one copy of anything two packages share, like react and react-dom
    options = ["--bundle", "--splitting", "--format=esm", "--minify", "--outdir=web.new", "--log-level=error"]
    options.append('--define:process.env.NODE_ENV="production"')
    entries = [f"entry/{file_name(name)}" for name in packages]
    run(shutil.which("node") or "node", esbuild, *entries, *options, folder=FOLDER)
    with open(os.path.join(spare, "packages.txt"), "w", encoding="utf-8") as file:
        file.writelines(f"{name}\n{name}@{version}\n" for name, version in packages.items())
    shutil.rmtree(web, ignore_errors=True)
    os.replace(spare, web)
    shutil.rmtree(source, ignore_errors=True)
