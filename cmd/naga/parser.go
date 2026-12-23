// Stage 2: tokens -> tree. One function per grammar rule in COMPILER.md
package main

import (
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
)

// Node is one piece of code. Which parts are used depends on its kind:
//
//	bin a text b, not a, neg a, index a[b], slice a[b:c], attr a.text, call a(items), list items, dict keys and items
//	let text = a, return a, if a items else other, while a items, for text in a items, try items catch text other,
//	assign a = b, expr a, yield a, mine a, named text = a, handler a, tag (see markup.go), type text is typ, live items, every typ seconds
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
	parameters []string
	body       []*Node
	value      *Node
	yields     bool    // does this function give its values one at a time?
	base       *Node   // the class that this class extends
	fields     []*Node // a let without a value has no a
	methods    []*Item
}

// The shared variables that every page can see
func (item *Item) isLive() bool {
	return item.kind == iShared && (item.side == "live" || item.side == "saved")
}

type Tree struct{ imports, functions, shared, classes []*Item }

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
	"def":      "'server fn' or 'client fn'",
	"function": "'server fn' or 'client fn'",
	"except":   "'catch'",
	"async":    "'server fn' or 'client fn'. Naga waits for you",
	"const":    "'let'",
	"var":      "'let'",
	"from":     "'import python package' and then package.name",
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
		deepest = max(deepest, part.depth)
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
	inside   int // how many ( [ or dictionary { are open
	nesting  int
	blocks   int
	yields   bool // was there a yield in this function?
}

func newParser(tokens []Token) *Parser { return &Parser{tokens: tokens, now: tokens[0]} }

func parse(source string) *Tree { return newParser(lex(source)).program() }

func (p *Parser) next() Token {
	token := p.now
	if token.kind != tEnd {
		p.position++
		p.lastLine = token.line
		p.now = p.tokens[p.position]
	}
	return token
}

func (p *Parser) isAt(text string) bool {
	return p.now.text == text && (p.now.kind == tKeyword || p.now.kind == tSymbol)
}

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
		mistake(p.now.line, "expected '%s' %s, but found %s.", text, where, p.found())
	}
	return p.next()
}

func (p *Parser) needName(where string) string {
	if p.now.kind == tKeyword {
		mistake(p.now.line, "'%s' is a Naga word, so it can't be %s.", p.now.text, where)
	}
	if p.now.kind != tName {
		mistake(p.now.line, "expected %s, but found %s.", where, p.found())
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
		mistake(p.now.line, "use %s instead of '%s'.", fix, p.now.text)
	}
}

// Programs

func (p *Parser) program() *Tree {
	tree := &Tree{}
	for p.now.kind != tEnd {
		switch {
		case p.isAt("import"):
			tree.imports = append(tree.imports, p.importItem())
		case p.isWord("live", "let") || p.isWord("saved", "let"):
			side := p.next()
			p.next()
			name := p.needName("a variable name")
			p.need("=", "after '"+side.text+" let "+name+"'")
			tree.shared = append(tree.shared, &Item{kind: iShared, line: side.line, side: side.text, name: name, value: p.expr()})
		case p.isClass():
			tree.classes = append(tree.classes, p.class("both", p.now.line))
		case p.now.kind == tName && p.now.text == "private":
			tree.imports = append(tree.imports, &Item{kind: iPrivate, line: p.next().line, name: " private"})
		case p.isAt("server") || p.isAt("client"):
			side := p.next()
			if p.now.kind == tName && p.now.text == "every" {
				tree.functions = append(tree.functions, p.every(side, len(tree.functions)+1))
			} else if p.isClass() {
				tree.classes = append(tree.classes, p.class(side.text, side.line))
			} else if p.take("let") {
				name := p.needName("a variable name")
				p.need("=", "after '"+side.text+" let "+name+"'")
				tree.shared = append(tree.shared, &Item{kind: iShared, line: side.line, side: side.text, name: name, value: p.expr()})
			} else {
				tree.functions = append(tree.functions, p.function(side))
			}
		default:
			p.checkHabit()
			mistake(p.now.line, "expected an import, 'server fn' or 'client fn', but found %s. All other code goes inside a function.", p.found())
		}
	}
	return tree
}

func (p *Parser) importItem() *Item {
	line := p.next().line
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
		return &Item{kind: iPython, line: line, pkg: strings.Join(path, "."), name: alias}
	}
	if p.now.kind == tName && p.now.text == "naga" {
		p.next()
		library := p.needName("a library name")
		alias := library
		if p.take("as") {
			alias = p.needName("a name for the import")
		}
		return &Item{kind: iNaga, line: line, pkg: library, name: alias}
	}
	if p.take("js") {
		if p.now.kind != tStr {
			mistake(line, "expected a package in quotes, but found %s.", p.found())
		}
		pkg := p.next().text
		p.need("as", "after the package")
		return &Item{kind: iJS, line: line, pkg: pkg, name: p.needName("a name for the import")}
	}
	mistake(line, "expected 'python', 'js' or 'naga' after import.")
	return nil
}

func (p *Parser) function(side Token) *Item {
	p.need("fn", "after '"+side.text+"'")
	item := &Item{kind: iFn, line: side.line, side: side.text, name: p.needName("a function name")}
	p.inputs(item)
	return item
}

// Reads the parameters, and then the body with their types in front
func (p *Parser) inputs(item *Item) {
	p.need("(", "after the function name")
	for !p.isAt(")") {
		line := p.now.line
		name := p.needName("a parameter name")
		item.parameters = append(item.parameters, name)
		if p.take(":") {
			switch p.now.text {
			case "num", "str", "bool", "list", "dict":
			default:
				mistake(p.now.line, "'%s' isn't a type. Use num, str, bool, list, dict.", p.now.text)
			}
			item.body = append(item.body, &Node{kind: nType, line: line, text: name, typ: p.next().text})
		}
		if !p.take(",") {
			break
		}
	}
	p.need(")", "after the parameters")
	p.yields = false
	item.body = append(item.body, p.block()...)
	item.yields = p.yields
}

// Becomes a function that nothing can call by name, because of the dot
func (p *Parser) every(side Token, number int) *Item {
	p.next()
	seconds, _ := strconv.ParseFloat(p.now.text, 64)
	if p.now.kind != tNum || seconds < 0.1 || seconds > 1_000_000 {
		mistake(p.now.line, "say how many seconds, like: %s every 5 { ... }. The least is 0.1.", side.text)
	}
	first := &Node{kind: nEvery, line: side.line, typ: p.next().text}
	p.yields = false
	body := append([]*Node{first}, p.block()...)
	return &Item{kind: iFn, line: side.line, side: side.text, name: "every." + strconv.Itoa(number), body: body, yields: p.yields}
}

// Statements

func (p *Parser) block() []*Node {
	if p.isAt(":") {
		mistake(p.now.line, "blocks go inside { } instead of after a ':'.")
	}
	opening := p.need("{", "to start a block")
	p.blocks++
	if p.blocks > maxBlocks {
		mistake(opening.line, "too many blocks inside each other. Move some code into a function.")
	}
	var statements []*Node
	for !p.isAt("}") {
		if p.now.kind == tEnd {
			mistake(opening.line, "this '{' is never closed. Add a '}'.")
		}
		statements = append(statements, p.statement())
	}
	p.next()
	p.blocks--
	return statements
}

func (p *Parser) statement() *Node {
	line := p.now.line
	p.checkHabit()
	if p.isWord("live", "{") {
		p.next()
		return &Node{kind: nLive, line: line, items: p.block()}
	}
	if p.now.kind == tKeyword {
		switch p.now.text {
		case "let":
			p.next()
			name := p.needName("a variable name")
			p.need("=", "after 'let "+name+"'")
			return &Node{kind: nLet, line: line, text: name, a: p.expr()}
		case "return":
			p.next()
			n := &Node{kind: nReturn, line: line}
			if p.now.line == line && p.now.kind != tEnd && !p.isAt("}") {
				n.a = p.expr()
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
			name := p.needName("a variable name")
			p.need("in", "after 'for "+name+"'")
			over := p.expr()
			return &Node{kind: nFor, line: line, text: name, a: over, items: p.block()}
		case "try":
			p.next()
			n := &Node{kind: nTry, line: line, items: p.block()}
			p.need("catch", "after the try block")
			if !p.isAt("{") {
				n.text = p.needName("a name for the error")
			}
			n.other = p.block()
			return n
		case "break":
			p.next()
			return &Node{kind: nBreak, line: line}
		case "continue":
			p.next()
			return &Node{kind: nContinue, line: line}
		}
	}
	value := p.expr()
	settable := value.kind == nName || value.kind == nIndex || value.kind == nAttr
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
	return &Node{kind: nExpr, line: line, a: value}
}

func (p *Parser) ifStatement() *Node {
	n := &Node{kind: nIf, line: p.next().line}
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
		mistake(p.now.line, "too many brackets inside each other. Split it up using let.")
	}
	result := p.binary(1)
	p.nesting--
	return result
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
			lines = append(lines, p.next().line)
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
		left = sized(&Node{kind: nBin, line: token.line, text: symbol, a: left, b: p.binary(high + 1)})
		if high == 4 {
			if p.now.kind == tSymbol && level(p.now.text) == 4 && p.now.line == p.lastLine {
				mistake(p.now.line, "comparisons can't be chained. Use 'and': a < b and b < c.")
			}
			if opposite {
				left = sized(&Node{kind: nNot, line: token.line, a: left})
				isNot = true
			}
		}
	}
}

func (p *Parser) minus() *Node {
	var lines []int
	for p.isAt("-") {
		lines = append(lines, p.next().line)
	}
	value := p.postfix()
	for i := len(lines) - 1; i >= 0; i-- {
		value = sized(&Node{kind: nNeg, line: lines[i], a: value})
	}
	return value
}

func (p *Parser) postfix() *Node {
	value := p.atom()
	for {
		switch {
		case p.continues("("):
			line := p.next().line
			value = sized(&Node{kind: nCall, line: line, a: value, items: p.arguments()})
		case p.continues("["):
			line := p.next().line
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
		case p.continues("."):
			line := p.next().line
			// Any word is fine after a dot, even a Naga word
			if p.now.kind != tName && p.now.kind != tKeyword {
				mistake(line, "expected a name after '.', but found %s.", p.found())
			}
			value = sized(&Node{kind: nAttr, line: line, a: value, text: p.next().text})
		default:
			return value
		}
	}
}

// Like values, but some can have a name: read(path, sep=";"). Only Python packages have these. The checker makes sure
func (p *Parser) arguments() []*Node {
	p.inside++
	var items []*Node
	named := false
	for !p.isAt(")") {
		after := p.tokens[min(p.position+1, len(p.tokens)-1)]
		if p.now.kind == tName && after.kind == tSymbol && after.text == "=" {
			name := p.next()
			p.next()
			items = append(items, sized(&Node{kind: nNamed, line: name.line, text: name.text, a: p.expr()}))
			named = true
		} else if named {
			mistake(p.now.line, "values without a name have to come before the ones with a name.")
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
		kind := nNum
		if token.kind == tStr {
			kind = nStr
		} else if token.kind == tName {
			kind = nName
		}
		return &Node{kind: kind, line: token.line, depth: 1, text: token.text}
	case tKeyword, tSymbol:
		switch token.text {
		case "true", "false":
			p.next()
			return &Node{kind: nBool, line: token.line, depth: 1, yes: token.text == "true"}
		case "null":
			p.next()
			return &Node{kind: nNull, line: token.line, depth: 1}
		case "(":
			p.next()
			p.inside++
			value := p.expr()
			p.need(")", "to close the '('")
			p.inside--
			return value
		case "[":
			p.next()
			return sized(&Node{kind: nList, line: token.line, items: p.values("]")})
		case "{":
			p.next()
			return p.dictionary(token.line)
		case "//":
			mistake(token.line, "comments start with #. In Naga // divides and rounds down, like in Python.")
		}
	}
	mistake(token.line, "expected a value, but found %s.", p.found())
	return nil
}

func (p *Parser) dictionary(line int) *Node {
	p.inside++
	n := &Node{kind: nDict, line: line}
	for !p.isAt("}") {
		if p.now.kind != tStr {
			mistake(p.now.line, `dictionary keys need quotes, like "name". Found %s.`, p.found())
		}
		n.keys = append(n.keys, p.next().text)
		p.need(":", "after the key")
		n.items = append(n.items, p.expr())
		if !p.take(",") {
			break
		}
	}
	p.need("}", "to close the dictionary")
	p.inside--
	return sized(n)
}
