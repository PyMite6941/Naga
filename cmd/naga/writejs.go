// Stage 4: tree -> JavaScript, because that's the only language a browser runs
package main

import (
	"fmt"
	"slices"
	"strconv"
	"strings"
	"unicode/utf16"
)

func mangle(name string) string {
	// A name from a library has a dot in it: ai.ask
	if strings.Contains(name, ".") {
		return "_" + strings.ReplaceAll(name, ".", "__") + "_"
	}
	return name + "_"
}

func quoteJS(text string) string {
	out := append(make([]byte, 0, len(text)+2), '"')
	for _, c := range text {
		switch {
		case c == '"' || c == '\\':
			out = append(out, '\\', byte(c))
		case c == '\n':
			out = append(out, '\\', 'n')
		case c == '\t':
			out = append(out, '\\', 't')
		case c == '\r':
			out = append(out, '\\', 'r')
		case c == '\b':
			out = append(out, '\\', 'b')
		case c == '\f':
			out = append(out, '\\', 'f')
		case c >= ' ' && c < 0x7f:
			out = append(out, byte(c))
		case c > 0xffff:
			high, low := utf16.EncodeRune(c)
			out = fmt.Appendf(out, "\\u%04x\\u%04x", high, low)
		default:
			out = fmt.Appendf(out, "\\u%04x", c)
		}
	}
	return string(append(out, '"'))
}

func numberJS(text string) string {
	if !strings.Contains(text, ".") {
		// 007 means something else in JavaScript
		if text = strings.TrimLeft(text, "0"); text == "" {
			return "0"
		}
		return text
	}
	value, _ := strconv.ParseFloat(text, 64)
	if value != 0 && (value < 1e-4 || value >= 1e16) {
		return strconv.FormatFloat(value, 'e', -1, 64)
	}
	text = strconv.FormatFloat(value, 'f', -1, 64)
	if !strings.Contains(text, ".") {
		text += ".0"
	}
	return text
}

// "@scope/name@1.2/part" -> "@scope/name/part"
func packageName(pkg string) string {
	head, rest, at := strings.Cut(pkg[1:], "@")
	name := pkg[:1] + head
	if slash := strings.IndexByte(rest, '/'); at && slash >= 0 {
		name += rest[slash:]
	}
	return name
}

func packageFile(name string) string { return strings.ReplaceAll(name, "/", "__") + ".js" }

// How many values it takes: 2, or 1, 2 for one or two
func (item *Item) amount() string {
	if least := item.least(); least != len(item.parameters) {
		return fmt.Sprintf("%d, %d", least, len(item.parameters))
	}
	return strconv.Itoa(len(item.parameters))
}

type jsWriter struct {
	servers   map[string]*Item
	classes   map[string]*Item
	live      map[string]bool
	temporary int
	out       strings.Builder
	marks     [][2]int // a line in out -> the line in the program
	kept      [][2]int // a line in the class or function -> the line in the program
}

// Adds what's before out to the lines in marks
func (w *jsWriter) keepMarks(before int) {
	for _, mark := range w.marks {
		w.kept = append(w.kept, [2]int{mark[0] + before, mark[1]})
	}
	w.marks = nil
}

func writeJS(tree *Tree, packages []string) string {
	text, _ := writeJSLines(tree, packages)
	return text
}

// Also gives which line of the program each line is from, as [JavaScript line, Naga line]
func writeJSLines(tree *Tree, packages []string) (string, [][2]int) {
	w := &jsWriter{classes: map[string]*Item{}, servers: map[string]*Item{}, live: map[string]bool{}}
	for _, name := range liveNames(tree) {
		w.live[name] = true
	}
	for _, item := range tree.functions {
		if item.side == "server" {
			w.servers[item.name] = item
		}
	}
	lines := []string{"// Made by the Naga compiler. Change the .naga file, not this one."}
	add := func(format string, values ...any) { lines = append(lines, fmt.Sprintf(format, values...)) }
	for _, item := range tree.imports {
		name := mangle(item.name)
		if item.kind == iJS && item.pkg == jsGlobals {
			add("const %s = globalThis;", name)
		} else if item.kind == iJS {
			address := "https://esm.sh/" + item.pkg
			if slices.Contains(packages, item.pkg) {
				address = "/packages/" + packageFile(packageName(item.pkg))
			}
			add("import * as _module%s from %s;", name, quoteJS(address))
			// Some packages are one thing, and some are a box of things
			add("const %s = _module%s.default ?? _module%s;", name, name, name)
		}
	}
	lines = append(lines, own("runtime/helpers.js"), own("runtime/page.js"))
	drawn, lets, places := false, []string{}, [][2]int{}
	for _, item := range tree.classes {
		w.classes[item.name] = item
		drawn = drawn || item.side == "client"
	}
	for _, item := range inOrder(tree.classes) {
		if item.side != "server" {
			lines = append(lines, "", w.class(item))
			w.found(lines, &places)
		}
	}
	temporaries := 0
	for _, item := range tree.shared {
		if item.side == "client" {
			w.temporary = 0
			text := "let " + mangle(item.name) + " = " + w.expr(item.value) + ";"
			for ; temporaries < w.temporary; temporaries++ {
				add("let _t%d;", temporaries+1)
			}
			lines = append(lines, text)
			lets = append(lets, mangle(item.name))
		}
	}
	for _, item := range tree.functions {
		if item.side != "client" {
			continue
		}
		var names []string
		for _, name := range item.parameters {
			names = append(names, mangle(name))
		}
		w.temporary = 0
		w.out.Reset()
		w.marks = nil
		w.block(item.body, "    ")
		lines = append(lines, "", "async function "+mangle(item.name)+"("+strings.Join(names, ", ")+") {")
		if inside := w.temporaries("    ") + w.out.String(); inside != "" {
			lines = append(lines, strings.TrimSuffix(inside, "\n"))
			if item.file == "" {
				w.keepMarks(min(w.temporary, 1))
				w.found(lines, &places)
			}
		}
		lines = append(lines, "    return null;", "}")
	}
	if drawn {
		// Objects on the page are drawn again when one of these changes too
		lines = append(lines, "", "_page_lets = () => ["+strings.Join(lets, ", ")+"];")
	}
	start := "frontend_()"
	if len(w.live) > 0 {
		start = "_start_live().then(frontend_)"
	}
	var waiting []string
	for _, item := range timers(tree, "client") {
		waiting = append(waiting, "_every("+numberJS(item.body[0].typ)+", "+mangle(item.name)+").catch(_report);")
	}
	if len(waiting) > 0 {
		start += ".then(() => { " + strings.Join(waiting, " ") + " })"
	}
	// places has the number of the piece so far, so add the lines of the pieces before it
	before, at := 0, 0
	for i := range places {
		for ; at < places[i][0]>>32; at++ {
			before += strings.Count(lines[at], "\n") + 1
		}
		places[i][0] = places[i][0]&(1<<32-1) + before
	}
	return strings.Join(append(lines, "", start+".catch(_report);", ""), "\n"), places
}

// Moves the lines of the last piece to places
func (w *jsWriter) found(lines []string, places *[][2]int) {
	for _, mark := range w.kept {
		*places = append(*places, [2]int{(len(lines)-1)<<32 | mark[0], mark[1]})
	}
	w.kept = nil
}

// The line that creates the temporaries
func (w *jsWriter) temporaries(space string) string {
	if w.temporary == 0 {
		return ""
	}
	var made []string
	for i := range w.temporary {
		made = append(made, "_t"+strconv.Itoa(i+1))
	}
	return space + "let " + strings.Join(made, ", ") + ";\n"
}

// The live variables that the page uses. Only these are sent to it
func liveNames(tree *Tree) (names []string) {
	used := map[string]bool{}
	for _, items := range [][]*Item{tree.functions, tree.classes} {
		for _, item := range items {
			if item.side == "client" {
				walk(item.code(), func(n *Node) { used[n.text] = used[n.text] || n.kind == nName })
			}
		}
	}
	for _, item := range tree.shared {
		if item.isLive() && used[item.name] {
			names = append(names, item.name)
		}
	}
	return names
}

// The functions made by every
func timers(tree *Tree, side string) (items []*Item) {
	for _, item := range tree.functions {
		if item.side == side && strings.HasPrefix(item.name, "every.") {
			items = append(items, item)
		}
	}
	return items
}

// Shows every piece of some code to look
func walk(items []*Node, look func(n *Node)) {
	for _, n := range items {
		if n != nil {
			look(n)
			walk([]*Node{n.a, n.b, n.c}, look)
			walk(n.items, look)
			walk(n.other, look)
		}
	}
}

func (w *jsWriter) line(parts ...string) {
	for _, part := range parts {
		w.out.WriteString(part)
	}
	w.out.WriteByte('\n')
}

func (w *jsWriter) block(body []*Node, space string) {
	for _, n := range body {
		w.marks = append(w.marks, [2]int{strings.Count(w.out.String(), "\n") + 1, lineOf(n.line)})
		w.statement(n, space)
	}
}

func (w *jsWriter) statement(n *Node, space string) {
	deeper := space + "    "
	switch n.kind {
	case nLet:
		w.line(space, "let ", mangle(n.text), " = ", w.expr(n.a), ";")
	case nReturn:
		value := "null"
		if n.a != nil {
			value = w.expr(n.a)
		}
		w.line(space, "return ", value, ";")
	case nIf:
		word := "if"
		for {
			w.line(space, word, " (", w.condition(n.a), ") {")
			w.block(n.items, deeper)
			if len(n.other) == 1 && n.other[0].kind == nIf {
				n, word = n.other[0], "} else if"
				continue
			}
			if len(n.other) > 0 {
				w.line(space, "} else {")
				w.block(n.other, deeper)
			}
			w.line(space, "}")
			return
		}
	case nWhile:
		w.line(space, "while (", w.condition(n.a), ") {")
		w.block(n.items, deeper)
		w.line(space, "}")
	case nFor:
		over, word := "", "for"
		if n.a.kind == nCall && n.a.a.kind == nName && isStream(w.servers[n.a.a.text]) {
			over, word = "_stream_server("+quoteJS(n.a.a.text)+", ["+w.all(n.a.items)+"])", "for await"
		} else if isRange(n.a) {
			over = "_steps(" + w.all(n.a.items) + ")"
		} else {
			over = "_iter(" + w.expr(n.a) + ")"
		}
		w.line(space, word, " (let ", mangle(n.text), " of ", over, ") {")
		w.block(n.items, deeper)
		w.line(space, "}")
	case nAssign:
		switch n.a.kind {
		case nName:
			w.line(space, mangle(n.a.text), " = ", w.expr(n.b), ";")
		case nAttr:
			box := w.expr(n.a.a)
			w.line(space, "_set_attr(", box, ", ", quoteJS(n.a.text), ", ", w.expr(n.b), ");")
		default:
			box, key := w.expr(n.a.a), w.expr(n.a.b)
			w.line(space, "_set(", box, ", ", key, ", ", w.expr(n.b), ");")
		}
	case nTry:
		w.line(space, "try {")
		w.block(n.items, deeper)
		if n.yes {
			w.line(space, "} catch (_error) {")
			if n.text != "" {
				w.line(space, "    let ", mangle(n.text), " = _message(_error);")
			}
			w.block(n.other, deeper)
		}
		if n.c != nil {
			w.line(space, "} finally {")
			w.block(n.c.items, deeper)
		}
		w.line(space, "}")
	case nDefault:
		w.line(space, "if (", mangle(n.text), " === undefined) ", mangle(n.text), " = ", w.expr(n.a), ";")
	case nType:
		w.line(space, "_need_type(", mangle(n.text), `, "`, n.typ, `", "`, strings.TrimSuffix(n.text, "."), `");`)
	case nExpr:
		text := w.expr(n.a)
		// A line starting with { would be read as a block
		if strings.HasPrefix(text, "{") {
			text = "(" + text + ")"
		}
		w.line(space, text, ";")
	case nLive:
		w.line(space, "await _live_block(async () => {")
		w.block(n.items, deeper)
		w.line(space, "});")
	case nBreak:
		w.line(space, "break;")
	case nContinue:
		w.line(space, "continue;")
	}
}

func isRange(n *Node) bool { return n.kind == nCall && n.a.kind == nName && n.a.text == "range" }

// JavaScript has its own idea of what counts as true, so _true follows Python's
func (w *jsWriter) condition(n *Node) string {
	if n.kind == nBin && (n.text == "and" || n.text == "or") {
		symbol := " && "
		if n.text == "or" {
			symbol = " || "
		}
		left := w.condition(n.a)
		return "(" + left + symbol + w.condition(n.b) + ")"
	}
	if n.kind == nNot || n.kind == nBool || n.kind == nBin && level(n.text) == 4 {
		return w.expr(n)
	}
	return "_true(" + w.expr(n) + ")"
}

func (w *jsWriter) all(items []*Node) string {
	texts := make([]string, len(items))
	for i, item := range items {
		texts[i] = w.expr(item)
	}
	return strings.Join(texts, ", ")
}

var helperNames = map[string]string{
	"//": "_floor", "in": "_has", "+=": "_grow", "+": "_add", "-": "_sub", "*": "_mul", "/": "_div", "%": "_mod",
	"**": "_pow", "==": "_eq", "<": "_less", ">": "_more", "<=": "_less_eq", ">=": "_more_eq",
}

func (w *jsWriter) expr(n *Node) string {
	switch n.kind {
	case nNum:
		return numberJS(n.text)
	case nStr:
		return quoteJS(n.text)
	case nName:
		if w.live[n.text] {
			return "_live_get(" + quoteJS(n.text) + ")"
		}
		if item := w.servers[n.text]; item != nil {
			return "_backend(" + quoteJS(n.text) + ", " + item.amount() + ")"
		}
		return mangle(n.text)
	case nBool:
		return strconv.FormatBool(n.yes)
	case nNull:
		return "null"
	case nMissing:
		return "undefined"
	case nSmall:
		return w.small(n)
	case nList:
		return "[" + w.all(n.items) + "]"
	case nDict:
		// [key] keeps "__proto__" an ordinary key
		pairs := make([]string, len(n.items))
		for i, value := range n.items {
			key := quoteJS(n.keys[i])
			if n.other[i] != nil {
				key = "_key(" + w.expr(n.other[i]) + ")"
			}
			pairs[i] = "[" + key + "]: " + w.expr(value)
		}
		return "{" + strings.Join(pairs, ", ") + "}"
	case nNot:
		return "(!" + w.condition(n.a) + ")"
	case nNeg:
		return "_neg(" + w.expr(n.a) + ")"
	case nIndex:
		return "_get(" + w.all([]*Node{n.a, n.b}) + ")"
	case nSlice:
		parts := []string{w.expr(n.a), "null", "null"}
		if n.b != nil {
			parts[1] = w.expr(n.b)
		}
		if n.c != nil {
			parts[2] = w.expr(n.c)
		}
		return "_slice(" + strings.Join(parts, ", ") + ")"
	case nPick:
		test := w.condition(n.a)
		return "(" + test + " ? " + w.expr(n.b) + " : " + w.expr(n.c) + ")"
	case nComp:
		names := strings.Split(n.text, " ")
		for i, name := range names {
			names[i] = mangle(name)
		}
		over, inputs := "_iter("+w.expr(n.b)+")", names[0]
		if len(names) > 1 {
			over = "_apart(" + strings.TrimSuffix(strings.TrimPrefix(over, "_iter("), ")") + ", " + strconv.Itoa(len(names)) + ")"
			inputs = "[" + strings.Join(names, ", ") + "]"
		}
		test := ""
		if n.c != nil {
			test = "!" + w.condition(n.c) + " ? null : "
		}
		return "(await _gather(" + over + ", async (" + inputs + ") => " + test + "[" + w.expr(n.a) + "]))"
	case nTag:
		return w.tag(n)
	case nHandler:
		return w.handler(n.a)
	case nMine:
		return "_mine(" + w.expr(n.a) + ")"
	case nAttr:
		return "_attr(" + w.expr(n.a) + ", " + quoteJS(n.text) + ")"
	case nCall:
		if last := len(n.items) - 1; last >= 0 && n.items[last].kind == nNamed {
			at := slices.IndexFunc(n.items, func(part *Node) bool { return part.kind == nNamed })
			plain := w.all(n.items[:at])
			named := make([]string, 0, len(n.items)-at)
			for _, part := range n.items[at:] {
				named = append(named, "["+quoteJS(part.text)+"]: "+w.expr(part.a))
			}
			return "(await _run_named(" + w.expr(n.a.a) + ", " + quoteJS(n.a.text) + ", [" + plain + "], {" + strings.Join(named, ", ") + "}))"
		}
		arguments := w.all(n.items)
		if n.a.kind == nAttr {
			if n.a.a.kind == nName && n.a.a.text == "super" {
				return "(await super." + n.a.text + "(" + arguments + "))"
			}
			return "(await _run(" + w.expr(n.a.a) + ", " + quoteJS(n.a.text) + ", [" + arguments + "]))"
		}
		if n.a.kind == nName {
			if _, found := builtins[n.a.text]; found {
				name := "_" + strings.TrimPrefix(n.a.text, ".")
				if n.a.text == ".set" { // _set is the one for box[key] = value
					name = "_set_of"
				}
				if strings.HasSuffix(name, "_by") { // these call a func, so they wait for it
					return "(await " + name + "(" + arguments + "))"
				}
				return name + "(" + arguments + ")"
			}
			if w.classes[n.a.text] != nil {
				return "(await _new(" + mangle(n.a.text) + ", [" + arguments + "]))"
			}
			if w.servers[n.a.text] != nil {
				return "(await _call_server(" + quoteJS(n.a.text) + ", [" + arguments + "]))"
			}
		}
		return "(await " + w.expr(n.a) + "(" + arguments + "))"
	}
	if n.text == "and" || n.text == "or" {
		// The left side is kept in a temporary, so it only runs once
		w.temporary++
		name := "_t" + strconv.Itoa(w.temporary)
		test := "_true(" + name + " = " + w.expr(n.a) + ")"
		right := w.expr(n.b)
		if n.text == "and" {
			return "(" + test + " ? " + right + " : " + name + ")"
		}
		return "(" + test + " ? " + name + " : " + right + ")"
	}
	if n.text == "!=" {
		return "(!_eq(" + w.all([]*Node{n.a, n.b}) + "))"
	}
	return helperNames[n.text] + "(" + w.all([]*Node{n.a, n.b}) + ")"
}

// This runs later, so it can't share its temporaries with the code around it
func (w *jsWriter) later(n *Node) (inside, text string) {
	before := w.temporary
	w.temporary = 0
	text = w.expr(n)
	inside = strings.TrimSpace(w.temporaries(""))
	if inside != "" {
		inside += " "
	}
	w.temporary = before
	return inside, text
}

func (w *jsWriter) small(n *Node) string {
	inside, text := w.later(n.a)
	if inside != "" {
		text = "{ " + inside + "return " + text + "; }"
	} else if strings.HasPrefix(text, "{") {
		text = "(" + text + ")"
	}
	list := func(names string) (string, int) {
		words := strings.Fields(names)
		for i, word := range words {
			words[i] = mangle(word)
		}
		return strings.Join(words, ", "), len(words)
	}
	names, amount := list(n.text)
	text = "async (" + names + ") => " + text
	if n.typ != "" {
		// The variables around it are remembered as they are now
		around, _ := list(n.typ)
		text = "((" + around + ") => " + text + ")(" + around + ")"
	}
	return "_small(" + strconv.Itoa(amount) + ", " + text + ")"
}
