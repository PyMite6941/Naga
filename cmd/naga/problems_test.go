package main

import (
	"go/ast"
	"go/parser"
	"go/token"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"testing"
)

func problemsOf(source string) *Report {
	app := &App{Name: "app.naga", Source: source, folder: "."}
	_, _, err := app.compile()
	report, _ := err.(*Report)
	return report
}

// Every example is really wrong, really has that code, and is really fine after it's fixed
func TestExplanations(t *testing.T) {
	for _, about := range explanations {
		if report := problemsOf(about.wrong); report == nil {
			t.Error(about.code, "the wrong example is fine")
		} else {
			for _, e := range report.list {
				if found := explanationOf(e); found == nil || found.code != about.code {
					t.Errorf("%s: %q has %v", about.code, e.message, found)
				}
			}
		}
		if report := problemsOf(about.right); report != nil {
			t.Errorf("%s: the right example is wrong: %s", about.code, report.show())
		}
	}
}

// Every mistake in the source code of Naga has a code
func TestEveryMessageHasACode(t *testing.T) {
	files, _ := filepath.Glob("*.go")
	set := token.NewFileSet()
	texts := map[string]string{}
	var trees []*ast.File
	var textOf func(e ast.Expr) string
	textOf = func(e ast.Expr) string {
		switch e := e.(type) {
		case *ast.BasicLit:
			text, _ := strconv.Unquote(e.Value)
			return text
		case *ast.BinaryExpr:
			return textOf(e.X) + textOf(e.Y)
		case *ast.Ident:
			return texts[e.Name]
		}
		return ""
	}
	for _, name := range files {
		if strings.HasSuffix(name, "_test.go") {
			continue
		}
		tree, err := parser.ParseFile(set, name, nil, 0)
		if err != nil {
			t.Fatal(err)
		}
		trees = append(trees, tree)
		ast.Inspect(tree, func(n ast.Node) bool {
			if spec, ok := n.(*ast.ValueSpec); ok && len(spec.Values) == 1 {
				texts[spec.Names[0].Name] = textOf(spec.Values[0])
			}
			return true
		})
	}
	fill := regexp.MustCompile(`%[a-z]`)
	check := func(message string) {
		if message == "" || message == "%s" || strings.HasPrefix(message, "in %s.naga, ") || message == quiet.message {
			return
		}
		filled := fill.ReplaceAllStringFunc(message, func(kind string) string {
			return map[string]string{"%d": "1", "%c": "$", "%s": "x"}[kind]
		})
		filled = strings.NewReplacer("doesn't work in x.", "doesn't work in the backend.", "is in x, so", "is in the backend, so").Replace(filled)
		if explanationOf(&NagaError{message: filled}) == nil {
			t.Errorf("no code: %s", message)
		}
	}
	amount := 0
	for _, tree := range trees {
		ast.Inspect(tree, func(n ast.Node) bool {
			call, ok := n.(*ast.CallExpr)
			if !ok {
				return true
			}
			at := 1
			switch f := call.Fun.(type) {
			case *ast.Ident:
				if f.Name != "mistake" && f.Name != "problem" {
					return true
				}
			case *ast.SelectorExpr:
				if f.Sel.Name == "noName" {
					at = 2
				} else if f.Sel.Name != "problem" {
					return true
				}
			default:
				return true
			}
			if len(call.Args) > at {
				amount++
				check(textOf(call.Args[at]))
			}
			return true
		})
	}
	for _, habit := range jsHabits {
		check(habit.fix)
	}
	if amount < 120 {
		t.Error("only found", amount)
	}
}

func TestSuggestions(t *testing.T) {
	names := []string{"name", "names", "show", "return", "is_ready", "total"}
	for word, wanted := range map[string]string{"nmae": "name", "shwo": "show", "retrun": "return", "isReady": "is_ready", "Total": "total", "x": "", "banana": "", "naem": "name"} {
		if found := closest(word, names); found != wanted {
			t.Errorf("%s: %q, not %q", word, found, wanted)
		}
	}
}

func fixed(source string) string {
	folder, _ := os.MkdirTemp("", "naga")
	defer os.RemoveAll(folder)
	path := filepath.Join(folder, "app.naga")
	os.WriteFile(path, []byte(source), 0o666)
	app, err := openApp(path)
	if err != nil {
		return err.Error()
	}
	app.fix()
	data, _ := os.ReadFile(path)
	return string(data)
}

func TestFix(t *testing.T) {
	for source, wanted := range map[string]string{
		"let a = 1;\nif a === 1 && !false || a !== 2 {\n    a++\n}\n":  "let a = 1\nif a == 1 and not false or a != 2 {\n    a += 1\n}\n",
		"def f(x) {\n    return x == None\n}\nprint(f(True))":          "func f(x) {\n    return x == null\n}\nprint(f(true))",
		"client fn main() {\r\n    show(\"é\", {a: 1, b: 2})\r\n}\r\n": "func frontend() {\r\n    show(\"é\", {\"a\": 1, \"b\": 2})\r\n}\r\n",
		"func backend() {\n    server func f() { }\n    show(1)\n}":    "func backend() {\n    func f() { }\n    print(1)\n}",
		"x = 5\nif x = 5 { print(x) }":                                 "let x = 5\nif x == 5 { print(x) }",
		"\ufeffprint(1);":                                              "\ufeffprint(1)",
		"let name = 1\nprint(nmae)":                                    "let name = 1\nprint(nmae)", // only a guess, so it stays
	} {
		if found := fixed(source); found != wanted {
			t.Errorf("%q\nbecame %q\nnot    %q", source, found, wanted)
		}
	}
}

func TestSeveralMistakes(t *testing.T) {
	for source, wanted := range map[string]string{
		"print(a)\nprint(b + c)\nprint(a)":                                                   "1 2 2",
		"let x = \nprint(1 +)\nlet y = 2\nprint(z":                                           "2 4",
		"func f(a {\n    print(1)\n}\nfunc g() {\n    let = 5\n    print(2)\n}":              "1 5",
		"if true {\n    print(1\n}\nprint(q)\nlet 5":                                         "3 5",
		"func backend() {\n    let x = )\n    print(]\n}\nfunc frontend() {\n    show(})\n}": "2 3 6",
	} {
		report, lines := problemsOf(source), []string{}
		if report != nil {
			for _, e := range report.sorted() {
				lines = append(lines, strconv.Itoa(lineOf(e.at)))
			}
		}
		if found := strings.Join(lines, " "); found != wanted {
			t.Errorf("%q\nfound %q, not %q", source, found, wanted)
		}
	}
}

func TestWarnings(t *testing.T) {
	tree := parse("import naga files\nfunc f() {\n    return 1\n    print(2)\n}\nlet total = 0\ntotal = 5\nlet _x = 1\nprint(1)", false)
	found := []string{}
	for _, e := range warnings(tree) {
		found = append(found, strconv.Itoa(lineOf(e.at)))
	}
	if strings.Join(found, " ") != "4 6 1 2" {
		t.Error(found)
	}
}

// A mistake anywhere can always be shown
func TestShowNeverBreaks(t *testing.T) {
	for _, source := range []string{"", "\n", "日本", "print(\"日本\", ä)", "\tprint(x)\t", strings.Repeat("a+", 500) + "b", "x\x1b[31m", "<", "func frontend() { <b>", "\"", "{", "}", "print(1))", "let"} {
		if report := problemsOf(source); report != nil {
			if text := report.show() + report.json(); strings.Contains(text, "\x1b[31mred") {
				t.Error(text)
			}
		}
	}
}
