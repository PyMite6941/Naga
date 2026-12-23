# The command line. Only sys, os and marshal are loaded up front, so that starting a program is quick
import marshal
import os
import sys

HELP = """Naga: one language for the whole web app

naga                        open the shell, to try things out, one line at a time
naga run                    run the program in this folder
naga app.naga               run any program
naga build app.naga         write server.py and client.js into build/app
naga convert app.py         turn a .py or .js file into a .naga file
naga env                    make an environment for this folder, in naga_env
naga add python requests    add a package from PyPI
naga add js three           add a package from npm
naga install                add everything listed in naga.json
naga tokens app.naga        print what the lexer makes
naga tree app.naga          print what the parser makes

Options for running
  --port 8001               use another port
  --online example.com      let other computers connect, using that web address
Options for convert
  --out new.naga            choose the name of the new file
  --force                   replace the new file if it exists"""
VALUES = ("--port", "--out", "--online")
FLAGS = ("--force",)


def main(argv=None):
    arguments = sys.argv[1:] if argv is None else list(argv)
    # A Windows console that can't show a character should print an escape, not crash
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    if not arguments or arguments[0] == "shell":
        from naga.shell import shell

        return shell()
    if arguments[0] in ("-h", "--help", "help"):
        print(HELP)
        return 0
    if arguments[0] in ("-V", "--version"):
        from naga import __version__

        print("Naga", __version__)
        return 0
    command = "run" if arguments[0].endswith(".naga") else arguments.pop(0)
    try:
        if command in ("env", "add", "install"):
            from naga import env

            return env.main(command, arguments)
        if command not in COMMANDS:
            return stop(f"there is no command called '{command}'. Try: naga help")
        if command in ("run", "build") and (not arguments or arguments[0].startswith("--")):
            arguments.insert(0, only_program())
        if not arguments:
            return stop(f"which file? Like this: naga {command} app.naga")
        file = arguments.pop(0)
        if command == "run":
            options, rest = split(arguments, True)
            return run(file, options, rest)
        options, rest = split(arguments, False)
        if rest:
            return stop(f"didn't expect '{rest[0]}'. Try: naga help")
        return COMMANDS[command](file, options)
    except OSError as problem:
        return stop(f"can't use {problem.filename}: {problem.strerror}")
    except Exception as problem:
        if type(problem).__name__ in ("NagaError", "ConvertError", "Stop"):
            return stop(problem)
        raise


def stop(message):
    print(message, file=sys.stderr)
    return 1


class Stop(Exception):
    pass


def only_program():
    # The program in this folder: app.naga, or the only one there is
    if os.path.exists("app.naga"):
        return "app.naga"
    found = sorted(name for name in os.listdir() if name.endswith(".naga"))
    if len(found) == 1:
        return found[0]
    if not found:
        raise Stop("there is no .naga file in this folder")
    raise Stop(f"there is more than one .naga file here, so say which: naga run {found[0]}")


def split(arguments, for_program):
    # Separates our options from everything else, which is given to the program
    options, rest = {}, []
    while arguments:
        word = arguments.pop(0)
        if word in VALUES:
            if not arguments:
                raise Stop(f"{word} needs a value after it")
            options[word] = arguments.pop(0)
        elif word in FLAGS:
            options[word] = True
        elif word == "--" and for_program:
            rest += arguments
            break
        else:
            rest.append(word)
    return options, rest


# Building, with a cache


def fingerprint():
    # Changes when Naga or Python does, so an old build is never used
    newest = 0
    here = os.path.dirname(os.path.abspath(__file__))
    for folder in (here, os.path.join(here, "runtime")):
        for item in os.scandir(folder):
            newest = max(newest, item.stat().st_mtime_ns)
    return sys.version, here, newest


def environment(folder):
    # The packages.txt in an environment lists the npm packages it has
    web = os.path.join(folder, "naga_env", "web")
    try:
        with open(os.path.join(web, "packages.txt"), encoding="utf-8") as file:
            return web, file.read()
    except OSError:
        return web, ""


def cached(cache, key):
    # Gives back the finished program if none of its files have changed
    try:
        with open(cache, "rb") as file:
            old_key, sources, missing, code, is_page = marshal.loads(file.read())
        if old_key != key or any(os.path.exists(path) for path in missing):
            return None
        for path, contents in sources:
            with open(path, "rb") as file:
                if file.read() != contents:
                    return None
        return code, is_page
    except (OSError, ValueError, EOFError, TypeError):
        return None


def prepare(path, out=None):
    """Compiles a program if it changed. Gives back its code, whether it has a page, and its folder."""
    if not os.path.isfile(path):
        raise Stop(f"can't find {path}")
    folder = os.path.dirname(os.path.abspath(path))
    out = out or os.path.join(folder, "build", os.path.basename(path).removesuffix(".naga"))
    web, packages = environment(folder)
    key = (*fingerprint(), packages)
    cache = os.path.join(out, "cache")
    server_path = os.path.join(out, "server.py")
    ready = cached(cache, key)
    if ready and os.path.isfile(server_path):
        return *ready, out

    from naga.compile import compile_file

    server, client, sources = compile_file(path, packages.split())
    is_page = "\n_functions = {" in server
    os.makedirs(out, exist_ok=True)
    write(server_path, server)
    if is_page:
        write(os.path.join(out, "client.js"), client)
    if packages:
        import shutil

        shutil.rmtree(os.path.join(out, "packages"), ignore_errors=True)
        shutil.copytree(web, os.path.join(out, "packages"), ignore=shutil.ignore_patterns("*.txt"))
    code = compile(server, server_path, "exec")
    # A new file next to the program could now be found before the library that was used
    missing = [
        place
        for source, _ in sources[1:]
        for place in (os.path.join(folder, os.path.basename(source)), os.path.join(folder, "naga_env", "libraries", os.path.basename(source)))
        if place != source and not os.path.exists(place)
    ]
    with open(cache, "wb") as file:
        file.write(marshal.dumps((key, sources, missing, code, is_page)))
    return code, is_page, out


def write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as file:
        file.write(text)


def run(path, options, rest):
    port = options.get("--port", "8000")
    if not port.isdigit() or int(port) > 65535:
        return stop("--port needs a number, like 8001")
    code, is_page, out = prepare(path, options.get("--out"))
    if is_page and rest:
        return stop(f"didn't expect '{rest[0]}'. Try: naga help")
    folder = os.path.dirname(os.path.abspath(path))
    use_environment(folder)
    read_settings(folder)
    saved = os.path.join(folder, os.path.basename(path).removesuffix(".naga") + ".saved.json")
    if is_page:
        sys.argv = [path, port, *([options["--online"]] if "--online" in options else [])]
        if "--port" not in options and "PORT" in os.environ:
            sys.argv[1] = os.environ["PORT"]
    else:
        sys.argv = [path, *rest]
    exec(code, {"__name__": "__main__", "__file__": os.path.join(out, "server.py"), "__builtins__": __builtins__, "_saved_path": saved})
    return 0


def read_settings(folder):
    # Keys and passwords can be kept in a .env file. Real environment variables win
    try:
        with open(os.path.join(folder, ".env"), encoding="utf-8-sig") as file:
            lines = file.read().splitlines()
    except FileNotFoundError:
        return
    for line in lines:
        name, equals, value = line.strip().partition("=")
        if equals and name.strip() and not name.startswith("#"):
            value = value.strip()
            if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            os.environ.setdefault(name.strip(), value)


def use_environment(folder):
    # Lets the program import the environment's Python packages
    venv = os.path.join(folder, "naga_env", "venv")
    version = f"python{sys.version_info[0]}.{sys.version_info[1]}"
    for packages in (os.path.join(venv, "Lib", "site-packages"), os.path.join(venv, "lib", version, "site-packages")):
        if os.path.isdir(packages):
            check_version(venv)
            import site

            before = len(sys.path)
            site.addsitedir(packages)
            # Before the packages installed for all of Python
            sys.path[1:1] = [sys.path.pop() for _ in range(len(sys.path) - before)][::-1]
            return


def check_version(venv):
    # Packages made for another Python version can crash
    with open(os.path.join(venv, "pyvenv.cfg"), encoding="utf-8") as file:
        lines = [line.partition("=") for line in file]
    for name, _, value in lines:
        if name.strip() in ("version", "version_info"):
            if value.strip().split(".")[:2] != [str(part) for part in sys.version_info[:2]]:
                raise Stop(f"this environment was made for Python {value.strip()}. Run: naga install")


def build(path, options):
    _, is_page, out = prepare(path, options.get("--out"))
    print(f"wrote {os.path.join(out, 'server.py')}" + (" and client.js" if is_page else ""))
    return 0


def convert(path, options):
    from naga.convert import convert as convert_source
    from naga.link import read

    text, notes = convert_source(read(path)[1], os.path.splitext(path)[1].lower())
    out = options.get("--out") or os.path.splitext(path)[0] + ".naga"
    if os.path.exists(out) and "--force" not in options:
        return stop(f"{out} already exists. Use --force to replace it.")
    write(out, text)
    print(f"wrote {out}")
    for note in notes:
        print(f"note: {note}")
    return 0


def show_tokens(path, options):
    from naga.lexer import lex
    from naga.link import read

    for token in lex(read(path)[1]):
        print(f"{token.line:>4}  {token.kind:<8} {token.text!r}")
    return 0


def show_tree(path, options):
    from pprint import pprint

    from naga.lexer import lex
    from naga.link import read
    from naga.parser import parse

    pprint(parse(lex(read(path)[1])))
    return 0


COMMANDS = {"run": run, "build": build, "convert": convert, "tokens": show_tokens, "tree": show_tree}
