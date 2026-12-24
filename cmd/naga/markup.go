// <tags> for the page, and \[colours] in text. See "Tags" and "Colours" in COMPILER.md
package main

import (
	"os"
	"regexp"
	"strconv"
	"strings"
	"unicode/utf8"
)

// What a terminal needs to start and stop each one. page.js knows the same numbers
var colourCodes = map[string]string{"red": "31", "green": "32", "yellow": "33", "blue": "34", "purple": "35", "cyan": "36",
	"gray": "90", "white": "97", "black": "30", "orange": "38;5;208", "pink": "38;5;213"}

const colourNames = "red, green, yellow, blue, purple, cyan, gray, white, black, orange, pink, bold, italic, underline"
const maxTags = 40

func codes(name string, line int) (start, stop string) {
	switch name {
	case "bold":
		return "1", "22"
	case "italic":
		return "3", "23"
	case "underline":
		return "4", "24"
	}
	if code := colourCodes[name]; code != "" {
		return code, "39"
	}
	if len(name) > 0 && name[0] == '#' && (len(name) == 4 || len(name) == 7) {
		digits := name[1:]
		if len(digits) == 3 {
			digits = strings.Repeat(digits[:1], 2) + strings.Repeat(digits[1:2], 2) + strings.Repeat(digits[2:], 2)
		}
		if number, err := strconv.ParseUint(digits, 16, 32); err == nil {
			return "38;2;" + strconv.Itoa(int(number>>16)) + ";" + strconv.Itoa(int(number>>8&255)) + ";" + strconv.Itoa(int(number&255)), "39"
		}
	}
	mistake(line, "there is no colour called '%s'. There are %s, and ones like #ff8800.", name, colourNames)
	return
}

// The length of \[red] or \[\red] at the start of text, or 0
func colourSize(text string) int {
	i := 2
	if i < len(text) && text[i] == '\\' {
		i++
	}
	for ; i < len(text); i++ {
		switch text[i] {
		case ']':
			return i + 1
		case '\\', '"', '\'', '\n':
			return 0
		}
	}
	return 0
}

// Swaps every \[red] for what a terminal understands, and does swap to the text in between
func colour(text string, line int, swap func(string) string) string {
	type open struct{ name, start, stop string }
	var opened []open
	var out strings.Builder
	at := 0
	for i := 0; i < len(text); i++ {
		if text[i] != '\\' || i+1 >= len(text) {
			continue
		}
		size := 0
		if text[i+1] == '[' {
			size = colourSize(text[i:])
		}
		if size == 0 {
			if text[i+1] == '\\' {
				i++
			}
			continue
		}
		out.WriteString(swap(text[at:i]))
		name := text[i+2 : i+size-1]
		closing := strings.HasPrefix(name, `\`)
		name = strings.TrimPrefix(name, `\`)
		at = i + size
		i = at - 1
		start, stop := codes(name, line)
		if !closing {
			opened = append(opened, open{name, start, stop})
		} else if len(opened) > 0 && opened[len(opened)-1].name != name {
			last := opened[len(opened)-1].name
			mistake(line, `close \[%s] first, with \[\%s].`, last, last)
		} else {
			if len(opened) > 0 {
				opened = opened[:len(opened)-1]
			}
			start = stop
			for _, older := range opened { // back to the one around it
				if older.stop == stop {
					start = older.start
				}
			}
		}
		out.WriteString("\x1b[" + start + "m")
	}
	out.WriteString(swap(text[at:]))
	return out.String()
}

var entities = strings.NewReplacer("&lt;", "<", "&gt;", ">", "&quot;", `"`, "&apos;", "'", "&nbsp;", "\u00a0", "&amp;", "&").Replace

func isClassTag(name string) bool {
	return name[0] >= 'A' && name[0] <= 'Z' || strings.Contains(name, ".")
}

var classTag = regexp.MustCompile(`^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$`)
var closeTag = regexp.MustCompile(`^</([A-Za-z][A-Za-z0-9_.-]*)[ \t\r\n]*>`)

func isLetter(c byte) bool { return c >= 'a' && c <= 'z' || c >= 'A' && c <= 'Z' }

// The length of the name at the start of text, with these characters allowed in it too
func nameSize(text, also string) int {
	i := 0
	for i < len(text) && (isWord(text[i]) || strings.IndexByte(also, text[i]) >= 0) {
		i++
	}
	return i
}

func (x *lexer) inBrackets() bool {
	closed := 0
	for i := len(x.tokens) - 1; i >= 0; i-- {
		if x.tokens[i].kind != tSymbol {
			continue
		}
		switch x.tokens[i].text {
		case ")", "]", "}":
			closed++
		case "(", "[", "{":
			if closed == 0 {
				return x.tokens[i].text != "{"
			}
			closed--
		}
	}
	return false
}

// Line breaks and the spaces around them only make the code easier to read, like in HTML
func squeeze(text string) string {
	lines := strings.Split(text, "\n")
	if len(lines) == 1 {
		return text
	}
	var kept []string
	for i, line := range lines {
		if i > 0 {
			line = strings.TrimLeft(line, " \t\r")
		}
		if i < len(lines)-1 {
			line = strings.TrimRight(line, " \t\r")
		}
		if line != "" {
			kept = append(kept, line)
		}
	}
	return strings.Join(kept, " ")
}

// After a value, < compares. Anywhere else, it can only be a tag. The same goes for the start of a line that isn't in ( ) or [ ]
func (x *lexer) startsValue(line int) bool {
	if len(x.tokens) == 0 {
		return true
	}
	last := x.tokens[len(x.tokens)-1]
	if last.line < line && !x.inBrackets() {
		return true
	}
	if last.kind != tKeyword && last.kind != tSymbol {
		return false
	}
	switch last.text {
	case ")", "]", "}", "true", "false", "null":
		return false
	}
	return true
}

func (x *lexer) skipLines(to int) {
	x.line += strings.Count(x.source[x.i:to], "\n")
	x.i = to
}

// Reads from a < to the end of that tag
func (x *lexer) markup(depth int) {
	type open struct {
		name string
		line int
	}
	var opened []open
	for {
		rest := x.source[x.i:]
		switch {
		case strings.HasPrefix(rest, "<!--"):
			end := strings.Index(rest[4:], "-->")
			if end < 0 {
				mistake(spot(x.line, x.i, 1), "this comment is never closed. Add --> at the end.")
			}
			x.skipLines(x.i + 4 + end)
			x.i += 3
		case strings.HasPrefix(rest, "<"):
			if found := closeTag.FindStringSubmatch(rest); found != nil {
				last := opened[len(opened)-1]
				if found[1] != last.name {
					mistake(spot(x.line, x.i, len(found[0])), "</%s> doesn't fit here, because <%s> on line %d is still open.", found[1], last.name, lineOf(last.line))
				}
				opened = opened[:len(opened)-1]
				x.add(tClose, found[1])
				x.skipLines(x.i + len(found[0]))
			} else if len(rest) > 1 && isLetter(rest[1]) {
				name := rest[1 : 1+nameSize(rest[1:], ".-")]
				line, from := x.line, x.i
				if x.tag(name, depth+len(opened)) {
					opened = append(opened, open{name, spot(line, from, 1+len(name))})
				}
			} else {
				mistake(spot(x.line, x.i, 1), "write &lt; to show a < on the page.")
			}
			if len(opened) == 0 {
				return
			}
		default:
			end := strings.IndexAny(rest, "<{")
			if end < 0 {
				last := opened[len(opened)-1]
				mistake(last.line, "<%s> is never closed. Add </%s>, or write <%s/>.", last.name, last.name, last.name)
			}
			if words := squeeze(rest[:end]); words != "" {
				x.add(tWords, colour(words, spot(x.line, x.i, 1), entities))
			}
			x.skipLines(x.i + end)
			if rest[end] == '{' {
				x.add(tSymbol, "{")
				x.i++
				x.code(depth + len(opened) + 1)
			}
		}
	}
}

// Reads <name ...>. Gives back whether something can come inside it
func (x *lexer) tag(name string, depth int) bool {
	start := spot(x.line, x.i, 1+len(name))
	if isClassTag(name) && !classTag.MatchString(name) {
		mistake(start, "'%s' can't be the name of a tag.", name)
	}
	if strings.ToLower(name) == "script" {
		mistake(start, "there's no <script> in Naga. Write a func in the frontend, or use: import js")
	}
	if depth >= maxTags {
		mistake(start, "this is nested too deeply. Split it up into functions.")
	}
	x.add(tTag, name)
	x.i += 1 + len(name)
	for {
		for x.i < len(x.source) && strings.IndexByte(" \t\r\n", x.source[x.i]) >= 0 {
			x.skipLines(x.i + 1)
		}
		rest := x.source[x.i:]
		if strings.HasPrefix(rest, "/>") {
			x.add(tTagEnd, "/>")
			x.i += 2
			return false
		}
		if strings.HasPrefix(rest, ">") {
			x.add(tTagEnd, ">")
			x.i++
			if name == "style" { // CSS has its own { }
				end := strings.Index(x.source[x.i:], "</style")
				if end < 0 {
					mistake(start, "<style> is never closed. Add </style>.")
				}
				if words := x.source[x.i : x.i+end]; strings.Trim(words, " \t\r\n") != "" {
					x.add(tWords, words)
				}
				x.skipLines(x.i + end)
			}
			return true
		}
		if rest == "" {
			mistake(start, "<%s> is never closed. Add a > at the end.", name)
		}
		if !isLetter(rest[0]) && rest[0] != '_' {
			character, _ := utf8.DecodeRuneInString(rest)
			mistake(spot(x.line, x.i, 1), "'%c' doesn't fit inside <%s>.", character, name)
		}
		word := rest[:nameSize(rest, ":.-")]
		x.add(tAttr, word)
		x.i += len(word)
		if rest = rest[len(word):]; !strings.HasPrefix(rest, "=") {
			continue
		}
		quote := byte(0)
		if len(rest) > 1 {
			quote = rest[1]
		}
		switch quote {
		case '{':
			x.add(tSymbol, "{")
			x.i += 2
			x.code(depth + 1)
		case '"', '\'':
			end := strings.IndexByte(rest[2:], quote)
			if end < 0 || strings.Contains(rest[2:2+end], "\n") {
				mistake(spot(x.line, x.i, 1), "this text is never closed. Add a %c at the end.", quote)
			}
			x.add(tStr, colour(rest[2:2+end], spot(x.line, x.i, 1), entities))
			x.i += end + 3
		default:
			mistake(spot(x.line, x.i, 1), `write %s="text" or %s={value}.`, word, word)
		}
	}
}

// The parser

// <name attribute="text" other={value}>text, {value} and other tags</name>. The lexer made sure that they're closed.
// The tag's name is in text, or a is the class. other has the attributes, and items what's inside it
func (p *Parser) tag() *Node {
	token := p.next()
	n := &Node{kind: nTag, line: token.at}
	class := isClassTag(token.text)
	if !class {
		n.text = token.text
	} else if box, name, found := strings.Cut(token.text, "."); found {
		n.a = sized(&Node{kind: nAttr, line: token.at, a: &Node{kind: nName, line: token.at, depth: 1, text: box}, text: name})
	} else {
		n.a = &Node{kind: nName, line: token.at, depth: 1, text: token.text}
	}
	for p.now.kind == tAttr {
		word := p.next()
		value := &Node{kind: nBool, line: word.at, depth: 1, yes: true}
		if p.now.kind == tStr {
			value = &Node{kind: nStr, line: word.at, depth: 1, text: p.next().text}
		} else if p.isAt("{") {
			value = p.valueInTag()
		}
		if !class && strings.HasPrefix(strings.ToLower(word.text), "on") {
			if value.kind == nStr || value.kind == nBool {
				mistake(word.at, "%s needs a func: %s={save}, or %s={save(1)}.", word.text, word.text, word.text)
			}
			value = sized(&Node{kind: nHandler, line: word.at, a: value})
		}
		n.other = append(n.other, sized(&Node{kind: nNamed, line: word.at, text: word.text, a: value}))
	}
	if p.next().text == ">" {
		for p.now.kind != tClose {
			switch p.now.kind {
			case tWords:
				n.items = append(n.items, &Node{kind: nStr, line: p.now.at, depth: 1, text: p.now.text})
				p.next()
			case tTag:
				n.items = append(n.items, p.tag())
			default:
				n.items = append(n.items, p.valueInTag())
			}
		}
		p.next()
	}
	return sized(n)
}

func (p *Parser) valueInTag() *Node {
	p.next()
	p.inside++
	value := p.expr()
	p.need("}", "after the value")
	p.inside--
	return value
}

// The checker

func (c *Checker) tag(n *Node) {
	if c.side != "client" {
		mistake(n.line, "a tag makes a part of the page, so it only works in the frontend.")
	}
	seen := map[string]bool{}
	for _, given := range n.other {
		if seen[given.text] {
			mistake(given.line, "%s is in this tag twice.", given.text)
		}
		seen[given.text] = true
		if n.a == nil && strings.ToLower(given.text) == "srcdoc" {
			mistake(given.line, "srcdoc could run code from someone's text. Put the tags in the page itself.")
		}
	}
	if n.a != nil {
		c.objectTag(n, seen)
	}
	for _, given := range n.other {
		if given.a.kind == nHandler {
			c.handler(given.a.a, given.line, given.text)
		} else {
			c.expr(given.a)
		}
	}
	for _, child := range n.items {
		c.expr(child)
	}
}

// <Card title="Hi"> makes an object, and gives everything inside it to its add
func (c *Checker) objectTag(n *Node, given map[string]bool) {
	name := n.a.text
	if n.a.kind == nAttr {
		name = n.a.a.text + "." + name
	}
	item := c.top[name]
	if item == nil || item.kind != iClass {
		mistake(n.line, "'%s' isn't a class. Tags that aren't objects start with a small letter.", name)
	}
	if c.find(name) == 0 {
		c.canMake(item, n.line)
	}
	names, needed := c.fields(item)
	has := strings.Join(names, ", ")
	if has == "" {
		has = "nothing"
	}
	for _, word := range n.other {
		if !contains(names, word.text) {
			mistake(n.line, "'%s' doesn't have '%s'. It has: %s.", name, word.text, has)
		}
	}
	for _, word := range needed {
		if !given[word] {
			mistake(n.line, "'%s' needs %s, like this: <%s %s={...}>", name, word, name, word)
		}
	}
	if len(n.items) > 0 {
		if _, add := c.member(item, "add"); add == nil || len(add.parameters) != 1 {
			mistake(n.line, "'%s' can't have anything inside it, because it has no func add(thing).", name)
		}
	}
}

func contains(words []string, word string) bool {
	for _, x := range words {
		if x == word {
			return true
		}
	}
	return false
}

// This code runs later, when someone clicks. So it can do what draw and live can't
func (c *Checker) handler(n *Node, line int, name string) {
	drawing, live := c.drawing, c.live
	c.drawing, c.live = false, false
	c.expr(n)
	c.drawing, c.live = drawing, live
	word := n.text
	var fn *Item
	if n.kind == nName && c.find(n.text) == 0 && c.top[n.text].kind == iFn {
		fn = c.top[n.text]
	} else if c.ofSelf(n) == "self" {
		word = "self." + word
		_, fn = c.member(c.inside, n.text)
	}
	if fn != nil && len(fn.parameters) > 0 {
		mistake(line, "'%s' needs %s, so write %s={%s(%s)}.", word, count(len(fn.parameters), "value"), name, word, strings.Join(fn.parameters, ", "))
	}
}

// Checks values like sep=";"
func (c *Checker) named(n *Node) {
	var seen []string
	for _, value := range n.items {
		if value.kind != nNamed {
			continue
		}
		if c.side != "server" || n.a.kind != nAttr || c.ofSelf(n.a) != "" {
			mistake(value.line, "'%s=' only works for functions from Python packages. Give the values in order instead.", value.text)
		}
		if strings.Contains(pythonWords, " "+value.text+" ") {
			mistake(value.line, "'%s=' can't be used here, because it's a Python word.", value.text)
		}
		if contains(seen, value.text) {
			mistake(value.line, "'%s=' can't be used here, because it's there twice.", value.text)
		}
		seen = append(seen, value.text)
	}
}

// The linker, for private programs

const privateTags = " meta link base iframe object embed animate set "
const privateAttributes = " href xlink:href action formaction ping "

func keepTag(n *Node) {
	refuse := func(word, refused string) {
		if strings.Contains(refused, " "+strings.ToLower(word)+" ") {
			mistake(n.line, "a private program can't use %s in a tag, because it could open another address.", word)
		}
	}
	if n.a == nil {
		refuse(n.text, privateTags)
		for _, given := range n.other {
			refuse(given.text, privateAttributes)
		}
	}
}

// The JavaScript writer

func (w *jsWriter) tag(n *Node) string {
	given := make([]string, len(n.other))
	for i, value := range n.other {
		given[i] = "[" + quoteJS(value.text) + "]: " + w.expr(value.a)
	}
	inside := "{" + strings.Join(given, ", ") + "}, [" + w.all(n.items) + "]"
	if n.a == nil {
		return "_tag(" + quoteJS(n.text) + ", " + inside + ")"
	}
	return "(await _tagged(" + mangle(n.a.text) + ", " + w.firstNames(n.a.text) + ", " + inside + "))"
}

// What init wants, in order. null if there is no init
func (w *jsWriter) firstNames(name string) string {
	for item := w.classes[name]; item != nil; {
		for _, method := range item.methods {
			if method.name == "init" {
				names := make([]string, len(method.parameters))
				for i, parameter := range method.parameters {
					names[i] = quoteJS(strings.TrimSuffix(parameter, "."))
				}
				return "[" + strings.Join(names, ", ") + "]"
			}
		}
		if item.base == nil {
			break
		}
		item = w.classes[item.base.text]
	}
	return "null"
}

func (w *jsWriter) handler(n *Node) string {
	if n.kind != nCall {
		return w.expr(n)
	}
	// Runs when someone clicks, so it can't share its temporaries with the code around it
	before := w.temporary
	w.temporary = 0
	text := w.expr(n)
	inside := strings.Replace(w.temporaries(""), "\n", " ", 1)
	w.temporary = before
	return "async () => { " + inside + text + "; }"
}

// Colours in the terminal

var colourMark = regexp.MustCompile("\x1b\\[[0-9;]*m")

// Colours are only for people. A file or another program gets normal text
func painted(out *os.File, text string) string {
	if strings.IndexByte(text, 0x1b) < 0 {
		return text
	}
	if info, err := out.Stat(); err != nil || info.Mode()&os.ModeCharDevice == 0 || os.Getenv("NO_COLOR") != "" || !showColours(out) {
		return colourMark.ReplaceAllString(text, "")
	}
	return text + "\x1b[0m"
}
