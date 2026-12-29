// Loading a program, and building it into one file that runs by itself
//
// A built program is this same naga program with the source at the end:
//
//	naga, then Python in a zip if it's needed, then the program as JSON, then the length of that JSON in 8 bytes, then the mark
package main

import (
	"encoding/binary"
	"encoding/json"
	"fmt"
	"io"
	"os"
	pathpkg "path"
	"path/filepath"
	"runtime"
	"slices"
	"strings"
)

const mark = "NagaApp1"

type App struct {
	Name      string
	Source    string
	Libraries map[string]string
	Packages  map[string][]byte // the npm packages, as files for the page
	Versions  []string          // their names, with and without versions
	Modules   map[string][]byte // the program's own .py files
	// Python itself is in front of the JSON, because it's big and only read once
	PythonHash  string
	PythonSize  int64
	pythonStart int64
	folder      string // where .env and naga_env are
	built       bool
	testing     bool   // are the tests part of the program?
	key         string // where it is in the folder, when it's a file of another program
}

func webFolder(folder string) string { return filepath.Join(folder, "naga_env", "web") }

func openApp(path string) (*App, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, fmt.Errorf("can't find %s", path)
	}
	full, err := filepath.Abs(path)
	if err != nil {
		return nil, err
	}
	app := &App{Name: path, folder: filepath.Dir(full)}
	if err := guard(func() { app.Source = decode(filepath.Base(path), data) }); err != nil {
		return nil, err
	}
	// packages.txt lists the npm packages in the environment
	if names, err := os.ReadFile(filepath.Join(webFolder(app.folder), "packages.txt")); err == nil {
		app.Versions = strings.Fields(string(names))
	}
	return app, nil
}

func (app *App) compile() (linker *Linker, tree *Tree, err error) {
	problem := guard(func() {
		linker = newLinker(app.folder, app.Name)
		linker.name = app.Name
		if app.key != "" {
			linker.program = app.key
		}
		if app.built {
			linker.packed = app.Libraries
			if linker.packed == nil {
				linker.packed = map[string]string{}
			}
		}
		own := linker.link(parse(app.Source, false), "", pathpkg.Dir(app.key))
		found := guard(func() { linker.checkPages(own) })
		if problems := linker.problems; len(problems) > 0 {
			if more, wrong := found.(*NagaError); wrong {
				problems = append(problems, more.and(nil))
				problems = append(problems, more.more...)
			}
			panic(problems[0].and(problems[1:]))
		} else if found != nil {
			panic(found)
		}
		if app.testing {
			own = own.withTests()
		}
		tree = linker.combine(own, true)
	})
	if found, wrong := problem.(*NagaError); wrong {
		err = app.report(found)
	}
	return
}

// A program with its tests as normal functions
func (t *Tree) withTests() *Tree {
	with := *t
	with.functions = append(slices.Clone(t.functions), t.tests...)
	return &with
}

// Every page is a program of its own with the same backend. That's how two pages can use the same names
func (l *Linker) checkPages(tree *Tree) {
	var problems []*NagaError
	pages := tree.pages()
	if len(tree.tests) > 0 {
		pages = append(pages, pages[0].withTests())
	}
	for i, page := range pages {
		onlyTests := i == len(pages)-1 && len(tree.tests) > 0
		found, wrong := guard(func() { check(l.combine(page, false), !onlyTests) }).(*NagaError)
		if !wrong {
			continue
		}
		all := append([]*NagaError{found}, found.more...)
		found.more = nil
		for _, one := range all {
			// A mistake in the backend is found once for each page
			if !slices.ContainsFunc(problems, func(older *NagaError) bool { return older.at == one.at && older.message == one.message }) {
				problems = append(problems, one)
			}
		}
	}
	if len(problems) > 0 {
		panic(problems[0].and(problems[1:]))
	}
}

func (app *App) isPage(tree *Tree) bool {
	return slices.ContainsFunc(tree.functions, func(item *Item) bool { return item.name == "frontend" })
}

func (app *App) file(name string) []byte {
	if app.built {
		return app.Packages[name]
	}
	// Only names that are really in the folder, so ../ can't reach anything else
	entries, _ := os.ReadDir(webFolder(app.folder))
	for _, entry := range entries {
		if entry.Name() == name && strings.HasSuffix(name, ".js") {
			data, _ := os.ReadFile(filepath.Join(webFolder(app.folder), name))
			return data
		}
	}
	return nil
}

func (app *App) build(out string, withPython bool) (path string, needsPython bool, err error) {
	linker, tree, err := app.compile()
	if err != nil {
		return "", false, err
	}
	var python []byte
	if names := pythonImports(tree); len(names) > 0 {
		if needsPython = !withPython || runtime.GOOS != "windows"; !needsPython {
			fmt.Println("packing Python...")
			if python, app.Modules, err = packPython(app.folder, names); err != nil {
				return "", false, err
			}
			app.PythonHash, app.PythonSize = shortHash(python), int64(len(python))
		}
	}
	app.Libraries = linker.sources
	if len(app.Versions) > 0 {
		app.Packages = map[string][]byte{}
		entries, _ := os.ReadDir(webFolder(app.folder))
		for _, entry := range entries {
			if data := app.file(entry.Name()); data != nil {
				app.Packages[entry.Name()] = data
			}
		}
	}
	name := strings.TrimSuffix(filepath.Base(app.Name), ".naga")
	app.Name = name
	if out == "" {
		out = filepath.Join(app.folder, "build", name)
		if runtime.GOOS == "windows" {
			out += ".exe"
		}
	}
	contents, err := json.Marshal(app)
	if err != nil {
		return "", false, err
	}
	self, err := os.Executable()
	if err != nil {
		return "", false, err
	}
	engine, err := os.ReadFile(self)
	if err != nil {
		return "", false, err
	}
	if app.isPage(tree) {
		withoutTerminal(engine)
	}
	engine = append(append(engine, python...), contents...)
	engine = append(binary.BigEndian.AppendUint64(engine, uint64(len(contents))), mark...)
	if err := os.MkdirAll(filepath.Dir(out), 0o777); err != nil {
		return "", false, err
	}
	// Written next to it first, so the old one still works if this goes wrong
	if err := os.WriteFile(out+".new", engine, 0o755); err != nil {
		return "", false, err
	}
	if err := os.Rename(out+".new", out); err != nil {
		os.Remove(out + ".new")
		return "", false, fmt.Errorf("can't replace %s. Is it still running?", out)
	}
	return out, needsPython, nil
}

func payloadSize(end []byte) int {
	if len(end) != 16 || string(end[8:]) != mark {
		return 0
	}
	return int(binary.BigEndian.Uint64(end))
}

// Gives back the program inside this file, or nil if this is just naga
func builtApp() (*App, error) {
	self, err := os.Executable()
	if err != nil {
		return nil, nil
	}
	file, err := os.Open(self)
	if err != nil {
		return nil, nil
	}
	defer file.Close()
	info, err := file.Stat()
	if err != nil || info.Size() < 16 {
		return nil, nil
	}
	end := make([]byte, 16)
	if _, err := file.ReadAt(end, info.Size()-16); err != nil {
		return nil, nil
	}
	size := int64(payloadSize(end))
	if size <= 0 {
		return nil, nil
	}
	app := &App{}
	if size > info.Size()-16 || json.NewDecoder(io.NewSectionReader(file, info.Size()-16-size, size)).Decode(app) != nil {
		return nil, fmt.Errorf("this program is damaged. Download or build it again")
	}
	app.built, app.folder = true, filepath.Dir(self)
	app.pythonStart = info.Size() - 16 - size - app.PythonSize
	return app, nil
}
