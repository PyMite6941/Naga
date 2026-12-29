// The shell: type Naga one piece at a time, like Python's own shell.
// It runs server code, because there's no page here. Variables last until you leave
package main

import (
	"fmt"
	"os"
	"os/signal"
	"strings"
	"time"
)

const shellHelp = `Type Naga and press Enter. A line that isn't finished yet, like one ending in {, continues on the next one.

  2 + 3                         shows the answer
  let name = "Ana"              variables stay until you leave
  func double(x) { return x * 2 }
  class Dog { let name }        then: Dog("Rex")
  import naga files             Naga's own: ai, files, internet, math, time and more
  import python numpy           any Python package, if you have Python
  run app.naga                  runs a whole program
  exit                          leaves (or press Ctrl+C twice)`

type Shell struct {
	program *Program
	th      *Thread
	loaded  map[string]bool  // library parts that already ran
	imports []*Item          // the libraries imported so far
	top     map[string]*Item // name -> its part of the tree
}

func newShell(folder string) *Shell {
	program := newProgram(newLinker(folder, ""), folder, nil)
	program.linker.name = "naga"
	program.lock.Lock()
	return &Shell{program: program, th: &Thread{program: program}, loaded: map[string]bool{}, top: map[string]*Item{}}
}

type typed struct {
	item      *Item
	statement *Node
}

// Splits what was typed into its parts. unfinished means it needs another line
func readTyped(source string, known map[string]*Item) (parts []typed, unfinished bool, err error) {
	var p *Parser
	err = guard(func() {
		p = newParser(lex(source))
		p.tree = &Tree{}
		for name := range known {
			p.top[name] = true
		}
		more := func() {
			for _, n := range p.statement() {
				parts = append(parts, typed{statement: n})
			}
		}
		for p.now.kind != tEnd {
			switch {
			case p.isAt("import"):
				parts = append(parts, typed{item: p.importItem()})
			case p.isFunc():
				parts = append(parts, typed{item: p.function(p.now.at, "server")})
			case p.isClass():
				parts = append(parts, typed{item: p.class("both", p.now.at)})
			case p.isPrivateLet():
				p.next() // with no page, it's the same as let
			case p.isWord("live", "let") || p.isWord("saved", "let"):
				p.next()
				more()
			case p.isAt("server") || p.isAt("client"):
				side := p.next()
				if side.text == "client" {
					mistake(side.at, "the shell has no page, so client code needs a .naga file.")
				}
				if p.isAt("let") {
					more()
				} else if p.isClass() {
					parts = append(parts, typed{item: p.class(side.text, side.at)})
				} else {
					parts = append(parts, typed{item: p.function(side.at, side.text)})
				}
			default:
				more()
			}
		}
	})
	return parts, err != nil && p != nil && p.now.kind == tEnd, err
}

func (s *Shell) one(part typed) {
	item, n := part.item, part.statement
	if n != nil {
		switch n.kind {
		case nReturn:
			mistake(n.line, "return only works inside a function.")
		case nYield:
			mistake(n.line, "yield only works inside a function.")
		case nLet:
			// A let here can be used by every function, and typing it again replaces it
			item, n = &Item{kind: iShared, line: n.line, side: "server", name: n.text, value: n.a}, nil
		default:
			// A statement is checked as if it were inside a function
			item = &Item{kind: iFn, line: n.line, side: "server", name: " ", body: []*Node{n}}
		}
	}
	if item.kind == iJS {
		mistake(item.line, "the shell has no page, so npm packages need a .naga file.")
	}
	var imports []*Item
	for _, older := range s.imports {
		if item.kind != iNaga || older.name != item.name {
			imports = append(imports, older)
		}
	}
	tree := &Tree{imports: append([]*Item{}, imports...)}
	switch item.kind {
	case iNaga:
		imports = append(imports, item)
		tree.imports = append(tree.imports, item)
	case iPython:
		tree.imports = append(tree.imports, item)
	case iFn:
		tree.functions = []*Item{item}
	case iShared:
		tree.shared = []*Item{item}
	case iClass:
		tree.classes = []*Item{item}
	}
	s.program.linker.problems = nil
	linked := s.program.linker.link(tree, "", "")
	if problems := s.program.linker.problems; len(problems) > 0 {
		panic(problems[0])
	}
	checker := newChecker()
	checker.views[1] = checker.top // there's no page here
	var libraries []*Item
	for _, library := range s.program.linker.libraries {
		for _, items := range library.tree.all() {
			libraries = append(libraries, items...)
		}
	}
	for _, x := range libraries {
		checker.top[x.name] = x
	}
	for name, x := range s.top {
		checker.top[name] = x
	}
	var fresh *Item
	for _, items := range linked.all() {
		for _, x := range items {
			fresh = x
		}
	}
	if item.kind == iNaga {
		fresh = nil
	}
	if fresh != nil {
		if n == nil {
			delete(checker.top, fresh.name)
		}
		switch {
		case fresh.kind == iPython:
			checker.importItem(fresh)
		case fresh.kind == iShared:
			checker.shared(fresh)
		case fresh.kind == iClass:
			checker.addTop(fresh)
			checker.shape(fresh)
			checker.class(fresh)
		case n == nil:
			checker.addTop(fresh)
			checker.function(fresh)
		default:
			checker.function(fresh)
		}
	}
	checker.stop()
	s.load(linked, fresh)
	s.imports = imports
	if item.kind == iNaga {
		delete(s.top, item.name)
		return
	}
	p := s.program
	switch {
	case n != nil:
		s.statement(fresh.body[0])
		return
	case fresh.kind == iClass:
		delete(p.functions, fresh.name)
		delete(p.globals, fresh.name)
		p.defineClasses([]*Item{fresh})
	case fresh.kind == iFn:
		delete(p.classes, fresh.name)
		if p.functions[fresh.name] == nil {
			p.functions[fresh.name] = &Func{name: fresh.name}
			delete(p.globals, fresh.name)
		}
		// Replaced in place, so older functions use the new one too
		*p.functions[fresh.name] = Func{name: fresh.name, id: p.functions[fresh.name].id}
		p.streams[fresh.name] = fresh.yields
		p.define(fresh)
	default:
		var value Value
		if fresh.kind == iPython {
			value = s.th.python("import", fresh.pkg)
		} else {
			value = p.evaluate(s.th, fresh.value, "")
		}
		delete(p.classes, fresh.name)
		if p.globals[fresh.name] == nil {
			p.globals[fresh.name] = &Global{}
			delete(p.functions, fresh.name)
		}
		p.globals[fresh.name].v = value
	}
	s.top[fresh.name] = fresh
}

// Runs the library parts that this piece needs, and that didn't run yet
func (s *Shell) load(linked *Tree, fresh *Item) {
	needed := s.program.linker.combine(linked, true)
	more := &Tree{}
	pick := func(items []*Item) (result []*Item) {
		for _, item := range items {
			if item != fresh && item.kind != iJS && item.side != "client" && !s.loaded[item.name] {
				s.loaded[item.name] = true
				result = append(result, item)
			}
		}
		return
	}
	more.imports, more.functions, more.shared, more.classes = pick(needed.imports), pick(needed.functions), pick(needed.shared), pick(needed.classes)
	s.program.load(s.th, more)
}

func (s *Shell) statement(n *Node) {
	if n.kind == nExpr {
		value := s.program.evaluate(s.th, n.a, "")
		if value.p != any(nullKind{}) {
			fmt.Println(string(inside(s.th, nil, value, 0)))
		}
		return
	}
	c := &compiler{program: s.program, slots: map[string]int{}}
	work := c.statement(n)
	f := s.th.enter(len(c.slots))
	work(f)
	s.th.leave(f)
}

// Runs what was typed. Gives back false if it needs another line
func (s *Shell) attempt(source string, last bool) bool {
	parts, unfinished, err := readTyped(source, s.top)
	if unfinished && !last {
		return false
	}
	s.th.depth = 0
	s.program.interrupted.Store(false)
	defer func() {
		if problem := recover(); problem != nil {
			if _, ok := problem.(stopped); !ok {
				panic(problem)
			}
			fmt.Println("stopped")
		}
	}()
	if err == nil {
		message, failed := s.th.attempt(func() {
			err = guard(func() {
				for _, part := range parts {
					s.one(part)
				}
			})
		})
		if failed {
			fmt.Println("error:", message)
			return true
		}
	}
	if problem, ok := err.(*NagaError); ok && lineOf(problem.at) == 1 {
		fmt.Println(problem.message)
	} else if err != nil {
		fmt.Println(err)
	}
	return true
}

func shell() error {
	readSettings(".")
	defer stopOnExit()
	s := newShell(".")
	info, err := os.Stdin.Stat()
	typing := err == nil && info.Mode()&os.ModeCharDevice != 0
	if typing {
		fmt.Printf("Naga %s. Type help for help, or exit to leave.\n", version)
	}
	presses := make(chan os.Signal, 1)
	signal.Notify(presses, os.Interrupt)
	pressed := make(chan bool, 1)
	go func() {
		for range presses {
			s.program.interrupted.Store(true)
			select {
			case pressed <- true:
			default:
			}
		}
	}()
	waiting, tired := "", false
	for {
		if typing {
			if waiting == "" {
				fmt.Print("naga> ")
			} else {
				fmt.Print("...   ")
			}
		}
		line, err := stdin.ReadString('\n')
		if err != nil && line == "" {
			// On Windows, Ctrl+C looks like the end of the file for a moment
			if typing {
				select {
				case <-pressed:
					fmt.Println()
					if tired {
						return nil
					}
					waiting, tired = "", true
					continue
				case <-time.After(100 * time.Millisecond):
				}
				fmt.Println()
			}
			if waiting != "" {
				s.attempt(waiting, true)
			}
			return nil
		}
		select {
		case <-pressed:
		default:
		}
		tired = false
		line = strings.TrimRight(line, "\r\n")
		word := strings.TrimSpace(line)
		if waiting == "" {
			switch word {
			case "exit", "quit", "exit()", "quit()":
				return nil
			case "help":
				fmt.Println(shellHelp)
				continue
			}
			if path, found := strings.CutPrefix(word, "run "); found && strings.HasSuffix(word, ".naga") {
				if err := command([]string{"run", strings.Trim(strings.TrimSpace(path), `"'`)}); err != nil {
					fmt.Println(err)
				}
				continue
			}
		}
		if waiting != "" && word == "" && typing {
			// An empty line means there's no more coming, so show what's wrong
			s.attempt(waiting, true)
			waiting = ""
			continue
		}
		if source := waiting + line + "\n"; s.attempt(source, false) {
			waiting = ""
		} else {
			waiting = source
		}
	}
}
