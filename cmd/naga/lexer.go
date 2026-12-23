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
	{"=>", "Naga has no arrow functions. Make a client fn or server fn instead."},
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
			kind := tName
			if isKeyword(source[start:i]) {
				kind = tKeyword
			}
			tokens = append(tokens, Token{kind, source[start:i], line})
		case c == '"' || c == '\'':
			text, end := lexString(source, i, line)
			tokens = append(tokens, Token{tStr, text, line})
			i = end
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
				case '`':
					mistake(line, "text needs \" or ' around it. Join pieces with +.")
				case ';':
					mistake(line, "Naga has no semicolons. Start a new line instead.")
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
				mistake(line, "%s", "\\[ starts a colour, like this: \\[red]text\\[\\red]. For a normal [, leave out the \\.")
			}
			colours = true
			i += size - 1
			continue
		default:
			character, _ := utf8.DecodeRuneInString(source[i+1:])
			mistake(line, "\\%c is not allowed in text. Use \\\" \\\\ \\n or \\t.", character)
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
	return strings.NewReplacer(`\\`, `\`, `\"`, `"`, `\'`, "'", `\n`, "\n", `\t`, "\t").Replace(text)
}
