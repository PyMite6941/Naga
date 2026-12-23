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

func lex(source string) []Token {
	tokens := make([]Token, 0, len(source)/4+1)
	line, i := 1, 0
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
			i += size
			tokens = append(tokens, Token{tSymbol, source[start:i], line})
		}
	}
	return append(tokens, Token{tEnd, "", line})
}

func lexString(source string, start, line int) (string, int) {
	quote := source[start]
	var out []byte
	escaped := false
	bad := ""
	from := start + 1
	for i := from; i < len(source) && source[i] != '\n'; i++ {
		c := source[i]
		if c == quote && bad == "" {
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
