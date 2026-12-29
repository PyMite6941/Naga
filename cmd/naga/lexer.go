// Stage 1: text -> tokens
package main

import (
	"strings"
	"unicode/utf8"
)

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
	tFormat // what's after the : in f"{x:.2f}"
)

// For a str, text is what's inside the quotes, with \n, \" etc. already swapped in
type Token struct {
	kind tokenKind
	text string
	line int
	at   int // its place, see problems.go
}

func isKeyword(word string) bool {
	switch word {
	case "import", "python", "js", "as", "server", "client", "func", "fn", "let", "return", "if", "elif", "else", "while", "for",
		"in", "yield", "break", "continue", "try", "catch", "and", "or", "not", "true", "false", "null":
		return true
	}
	return false
}

// Habits from JavaScript, what to say about them, and what the rest of the program is read with instead
var jsHabits = []struct {
	text, fix string
	kind      tokenKind
	instead   string
}{
	{"===", "use '==' instead of '==='.", tSymbol, "=="},
	{"!==", "use '!=' instead of '!=='.", tSymbol, "!="},
	{"&&", "use 'and' instead of '&&'.", tKeyword, "and"},
	{"||", "use 'or' instead of '||'.", tKeyword, "or"},
	{"++", "use '+= 1' instead of '++'.", tEnd, ""},
	{"/*", "comments start with #.", tEnd, ""},
}

const maxNumberLength = 300

func isDigit(c byte) bool { return c >= '0' && c <= '9' }
func isWord(c byte) bool {
	return c == '_' || isDigit(c) || c >= 'a' && c <= 'z' || c >= 'A' && c <= 'Z'
}

type lexer struct {
	source   string
	tokens   []Token
	i, line  int
	problems []*NagaError // the ones that didn't stop it
}

// Notes a mistake, and goes on
func (x *lexer) problem(at int, format string, values ...any) {
	x.problems = append(x.problems, problem(at, format, values...))
}

func (x *lexer) add(kind tokenKind, text string) {
	x.tokens = append(x.tokens, Token{kind, text, x.line, spot(x.line, x.i, max(len(text), 1))})
}

// Every token, or the first mistake
func lex(source string) []Token {
	tokens, problems := lexAll(source)
	if len(problems) > 0 {
		panic(problems[0].and(problems[1:]))
	}
	return tokens
}

// Goes on after a mistake where it can. No tokens means that it couldn't
func lexAll(source string) ([]Token, []*NagaError) {
	x := &lexer{source: source, tokens: make([]Token, 0, len(source)/4+1), line: 1}
	if err := guard(func() { x.code(0) }); err != nil {
		return nil, append(x.problems, err.(*NagaError))
	}
	x.add(tEnd, "")
	return x.tokens, x.problems
}

// Reads Naga code until the end of the file, or until the } that ends a value in a tag
func (x *lexer) code(depth int) {
	source, tokens, line, i := x.source, x.tokens, x.line, x.i
	first, braces := spot(line, max(i-1, 0), 1), 0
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
				from, digit := i, i
				for i < len(source) && isWord(source[i]) {
					i++
				}
				x.problem(spot(line, start, i-start), "a name can't start with a digit: '%s%c...'", source[start:from], source[digit])
			}
			if i-start > maxNumberLength {
				mistake(spot(line, start, i-start), "this number is too long")
			}
			tokens = append(tokens, Token{tNum, source[start:i], line, spot(line, start, i-start)})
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
			tokens = append(tokens, Token{kind, source[start:i], line, spot(line, start, i-start)})
		case c == '"' || c == '\'':
			text, end := "", 0
			if err := guard(func() { text, end = lexString(source, i, line) }); err != nil {
				// The rest of the line is left out, so the next lines can still be checked
				x.problems = append(x.problems, err.(*NagaError))
				for end = i; end < len(source) && source[end] != '\n'; end++ {
				}
			}
			tokens = append(tokens, Token{tStr, text, line, spot(line, i, end-i)})
			i = end
		case c == '`':
			x.tokens, x.line, x.i = tokens, line, i
			x.withValues(depth)
			tokens, line, i = x.tokens, x.line, x.i
		default:
			known := false
			for _, habit := range jsHabits {
				if strings.HasPrefix(source[i:], habit.text) {
					x.problem(spot(line, i, len(habit.text)), "%s", habit.fix)
					i, known = i+len(habit.text), true
					if habit.kind != tEnd {
						tokens = append(tokens, Token{habit.kind, habit.instead, line, spot(line, start, len(habit.text))})
					}
					break
				}
			}
			if known {
				continue
			}
			// Two-character symbols come first, so >= is never read as > then =
			size := 0
			if i+1 < len(source) {
				switch source[i : i+2] {
				case "==", "!=", "<=", ">=", "+=", "-=", "*=", "/=", "//", "=>", "**":
					size = 2
				}
			}
			if size == 0 && strings.IndexByte("-+*/%<>=(){}[],.:", c) >= 0 {
				size = 1
			}
			if size == 0 {
				character, width := utf8.DecodeRuneInString(source[i:])
				at := spot(line, i, width)
				switch c {
				case ';':
					x.problem(at, "Naga has no semicolons. Start a new line instead.")
				case '?':
					x.problem(at, "Naga has no '?'. Write it like this: 1 if ready else 2.")
				case '!':
					x.problem(at, "use 'not' instead of '!'.")
				default:
					x.problem(at, "'%c' is not part of Naga.", character)
				}
				i += width
				continue
			}
			if c == '<' && size == 1 && i+1 < len(source) && isLetter(source[i+1]) {
				if x.tokens = tokens; x.startsValue(line) {
					x.line, x.i = line, i
					x.markup(depth)
					tokens, line, i = x.tokens, x.line, x.i
					continue
				}
			}
			i += size
			tokens = append(tokens, Token{tSymbol, source[start:i], line, spot(line, start, size)})
			if depth == 0 || size > 1 {
				continue
			}
			switch c { // braces counts ( and [ too
			case '{', '(', '[':
				braces++
			case ')', ']':
				braces = max(braces-1, 0)
			case '}':
				if braces--; braces < 0 {
					x.tokens, x.line, x.i = tokens, line, i
					return
				}
			case ':':
				if braces == 0 {
					// {price:.2f} has a format, up to the }
					for i < len(source) && source[i] != '}' && source[i] != '\n' {
						i++
					}
					tokens[len(tokens)-1] = Token{tFormat, source[start+1 : i], line, spot(line, start, i-start)}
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

const colourHelp = "\\[ starts a colour, like this: \\[red]text\\[\\red]. For a normal [, leave out the \\."
const badEscape = "\\%c is not allowed in text. Use \\\" \\\\ \\n or \\t."

// Reads f"text {value}" or `text ${value}`. x.i is where the quote is
func (x *lexer) withValues(depth int) {
	source, quote, first := x.source, x.source[x.i], x.line
	opening := spot(x.line, x.i, 1)
	tick := quote == '`'
	if depth >= maxInside {
		mistake(opening, "too many values inside each other. Split it up using let.")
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
			mistake(opening, "this text is never closed. Add a %c at the end.", quote)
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
			mistake(spot(x.line, x.i, 1), "this text has a character that Naga can't read.")
		case c == '\\':
			size = 2
			if found := 0; next == '[' {
				if found = colourSize(source[x.i:]); found == 0 {
					mistake(spot(x.line, x.i, 2), "%s", colourHelp)
				}
				size, colours = found, true
			} else if strings.IndexByte("\"'\\nt", next) < 0 && !(tick && (next == '`' || next == '$')) {
				character, _ := utf8.DecodeRuneInString(source[x.i+1:])
				mistake(spot(x.line, x.i, 2), badEscape, character)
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
		whole = colour(whole, opening, unescape)
	} else if escaped {
		whole = unescape(whole)
	}
	for i, piece := range strings.Split(whole, "\x00") {
		x.tokens[places[i]] = Token{tStr, piece, first, opening}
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
				return colour(source[start+1:i], spot(line, start, i+1-start), unescape), i + 1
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
				mistake(spot(line, i, 2), "%s", colourHelp)
			}
			colours = true
			i += size - 1
			continue
		default:
			character, _ := utf8.DecodeRuneInString(source[i+1:])
			mistake(spot(line, i, 2), badEscape, character)
		}
		escaped = true
		out = append(append(out, source[from:i]...), swap)
		i++
		from = i + 1
	}
	mistake(spot(line, start, 1), "this text is never closed. Add a %c at the end.", quote)
	return "", 0
}

func unescape(text string) string {
	return strings.NewReplacer(`\\`, `\`, `\"`, `"`, `\'`, "'", `\n`, "\n", `\t`, "\t", "\\`", "`", `\$`, "$").Replace(text)
}
