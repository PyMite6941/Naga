// Stage 1: text -> tokens
package main

import (
	"fmt"
	"strings"
	"unicode/utf8"
)

// NagaError is a mistake in the user's .naga file. Every one needs a line number.
type NagaError struct {
	line    int
	message string
}

func (e *NagaError) Error() string { return fmt.Sprintf("error on line %d: %s", e.line, e.message) }

// The compiler stops at the first mistake by panicking. guard turns that back into an error.
func mistake(line int, format string, values ...any) {
	if len(values) > 0 {
		format = fmt.Sprintf(format, values...)
	}
	panic(&NagaError{line, format})
}

func guard(work func()) (err error) {
	defer func() {
		if problem := recover(); problem != nil {
			found, ok := problem.(*NagaError)
			if !ok {
				panic(problem)
			}
			err = found
		}
	}()
	work()
	return nil
}

type tokenKind uint8

const (
	tEnd tokenKind = iota
	tNum
	tStr
	tName
	tKeyword
	tSymbol
	tTag
	tAttr
	tTagEnd
	tWords
	tClose
	tOpen // text with values in it: an open, then every str and { value }, and then a shut
	tShut
)

// For a str, text is what's inside the quotes, with \n, \" etc. already swapped in
type Token struct {
	kind tokenKind
	text string
	line int
}

func isKeyword(word string) bool {
	switch word {
	case "import", "python", "js", "as", "server", "client", "fn", "let", "return", "if", "elif", "else", "while", "for",
		"in", "yield", "break", "continue", "try", "catch", "and", "or", "not", "true", "false", "null":
		return true
	}
	return false
}

// Habits from JavaScript, and what to write instead
var jsHabits = []struct{ text, fix string }{
	{"===", "use '==' instead of '==='."},
	{"!==", "use '!=' instead of '!=='."},
	{"&&", "use 'and' instead of '&&'."},
	{"||", "use 'or' instead of '||'."},
	{"++", "use '+= 1' instead of '++'."},
	{"=>", "Naga has no arrow functions. Make a fn, or a list like this: [x * 2 for x in numbers]."},
	{"/*", "comments start with #."},
}

const maxNumberLength = 300

func isDigit(c byte) bool { return c >= '0' && c <= '9' }
func isWord(c byte) bool {
	return c == '_' || isDigit(c) || c >= 'a' && c <= 'z' || c >= 'A' && c <= 'Z'
}

type lexer struct {
	source  string
	tokens  []Token
	i, line int
}

func (x *lexer) add(kind tokenKind, text string) {
	x.tokens = append(x.tokens, Token{kind, text, x.line})
}

func lex(source string) []Token {
	x := &lexer{source: source, tokens: make([]Token, 0, len(source)/4+1), line: 1}
	x.code(0)
	x.add(tEnd, "")
	return x.tokens
}

// Reads Naga code until the end of the file, or until the } that ends a value in a tag
func (x *lexer) code(depth int) {
	source, tokens, line, i := x.source, x.tokens, x.line, x.i
	first, braces := line, 0
	for i < len(source) {
		c := source[i]
		start := i
		switch {
		case c == ' ' || c == '\t' || c == '\r':
			i++
		case c == '\n':
			i++
			line++
		case c == '#':
			for i < len(source) && source[i] != '\n' {
				i++
			}
		case isDigit(c):
			for i < len(source) && isDigit(source[i]) {
				i++
			}
			if i+1 < len(source) && source[i] == '.' && isDigit(source[i+1]) {
				i++
				for i < len(source) && isDigit(source[i]) {
					i++
				}
			}
			if i < len(source) && isWord(source[i]) {
				if n := len(tokens); depth > 0 && (tokens[n-1].text == ":" || tokens[n-1].text == "." && tokens[n-2].text == ":") {
					mistake(line, "%s", formatHelp)
				}
				mistake(line, "a name can't start with a digit: '%s%c...'", source[start:i], source[i])
			}
			if i-start > maxNumberLength {
				mistake(line, "this number is too long")
			}
			tokens = append(tokens, Token{tNum, source[start:i], line})
		case isWord(c):
			for i < len(source) && isWord(source[i]) {
				i++
			}
			if i-start == 1 && (c == 'f' || c == 'F') && i < len(source) && (source[i] == '"' || source[i] == '\'') {
				x.tokens, x.line, x.i = tokens, line, i
				x.withValues(depth)
				tokens, line, i = x.tokens, x.line, x.i
				continue
			}
			kind := tName
			if isKeyword(source[start:i]) {
				kind = tKeyword
			}
			tokens = append(tokens, Token{kind, source[start:i], line})
		case c == '"' || c == '\'':
			text, end := lexString(source, i, line)
			tokens = append(tokens, Token{tStr, text, line})
			i = end
		case c == '`':
			x.tokens, x.line, x.i = tokens, line, i
			x.withValues(depth)
			tokens, line, i = x.tokens, x.line, x.i
		default:
			for _, habit := range jsHabits {
				if strings.HasPrefix(source[i:], habit.text) {
					mistake(line, "%s", habit.fix)
				}
			}
			// Two-character symbols come first, so >= is never read as > then =
			size := 0
			if i+1 < len(source) {
				switch source[i : i+2] {
				case "==", "!=", "<=", ">=", "+=", "-=", "*=", "/=", "//":
					size = 2
				}
			}
			if size == 0 && strings.IndexByte("-+*/%<>=(){}[],.:", c) >= 0 {
				size = 1
			}
			if size == 0 {
				switch c {
				case ';':
					mistake(line, "Naga has no semicolons. Start a new line instead.")
				case '?':
					mistake(line, "Naga has no '?'. Write it like this: 1 if ready else 2.")
				case '!':
					mistake(line, "use 'not' instead of '!'.")
				}
				character, _ := utf8.DecodeRuneInString(source[i:])
				mistake(line, "'%c' is not part of Naga.", character)
			}
			if c == '<' && size == 1 && i+1 < len(source) && isLetter(source[i+1]) {
				if x.tokens = tokens; x.startsValue() {
					x.line, x.i = line, i
					x.markup(depth)
					tokens, line, i = x.tokens, x.line, x.i
					continue
				}
			}
			i += size
			tokens = append(tokens, Token{tSymbol, source[start:i], line})
			if depth > 0 && c == '{' {
				braces++
			} else if depth > 0 && c == '}' {
				if braces--; braces < 0 {
					x.tokens, x.line, x.i = tokens, line, i
					return
				}
			}
		}
	}
	if depth > 0 {
		mistake(first, "this '{' is never closed. Add a '}'.")
	}
	x.tokens, x.line, x.i = tokens, line, i
}

const maxInside = 40

const formatHelp = "a value in text can't have a format after ':'. For fewer digits, write {round(x, 2)}."
const colourHelp = "\\[ starts a colour, like this: \\[red]text\\[\\red]. For a normal [, leave out the \\."
const badEscape = "\\%c is not allowed in text. Use \\\" \\\\ \\n or \\t."

// Reads f"text {value}" or `text ${value}`. x.i is where the quote is
func (x *lexer) withValues(depth int) {
	source, quote, first := x.source, x.source[x.i], x.line
	tick := quote == '`'
	if depth >= maxInside {
		mistake(first, "too many values inside each other. Split it up using let.")
	}
	x.add(tOpen, "text with values")
	x.i++
	// A colour can start before a value and stop after it, so the text is done as a whole, with \0 where the values go
	var raw []byte
	places, colours, escaped := []int{len(x.tokens)}, false, false
	x.add(tStr, "")
	for {
		if x.i >= len(source) || source[x.i] == '\n' && !tick ||
			source[x.i] == '\\' && (x.i+1 >= len(source) || source[x.i+1] == '\n') {
			mistake(first, "this text is never closed. Add a %c at the end.", quote)
		}
		c, next := source[x.i], byte(0)
		if x.i+1 < len(source) {
			next = source[x.i+1]
		}
		if c == quote {
			break
		}
		size := 1
		switch {
		case tick && c == '$' && next == '{' || !tick && c == '{' && next != '{':
			x.add(tSymbol, "{")
			x.i++
			if tick {
				x.i++
			}
			x.code(depth + 1)
			raw = append(raw, 0)
			places = append(places, len(x.tokens))
			x.add(tStr, "")
			continue
		case c == 0:
			mistake(x.line, "this text has a character that Naga can't read.")
		case c == '\\':
			size = 2
			if found := 0; next == '[' {
				if found = colourSize(source[x.i:]); found == 0 {
					mistake(x.line, "%s", colourHelp)
				}
				size, colours = found, true
			} else if strings.IndexByte("\"'\\nt", next) < 0 && !(tick && (next == '`' || next == '$')) {
				character, _ := utf8.DecodeRuneInString(source[x.i+1:])
				mistake(x.line, badEscape, character)
			}
			escaped = true
		case !tick && (c == '{' || c == '}' && next == '}'):
			x.i++
		case c == '\n':
			x.line++
		}
		raw = append(raw, source[x.i:x.i+size]...)
		x.i += size
	}
	x.i++
	whole := string(raw)
	if colours {
		whole = colour(whole, first, unescape)
	} else if escaped {
		whole = unescape(whole)
	}
	for i, piece := range strings.Split(whole, "\x00") {
		x.tokens[places[i]] = Token{tStr, piece, first}
	}
	x.add(tShut, "")
}

func lexString(source string, start, line int) (string, int) {
	quote := source[start]
	var out []byte
	escaped, colours := false, false
	from := start + 1
	for i := from; i < len(source) && source[i] != '\n'; i++ {
		c := source[i]
		if c == quote {
			if colours {
				return colour(source[start+1:i], line, unescape), i + 1
			}
			if !escaped {
				return source[from:i], i + 1
			}
			return string(append(out, source[from:i]...)), i + 1
		}
		if c != '\\' {
			continue
		}
		if i+1 >= len(source) || source[i+1] == '\n' {
			break
		}
		next := source[i+1]
		swap := next
		switch next {
		case 'n':
			swap = '\n'
		case 't':
			swap = '\t'
		case '"', '\'', '\\':
		case '[':
			size := colourSize(source[i:])
			if size == 0 {
				mistake(line, "%s", colourHelp)
			}
			colours = true
			i += size - 1
			continue
		default:
			character, _ := utf8.DecodeRuneInString(source[i+1:])
			mistake(line, badEscape, character)
		}
		escaped = true
		out = append(append(out, source[from:i]...), swap)
		i++
		from = i + 1
	}
	mistake(line, "this text is never closed. Add a %c at the end.", quote)
	return "", 0
}

func unescape(text string) string {
	return strings.NewReplacer(`\\`, `\`, `\"`, `"`, `\'`, "'", `\n`, "\n", `\t`, "\t", "\\`", "`", `\$`, "$").Replace(text)
}
