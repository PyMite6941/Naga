// The naga command
package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"runtime/debug"
	"slices"
	"strconv"
	"strings"
)

const version = "0.9.0"

const help = `Naga: one language for the whole web app

naga new myapp              make a folder with everything to start an app.
                            Other kinds: naga new myapp ai (or python, data, terminal)
naga run                    run the program in this folder
naga run --window           the same, with the page in a window of its own
naga app.naga               run any program
naga watch                  run it, and start it again each time you save a file
naga check                  find mistakes without running anything
naga fix                    fix the mistakes that have one sure answer
naga test                   run the tests in the program and in its files
naga explain N201           learn about a mistake, with an example
naga build                  make one file that runs by itself, in the build folder.
                            If it has a page, it opens as a window
naga                        open the shell, to try things out, one line at a time
naga editor                 put the Naga plugin in VS Code: colours, mistakes and fixes
naga setup                  install naga on this computer, and see what else you could use
naga convert app.py         turn a .py or .js file into a .naga file (needs Python)
naga env                    make an environment for this folder, in naga_env
naga add python requests    add a package from PyPI
naga add js three           add a package from npm
naga install                add everything listed in naga.json
naga js app.naga            show the JavaScript that the page runs

Options for running
  --port 8001               use another port
  --online example.com      let other computers connect, using that web address
Options for build, convert and editor
  --no-python               (build) leave Python out, which makes a smaller file
  --out name                choose the name of the new file
  --json                    (check) write the mistakes for an editor
  --force                   (convert) replace the new file if it exists
Options for setup
  --folder path             install somewhere else
  --no-path                 don't change which folders the terminal looks in`

var hidden bool // is there no terminal to print to?

func main() {
	// Programs are short, or wait most of the time. Cleaning up less often makes them quicker
	debug.SetGCPercent(400)
	app, err := builtApp()
	if err == nil {
		if app != nil {
			hidden = !useTerminal()
			err = runBuilt(app, os.Args[1:])
		} else {
			err = command(os.Args[1:])
		}
	}
	if err != nil {
		if hidden {
			showProblem(err.Error())
		}
		if err != errSaid {
			fmt.Fprintln(os.Stderr, shown(err))
		}
		os.Exit(1)
	}
}

func runBuilt(app *App, words []string) error {
	linker, tree, err := app.compile()
	if err != nil {
		return err
	}
	if !app.isPage(tree) {
		// Everything belongs to the program, even words like --port
		return app.run(linker, tree, nil, words)
	}
	options, rest, err := splitWords(words, false)
	if err != nil {
		return err
	}
	// It's a window, unless someone wants to use it as a server
	if options["--port"] == "" && options["--online"] == "" && os.Getenv("PORT") == "" {
		options["--window"] = "yes"
	}
	return app.run(linker, tree, options, rest)
}

func command(words []string) error {
	if len(words) == 0 || words[0] == "shell" {
		return shell()
	}
	first, rest := words[0], words[1:]
	switch first {
	case "-h", "--help", "help":
		fmt.Println(help)
		return nil
	case "-V", "--version", "version":
		fmt.Println("Naga", version)
		return nil
	case "env", "add", "install":
		return environment(first, rest)
	case "new":
		return newProject(rest)
	case "setup":
		return setup(rest)
	case "explain":
		return explain(rest)
	case "editor":
		return editor(rest)
	}
	if strings.HasSuffix(first, ".naga") {
		first, rest = "run", words
	}
	switch first {
	case "run", "build", "convert", "js", "check", "fix", "test", "watch":
	default:
		return fmt.Errorf("there is no command called '%s'. Try: naga help", first)
	}
	if slices.Contains([]string{"run", "build", "check", "fix", "test", "watch"}, first) && (len(rest) == 0 || strings.HasPrefix(rest[0], "--")) {
		if i := slices.IndexFunc(rest, func(word string) bool { return strings.HasSuffix(word, ".naga") }); i > 0 && first == "check" {
			return command(append([]string{first, rest[i]}, slices.Delete(slices.Clone(rest), i, i+1)...))
		}
		path, err := onlyProgram()
		if err != nil {
			return err
		}
		rest = append([]string{path}, rest...)
	}
	if len(rest) == 0 {
		return fmt.Errorf("which file? Like this: naga %s app.naga", first)
	}
	path := rest[0]
	options, rest, err := splitWords(rest[1:], first == "run" || first == "watch")
	if err != nil {
		return err
	}
	if first != "run" && first != "watch" && len(rest) > 0 {
		return fmt.Errorf("didn't expect '%s'. Try: naga help", rest[0])
	}
	if first == "convert" {
		return convert(path, options)
	}
	app, err := openApp(path)
	if err != nil {
		return err
	}
	switch first {
	case "check":
		return app.check(options["--json"] != "")
	case "fix":
		return app.fix()
	case "test":
		return app.test()
	case "watch":
		return watch(path, options, rest)
	case "build":
		report := app.warnings()
		out, needsPython, err := app.build(options["--out"], options["--no-python"] == "")
		if err != nil {
			return err
		}
		if report != nil {
			fmt.Fprintln(os.Stderr, painted(os.Stderr, report.show()))
		}
		fmt.Println("made", out)
		if needsPython {
			fmt.Println("note: it uses a Python package, so the computer that runs it needs Python and that package too")
		}
		return nil
	}
	linker, tree, err := app.compile()
	if err != nil {
		return err
	}
	if first == "js" {
		for i, page := range tree.pages() {
			if len(tree.addresses) > 1 {
				fmt.Printf("%s// The page at %s\n", strings.Repeat("\n", min(i, 1)), tree.addresses[i])
			}
			fmt.Print(writeJS(page, app.Versions))
		}
		return nil
	}
	return app.run(linker, tree, options, rest)
}

// The page's JavaScript. While someone is working on it, a mistake on the page says which line it was
func (app *App) client(tree *Tree, developing bool) string {
	text, places := writeJSLines(tree, app.Versions)
	if app.built || !developing || len(places) == 0 {
		return text
	}
	table, _ := json.Marshal(places)
	end := strings.LastIndexByte(strings.TrimSuffix(text, "\n"), '\n') + 1
	return text[:end] + "_places = " + string(table) + "; " + text[end:]
}

// Separates our options from everything else, which is given to the program
func splitWords(words []string, forProgram bool) (options map[string]string, rest []string, err error) {
	options = map[string]string{}
	for i := 0; i < len(words); i++ {
		switch word := words[i]; {
		case word == "--port" || word == "--out" || word == "--online" || word == "--folder":
			if i+1 == len(words) {
				return nil, nil, fmt.Errorf("%s needs a value after it", word)
			}
			i++
			options[word] = words[i]
		case word == "--force" || word == "--no-path" || word == "--no-python" || word == "--window" || word == "--json":
			options[word] = "yes"
		case word == "--" && forProgram:
			return options, append(rest, words[i+1:]...), nil
		default:
			rest = append(rest, word)
		}
	}
	return options, rest, nil
}

func (app *App) run(linker *Linker, tree *Tree, options map[string]string, words []string) (err error) {
	readSettings(app.folder)
	isPage := app.isPage(tree)
	port := 8000
	if isPage {
		if len(words) > 0 {
			return fmt.Errorf("didn't expect '%s'. Try: naga help", words[0])
		}
		given := options["--port"]
		if given == "" {
			given = os.Getenv("PORT")
		}
		if given != "" {
			if port, err = strconv.Atoi(given); err != nil || port < 0 || port > 65535 {
				return errors.New("--port needs a number, like 8001")
			}
		}
	} else if given, found := options["--port"]; found {
		if _, err := strconv.ParseUint(given, 10, 16); err != nil {
			return errors.New("--port needs a number, like 8001")
		}
	}
	browser := ""
	if options["--window"] != "" {
		if !isPage {
			return errors.New("--window needs a page, so write: func frontend() { ... }")
		}
		if browser = findBrowser(); browser == "" {
			return errNoBrowser
		}
		if options["--port"] == "" {
			port = 0 // any free one, because nobody has to type it
		}
	}
	program := newProgram(linker, app.folder, words)
	program.page = isPage
	program.name, program.source = app.Name, app.Source
	program.values = options["--online"] == "" // a log on a server shouldn't have what visitors wrote
	if app.PythonSize > 0 {
		program.unpack = app.unpackPython
	}
	program.lock.Lock()
	th := &Thread{program: program}
	defer stopOnExit()
	defer func() {
		if !isPage {
			th.attempt(func() { program.keep(th, 0) }) // after sys.exit too
		}
	}()
	for _, item := range tree.imports {
		program.private = program.private || item.kind == iPrivate
	}
	if program.private && options["--online"] != "" {
		return errors.New("a private program can't go online, because then other computers could read it")
	}
	if err := program.openSaved(tree, filepath.Join(app.folder, strings.TrimSuffix(filepath.Base(app.Name), ".naga")+".saved.json")); err != nil {
		return err
	}
	message, failed := th.attempt(func() {
		program.load(th, tree)
		program.saved.ready = true
		program.startTimers(tree)
		if start := program.functions["backend"]; start != nil {
			th.call(Value{p: start}, nil)
		}
	})
	if problem, broken := th.attempt(func() { program.keep(th, 0) }); broken && !failed {
		message, failed = problem, true
	}
	if failed {
		return program.explain(th, "error", message)
	}
	if !isPage {
		return nil
	}
	server := &Server{program: program, calls: map[string]*Func{}, pages: map[string]*Page{}, live: map[string]*LiveValue{}, packages: app.file,
		hosts: []string{"127.0.0.1", "localhost"},
		title: strings.TrimSuffix(filepath.Base(app.Name), ".naga"), private: program.private}
	for i, page := range tree.pages() {
		address := "/"
		if i < len(tree.addresses) {
			address = tree.addresses[i]
		}
		server.pages[address] = &Page{script: clientFile(address), client: app.client(page, options["--online"] == ""), live: liveNames(page)}
	}
	for name := range calledFunctions(tree) {
		if fn := program.functions[name]; fn != nil {
			server.calls[name] = fn
		}
	}
	server.watch = os.Getenv(watchName)
	if host := options["--online"]; host != "" {
		server.online = true
		server.hosts = append(server.hosts, host)
	}
	return server.start(port, browser)
}

// Python's sys.exit stops the whole program
func stopOnExit() {
	problem := recover()
	if code, ok := problem.(exit); ok {
		os.Exit(int(code))
	}
	if problem != nil {
		panic(problem)
	}
}

// Keys and passwords can be kept in a .env file. Real environment variables win
func readSettings(folder string) {
	data, err := os.ReadFile(filepath.Join(folder, ".env"))
	if err != nil {
		return
	}
	for _, line := range splitLines(strings.TrimPrefix(string(data), "\ufeff")) {
		name, value, found := strings.Cut(strings.TrimSpace(line), "=")
		name, value = strings.TrimSpace(name), strings.TrimSpace(value)
		if !found || name == "" || name[0] == '#' {
			continue
		}
		if len(value) > 1 && value[0] == value[len(value)-1] && (value[0] == '"' || value[0] == '\'') {
			value = value[1 : len(value)-1]
		}
		if _, set := os.LookupEnv(name); !set {
			os.Setenv(name, value)
		}
	}
}
