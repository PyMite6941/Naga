// Stage 5: finds mistakes in the tree before anything runs
package main

import (
	"fmt"
	"regexp"
	"slices"
	"strconv"
	"strings"
)

// The built-in functions: where each one works, and how many arguments it takes
type builtin struct {
	sides       string
	least, most int
}

var builtins = map[string]builtin{
	"len": {"both", 1, 1}, "str": {"both", 1, 1}, "range": {"both", 1, 3}, "push": {"both", 2, 2}, "fail": {"both", 1, 1},
	"print": {"server", 0, 99}, "show": {"client", 1, 99}, "button": {"client", 2, 9}, "input": {"both", 0, 1},
	"value": {"client", 1, 1}, "clear": {"client", 0, 0},

	// A program can use these names for its own things too. The parser puts a . in front when the built-in one is meant
	".max": {"both", 1, 99}, ".min": {"both", 1, 99}, ".sum": {"both", 1, 1}, ".abs": {"both", 1, 1}, ".round": {"both", 1, 2},
	".sorted": {"both", 1, 1}, ".reversed": {"both", 1, 1}, ".enumerate": {"both", 1, 2}, ".zip": {"both", 2, 9},
	".int": {"both", 1, 1}, ".float": {"both", 1, 1}, ".list": {"both", 1, 1}, ".any": {"both", 1, 1}, ".all": {"both", 1, 1},
	".set": {"both", 0, 1},
	// Takes a value apart: let a, b = pair. Only the parser writes this one
	".parts": {"both", 2, 2},
	// These are only written by the parser too: f"{x:.2f}", {a: b for a, b in pairs}, and sorted, max and min with key=
	".format": {"both", 2, 2}, ".dict_of": {"both", 1, 1}, ".sorted_by": {"both", 3, 3}, ".max_by": {"both", 2, 2}, ".min_by": {"both", 2, 2},
}

func spare(name string) bool {
	_, found := builtins["."+name]
	return found && name != "parts" && name != "format" && !strings.Contains(name, "_")
}

// import js "js:globals" gives the browser's own functions, like python's builtins module
const jsGlobals = "js:globals"

const npmPattern = `^(@[\w.-]+/)?[\w][\w.-]*(@[\w.^~-]+)?(/[\w.-]+)*$`

// Words from Python and JavaScript, and what to write instead
var checkerHabits = map[string]string{
	"True": "true", "False": "false", "None": "null", "undefined": "null", "throw": "fail(message)", "raise": "fail(message)",
	"console": "show(x) or print(x)", "alert": "show(x)", "append": "push(list, x)",
	"this": "self", "new": "the class's name on its own, like Dog(...)",
}

const pythonWords = " False None True and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield "
const biggestNumber = 9_007_199_254_740_991

func count(number int, thing string) string {
	if number != 1 {
		thing += "s"
	}
	return fmt.Sprintf("%d %s", number, thing)
}

func amounts(least, most int, thing string) string {
	if least == most {
		return count(least, thing)
	}
	return fmt.Sprintf("%d to %d %ss", least, most, thing)
}

// How many values a func or method can't do without
func (item *Item) least() int {
	least := len(item.parameters)
	for _, n := range item.body {
		if n.kind == nDefault {
			least--
		}
	}
	return least
}

func (item *Item) fits(amount int) bool {
	return item.least() <= amount && amount <= len(item.parameters)
}

func (item *Item) needs(thing string) string {
	return amounts(item.least(), len(item.parameters), thing)
}

// For calls where nobody knows what the values are called
func unnamed(word string, arguments []*Node) {
	for _, part := range arguments {
		if part.kind == nNamed {
			what := "only a func's own name knows what its values are called"
			if word != "" {
				what = "'" + word + "' doesn't have names for its values"
			}
			mistake(part.line, "'%s=' can't be used here, because %s. Give the values in order instead.", part.text, what)
		}
	}
}

// Puts the values with a name in their place, so nothing after this has to know about the names
func arrange(word string, names []string, least func(name string) bool, n *Node) {
	names = slices.Clone(names)
	for i, name := range names {
		names[i] = strings.TrimSuffix(name, ".") // see stepAside
	}
	var plain []*Node
	var first *Node
	given, last := map[string]*Node{}, 0
	for _, part := range n.items {
		if part.kind != nNamed {
			plain = append(plain, part)
			continue
		}
		if first == nil {
			first = part
		}
	}
	if first == nil {
		return
	}
	before := len(plain)
	for _, part := range n.items[before:] {
		i := slices.Index(names, part.text)
		if i < 0 {
			has := strings.Join(names, ", ")
			if has == "" {
				has = "no values"
			}
			mistake(part.line, "'%s' doesn't have '%s'. It has %s.", word, part.text, has)
		}
		if i < before {
			mistake(part.line, "'%s' already has a value, because the values without a name are used first.", part.text)
		}
		given[part.text], last = part.a, max(last, i)
	}
	for _, name := range names[before : last+1] {
		if value := given[name]; value != nil {
			plain = append(plain, value)
		} else if least(name) {
			mistake(first.line, "'%s' needs a value for '%s' too.", word, name)
		} else {
			plain = append(plain, &Node{kind: nMissing, line: n.line, depth: 1})
		}
	}
	n.items = plain
}

// Can this func not do without this value?
func (item *Item) wants(name string) bool {
	for _, wanted := range item.parameters[:item.least()] {
		if strings.TrimSuffix(wanted, ".") == name {
			return true
		}
	}
	return false
}

type Checker struct {
	views  [2]map[string]*Item // what the frontend and the backend see
	top    map[string]*Item    // the one for the code that's being checked: name -> import, function or shared variable
	scopes []map[string]int
	side   string
	loops  int
	last   bool // inside a finally block?
	live   bool // inside a live block?
	atTop  bool // in a variable outside a function?
	yields bool // in a function with yield?
	noPage bool // is this a whole program without a page?

	inside  *Item // the class that this code is in
	drawing bool  // in the draw of a client class?

	problems []*NagaError
	made     []*Item         // the variables of frontend and backend, to suggest one that's misspelled
	missing  map[string]bool // the names that don't exist, so each one is only said once
}

// Runs work. A mistake in it is kept, and the checker goes on
func (c *Checker) recover(work func()) {
	scopes, loops, last, live, drawing := len(c.scopes), c.loops, c.last, c.live, c.drawing
	if err := guard(work); err != nil {
		if found := err.(*NagaError); found != quiet {
			c.problems = append(c.problems, found)
		}
		c.scopes, c.loops, c.last, c.live, c.drawing = c.scopes[:min(scopes, len(c.scopes))], loops, last, live, drawing
	}
}

// Stops if there were mistakes, and gives all of them
func (c *Checker) stop() {
	if len(c.problems) > 0 {
		panic(c.problems[0].and(c.problems[1:]))
	}
}

// The name of something that was already said
const alreadySaid = "?"

// For something that was already said
var quiet = &NagaError{message: "already said"}

func newChecker() *Checker {
	c := &Checker{views: [2]map[string]*Item{{}, {}}, missing: map[string]bool{alreadySaid: true}}
	c.top = c.views[0]
	return c
}

// Everything that's checked after this is code of this side
func (c *Checker) enter(side string) {
	c.side, c.top = side, c.views[0]
	if side == "server" {
		c.top = c.views[1]
	}
}

// The only side that something at the top belongs to, or nothing
func (item *Item) home() string {
	switch {
	case item.kind == iPython:
		return "server"
	case item.kind == iJS:
		return "client"
	case (item.kind == iFn || item.kind == iShared) && (item.side == "client" || item.side == "server"):
		return item.side
	}
	return ""
}

func (item *Item) isBackendFunc() bool { return item.kind == iFn && item.side == "server" }

// Can't code on this side use this at all? Then its name is free there. The frontend sees the backend's funcs
func (item *Item) hidden(side string) bool {
	home := item.home()
	return home != "" && home != side && !(item.isBackendFunc() && side != "server")
}

func check(tree *Tree, needsStart bool) *Checker {
	c := newChecker()
	c.made = tree.made
	c.noPage = needsStart && !slices.ContainsFunc(tree.functions, func(item *Item) bool { return item.name == "frontend" })
	for _, item := range tree.imports {
		c.recover(func() { c.importItem(item) })
	}
	for _, item := range tree.functions {
		c.recover(func() { c.addTop(item) })
	}
	for _, item := range tree.classes {
		c.recover(func() { c.addTop(item) })
	}
	for _, item := range tree.classes {
		c.recover(func() { c.shape(item) })
	}
	c.stop() // the rest needs to know what every name is
	for _, item := range tree.shared {
		c.recover(func() { c.shared(item) })
	}
	for _, item := range tree.functions {
		c.recover(func() { c.function(item) })
	}
	for _, item := range tree.classes {
		c.recover(func() { c.class(item) })
	}
	if needsStart && !slices.ContainsFunc(tree.functions, func(item *Item) bool { return starts[item.name] != "" }) {
		c.recover(func() {
			mistake(1, "this program never starts anything. Write func frontend() { } for a page, or func backend() { } for the terminal.")
		})
	}
	c.stop()
	return c
}

// Checked in order, so each one can only use the ones above it
func (c *Checker) shared(item *Item) {
	c.enter("server")
	if item.side == "client" {
		c.enter("client")
	}
	c.scopes = []map[string]int{{}}
	c.atTop = true
	c.expr(item.value)
	c.atTop = false
	if !item.isPrivate() {
		c.nobodyVisits(item.value)
	} else if c.noPage {
		mistake(item.line, "this program has no page, so it has no visitors. Write let instead of private let.")
	}
	if c.side == "client" && c.callsServer(item.value) {
		mistake(item.line, "a client let can't call the backend. Set it to null, and load it in func frontend().")
	}
	c.addTop(item)
}

func (c *Checker) callsServer(n *Node) bool {
	if n == nil || n.kind == nSmall { // that one runs later
		return false
	}
	if n.kind == nCall && n.a.kind == nName && c.top[n.a.text] != nil && c.top[n.a.text].kind == iFn {
		return true
	}
	for _, part := range n.items {
		if c.callsServer(part) {
			return true
		}
	}
	return c.callsServer(n.a) || c.callsServer(n.b) || c.callsServer(n.c)
}

func (c *Checker) importItem(item *Item) {
	if item.kind == iPrivate {
		if older := c.top[item.name]; older != nil {
			mistake(item.line, "'private' is already on line %d. Once is enough.", lineOf(older.line))
		}
		c.top[item.name] = item
		return
	}
	if item.kind == iPython {
		for _, part := range strings.Split(item.pkg, ".") {
			if strings.Contains(pythonWords, " "+part+" ") {
				mistake(item.line, "'%s' is a python word, so it can't be a package.", part)
			}
		}
	} else if item.pkg != jsGlobals && !regexp.MustCompile(npmPattern).MatchString(item.pkg) {
		mistake(item.line, `"%s" is not an npm package name.`, item.pkg)
	}
	c.addTop(item)
}

func (c *Checker) addTop(item *Item) {
	if _, found := builtins[item.name]; found {
		mistake(item.line, "'%s' is a built-in function. Pick another name.", item.name)
	}
	home := item.home()
	for _, view := range c.views {
		// The two parts can use the same name, when neither of them sees the other one
		if older := view[item.name]; older != nil && (home == "" || older.home() == "" || home == older.home() || item.isBackendFunc() || older.isBackendFunc()) {
			problem(item.line, "'%s' was already created on line %d. Pick another name.", item.name, lineOf(older.line)).note(older.line, "the first one").stop()
		}
	}
	for i, view := range c.views {
		if view[item.name] == nil || home == [2]string{"client", "server"}[i] {
			view[item.name] = item
		}
	}
}

func (c *Checker) function(item *Item) {
	c.enter(item.side)
	c.scopes = []map[string]int{{}}
	c.parameters(item)
	c.yields = isStream(item)
	if c.yields && c.side == "server" && (starts[item.name] != "" || strings.HasPrefix(item.name, "every.") || item.title != "") {
		mistake(item.line, "nothing is waiting for the values here, so it can't use yield.")
	}
	c.block(item.body, "", 0)
	c.yields = false
	if starts[item.name] != "" || strings.HasPrefix(item.name, "every.") {
		c.nobodyVisits(item.body...)
	}
}

// func backend() and every run by themselves, so there are no variables of a visitor there
func (c *Checker) nobodyVisits(code ...*Node) {
	if c.side == "server" {
		walk(code, func(n *Node) {
			if item := c.top[n.text]; n.kind == nName && item != nil && item.isPrivate() {
				c.recover(func() {
					mistake(n.line, "every visitor has their own '%s', and nobody is visiting here. Use it in a func that the page calls.", n.text)
				})
			}
		})
	}
}

// Creates them in order, so the value after a = can only use the ones before it
func (c *Checker) parameters(item *Item) {
	first := map[string]*Node{}
	for _, n := range item.body {
		if n.kind == nDefault {
			first[n.text] = n.a
		}
	}
	for i, name := range item.parameters {
		c.recover(func() {
			if first[name] != nil {
				c.expr(first[name])
			}
			c.create(name, item.parameterAt(i))
		})
	}
}

// Is it a function that gives its values one at a time?
func isStream(item *Item) bool {
	return item != nil && item.kind == iFn && item.yields
}

func oneAtATime(name string, line int) {
	mistake(line, "'%s' gives its values one at a time, so use it in a loop: for x in %s(...)", name, name)
}

// Scope

func (c *Checker) create(name string, line int) {
	if _, found := builtins[name]; found {
		if len(c.scopes) > 0 { // it's still a variable in the lines after this one
			c.put(name, line)
		}
		mistake(line, "'%s' is a built-in function. Pick another name.", name)
	}
	if c.inside != nil && (name == "self" || name == "super") {
		mistake(line, "'%s' means something else in a class. Pick another name.", name)
	}
	older := c.find(name)
	item := c.top[name]
	if item != nil && !item.hidden(c.side) {
		older = item.line
	} else {
		item = nil
	}
	if older != 0 {
		if len(c.scopes) > 0 {
			c.put(name, line) // so the lines after this one don't get mistakes because of it
		}
		found := problem(line, "'%s' was already created on line %d. Pick another name, or drop the 'let'.", name, lineOf(older))
		if item == nil || item.file == "" {
			found.note(older, "the first one")
		}
		found.stop()
	}
	c.put(name, line)
}

func (c *Checker) put(name string, line int) {
	scope := &c.scopes[len(c.scopes)-1]
	if *scope == nil {
		*scope = map[string]int{}
	}
	(*scope)[name] = line
}

// Gives back the line, or 0
func (c *Checker) find(name string) int {
	for i := len(c.scopes) - 1; i >= 0; i-- {
		if line := c.scopes[i][name]; line != 0 {
			return line
		}
	}
	return 0
}

func (c *Checker) block(body []*Node, name string, line int) {
	c.scopes = append(c.scopes, nil)
	if name != "" {
		c.create(name, line)
	}
	for _, statement := range body {
		c.recover(func() { c.statement(statement) })
	}
	c.scopes = c.scopes[:len(c.scopes)-1]
}

func (c *Checker) statement(n *Node) {
	switch n.kind {
	case nLet:
		c.recover(func() { c.expr(n.a) })
		c.create(n.text, n.line)
	case nLive:
		if c.side != "client" {
			mistake(n.line, "a live block only works in the frontend.")
		}
		if c.live {
			mistake(n.line, "a live block can't be inside another one.")
		}
		if c.drawing {
			mistake(n.line, "draw doesn't need a live block, because it already runs again when something changes.")
		}
		loops := c.loops
		c.loops, c.live = 0, true
		c.block(n.items, "", 0)
		c.loops, c.live = loops, false
	case nReturn, nExpr:
		if c.live && n.kind == nReturn {
			mistake(n.line, "return can't be used inside a live block.")
		}
		if c.last && n.kind == nReturn {
			mistake(n.line, "'return' can't be used in finally, because it would hide a mistake.")
		}
		if n.a != nil {
			if c.yields && n.kind == nReturn {
				mistake(n.line, "a function with yield can't return a value. Use yield, or return on its own.")
			}
			c.expr(n.a)
		}
	case nYield:
		if c.inside != nil {
			mistake(n.line, "yield doesn't work in a class. Use a func in the backend.")
		}
		if c.side != "server" {
			mistake(n.line, "yield only works in the backend. Use show(x) here.")
		}
		if c.last {
			mistake(n.line, "'yield' can't be used in finally, because nobody could be waiting anymore.")
		}
		c.expr(n.a)
	case nIf:
		c.recover(func() { c.expr(n.a) })
		c.block(n.items, "", 0)
		c.block(n.other, "", 0)
	case nWhile, nFor:
		c.recover(func() {
			if n.kind == nFor && n.a.kind == nCall {
				c.call(n.a, true)
			} else {
				c.expr(n.a)
			}
		})
		c.loops++
		c.block(n.items, n.text, n.line)
		c.loops--
	case nTry:
		c.block(n.items, "", 0)
		if n.yes {
			c.block(n.other, n.text, n.line)
		}
		if n.c != nil {
			loops, last := c.loops, c.last
			c.loops, c.last = 0, true
			c.block(n.c.items, "", 0)
			c.loops, c.last = loops, last
		}
	case nAssign:
		box := n.a
		for box.kind == nIndex || box.kind == nAttr {
			box = box.a
		}
		if item := c.top[box.text]; box.kind == nName && c.side == "client" && c.find(box.text) == 0 && item != nil && item.isLive() {
			mistake(n.line, "'%s' is a %s let, so only the backend can change it.", box.text, item.side)
		}
		name := n.a.text
		if n.a.kind == nName && c.find(name) == 0 && (c.top[name] == nil || c.top[name].kind != iShared) {
			if _, found := builtins[name]; found || c.top[name] != nil {
				mistake(n.line, "'%s' is a function or an import, so it can't be changed.", name)
			}
			c.noName(name, n.line, "'%s' doesn't exist here. Create it first: let %s = ...", name, name)
		}
		if c.ofSelf(n.a) == "self" {
			if c.drawing {
				mistake(n.line, "draw can't change the object, because every change draws it again. Do it in another func.")
			}
			if _, method := c.member(c.inside, name); method != nil {
				mistake(n.line, "'%s' is a func, so it can't be changed.", name)
			}
		}
		c.expr(n.a)
		c.expr(n.b)
	case nBreak, nContinue:
		if c.loops == 0 {
			word := "break"
			if n.kind == nContinue {
				word = "continue"
			}
			if c.last {
				mistake(n.line, "'%s' can't leave a finally block.", word)
			}
			mistake(n.line, "'%s' only works inside a loop.", word)
		}
	}
}

// Expressions

func (c *Checker) expr(n *Node) {
	switch n.kind {
	case nName:
		c.name(n.text, n.line)
	case nNum:
		if value, _ := strconv.ParseFloat(n.text, 64); value > biggestNumber {
			mistake(n.line, "numbers above %d lose accuracy in JavaScript.", biggestNumber)
		}
	case nCall:
		c.call(n, false)
	case nSmall:
		c.small(n)
	case nTag:
		c.tag(n)
	case nComp:
		c.expr(n.b)
		c.scopes = append(c.scopes, nil)
		for _, name := range strings.Split(n.text, " ") {
			c.create(name, n.line)
		}
		if n.c != nil {
			c.expr(n.c)
		}
		c.expr(n.a)
		c.scopes = c.scopes[:len(c.scopes)-1]
	case nAttr:
		if c.ofSelf(n) == "self" {
			if field, method := c.member(c.inside, n.text); field == nil && method == nil {
				mistake(n.line, "'%s' doesn't have '%s'. Add it at the top of the class: let %s = null", c.inside.name, n.text, n.text)
			}
		}
		c.expr(n.a)
	default:
		for _, part := range [3]*Node{n.a, n.b, n.c} {
			if part != nil {
				c.recover(func() { c.expr(part) })
			}
		}
		for i, part := range n.items {
			if n.kind == nDict && n.other[i] != nil {
				c.recover(func() { c.key(n.other[i], part) })
			} else if n.kind == nDict {
				for j, older := range n.keys[:i] {
					if older == n.keys[i] && n.other[j] == nil {
						mistake(n.line, `the key "%s" is in this dictionary twice.`, older)
					}
				}
			}
			c.recover(func() { c.expr(part) })
		}
	}
}

// A key without quotes is a variable. If there is none, the quotes were forgotten
func (c *Checker) key(key, value *Node) {
	if key.kind == nName {
		name := key.text
		_, isBuiltin := builtins[name]
		if c.find(name) == 0 && (isBuiltin || c.top[name] == nil || c.top[name].hidden(c.side)) {
			mistake(key.line, keyHelp, "'"+name+"'")
		}
		if value.kind == nName && value.text == name {
			mistake(key.line, "this uses what's in '%s' as the key. For a key called \"%s\", write \"%s\": %s.", name, name, name, name)
		}
	}
	c.expr(key)
}

// x => x * 2. It runs later, so it can do what draw and live can't
func (c *Checker) small(n *Node) {
	names, around := strings.Fields(n.text), []string{}
	walk([]*Node{n.a}, func(part *Node) {
		if part.kind == nName && part.text != "self" && c.find(part.text) != 0 && !slices.Contains(names, part.text) && !slices.Contains(around, part.text) {
			around = append(around, part.text)
		}
	})
	slices.Sort(around)
	n.typ = strings.Join(around, " ")
	drawing, live := c.drawing, c.live
	c.drawing, c.live = false, false
	c.scopes = append(c.scopes, nil)
	for _, name := range names {
		c.create(name, n.line)
	}
	c.expr(n.a)
	c.scopes = c.scopes[:len(c.scopes)-1]
	c.drawing, c.live = drawing, live
}

func (c *Checker) call(n *Node, inFor bool) {
	c.named(n)
	name, isBuiltin := "", false
	var rule builtin
	if n.a.kind == nName && c.find(n.a.text) == 0 {
		name = n.a.text
		rule, isBuiltin = builtins[name]
	}
	target := c.top[name]
	if n.a.kind != nAttr && (isBuiltin || target == nil || target.kind != iFn && target.kind != iClass) {
		word := ""
		if isBuiltin {
			word = strings.TrimPrefix(name, ".")
		}
		unnamed(word, n.items)
	}
	if isBuiltin {
		if rule.sides != "both" && c.side == "both" {
			mistake(n.line, "'%s' doesn't work in a class for both sides. Move the class into %s to use it.", name, places[rule.sides])
		}
		if rule.sides != "both" && rule.sides != c.side {
			fix := "Only " + places[rule.sides] + " can use it."
			if name == "show" {
				fix = "Use print(x) here."
			} else if name == "print" {
				fix = "Use show(x) here."
			}
			mistake(n.line, "'%s' doesn't work in %s. %s", name, places[c.side], fix)
		}
		if name == "input" && c.side != "client" && c.top["frontend"] != nil {
			mistake(n.line, "'input' makes a box on the page, so only the frontend can use it in a program with a page.")
		}
		if len(n.items) < rule.least || len(n.items) > rule.most {
			amount := amounts(rule.least, rule.most, "argument")
			if rule.most == 99 {
				amount = "at least " + count(rule.least, "argument")
			}
			mistake(n.line, "'%s' needs %s, but got %d.", strings.TrimPrefix(name, "."), amount, len(n.items))
		}
	} else if target != nil && target.kind == iFn {
		if starts[name] != "" {
			mistake(n.line, "%s runs by itself when the program starts, so nothing can call it.", name)
		}
		if c.side == "both" {
			c.cannotShare(name, n.line)
		}
		if c.drawing && target.side == "server" {
			mistake(n.line, "draw can't call the backend, because it runs again and again. "+
				"Call it in another func, and keep the answer in a variable of the class.")
		}
		if c.side == "server" && target.side == "client" {
			mistake(n.line, "'%s' is in the frontend, so the backend can't call it. Return a value to the frontend instead.", name)
		}
		if c.live && target.side == "server" {
			mistake(n.line, "a live block can't call the backend, because it runs again and again. Use a live let instead.")
		}
		arrange(name, target.parameters, target.wants, n)
		if !target.fits(len(n.items)) {
			problem(n.line, "'%s' needs %s, but got %d.", name, target.needs("argument"), len(n.items)).noteIn(target, "made here").stop()
		}
		if !inFor && isStream(target) {
			oneAtATime(name, n.line)
		}
	} else if target != nil && target.kind == iClass {
		c.canMake(target, n.line)
		c.makes(target, n)
	} else if word := c.ofSelf(n.a); word != "" {
		c.ownMethod(n.a, n, "argument")
		if word == "self" {
			c.expr(n.a)
		}
	} else {
		c.expr(n.a)
	}
	for _, value := range n.items {
		c.recover(func() { c.expr(value) })
	}
	if name == "button" && n.items[1].kind == nName && c.find(n.items[1].text) == 0 {
		// The values after the function are given to it when the button is clicked
		target, given := c.top[n.items[1].text], len(n.items)-2
		if target != nil && target.kind == iFn && !target.fits(given) {
			problem(n.line, "'%s' needs %s, but this button gives it %d. Write it like this: button(\"Go\", %s)", target.name,
				target.needs("value"), given, strings.Join(append([]string{target.name}, target.parameters...), ", ")).noteIn(target, "made here").stop()
		}
	} else if name == "button" && c.ofSelf(n.items[1]) == "self" {
		c.ownMethod(n.items[1], &Node{line: n.line, items: n.items[2:]}, "value")
	} else if name == "button" && n.items[1].kind == nSmall {
		if wanted, given := len(strings.Fields(n.items[1].text)), len(n.items)-2; wanted != given {
			mistake(n.line, "this func needs %s, but this button gives it %d.", count(wanted, "value"), given)
		}
	}
}

func (c *Checker) name(name string, line int) {
	if c.find(name) != 0 {
		return
	}
	if c.inside != nil && name == "super" {
		mistake(line, "super only works like this: super.init(...)")
	}
	if _, found := builtins[name]; found {
		mistake(line, "'%s' is a built-in function, so it can only be called: %s(...)", name, name)
	}
	item := c.top[name]
	if item == nil {
		if spare(name) {
			mistake(line, "'%s' is a built-in function, so it can only be called: %s(...)", name, name)
		}
		if fix := checkerHabits[name]; fix != "" {
			mistake(line, "'%s' doesn't exist in Naga. Use %s.", name, fix)
		}
		c.noName(name, line, "'%s' doesn't exist here. Check the spelling, or create it with let.", name)
	}
	if starts[name] != "" {
		mistake(line, "%s runs by itself when the program starts, so nothing can call it.", name)
	}
	if item.kind == iClass {
		mistake(line, "'%s' is a class, so make an object with it: %s(...)", name, name)
	}
	if c.side == "both" {
		c.cannotShare(name, line)
	}
	switch {
	case item.isLive():
		if c.atTop && c.side == "client" {
			mistake(line, "a client let can't use '%s', because the page doesn't have it yet. Use it in func frontend().", name)
		}
	case item.isPrivate() && c.side == "client":
		problem(line, "'%s' is only for the backend. To show it on the page, write: private live let %s", name, name).noteIn(item, "made here").stop()
	case item.isPrivate():
	case item.kind == iShared && item.side != c.side:
		fix := "Pass the value in instead."
		if c.side == "client" {
			fix = "Return it from a func in the backend instead."
		}
		problem(line, "'%s' belongs to %s, so %s can't use it. %s", name, places[item.side], places[c.side], fix).noteIn(item, "made here").stop()
	case item.kind == iFn && item.side == "client" && c.side == "server":
		mistake(line, "'%s' is in the frontend, so the backend can't pass it around. Return a value to the frontend instead.", name)
	case item.kind == iPython && c.side == "client":
		mistake(line, "'%s' is a python import, so the frontend can't use it.\nPut that code in a func in the backend, and call it from here.", name)
	case item.kind == iJS && c.side == "server":
		mistake(line, "'%s' is a js import, so the backend can't use it.\nPut that code in a func in the frontend, and give it the values it needs.", name)
	case isStream(item):
		oneAtATime(name, line)
	}
}
