// Formats, like .2f in f"{price:.2f}". See "Formats" in COMPILER.md
package main

import (
	"math"
	"strconv"
	"strings"
	"unicode/utf8"
)

type format struct {
	fill                      string
	align, kind               byte // 0 if it isn't there
	plus, zero, comma, digits bool
	width, amount             int
}

// Takes the text after the : apart. Without ok, it isn't a format
func readFormat(text string) (f format, ok bool) {
	f.fill, f.amount = " ", 6
	c, size := utf8.DecodeRuneInString(text)
	if size > 0 && size < len(text) && strings.IndexByte("<>^", text[size]) >= 0 && c != '{' && c != '}' {
		f.fill, f.align, text = text[:size], text[size], text[size+1:]
	} else if text != "" && strings.IndexByte("<>^", text[0]) >= 0 {
		f.align, text = text[0], text[1:]
	}
	take := func(c byte) bool {
		if text != "" && text[0] == c {
			text = text[1:]
			return true
		}
		return false
	}
	number := func(most int) (n, size int) {
		for size < len(text) && size < most && isDigit(text[size]) {
			n = n*10 + int(text[size]-'0')
			size++
		}
		text = text[size:]
		return n, size
	}
	f.plus = take('+')
	if f.zero = take('0'); f.zero && strings.HasPrefix(text, "0") {
		return f, false
	}
	f.width, _ = number(3)
	f.comma = take(',')
	if take('.') {
		size := 0
		if f.amount, size = number(2); size == 0 {
			return f, false
		}
		f.digits = true
	}
	for _, kind := range []byte("fd%") {
		if take(kind) {
			f.kind = kind
			break
		}
	}
	return f, text == ""
}

// Stops if it isn't a format that Naga knows
func checkFormat(token Token) {
	f, ok := readFormat(token.text)
	switch {
	case !ok || token.text == "":
		mistake(token.at, "':%s' isn't a format. Some that work: {x:.2f} for 2 digits, {x:,} for 1,000 and {x:>10} for a width of 10.", token.text)
	case f.digits && f.kind != 'f' && f.kind != '%':
		digits := strings.TrimSuffix(token.text[strings.LastIndexByte(token.text, '.')+1:], "d")
		mistake(token.at, "put an f at the end of ':%s', like this: {x:.%sf}.", token.text, digits)
	case f.digits && f.amount > 15:
		mistake(token.at, "a format can have 15 digits at most.")
	case f.zero && (f.comma || f.align != 0 || f.width == 0):
		mistake(token.at, "the 0 in ':%s' fills up a number to a width, like this: {x:05}. It can't be used with a comma or < > ^.", token.text)
	}
}

func formatted(th *Thread, v Value, text string) Value {
	if isPython(v) {
		return th.python("help", "_format", v, Value{p: text})
	}
	f, _ := readFormat(text)
	align, result := byte('<'), ""
	if v.p == nil {
		align = '>'
		x := math.Abs(v.n)
		fixed := func(x float64, digits int) string {
			if math.IsInf(x, 0) || math.IsNaN(x) {
				return numberText(x)
			}
			return strconv.FormatFloat(x, 'f', digits, 64)
		}
		switch f.kind {
		case 'd':
			if !whole(v) {
				fail("the format ':" + text + "' needs a whole number, but it got " + numberText(v.n))
			}
			result = fixed(x, 0)
		case 'f':
			result = fixed(x, f.amount)
		case '%':
			result = fixed(x*100, f.amount)
		default:
			result = numberText(x)
		}
		if f.comma && strings.Trim(result, "0123456789.") == "" {
			whole, rest, _ := strings.Cut(result, ".")
			grouped := ""
			for len(whole) > 3 {
				grouped = "," + whole[len(whole)-3:] + grouped
				whole = whole[:len(whole)-3]
			}
			if rest != "" {
				rest = "." + rest
			}
			result = whole + grouped + rest
		}
		if f.kind == '%' {
			result += "%"
		}
		sign := ""
		if v.n < 0 && strings.ContainsAny(result, "123456789I") {
			sign = "-"
		} else if f.plus {
			sign = "+"
		}
		if f.zero {
			sign += strings.Repeat("0", max(f.width-len(sign)-len(result), 0))
		}
		result = sign + result
	} else if result = str(th, v); f.plus || f.zero || f.comma || f.kind != 0 {
		fail("the format ':" + text + "' needs a number, but it got " + kindName(th, v))
	}
	if f.align != 0 {
		align = f.align
	}
	missing := max(f.width-utf8.RuneCountInString(result), 0)
	before := map[byte]int{'<': 0, '>': missing, '^': missing / 2}[align]
	return Value{p: strings.Repeat(f.fill, before) + result + strings.Repeat(f.fill, missing-before)}
}
