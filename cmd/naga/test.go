// naga test: runs every test "..." { } of a program, and of the files that it imports
package main

import (
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"strings"
)

func (app *App) test() error {
	good, bad, linker, err := app.runTests("")
	if err != nil {
		return err
	}
	var files []string
	for key := range linker.sources {
		if !strings.HasPrefix(key, "own:") && !strings.HasPrefix(key, "naga_env/") {
			files = append(files, key)
		}
	}
	slices.Sort(files)
	for _, key := range files {
		file, err := openApp(filepath.Join(app.folder, filepath.FromSlash(key)))
		if err != nil {
			return err
		}
		// Its own imports still start from there, and it can use the rest of the folder too
		file.folder, file.key, file.Name = app.folder, key, filepath.Join(filepath.Dir(app.Name), filepath.FromSlash(key))
		if len(testsIn(file.Source)) == 0 {
			continue
		}
		more, wrong, _, err := file.runTests(key)
		if err != nil {
			return err
		}
		good, bad = good+more, bad+wrong
	}
	switch {
	case good+bad == 0:
		return fmt.Errorf("%s has no tests yet. Write one like this:\n\ntest \"adds numbers\" {\n    assert add(1, 2) == 3\n}", app.Name)
	case bad > 0:
		fmt.Printf("\n%s went wrong, %d went well\n", count(bad, "test"), good)
		return errSaid
	}
	fmt.Printf("\n%s went well\n", count(good, "test"))
	return nil
}

func testsIn(source string) (tests []*Item) {
	guard(func() { tests = parse(source, true).tests })
	return
}

// Every test gets a program that just started. So the order doesn't matter, and one test can't break another
func (app *App) runTests(title string) (good, bad int, linker *Linker, err error) {
	app.testing = true
	readSettings(app.folder)
	linker, tree, err := app.compile()
	if err != nil || len(tree.tests) == 0 {
		return 0, 0, linker, err
	}
	tree = onlyLets(tree)
	if title != "" {
		fmt.Printf("\n%s\n", title)
	}
	for _, item := range tree.tests {
		problem, err := app.runTest(linker, tree, item)
		if err != nil {
			return good, bad, linker, err
		}
		if problem == nil {
			good++
			fmt.Println(painted(os.Stdout, "\x1b[32mok\x1b[0m    "+clean(item.title)))
			continue
		}
		bad++
		fmt.Println(painted(os.Stdout, "\x1b[31mwrong\x1b[0m "+clean(item.title)))
		fmt.Println(shownOn(os.Stdout, problem))
	}
	return good, bad, linker, nil
}

func (app *App) runTest(linker *Linker, tree *Tree, item *Item) (problem, err error) {
	folder, err := os.MkdirTemp("", "naga-test-")
	if err != nil {
		return nil, err
	}
	defer os.RemoveAll(folder)
	program := newProgram(linker, app.folder, nil)
	program.testing, program.page = folder, app.isPage(tree)
	program.name, program.source, program.values = app.Name, app.Source, true
	for _, item := range tree.imports {
		program.private = program.private || item.kind == iPrivate
	}
	program.lock.Lock()
	// The test is a visitor too, so it can use what every visitor has their own of
	th := &Thread{program: program, visitor: &Visitor{values: map[string]Value{}, live: map[string]*LiveValue{}}}
	defer func() {
		th.finish()
		for _, line := range program.bridge.spare {
			line.connection.Close() // Python stops when nobody is talking to it
		}
	}()
	message, failed := th.attempt(func() {
		program.load(th, tree)
		if start := program.functions["backend"]; start != nil {
			th.call(Value{p: start}, nil)
		}
		th.call(Value{p: program.functions[item.name]}, nil)
	})
	if failed {
		return program.explain(th, "error", message), nil
	}
	return nil, nil
}

// func backend() for a test only gives the variables their values. The rest could ask for something, or never stop
func onlyLets(tree *Tree) *Tree {
	with := *tree
	with.functions = nil
	for _, item := range tree.functions {
		if item.name == "backend" && item.file == "" {
			only := *item
			only.body = nil
			for _, n := range item.body {
				if n.kind == nLet || n.kind == nAssign && n.yes {
					only.body = append(only.body, n)
				}
			}
			item = &only
		}
		with.functions = append(with.functions, item)
	}
	return &with
}
