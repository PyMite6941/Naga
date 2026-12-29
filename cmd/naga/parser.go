// Stage 2: tokens -> tree. One function per grammar rule in COMPILER.md
package main

import (
	"slices"
	"strconv"
	"strings"
)

const (
	maxDepth   = 80
	maxNesting = 40
	maxBlocks  = 18
)

type nodeKind uint8

const (
	nNum nodeKind = iota
	nStr
	nName
	nBool
	nNull
	nList
	nDict
	nNot
	nNeg
	nIndex
	nSlice
	nAttr
	nCall
	nBin
	nLet
	nReturn
	nIf
	nWhile
	nFor
	nTry
	nAssign
	nExpr
	nType
	nBreak
	nContinue
	nLive
	nEvery
	nYield
	nMine
	nNamed
	nTag
	nHandler
	nPick
	nComp
	nDefault
	nSmall
	nMissing
)

// Node is one piece of code. Which parts are used depends on its kind:
//
//	bin a text b, not a, neg a, index a[b], slice a[b:c], attr a.text, call a(items), list items,
//	dict keys and items (with the key in other instead, if it isn't only text)
//	let text = a, return a, if a items else other, while a items, for text in a items,
//	try items catch text other finally c.items (yes says if there's a catch, and c is nil without a finally)
//	assign a = b, expr a, yield a, mine a, named text = a, handler a, tag (see markup.go), type text is typ, live items, every typ seconds,
//	pick b if a else c, comp [a for text in b if c]. text has every name, with a space between them
//	default text = a (the first value of a parameter), missing (a value that a call left out)
//	small text => a. typ has the names around it that it uses. Only the checker knows those
type Node struct {
	kind        nodeKind
	yes         bool
	line, depth int
	text, typ   string
	a, b, c     *Node
	items       []*Node
	other       []*Node
	keys        []string
}

type itemKind uint8

const (
	iPython itemKind = iota
	iJS
	iNaga
	iFn
	iShared
	iPrivate
	iClass
)

// Item is anything outside a function: an import, a function, a shared variable or a class.
type Item struct {
	kind       itemKind
	line       int
	side       string
	pkg, name  string
	page       string // the address of the only page that has this, or nothing
	file       string // the library that it's from, or nothing
	parameters []string
	at         []int // the places of the parameters
	body       []*Node
	value      *Node
	title      string  // of a test
	yields     bool    // does this function give its values one at a time?
	base       *Node   // the class that this class extends
	fields     []*Node // a let without a value has no a
	methods    []*Item
}

// The shared variables that every page can see
func (item *Item) isLive() bool {
	return item.kind == iShared && (item.side == "live" || item.side == "saved" || item.side == "private live")
}

// Does every visitor have their own?
func (item *Item) isPrivate() bool {
	return item.kind == iShared && strings.HasPrefix(item.side, "private")
}

type Tree struct {
	imports, functions, shared, classes []*Item
	made                                []*Item  // the variables of frontend and backend
	addresses                           []string // of its pages
	tests                               []*Item  // like functions, but only naga test runs them
}

// What one page sees: its own things, and everything that isn't only for another page
func (t *Tree) forPage(address string) *Tree {
	if len(t.addresses) < 2 {
		return t
	}
	mine := func(items []*Item) (kept []*Item) {
		for _, item := range items {
			if item.page == "" || item.page == address {
				kept = append(kept, item)
			}
		}
		return
	}
	return &Tree{imports: mine(t.imports), functions: mine(t.functions), shared: mine(t.shared), classes: mine(t.classes), made: mine(t.made), tests: t.tests}
}

// The trees of its pages. A program without a page has one too
func (t *Tree) pages() []*Tree {
	if len(t.addresses) < 2 {
		return []*Tree{t}
	}
	var pages []*Tree
	for _, address := range t.addresses {
		pages = append(pages, t.forPage(address))
	}
	return pages
}

func (t *Tree) all() [][]*Item { return [][]*Item{t.imports, t.functions, t.shared, t.classes} }

// Every piece of code in an item
func (item *Item) code() []*Node {
	parts := append([]*Node{item.value, item.base}, item.body...)
	for _, field := range item.fields {
		parts = append(parts, field.a)
	}
	for _, method := range item.methods {
		parts = append(parts, method.body...)
	}
	return parts
}

// Words from Python and JavaScript, and what to write instead
var parserHabits = map[string]string{
	"def":      "'func'",
	"function": "'func'",
	"except":   "'catch'",
	"async":    "'func'. Naga waits for you",
	"const":    "'let'",
	"var":      "'let'",
	"from":     "'import python package' and then package.name",

	"switch":    "'match'",
	"enum":      "a class or a dictionary",
	"struct":    "'class'",
	"interface": "'class'",
	"lambda":    "x => x * 2",
}

func hasCall(n *Node) bool {
	if n == nil {
		return false
	}
	if n.kind == nCall || hasCall(n.a) || hasCall(n.b) || hasCall(n.c) {
		return true
	}
	for _, item := range n.items {
		if hasCall(item) {
			return true
		}
	}
	return false
}

// Works out how deep a new node is, and stops before it gets silly
func sized(n *Node) *Node {
	deepest := 0
	for _, part := range [3]*Node{n.a, n.b, n.c} {
		if part != nil {
			deepest = max(deepest, part.depth)
		}
	}
	for _, part := range n.items {
		deepest = max(deepest, part.depth)
	}
	for _, part := range n.other {
		if part != nil {
			deepest = max(deepest, part.depth)
		}
	}
	n.depth = deepest + 1
	if deepest >= maxDepth {
		mistake(n.line, "this expression is too long. Split it up using let.")
	}
	return n
}

type Parser struct {
	tokens   []Token
	position int
	now      Token
	lastLine int
	lastAt   int
	inside   int // how many ( [ or dictionary { are open
	nesting  int
	blocks   int
	yields   bool // was there a yield in this function?

	top    map[string]bool // what the file creates outside its functions
	scopes [][]string      // the variables that exist here
	free   []string        // every name that was used, but isn't one of those
	hidden int

	tree  *Tree
	parts []*Part

	library   bool
	seen      [4]int            // how many of each kind of item are given to a page, or to all of them
	importers map[[2]string]int // a library -> the part that imports it
	tested    []string          // the names used by tests
	problems  *[]*NagaError     // where mistakes go, or nil to stop at the first one
}

// Where a program starts. Everything inside func frontend() runs on the page, and everything inside func backend() on the server
var starts = map[string]string{"frontend": "client", "backend": "server"}
var places = map[string]string{"client": "the frontend", "server": "the backend"}

// Part is func frontend() { ... } or func backend() { ... }
type Part struct {
	side, name   string // no name means that it's code outside functions
	address      string // of a page
	line         int
	body         []*Node
	made         []string // the variables of its own code
	inside, used []string // the names used by its functions, and by its own code
}

func newParser(tokens []Token) *Parser {
	return &Parser{tokens: tokens, now: tokens[0], top: namesAtTop(tokens), scopes: [][]string{nil}}
}

// Reads a whole file. It goes on after a mistake, to find the others too
func parse(source string, library bool) *Tree {
	tokens, problems := lexAll(source)
	if tokens == nil {
		panic(problems[0].and(problems[1:]))
	}
	p := newParser(tokens)
	p.problems = &problems
	tree := p.program(library)
	if len(problems) > 0 {
		explainBraces(tokens, problems)
		panic(problems[0].and(problems[1:]))
	}
	return tree
}

// What the file creates outside its functions. Known before parsing, because a func can use one that comes later
func namesAtTop(tokens []Token) map[string]bool {
	found, depth, part := map[string]bool{}, 0, ""
	for i, token := range tokens {
		if token.kind == tSymbol && token.text == "{" {
			// What's directly in func frontend() or func backend() counts too
			if depth == 0 && part == "starts" {
				part = "open"
			} else {
				depth++
			}
		} else if token.kind == tSymbol && token.text == "}" {
			if depth == 0 && part == "open" {
				part = ""
			} else {
				depth--
			}
		} else if token.kind == tName && depth == 0 && starts[token.text] != "" && i > 0 && isFunc(tokens[i-1].text) {
			part = "starts"
		} else if token.kind == tName && depth == 0 && i > 0 {
			last, older := tokens[i-1].text, ""
			if i > 1 {
				older = tokens[i-2].text
			}
			switch {
			case isFunc(last) || last == "class" || last == "as",
				last == "let" && (older == "server" || older == "client" || older == "live" || older == "saved" || older == "private"),
				older == "import" && (last == "naga" || last == "python"):
				found[token.text] = true
			}
		}
	}
	return found
}

// Does this use something that only a page has?
func usesPage(items []*Node, names []string) bool {
	found := false
	walk(items, func(n *Node) {
		found = found || n.kind == nTag || n.kind == nLive || n.kind == nName && slices.Contains(names, n.text)
	})
	return found
}

func (p *Parser) next() Token {
	token := p.now
	if token.kind != tEnd {
		p.position++
		p.lastLine, p.lastAt = token.line, token.at
		p.now = p.tokens[p.position]
	}
	return token
}

func (p *Parser) isAt(text string) bool {
	return p.now.text == text && (p.now.kind == tKeyword || p.now.kind == tSymbol)
}

// func and fn are the same word
func isFunc(word string) bool { return word == "func" || word == "fn" }

func (p *Parser) isFunc() bool { return p.now.kind == tKeyword && isFunc(p.now.text) }

// Stretches a place, so it starts at the start of n and stops after the last token. It never leaves its line
func (p *Parser) cover(at int, n *Node) int { return span(near(at, n.line), at, near(at, p.lastAt)) }

// Runs work. After a mistake, it's kept and the parser goes on at the next statement
func (p *Parser) recover(work func()) {
	if p.problems == nil {
		work()
		return
	}
	from, inside, nesting, blocks, scopes := p.now, p.inside, p.nesting, p.blocks, len(p.scopes)
	err := guard(work)
	if err == nil {
		return
	}
	found := err.(*NagaError)
	p.keep(found, from)
	open := p.inside - inside
	skipBody := p.startsPart(from)
	p.inside, p.nesting, p.blocks, p.scopes = inside, nesting, blocks, p.scopes[:min(scopes, len(p.scopes))]
	line := lineOf(found.at)
	if p.now.at == from.at {
		p.next() // so it always gets further
	}
	for p.now.kind != tEnd {
		if fresh := p.now.line > line && p.now.line > p.lastLine; fresh && (open <= 0 || p.startsStatement()) {
			return
		}
		if p.now.kind == tSymbol {
			switch p.now.text {
			case "(", "[", "{":
				if p.now.text == "{" && p.opensBlock() {
					// The start of this block was wrong, but what's inside it can still be read
					if skipBody {
						p.skipBlock()
					} else if err := guard(func() { p.block() }); err != nil {
						p.keep(err.(*NagaError), p.now)
						return
					}
					p.inside, p.nesting, p.blocks, p.scopes = inside, nesting, blocks, p.scopes[:min(scopes, len(p.scopes))]
					if p.isAt("else") || p.isAt("elif") || p.isAt("catch") {
						open = 0
						p.next()
						continue
					}
					return
				}
				open++
			case ")", "]", "}":
				if open <= 0 && p.now.text == "}" {
					return
				}
				open--
			}
		}
		p.next()
	}
}

// Is this { the start of a block? A dictionary has text or a } after it
func (p *Parser) opensBlock() bool {
	after := p.tokens[p.position+1]
	return after.kind != tStr && (after.text != "}" || after.line > p.now.line)
}

// The inside of a class or of func frontend() doesn't look like other blocks
func (p *Parser) startsPart(from Token) bool {
	if from.kind == tName && from.text == "class" || isFunc(from.text) && starts[p.now.text] != "" {
		return true
	}
	for i := p.position; i > 0 && p.tokens[i].line == from.line; i-- {
		if starts[p.tokens[i].text] != "" && isFunc(p.tokens[i-1].text) {
			return true
		}
	}
	return false
}

func (p *Parser) skipBlock() {
	for open := 0; p.now.kind != tEnd; {
		if p.isAt("{") {
			open++
		} else if p.isAt("}") {
			open--
		}
		p.next()
		if open == 0 {
			return
		}
	}
}

func (p *Parser) startsStatement() bool {
	switch p.now.text {
	case "let", "func", "fn", "if", "for", "while", "return", "try", "yield", "server", "client", "import", "}":
		return p.now.kind == tKeyword || p.now.kind == tSymbol
	}
	return false
}

// Keeps a mistake, unless it only comes from an older one
func (p *Parser) keep(found *NagaError, from Token) {
	for _, older := range *p.problems {
		if lineOf(older.at) == lineOf(found.at) || found.message == neverClosed {
			return
		}
	}
	if from.kind == tName {
		found.misspelled(from)
	}
	*p.problems = append(*p.problems, found)
}

const neverClosed = "this '{' is never closed. Add a '}'."

// The new line rule: a symbol only continues an expression on the same line, or inside brackets
func (p *Parser) continues(text string) bool {
	return p.isAt(text) && (p.inside > 0 || p.now.line == p.lastLine)
}

func (p *Parser) take(text string) bool {
	if p.isAt(text) {
		p.next()
		return true
	}
	return false
}

func (p *Parser) need(text, where string) Token {
	if !p.isAt(text) {
		mistake(p.now.at, "expected '%s' %s, but found %s.", text, where, p.found())
	}
	return p.next()
}

func (p *Parser) needName(where string) string {
	if p.now.kind == tKeyword {
		mistake(p.now.at, "'%s' is a Naga word, so it can't be %s.", p.now.text, where)
	}
	if p.now.kind != tName {
		mistake(p.now.at, "expected %s, but found %s.", where, p.found())
	}
	return p.next().text
}

func (p *Parser) found() string {
	switch p.now.kind {
	case tEnd:
		return "the end of the file"
	case tStr:
		return `"` + p.now.text + `"`
	}
	return "'" + p.now.text + "'"
}

// live and every only mean something special in one place, so they still work as names
func (p *Parser) isWord(word, after string) bool {
	if p.now.kind != tName || p.now.text != word {
		return false
	}
	following := p.tokens[p.position+1]
	return (following.kind == tKeyword || following.kind == tSymbol) && following.text == after
}

// Only a mistake when another word follows: "def add", but not "def = 1"
func (p *Parser) checkHabit() {
	if p.now.kind != tName {
		return
	}
	fix, known := parserHabits[p.now.text]
	after := p.tokens[min(p.position+1, len(p.tokens)-1)]
	if known && (after.kind == tName || after.kind == tKeyword) {
		mistake(p.now.at, "use %s instead of '%s'.", fix, p.now.text)
	}
	if p.startsMatch("switch") {
		mistake(p.now.at, "use 'match' instead of 'switch'.")
	}
}

// Programs

func (p *Parser) program(library bool) *Tree {
	p.tree, p.library, p.importers = &Tree{}, library, map[[2]string]int{}
	var loose []*Node // the code outside functions, and its variables
	var outside []string
	for p.now.kind != tEnd {
		p.scopes = [][]string{nil}
		p.recover(func() {
			after := p.tokens[p.position+1]
			if p.isFunc() && after.kind == tName && starts[after.text] != "" {
				p.part()
			} else if !p.item("") {
				used := p.free
				p.free, p.scopes = nil, [][]string{outside}
				loose = append(loose, p.statement()...)
				p.free, outside = used, p.scopes[0]
			}
		})
	}
	if p.problems == nil || len(*p.problems) == 0 {
		p.join(library, loose)
	}
	for _, part := range p.parts {
		if part.address != "" {
			p.tree.addresses = append(p.tree.addresses, part.address)
		}
	}
	return p.tree
}

// Reads one thing that isn't a statement, if there is one. side is where it runs, or empty outside a part
func (p *Parser) item(side string) bool {
	line, tree := p.now.at, p.tree
	class := side
	if side == "" {
		class = "both"
	}
	switch {
	case p.isAt("import"):
		item := p.importItem()
		if item.kind == iPython && side == "client" {
			mistake(item.line, "Python packages only work in the backend. Move this import into func backend(), or to the top of the file.")
		} else if item.kind == iJS && side == "server" {
			mistake(item.line, "npm packages only work in the frontend. Move this import into func frontend(), or to the top of the file.")
		}
		// Two parts can import the same library, because it's for the whole program
		part := 0
		if side != "" {
			part = len(p.parts)
		}
		what := [2]string{item.pkg, item.name}
		if older, found := p.importers[what]; item.kind == iNaga && found && older != part {
			break
		} else if item.kind == iNaga {
			p.importers[what] = part
		}
		tree.imports = append(tree.imports, item)
	case p.isPrivateLet():
		p.privateLet(side)
	case p.isWord("live", "let") || p.isWord("saved", "let"):
		word := p.next().text
		if side == "client" {
			mistake(line, "a %s let belongs to the backend. Move it into func backend().", word)
		}
		p.next()
		p.sharedLet(line, word)
	case p.isClass():
		tree.classes = append(tree.classes, p.class(class, line))
	case side == "" && p.now.kind == tName && p.now.text == "private":
		tree.imports = append(tree.imports, &Item{kind: iPrivate, line: p.next().at, name: " private"})
	case p.isFunc():
		tree.functions = append(tree.functions, p.function(line, side))
	case p.now.kind == tName && p.now.text == "every" && p.tokens[p.position+1].kind == tNum:
		tree.functions = append(tree.functions, p.every(line, side, "every"))
	case p.now.kind == tName && p.now.text == "test" && p.tokens[p.position+1].kind == tStr:
		p.test(line, side)
	case p.isAt("server") || p.isAt("client"):
		word := p.next().text
		if side != "" {
			mistake(line, "everything in here already runs in %s, so leave out '%s'.", places[side], word)
		}
		if p.now.kind == tName && p.now.text == "every" {
			tree.functions = append(tree.functions, p.every(line, word, word+" every"))
		} else if p.isClass() {
			tree.classes = append(tree.classes, p.class(word, line))
		} else if p.take("let") {
			p.sharedLet(line, word)
		} else {
			tree.functions = append(tree.functions, p.function(line, word))
		}
	default:
		return false
	}
	return true
}

// private let and private live let. A private on its own line is about the whole program
func (p *Parser) isPrivateLet() bool {
	after := p.tokens[min(p.position+1, len(p.tokens)-1)]
	return p.now.kind == tName && p.now.text == "private" && lineOf(after.at) == lineOf(p.now.at) &&
		(after.text == "let" || after.text == "live" || after.text == "saved")
}

func (p *Parser) privateLet(side string) {
	line := p.next().at
	if p.now.text == "saved" {
		mistake(line, "a private variable is forgotten when its visitor stays away, so it can't be saved too.")
	}
	word := "private"
	if p.now.text == "live" {
		word = "private live"
	}
	if side == "client" {
		mistake(line, "a %s let belongs to the backend. Move it into func backend().", word)
	}
	if word == "private live" {
		p.next()
	}
	p.need("let", "after '"+word+"'")
	p.sharedLet(line, word)
}

func (p *Parser) sharedLet(line int, side string) {
	line = near(line, p.now.at)
	name := p.needName("a variable name")
	p.need("=", "after '"+side+" let "+name+"'")
	p.tree.shared = append(p.tree.shared, &Item{kind: iShared, line: line, side: side, name: name, value: p.expr()})
}

// func frontend() { ... } or func backend() { ... }. Its functions and variables belong to that side
func (p *Parser) part() {
	line := p.next().at
	line = near(line, p.now.at)
	name := p.next().text
	part := &Part{side: starts[name], name: name, line: line}
	p.need("(", "after the function name")
	if part.side == "client" {
		part.address = "/"
		if p.now.kind == tStr {
			part.address = p.address()
		}
	}
	for _, older := range p.parts {
		if older.side != part.side || older.address != part.address {
			continue
		}
		if len(part.address) < 2 {
			problem(line, "this program already has a func %s() on line %d. Put everything in that one.", name, lineOf(older.line)).
				note(older.line, "the first one").stop()
		}
		problem(line, `the page "%s" is already on line %d. One address is one page, so put everything in that one.`, part.address, lineOf(older.line)).
			note(older.line, "the first one").stop()
	}
	if !p.isAt(")") {
		if part.side == "client" {
			mistake(p.now.at, `frontend can't have parameters, because nothing calls it with values. Only the address of a page can go here: func frontend("/about").`)
		}
		mistake(p.now.at, "%s can't have parameters, because nothing calls it with values.", name)
	}
	p.next()
	if p.isAt(":") {
		mistake(p.now.at, "blocks go inside { } instead of after a ':'.")
	}
	opening := p.need("{", "to start a block")
	p.owned("")
	p.parts = append(p.parts, part)
	whole := p.free
	for !p.isAt("}") {
		if p.now.kind == tEnd {
			mistake(opening.at, neverClosed)
		}
		p.free, p.scopes = nil, [][]string{nil}
		p.recover(func() {
			if p.item(part.side) {
				part.inside = append(part.inside, p.free...)
			} else {
				p.scopes = [][]string{part.made}
				part.body = append(part.body, p.statement()...)
				part.made, part.used = p.scopes[0], append(part.used, p.free...)
			}
		})
	}
	p.next()
	p.owned(part.address)
	p.free = whole
}

// Everything that was added since the last time belongs to this page. An import naga works everywhere
func (p *Parser) owned(page string) {
	for i, items := range p.tree.all() {
		for ; p.seen[i] < len(items); p.seen[i]++ {
			if item := items[p.seen[i]]; item.kind != iNaga {
				item.page = page
			}
		}
	}
}

var goodAddress = lazily(`^(/[a-z0-9_-]+)+$`)

// The address of a page, like "/about". There's only one way to write it, so one page never gets two
func (p *Parser) address() string {
	token := p.next()
	line, text := token.at, token.text
	first, _, _ := strings.Cut(strings.TrimPrefix(text, "/"), "/")
	switch {
	case p.library:
		mistake(line, "a page with its own address belongs in the program, not in a file that's imported.")
	case !strings.HasPrefix(text, "/"):
		if text == "" {
			text = "about"
		}
		mistake(line, `the address of a page starts with a /, like "/%s".`, text)
	case text != "/" && strings.HasSuffix(text, "/"):
		if text = strings.TrimRight(text, "/"); text == "" {
			text = "/"
		}
		mistake(line, `leave out the / at the end of an address: "%s".`, text)
	case text != strings.ToLower(text):
		mistake(line, `write an address in small letters: "%s".`, strings.ToLower(text))
	case text != "/" && !goodAddress().MatchString(text):
		mistake(line, `an address can only have letters, digits, - and _, with a / between its parts, like "/shop/new-books".`)
	case slices.Contains([]string{"call", "live", "packages", "watch"}, first): // what the server already uses
		mistake(line, "Naga uses /%s itself. Pick another address.", first)
	}
	return text
}

const noStart = "a file that's imported can't start anything. It only has funcs, classes and variables."

// Turns the code outside functions into frontend or backend, and works out where everything runs
func (p *Parser) join(library bool, loose []*Node) {
	tree := p.tree
	var plain *Item
	var plainCode []*Node
	for _, item := range tree.functions {
		if item.side == "" {
			if plain == nil {
				plain = item
			}
			plainCode = append(plainCode, item.body...)
		}
	}
	if library {
		if loose != nil {
			mistake(loose[0].line, noStart)
		}
		if plain != nil {
			mistake(plain.line, "in a file that's imported, say where this runs: put it in func frontend() or func backend().")
		}
		for _, part := range p.parts {
			for _, n := range part.body {
				if n.kind != nLet {
					mistake(n.line, noStart)
				}
				tree.shared = append(tree.shared, &Item{kind: iShared, line: n.line, side: part.side, name: n.text, value: n.a})
			}
		}
		return
	}
	side := ""
	if len(p.parts) > 0 {
		side = p.parts[0].side
		if loose != nil {
			mistake(loose[0].line, "this program has a func %s(), so other code goes inside it too.", p.parts[0].name)
		}
		if plain != nil && slices.ContainsFunc(p.parts, func(part *Part) bool { return part.side != side }) {
			what := "'" + plain.name + "'"
			if strings.Contains(plain.name, ".") {
				what = "this 'every'"
			}
			mistake(plain.line, "Naga can't tell where %s runs. Move it into func frontend() or func backend().", what)
		}
	} else {
		names := []string{"show", "button", "value", "clear"}
		for _, item := range tree.imports {
			if item.kind == iJS || item.kind == iNaga && (item.pkg == "ui" || item.pkg == "window") {
				names = append(names, item.name)
			}
		}
		side = "server"
		for _, items := range [][]*Item{tree.functions, tree.shared, tree.classes} {
			for _, item := range items {
				if item.side == "client" {
					side = "client"
				}
			}
		}
		if usesPage(loose, names) || usesPage(plainCode, names) {
			side = "client"
		}
	}
	for _, item := range tree.functions {
		if item.side == "" {
			item.side = side
		}
	}
	if loose != nil {
		p.parts = []*Part{{side: side, line: loose[0].line, body: loose}}
		if side == "client" {
			p.parts[0].address = "/"
		}
	} else if len(p.parts) == 0 {
		for _, item := range tree.functions {
			if item.name == "main" {
				start := startOf(item.side)
				mistake(item.line, "a program doesn't start in main. Call it %s: func %s() { ... }", start, start)
			}
		}
	}
	p.needBoth()
	var other *Part // a page that isn't the first one
	first := false
	for _, part := range p.parts {
		first = first || part.address == "/"
		if other == nil && len(part.address) > 1 {
			other = part
		}
	}
	if other != nil && !first {
		mistake(other.line, `this program has no first page. Add func frontend() { }, which is the page at "/".`)
	}
	p.owned("")
	for _, part := range p.parts {
		used := append(slices.Clone(p.free), part.inside...)
		if part.side == "server" {
			used = append(used, p.tested...)
		}
		for _, other := range p.parts {
			if other.side != part.side {
				for _, name := range append(slices.Clone(other.inside), other.used...) {
					if !slices.Contains(other.made, name) {
						used = append(used, name)
					}
				}
			}
		}
		made := map[string]bool{}
		yields := false
		for _, name := range part.made {
			tree.made = append(tree.made, &Item{kind: iShared, side: part.side, name: name, page: part.address})
		}
		for i, n := range part.body {
			// A func uses this variable, so it has to be a shared one. It still gets its value here
			if n.kind == nLet && !made[n.text] && slices.Contains(used, n.text) {
				made[n.text] = true
				empty := &Node{kind: nNull, line: n.line, depth: 1}
				tree.shared = append(tree.shared, &Item{kind: iShared, line: n.line, side: part.side, name: n.text, value: empty})
				part.body[i] = &Node{kind: nAssign, line: n.line, yes: true, a: &Node{kind: nName, line: n.line, depth: 1, text: n.text}, b: n.a}
			}
		}
		walk(part.body, func(n *Node) { yields = yields || n.kind == nYield })
		tree.functions = append(tree.functions, &Item{kind: iFn, line: part.line, side: part.side, name: startOf(part.side), body: part.body, yields: yields})
		p.owned(part.address)
	}
}

func startOf(side string) string {
	if side == "client" {
		return "frontend"
	}
	return "backend"
}

// A program with a page and a server part says what runs where, with func frontend() and func backend()
func (p *Parser) needBoth() {
	first, named := map[string]int{}, map[string]bool{}
	for _, items := range [][]*Item{p.tree.functions, p.tree.shared, p.tree.classes} {
		for _, item := range items {
			if item.side == "both" {
				continue
			}
			side := "server"
			if item.side == "client" {
				side = "client"
			}
			if older := first[side]; older == 0 || lineOf(item.line) < lineOf(older) {
				first[side] = item.line
			}
		}
	}
	for _, part := range p.parts {
		if first[part.side] == 0 {
			first[part.side] = part.line
		}
		named[part.side] = part.name != ""
	}
	if first["client"] == 0 || first["server"] == 0 {
		return
	}
	if !named["client"] {
		mistake(first["client"], "this program has a page and a server part, so it needs func frontend() { }. Put the page's code in it.")
	}
	if !named["server"] {
		mistake(first["server"], "this program has a page and a server part, so it needs func backend() { }. Put the server's code in it.")
	}
}

func (p *Parser) importItem() *Item {
	line := p.next().at
	whole := func() int { return span(line, line, near(line, p.lastAt)) }
	if p.take("python") {
		path := []string{p.needName("a python package name")}
		for p.take(".") {
			// http.client is fine, because only the last name is ever written in the program
			if p.now.kind == tKeyword {
				path = append(path, p.next().text)
			} else {
				path = append(path, p.needName("a python package name"))
			}
		}
		alias := path[0]
		if p.take("as") {
			alias = p.needName("a name for the import")
		} else if len(path) > 1 {
			mistake(line, "add a short name: import python %s as %s", strings.Join(path, "."), path[len(path)-1])
		}
		return &Item{kind: iPython, line: whole(), pkg: strings.Join(path, "."), name: alias}
	}
	if p.now.kind == tStr {
		return p.importFile(line, whole)
	}
	if p.now.kind == tName && p.now.text == "naga" {
		p.next()
		if p.now.kind == tStr && strings.HasSuffix(p.now.text, ".naga") {
			mistake(line, `a file of yours is imported without 'naga': import "%s".`, p.now.text)
		}
		library := p.needName("a library name")
		alias := library
		if p.take("as") {
			alias = p.needName("a name for the import")
		}
		return &Item{kind: iNaga, line: whole(), pkg: library, name: alias}
	}
	if p.take("js") {
		if p.now.kind != tStr {
			mistake(line, "expected a package in quotes, but found %s.", p.found())
		}
		pkg := p.next().text
		p.need("as", "after the package")
		name := p.needName("a name for the import")
		return &Item{kind: iJS, line: whole(), pkg: pkg, name: name}
	}
	if p.now.kind == tName {
		name, next := p.next().text, p.now
		if next.kind == tName && next.text == "from" && p.tokens[p.position+1].kind == tStr {
			if from := p.tokens[p.position+1].text; strings.HasSuffix(from, ".naga") {
				mistake(line, `write it like this: import "%s" as %s.`, from, name)
			}
			mistake(line, "write it like this: import js \"%s\" as %s.", p.tokens[p.position+1].text, name)
		}
		mistake(line, "say where '%s' comes from: import python %s, import naga %s, or import js \"%s\" as %s.", name, name, name, name, name)
	}
	mistake(line, "expected 'python', 'js', 'naga' or a file in quotes after import.")
	return nil
}

// import "shapes.naga" as shapes is a file of yours
func (p *Parser) importFile(line int, whole func() int) *Item {
	path := p.next().text
	parts := strings.Split(strings.ReplaceAll(path, `\`, "/"), "/")
	name, isNaga := strings.CutSuffix(parts[len(parts)-1], ".naga")
	if !isNaga || name == "" {
		what := `import js "` + path + `" as name`
		if module, found := strings.CutSuffix(name, ".py"); found {
			what = "import python " + module
		}
		mistake(line, "only .naga files are imported like this. For other things, say where they come from: %s.", what)
	}
	if p.take("as") {
		name = p.needName("a name for the import")
	} else if nameSize(name, "") != len(name) || isDigit(name[0]) || isKeyword(name) {
		short := strings.ToLower(strings.Trim(plainName(name), "_"))
		if short == "" || !isLetter(short[0]) || isKeyword(short) {
			short = "mine"
		}
		mistake(line, `add a short name: import "%s" as %s`, path, short)
	}
	return &Item{kind: iNaga, line: whole(), pkg: path, name: name}
}

// Every other letter becomes a _
func plainName(name string) string {
	var out strings.Builder
	for _, c := range name {
		if c < 128 && (isLetter(byte(c)) || isDigit(byte(c))) {
			out.WriteRune(c)
		} else if text := out.String(); !strings.HasSuffix(text, "_") {
			out.WriteByte('_')
		}
	}
	return out.String()
}

func (p *Parser) function(line int, side string) *Item {
	if !p.isFunc() {
		mistake(p.now.at, "expected 'func' after '%s', but found %s.", side, p.found())
	}
	p.next()
	line = near(line, p.now.at)
	item := &Item{kind: iFn, line: line, side: side, name: p.needName("a function name")}
	if starts[item.name] != "" {
		mistake(line, "%s is where a program starts, so it's always outside everything else, like this: func %s() { ... }", item.name, item.name)
	}
	p.inputs(item)
	return item
}

// Reads the parameters, and then the body with their types in front
func (p *Parser) inputs(item *Item) {
	p.need("(", "after the function name")
	p.scopes = [][]string{nil}
	optional := false
	p.inside++
	for !p.isAt(")") {
		line := p.now.at
		name := p.needName("a parameter name")
		item.parameters, item.at = append(item.parameters, name), append(item.at, line)
		kind := ""
		if p.take(":") {
			switch p.now.text {
			case "num", "str", "bool", "list", "dict", "set":
			default:
				mistake(p.now.at, "'%s' isn't a type. Use num, str, bool, list, dict, set.", p.now.text)
			}
			kind = p.next().text
		}
		if p.take("=") {
			// Worked out at each call, so a list isn't shared between them
			item.body = append(item.body, &Node{kind: nDefault, line: line, text: name, a: p.expr()})
			optional = true
		} else if optional {
			mistake(line, "'%s' needs a value after = too, because the one before it has one.", name)
		}
		p.scopes[0] = append(p.scopes[0], name)
		if kind != "" {
			item.body = append(item.body, &Node{kind: nType, line: line, text: name, typ: kind})
		}
		if !p.take(",") {
			break
		}
	}
	p.need(")", "after the parameters")
	p.inside--
	p.yields = false
	item.body = append(item.body, p.block()...)
	item.yields = p.yields
}

// Becomes a function that nothing can call by name, because of the dot
func (p *Parser) every(line int, side, word string) *Item {
	p.next()
	seconds, _ := strconv.ParseFloat(p.now.text, 64)
	if p.now.kind != tNum || seconds < 0.1 || seconds > 1_000_000 {
		mistake(p.now.at, "say how many seconds, like: %s 5 { ... }. The least is 0.1.", word)
	}
	first := &Node{kind: nEvery, line: line, typ: p.next().text}
	p.yields = false
	body := append([]*Node{first}, p.block()...)
	return &Item{kind: iFn, line: line, side: side, name: "every." + strconv.Itoa(len(p.tree.functions)+1), body: body, yields: p.yields}
}

// test "adds numbers" { ... } is a func in the backend that only naga test runs
func (p *Parser) test(line int, side string) {
	p.next()
	if side == "client" {
		mistake(line, "a test runs without a page, so it can only test the backend. Move it out of func frontend().")
	}
	title := strings.TrimSpace(p.next().text)
	if title == "" {
		mistake(line, `say what this tests, like this: test "adds numbers" { ... }`)
	}
	used := p.free
	p.free, p.yields = nil, false
	item := &Item{kind: iFn, line: line, side: "server", name: "test." + strconv.Itoa(len(p.tree.tests)+1), title: title}
	p.tree.tests = append(p.tree.tests, item)
	item.body = p.block()
	item.yields = p.yields
	p.tested, p.free = append(p.tested, p.free...), used
}

// Statements

func (p *Parser) block(names ...string) []*Node {
	if p.isAt(":") {
		mistake(p.now.at, "blocks go inside { } instead of after a ':'.")
	}
	opening := p.need("{", "to start a block")
	p.blocks++
	if p.blocks > maxBlocks {
		mistake(opening.at, "too many blocks inside each other. Move some code into a function.")
	}
	var statements []*Node
	p.scopes = append(p.scopes, names)
	for !p.isAt("}") {
		if p.now.kind == tEnd {
			mistake(opening.at, neverClosed)
		}
		p.recover(func() { statements = append(statements, p.statement()...) })
	}
	p.next()
	p.scopes = p.scopes[:len(p.scopes)-1]
	p.blocks--
	return statements
}

func (p *Parser) create(names ...string) {
	last := len(p.scopes) - 1
	p.scopes[last] = append(p.scopes[last], names...)
}

func (p *Parser) isLocal(name string) bool {
	for _, scope := range p.scopes {
		if slices.Contains(scope, name) {
			return true
		}
	}
	return false
}

// One name, or more with a comma between them
func (p *Parser) names(where string) []string {
	names := []string{p.needName(where)}
	for p.take(",") {
		names = append(names, p.needName(where))
	}
	return names
}

// A variable for the compiler. No program can write its name, because of the dot
func (p *Parser) hide(word string) string {
	p.hidden++
	return word + "." + strconv.Itoa(p.hidden)
}

// Puts the parts of a value in a hidden variable. Gives back that statement, and code for each part
func (p *Parser) takeApart(line int, value *Node, amount int) (*Node, []*Node) {
	name := func(text string) *Node { return &Node{kind: nName, line: line, depth: 1, text: text} }
	num := func(n int) *Node { return &Node{kind: nNum, line: line, depth: 1, text: strconv.Itoa(n)} }
	hidden := p.hide("parts")
	first := &Node{kind: nLet, line: line, text: hidden,
		a: sized(&Node{kind: nCall, line: line, a: name(".parts"), items: []*Node{value, num(amount)}})}
	parts := make([]*Node, amount)
	for i := range parts {
		parts[i] = sized(&Node{kind: nIndex, line: line, a: name(hidden), b: num(i)})
	}
	return first, parts
}

func letEach(line int, names []string, first *Node, parts []*Node) []*Node {
	result := []*Node{first}
	for i, name := range names {
		result = append(result, &Node{kind: nLet, line: line, text: name, a: parts[i]})
	}
	return result
}

// A value, or more with a comma between them. Those become a list, like a tuple in Python
func (p *Parser) listed() *Node {
	line, value := p.now.at, p.expr()
	if !p.continues(",") {
		return value
	}
	values := []*Node{value}
	for p.continues(",") {
		p.next()
		values = append(values, p.expr())
	}
	return sized(&Node{kind: nList, line: line, items: values})
}

// Gives back a list, because a, b = b, a becomes more than one
func (p *Parser) statement() []*Node {
	line := p.now.at
	if p.isAt("let") {
		p.next()
		line = near(line, p.now.at)
		names := p.names("a variable name")
		p.need("=", "after 'let "+strings.Join(names, ", ")+"'")
		var value *Node
		if len(names) == 1 {
			value = p.expr()
		} else {
			value = p.listed()
		}
		p.create(names...)
		if len(names) == 1 {
			return []*Node{{kind: nLet, line: line, text: names[0], a: value}}
		}
		first, parts := p.takeApart(line, value, len(names))
		return letEach(line, names, first, parts)
	}
	if p.isFunc() {
		mistake(line, "a func can't be in here. Put it directly in func frontend() or func backend().")
	}
	if p.isAt("import") {
		mistake(line, "an import can't be in here. Put it at the top of the file, or directly in func frontend() or func backend().")
	}
	n := p.oneStatement()
	if n.kind == nList { // more than one statement
		return n.items
	}
	return []*Node{n}
}

func (p *Parser) oneStatement() *Node {
	line := p.now.at
	p.checkHabit()
	if p.isWord("live", "{") {
		p.next()
		return &Node{kind: nLive, line: line, items: p.block()}
	}
	if p.now.kind == tKeyword {
		switch p.now.text {
		case "return":
			p.next()
			n := &Node{kind: nReturn, line: line}
			if p.now.line == lineOf(line) && p.now.kind != tEnd && !p.isAt("}") {
				n.a = p.listed()
			}
			return n
		case "yield":
			p.next()
			p.yields = true
			return &Node{kind: nYield, line: line, a: p.expr()}
		case "if":
			return p.ifStatement()
		case "while":
			p.next()
			condition := p.expr()
			return &Node{kind: nWhile, line: line, a: condition, items: p.block()}
		case "for":
			p.next()
			line = near(line, p.now.at)
			names := p.names("a variable name")
			p.need("in", "after 'for "+strings.Join(names, ", ")+"'")
			over := p.expr()
			if len(names) == 1 {
				return &Node{kind: nFor, line: line, text: names[0], a: over, items: p.block(names...)}
			}
			item := p.hide("item")
			first, parts := p.takeApart(line, &Node{kind: nName, line: line, depth: 1, text: item}, len(names))
			return &Node{kind: nFor, line: line, text: item, a: over, items: append(letEach(line, names, first, parts), p.block(names...)...)}
		case "try":
			p.next()
			n := &Node{kind: nTry, line: line, items: p.block()}
			if !p.isWord("finally", "{") {
				p.need("catch", "after the try block")
				n.yes = true
				if !p.isAt("{") {
					n.text = p.needName("a name for the error")
					n.other = p.block(n.text)
				} else {
					n.other = p.block()
				}
			}
			if p.isWord("finally", "{") {
				p.next()
				n.c = &Node{kind: nNull, line: line, items: p.block()}
			}
			return n
		case "break":
			p.next()
			return &Node{kind: nBreak, line: line}
		case "continue":
			p.next()
			return &Node{kind: nContinue, line: line}
		}
	}
	if p.startsMatch("match") {
		return p.match()
	}
	if p.isAssert() {
		return p.assert()
	}
	value := p.expr()
	line = near(line, value.line)
	canSet := func(n *Node) bool { return n.kind == nName || n.kind == nIndex || n.kind == nAttr }
	settable := canSet(value)
	if p.continues(",") {
		targets := []*Node{value}
		for p.take(",") {
			targets = append(targets, p.expr())
		}
		p.need("=", "after these names")
		for _, target := range targets {
			if !canSet(target) {
				mistake(line, "only variables or things like list[0] can go before '='.")
			}
		}
		first, parts := p.takeApart(line, p.listed(), len(targets))
		all := []*Node{first}
		for i, target := range targets {
			all = append(all, &Node{kind: nAssign, line: line, a: target, b: parts[i]})
		}
		return &Node{kind: nList, items: all}
	}
	if p.continues("=") {
		if !settable {
			mistake(line, "only a variable or something like list[0] can go before '='.")
		}
		p.next()
		return &Node{kind: nAssign, line: line, a: value, b: p.expr()}
	}
	if p.continues("+=") || p.continues("-=") || p.continues("*=") || p.continues("/=") {
		if !settable {
			mistake(line, "only a variable or something like list[0] can go before '%s'.", p.now.text)
		}
		if hasCall(value) {
			mistake(line, "put the function call in a variable first, so it only runs once.")
		}
		// += keeps its own name, because adding to a list changes that list, like in Python
		symbol := p.next().text
		if symbol != "+=" {
			symbol = symbol[:1]
		}
		return &Node{kind: nAssign, line: line, a: value, b: sized(&Node{kind: nBin, line: line, text: symbol, a: value, b: p.expr()})}
	}
	if value.kind == nTag { // a tag on its own is shown
		value = sized(&Node{kind: nCall, line: line, a: &Node{kind: nName, line: line, depth: 1, text: "show"}, items: []*Node{value}})
	}
	return &Node{kind: nExpr, line: line, a: value}
}

// match is only special in front of a value and a {, so it still works as a name
func (p *Parser) startsMatch(word string) bool {
	if p.now.kind != tName || p.now.text != word {
		return false
	}
	depth := 0
	for i := p.position + 1; i < len(p.tokens); i++ {
		token, first := p.tokens[i], i == p.position+1
		if token.line != p.now.line && depth == 0 || token.kind == tEnd {
			return false
		}
		if token.kind != tSymbol {
			continue
		}
		if token.text == "{" && depth == 0 && !first {
			return true
		}
		switch token.text {
		case "=", "+=", "-=", "*=", "/=":
			if depth == 0 {
				return false
			}
		}
		if first && token.text != "(" && token.text != "[" && token.text != "{" && token.text != "-" {
			return false
		}
		switch token.text {
		case "(", "[", "{":
			depth++
		case ")", "]", "}":
			if depth--; depth < 0 {
				return false
			}
		}
	}
	return false
}

// match x { case 1, 2 { } else { } } becomes a hidden variable, and an if for each case
func (p *Parser) match() *Node {
	line := p.next().at
	value := p.expr()
	hidden := p.hide("match")
	opening := p.need("{", "to start the cases")
	var cases []*Node
	var other []*Node
	hasElse, broken := false, false
	for !p.isAt("}") {
		at := p.now.at
		if p.now.kind == tEnd {
			mistake(opening.at, neverClosed)
		}
		if hasElse {
			mistake(at, "else is for everything that's left, so it has to be the last one in a match.")
		}
		if p.isAt("else") || p.isWord("default", "{") {
			p.next()
			hasElse, other = true, p.block()
			continue
		}
		if p.now.kind != tName || p.now.text != "case" {
			found := problem(at, "a match only has 'case' and 'else' in it, but found %s.", p.found())
			if p.problems == nil {
				found.stop()
			}
			*p.problems, broken = append(*p.problems, found), true
			p.statement() // so what comes after the match can still be read
			continue
		}
		p.next()
		if p.isWord("_", "{") {
			mistake(at, "write 'else' instead of 'case _'.")
		}
		var test *Node
		for {
			same := p.expr()
			same = sized(&Node{kind: nBin, line: near(at, same.line), text: "==", a: &Node{kind: nName, line: at, depth: 1, text: hidden}, b: same})
			if test == nil {
				test = same
			} else {
				test = sized(&Node{kind: nBin, line: at, text: "or", a: test, b: same})
			}
			if !p.take(",") {
				break
			}
		}
		cases = append(cases, &Node{kind: nIf, line: at, a: test, items: p.block()})
	}
	p.next()
	if cases == nil && broken {
		return &Node{kind: nList}
	}
	if cases == nil {
		mistake(line, "a match needs at least one case, like this: match x { case 1 { } else { } }")
	}
	for i := len(cases) - 1; i >= 0; i-- {
		cases[i].other = other
		other = cases[i : i+1]
	}
	return &Node{kind: nList, items: []*Node{{kind: nLet, line: line, text: hidden, a: value}, cases[0]}}
}

// assert is only special in front of a value, and when nothing has that name
func (p *Parser) isAssert() bool {
	after := p.tokens[min(p.position+1, len(p.tokens)-1)]
	if p.now.kind != tName || p.now.text != "assert" || lineOf(after.at) != lineOf(p.now.at) || p.top["assert"] {
		return false
	}
	for _, scope := range p.scopes {
		if slices.Contains(scope, "assert") {
			return false
		}
	}
	switch after.kind {
	case tName, tNum, tStr, tFormat:
		return true
	}
	return slices.Contains([]string{"not", "true", "false", "null", "(", "[", "{", "-"}, after.text)
}

// assert a == b becomes an if with a fail in it, that says what the two sides are
func (p *Parser) assert() *Node {
	line := p.next().at
	test := p.expr()
	line = near(line, test.line)
	name := func(text string) *Node { return &Node{kind: nName, line: line, depth: 1, text: text} }
	str := func(text string) *Node { return &Node{kind: nStr, line: line, depth: 1, text: text} }
	one := func() *Node { return &Node{kind: nNum, line: line, depth: 1, text: "1"} }
	call := func(what string, x *Node) *Node {
		return sized(&Node{kind: nCall, line: line, a: name(what), items: []*Node{x}})
	}
	var before []*Node
	message := str("this should be true, but it isn't")
	if p.take(",") {
		message = p.expr()
	} else if test.kind == nBin && (slices.Contains([]string{"==", "!=", "<", ">", "<=", ">="}, test.text)) {
		message = str("this should be true, but the left side is ")
		add := func(x *Node) { message = sized(&Node{kind: nBin, line: line, text: "+", a: message, b: x}) }
		side := func(word string, value *Node) *Node {
			hidden := p.hide(word)
			before = append(before, &Node{kind: nLet, line: line, text: hidden, a: value})
			// A text in a list has quotes around it, so "5" and 5 look different
			shown := call("str", sized(&Node{kind: nList, line: line, items: []*Node{name(hidden)}}))
			add(sized(&Node{kind: nSlice, line: line, a: shown, b: one(), c: sized(&Node{kind: nNeg, line: line, a: one()})}))
			return name(hidden)
		}
		left := side("left", test.a)
		add(str(" and the right side is "))
		test = sized(&Node{kind: nBin, line: test.line, text: test.text, a: left, b: side("right", test.b)})
	}
	fail := &Node{kind: nExpr, line: line, a: call("fail", message)}
	return &Node{kind: nList, items: append(before, &Node{kind: nIf, line: line, a: sized(&Node{kind: nNot, line: line, a: test}), items: []*Node{fail}})}
}

func (p *Parser) ifStatement() *Node {
	n := &Node{kind: nIf, line: p.next().at}
	n.a = p.expr()
	n.items = p.block()
	if p.isAt("elif") {
		n.other = []*Node{p.ifStatement()}
	} else if p.take("else") {
		if p.isAt("if") {
			n.other = []*Node{p.ifStatement()}
		} else {
			n.other = p.block()
		}
	}
	return n
}

// Expressions

func (p *Parser) expr() *Node {
	p.nesting++
	if p.nesting > maxNesting {
		mistake(p.now.at, "too many brackets inside each other. Split it up using let.")
	}
	if p.isSmall() {
		result := p.small()
		p.nesting--
		return result
	}
	result := p.binary(1)
	if p.continues("if") {
		position, now, lastLine, used := p.position, p.now, p.lastLine, len(p.free)
		line := p.next().at
		condition := p.binary(1)
		if p.inside == 0 && p.isAt("{") {
			// It was the next statement: n += 1 if n > 5 { break }
			p.position, p.now, p.lastLine, p.free = position, now, lastLine, p.free[:used]
		} else {
			p.need("else", "after the condition, like this: 1 if ready else 2")
			other := p.expr()
			result = sized(&Node{kind: nPick, line: p.cover(line, result), a: condition, b: result, c: other})
		}
	}
	p.nesting--
	return result
}

// Is this the start of x => ..., or (a, b) => ...?
func (p *Parser) isSmall() bool {
	i := p.position
	arrow := func(i int) bool { return p.tokens[i].kind == tSymbol && p.tokens[i].text == "=>" }
	if p.now.kind == tName {
		return arrow(i + 1)
	}
	if !p.isAt("(") {
		return false
	}
	for i++; p.tokens[i].kind == tName && p.tokens[i+1].text == ","; {
		i += 2
	}
	if p.tokens[i].kind == tName {
		i++
	}
	return p.tokens[i].kind == tSymbol && p.tokens[i].text == ")" && arrow(i+1)
}

// x => x * 2 is a func with one value and no name
func (p *Parser) small() *Node {
	line := p.now.at
	var names []string
	if p.take("(") {
		for !p.take(")") {
			names = append(names, p.needName("a parameter name"))
			p.take(",")
		}
	} else {
		names = append(names, p.needName("a parameter name"))
	}
	p.need("=>", "after the names")
	if p.isAt("{") {
		mistake(p.now.at, "only one value fits after =>. For more lines, make a func. For a dictionary, put ( ) around it.")
	}
	p.scopes = append(p.scopes, names)
	n := &Node{kind: nSmall, line: line, text: strings.Join(names, " "), a: p.expr()}
	p.scopes = p.scopes[:len(p.scopes)-1]
	return sized(n)
}

// Higher numbers are done first. "not" is 3
func level(symbol string) int {
	switch symbol {
	case "or":
		return 1
	case "and":
		return 2
	case "in", "==", "!=", "<", ">", "<=", ">=":
		return 4
	case "+", "-":
		return 5
	case "*", "/", "//", "%":
		return 6
	}
	return 0
}

// Reads values joined by symbols, as long as their level is at least lowest
func (p *Parser) binary(lowest int) *Node {
	isNot := false
	var left *Node
	if lowest <= 3 && p.isAt("not") {
		var lines []int
		for p.isAt("not") {
			lines = append(lines, p.next().at)
		}
		left = p.binary(4)
		for i := len(lines) - 1; i >= 0; i-- {
			left = sized(&Node{kind: nNot, line: lines[i], a: left})
		}
		isNot = true
	} else {
		left = p.minus()
	}
	for {
		token := p.now
		if token.kind != tKeyword && token.kind != tSymbol {
			return left
		}
		symbol, high := token.text, level(token.text)
		opposite := symbol == "not" && token.line == p.lastLine
		if opposite {
			high = 4
		}
		if high == 0 || high < lowest || isNot && high > 2 {
			return left
		}
		if token.kind == tSymbol && token.line != p.lastLine && p.inside == 0 {
			return left
		}
		p.next()
		if opposite {
			symbol = p.need("in", "after 'not'").text
		}
		right := p.binary(high + 1)
		left = sized(&Node{kind: nBin, line: p.cover(token.at, left), text: symbol, a: left, b: right})
		if high == 4 {
			if p.now.kind == tSymbol && level(p.now.text) == 4 && p.now.line == p.lastLine {
				mistake(p.now.at, "comparisons can't be chained. Use 'and': a < b and b < c.")
			}
			if opposite {
				left = sized(&Node{kind: nNot, line: left.line, a: left})
				isNot = true
			}
		}
	}
}

func (p *Parser) minus() *Node {
	var lines []int
	for p.isAt("-") {
		lines = append(lines, p.next().at)
	}
	value := p.power()
	for i := len(lines) - 1; i >= 0; i-- {
		value = sized(&Node{kind: nNeg, line: span(lines[i], lines[i], near(lines[i], p.lastAt)), a: value})
	}
	return value
}

// -2 ** 2 is -(2 ** 2), and 2 ** 3 ** 2 is 2 ** (3 ** 2), like in Python and in maths
func (p *Parser) power() *Node {
	value := p.postfix()
	if !p.continues("**") {
		return value
	}
	line := p.next().at
	p.nesting++
	if p.nesting > maxNesting {
		mistake(line, "too many brackets inside each other. Split it up using let.")
	}
	right := p.minus()
	p.nesting--
	return sized(&Node{kind: nBin, line: p.cover(line, value), text: "**", a: value, b: right})
}

func (p *Parser) postfix() *Node {
	value := p.atom()
	for {
		switch {
		case p.continues("("):
			line := p.next().at
			items := p.arguments()
			value = p.withKey(&Node{kind: nCall, line: p.cover(line, value), a: value, items: items})
		case p.continues("["):
			line := p.next().at
			p.inside++
			var start *Node
			if !p.isAt(":") {
				start = p.expr()
			}
			if p.take(":") {
				var stop *Node
				if !p.isAt("]") {
					stop = p.expr()
				}
				value = sized(&Node{kind: nSlice, line: line, a: value, b: start, c: stop})
			} else {
				value = sized(&Node{kind: nIndex, line: line, a: value, b: start})
			}
			p.need("]", "after the index")
			p.inside--
			value.line = p.cover(line, value.a)
		case p.continues("."):
			line := p.next().at
			// Any word is fine after a dot, even a Naga word
			if p.now.kind != tName && p.now.kind != tKeyword {
				mistake(near(line, p.now.at), "expected a name after '.', but found %s.", p.found())
			}
			name := p.next().text
			value = sized(&Node{kind: nAttr, line: p.cover(line, value), a: value, text: name})
		default:
			return value
		}
	}
}

// sorted(people, key=age, reverse=true) becomes a hidden built-in. Any other call stays as it is
func (p *Parser) withKey(n *Node) *Node {
	word := ""
	if n.a.kind == nName && (n.a.text == ".sorted" || n.a.text == ".max" || n.a.text == ".min") {
		word = n.a.text[1:]
	}
	named, twice := map[string]*Node{}, false
	for _, part := range n.items {
		if part.kind == nNamed {
			twice = twice || named[part.text] != nil
			named[part.text] = part.a
		}
	}
	if word == "" || len(named) == 0 {
		return sized(n)
	}
	allowed := "key"
	if word == "sorted" {
		allowed = "key and reverse"
	}
	for _, part := range n.items {
		if part.kind == nNamed && part.text != "key" && (part.text != "reverse" || word != "sorted") {
			mistake(part.line, "'%s' doesn't have '%s'. It has %s.", word, part.text, allowed)
		}
	}
	if len(n.items) != len(named)+1 {
		if twice {
			mistake(n.line, "key= or reverse= is there twice.")
		}
		mistake(n.line, "'%s' with key= needs one list, like this: %s(people, key=age)", word, word)
	}
	key, reverse := named["key"], named["reverse"]
	if key == nil {
		key = &Node{kind: nNull, line: n.line, depth: 1}
	}
	items := []*Node{n.items[0], key}
	if word == "sorted" {
		if reverse == nil {
			reverse = &Node{kind: nBool, line: n.line, depth: 1}
		}
		items = append(items, reverse)
	}
	return sized(&Node{kind: nCall, line: n.line, a: &Node{kind: nName, line: n.a.line, depth: 1, text: "." + word + "_by"}, items: items})
}

// Like values, but some can have a name: read(path, sep=";"). The checker puts those in their place
func (p *Parser) arguments() []*Node {
	p.inside++
	var items []*Node
	named := false
	for !p.isAt(")") {
		after := p.tokens[min(p.position+1, len(p.tokens)-1)]
		if p.now.kind == tName && after.kind == tSymbol && after.text == "=" {
			name := p.next()
			p.next()
			items = append(items, sized(&Node{kind: nNamed, line: name.at, text: name.text, a: p.expr()}))
			named = true
		} else if named {
			mistake(p.now.at, "values without a name have to come before the ones with a name.")
		} else {
			items = append(items, p.expr())
		}
		if !p.take(",") {
			break
		}
	}
	p.need(")", "at the end of the list")
	p.inside--
	return items
}

func (p *Parser) values(closing string) []*Node {
	p.inside++
	var items []*Node
	for !p.isAt(closing) {
		items = append(items, p.expr())
		if !p.take(",") {
			break
		}
	}
	p.need(closing, "at the end of the list")
	p.inside--
	return items
}

func (p *Parser) atom() *Node {
	token := p.now
	switch token.kind {
	case tTag:
		return p.tag()
	case tNum, tStr, tName:
		p.next()
		kind, text := nNum, token.text
		if token.kind == tStr {
			kind = nStr
		} else if token.kind == tName {
			kind = nName
			if !p.isLocal(text) {
				p.free = append(p.free, text)
				if spare(text) && !p.top[text] && p.continues("(") {
					text = "." + text
				}
			}
		}
		return &Node{kind: kind, line: token.at, depth: 1, text: text}
	case tOpen:
		return p.text()
	case tKeyword, tSymbol:
		switch token.text {
		case "true", "false":
			p.next()
			return &Node{kind: nBool, line: token.at, depth: 1, yes: token.text == "true"}
		case "null":
			p.next()
			return &Node{kind: nNull, line: token.at, depth: 1}
		case "(":
			p.next()
			p.inside++
			value := p.expr()
			p.need(")", "to close the '('")
			p.inside--
			return value
		case "[":
			p.next()
			return p.list(token.at)
		case "{":
			p.next()
			return p.dictionary(token.at)
		case "//":
			mistake(token.at, "comments start with #. In Naga // divides and rounds down, like in Python.")
		}
	}
	mistake(token.at, "expected a value, but found %s.", p.found())
	return nil
}

// f"hi {name}" is "hi " + str(name)
func (p *Parser) text() *Node {
	line := p.next().at
	var result *Node
	for p.now.kind != tShut {
		var part *Node
		if p.now.kind == tStr {
			if part = p.atom(); part.text == "" {
				continue
			}
		} else {
			at := p.next().at
			p.inside++
			value := p.expr()
			name, items := "str", []*Node{value}
			if p.now.kind == tFormat {
				format := p.next()
				checkFormat(format)
				name, items = ".format", append(items, &Node{kind: nStr, line: at, depth: 1, text: format.text})
			}
			p.need("}", "after the value")
			p.inside--
			part = sized(&Node{kind: nCall, line: at, a: &Node{kind: nName, line: at, depth: 1, text: name}, items: items})
		}
		if result == nil {
			result = part
		} else {
			result = sized(&Node{kind: nBin, line: line, text: "+", a: result, b: part})
		}
	}
	p.next()
	if result == nil {
		return &Node{kind: nStr, line: line, depth: 1}
	}
	return result
}

// [1, 2], or [x * 2 for x in numbers if x > 1]
func (p *Parser) list(line int) *Node {
	used := len(p.free)
	p.inside++
	var items []*Node
	if !p.isAt("]") {
		items = append(items, p.expr())
	}
	if items != nil && p.isAt("for") {
		n := p.each(line, items[0], used)
		p.need("]", "at the end of the list")
		p.inside--
		return n
	}
	p.inside--
	if items != nil && p.isAt(",") {
		p.next()
		items = append(items, p.values("]")...)
	} else {
		p.inside++
		p.need("]", "at the end of the list")
		p.inside--
	}
	return sized(&Node{kind: nList, line: span(line, line, near(line, p.lastAt)), items: items})
}

// The part after the value: for x in numbers if x > 1. used is how many free names there were before the value
func (p *Parser) each(line int, value *Node, used int) *Node {
	p.next()
	names := p.names("a variable name")
	p.need("in", "after 'for "+strings.Join(names, ", ")+"'")
	p.free = append(p.free[:used:used], slices.DeleteFunc(slices.Clone(p.free[used:]), func(name string) bool { return slices.Contains(names, name) })...)
	n := &Node{kind: nComp, line: line, text: strings.Join(names, " "), a: value, b: p.binary(1)}
	p.scopes = append(p.scopes, names)
	if p.take("if") {
		n.c = p.binary(1)
	}
	p.scopes = p.scopes[:len(p.scopes)-1]
	if p.isAt("for") {
		mistake(p.now.at, "a list can only have one 'for' in it. Use a normal loop with push.")
	}
	return sized(n)
}

const keyHelp = `dictionary keys need quotes, like "name". Found %s.`

// {"name": 1}, {key: value}, {word: 1 for word in words}, or a set: {1, 2}
func (p *Parser) dictionary(line int) *Node {
	used := len(p.free)
	p.inside++
	n := &Node{kind: nDict, line: line}
	whole := func() int { return span(line, line, near(line, p.lastAt)) }
	hidden := func(name string, item *Node) *Node {
		return sized(&Node{kind: nCall, line: whole(), a: &Node{kind: nName, line: line, depth: 1, text: name}, items: []*Node{item}})
	}
	var items []*Node
	for !p.isAt("}") {
		first, after := p.now, p.tokens[min(p.position+1, len(p.tokens)-1)]
		colon := after.kind == tSymbol && after.text == ":"
		word, key := "", (*Node)(nil)
		if first.kind == tStr && colon {
			word = p.next().text
		} else {
			if first.kind == tKeyword && colon {
				found := problem(first.at, keyHelp, p.found())
				if p.problems == nil {
					found.stop()
				}
				*p.problems = append(*p.problems, found) // it's clear what was meant, so the rest can be read
				word = p.next().text
			} else {
				key = p.expr()
			}
			if n.items == nil && !p.isAt(":") {
				if p.isAt("for") {
					mistake(p.now.at, "for a set, make a list and turn it into one: set([x * 2 for x in numbers])")
				}
				if items = append(items, key); !p.take(",") {
					break
				}
				continue
			}
			if items != nil {
				mistake(p.now.at, "this has a ':', but the ones before it don't. A dictionary has one for every key, and a set has none.")
			}
			if key != nil && key.kind == nNum {
				mistake(first.at, `dictionary keys are always text, so put quotes around it: "%s".`, first.text)
			}
		}
		p.need(":", "after the key")
		value := p.expr()
		if p.isAt("for") && n.items == nil {
			if key == nil {
				key = &Node{kind: nStr, line: first.at, depth: 1, text: word}
			}
			pairs := p.each(line, sized(&Node{kind: nList, line: line, items: []*Node{key, value}}), used)
			p.need("}", "to close the dictionary")
			p.inside--
			return hidden(".dict_of", pairs)
		}
		n.keys, n.other, n.items = append(n.keys, word), append(n.other, key), append(n.items, value)
		if !p.take(",") {
			break
		}
	}
	p.need("}", "to close the dictionary")
	p.inside--
	if items != nil {
		return hidden(".set", sized(&Node{kind: nList, line: line, items: items}))
	}
	n.line = whole()
	return sized(n)
}
