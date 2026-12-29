// What a program that's running says when something goes wrong: where it was, how it got there, and what was in the variables
package main

import (
	"os"
	"strconv"
	"strings"
)

// call is one function that was running
type call struct {
	fn     *Func
	at     int
	values []Value
}

// The most calls that are remembered. A function that calls itself could have thousands
const mostCalls = 12

// Remembers every function that's running, the newest one first
func (th *Thread) trace(from int) (calls []call) {
	for i := th.depth - 1; i >= from && len(calls) < mostCalls; i-- {
		f := th.frames[i]
		if f.at == 0 || f.fn == nil { // it didn't start yet, or it's one of Naga's own
			continue
		}
		one := call{fn: f.fn, at: f.at}
		if len(calls) < 2 {
			one.values = append([]Value{}, f.v...)
		}
		if last := len(calls) - 1; last > 0 && calls[last].fn == one.fn && calls[last].at == one.at {
			continue // a function that calls itself
		}
		calls = append(calls, one)
	}
	return
}

// Crash is a mistake while the program was running
type Crash struct{ plain, full string }

func (c *Crash) Error() string { return c.plain }
func (c *Crash) show() string  { return c.full }

// Explains a mistake that attempt found. title is what comes in front of it
func (p *Program) explain(th *Thread, title, message string) *Crash {
	crash := &Crash{plain: title + ": " + message}
	crash.full = crash.plain
	if os.Getenv("NAGA_ERRORS") == "short" || th.failure == nil || th.failure.message != message {
		return crash
	}
	var calls []call
	for _, one := range th.failure.calls {
		// The inside of a library doesn't help anyone who only uses it, unless it's their own
		if text, found := p.sourceOf(one.fn.file); found && sizeOf(one.at) > 0 && startAt(one.at) < len(text) {
			calls = append(calls, one)
		}
	}
	if len(calls) == 0 {
		return crash
	}
	first := calls[0]
	source, _ := p.sourceOf(first.fn.file)
	d := &drawing{source: source, margin: len(strconv.Itoa(lineOf(first.at))) + 1}
	d.line(red, title, normal, bold, ": ", message, normal)
	d.line(strings.Repeat(" ", d.margin-1), blue, "--> ", normal, p.position(first))
	d.line(d.bar(""))
	d.places(first.at, "", red, nil)
	d.line(d.bar(""))
	if p.values {
		for _, line := range p.valuesAt(d, first) {
			d.line(strings.Repeat(" ", d.margin), " ", cyan, line[0], normal, " = ", line[1])
		}
	}
	for i, one := range calls[1:] {
		word := "called from "
		if i > 0 {
			word = "       from "
		}
		source, _ := p.sourceOf(one.fn.file)
		text, _ := (&drawing{source: source}).lineAt(one.at)
		d.line(strings.Repeat(" ", d.margin), " ", cyan, word, normal, p.position(one), "  ", window(clean(strings.TrimSpace(text)), 0))
	}
	crash.full = strings.TrimSuffix(d.out.String(), "\n")
	return crash
}

func (p *Program) sourceOf(file string) (text string, found bool) {
	if file == "" {
		return p.source, p.source != ""
	}
	text, found = p.linker.sources[file]
	return
}

func (p *Program) position(one call) string {
	name := p.name
	if one.fn.file != "" {
		name = one.fn.file
	}
	name += ":" + strconv.Itoa(lineOf(one.at))
	switch what := short(one.fn.name); {
	case what == "":
		return name
	case strings.HasPrefix(one.fn.name, "test."):
		return name
	case strings.HasPrefix(one.fn.name, "every."):
		return name + ", in every"
	default:
		return name + ", in " + what
	}
}

var (
	words   = lazily(`[\pL_][\pL\pN_]*`)
	secrets = lazily(`(?i)passw|secret|token|key|^pin$|code$`)
)

// The variables on the line that went wrong, and what's in them
func (p *Program) valuesAt(d *drawing, one call) (found [][2]string) {
	text, from := d.lineAt(one.at)
	spot := startAt(one.at) - from
	said := map[string]bool{}
	before := ""
	for _, where := range words().FindAllStringIndex(text, -1) {
		name := text[where[0]:where[1]]
		older := before
		before = name
		slot, known := one.fn.names[name]
		var value Value
		if known && slot < len(one.values) {
			value = one.values[slot]
		} else if global := p.globals[name]; global != nil && one.fn.file == "" && !isPython(global.v) {
			value = global.v
		} else {
			continue
		}
		if said[name] || older == "let" || older == "for" && where[0] > spot {
			continue
		}
		if where[0] > 0 && text[where[0]-1] == '.' || strings.HasPrefix(strings.TrimLeft(text[where[1]:], " "), "= ") {
			continue // the name of something inside an object, or one that's only getting its value now
		}
		if after := strings.Index(text[where[1]:], "for "+name); after >= 0 && where[1]+after < spot {
			continue // a list like [f(x) for x in y] that didn't get to its first x
		}
		said[name] = true
		what := brief(value, 0)
		if secrets().MatchString(name) {
			what = "(hidden, because it could be a secret)"
		}
		found = append(found, [2]string{name, what})
	}
	return
}

// A value in a few words. It never runs any code, because that could go wrong too
func brief(v Value, depth int) string {
	const most = 60
	inside := func(size int, opening, closing string, one func(i int) string) string {
		if size > 0 && depth > 1 {
			return opening + "..." + closing
		}
		out := opening
		for i := range size {
			if i > 0 {
				out += ", "
			}
			if len(out) > most {
				return out + "..." + closing
			}
			out += one(i)
		}
		return out + closing
	}
	switch x := v.p.(type) {
	case nil:
		return strconv.FormatFloat(v.n, 'g', 15, 64)
	case boolKind:
		return strconv.FormatBool(v.n != 0)
	case nullKind:
		return "null"
	case string:
		letters := []rune(x)
		if len(letters) > most {
			return strconv.Quote(string(letters[:most])) + "... (" + strconv.Itoa(len(letters)) + " characters)"
		}
		return strconv.Quote(x)
	case *List:
		text := inside(len(x.items), "[", "]", func(i int) string { return brief(x.items[i], depth+1) })
		if len(x.items) > 5 && depth == 0 {
			text += " (" + strconv.Itoa(len(x.items)) + " items)"
		}
		return text
	case *Dict:
		return inside(len(x.keys), "{", "}", func(i int) string {
			value := brief(x.values[i], depth+1)
			if secrets().MatchString(x.keys[i]) {
				value = "(hidden)"
			}
			return brief(text(x.keys[i]), 0) + ": " + value
		})
	case *Set:
		return inside(len(x.items), "{", "}", func(i int) string { return brief(x.items[i], depth+1) })
	case *Object:
		return inside(len(x.fields), x.class.name+"(", ")", func(i int) string {
			value := brief(x.fields[i], depth+1)
			if secrets().MatchString(x.class.fields[i]) {
				value = "(hidden)"
			}
			return x.class.fields[i] + ": " + value
		})
	case *Func:
		return "a func"
	}
	return "something from Python"
}

// How a mistake looks in the terminal. short is for programs that read it
func shown(err error) string { return shownOn(os.Stderr, err) }

func shownOn(out *os.File, err error) string {
	if one, ok := err.(interface{ show() string }); ok && os.Getenv("NAGA_ERRORS") != "short" {
		return painted(out, one.show())
	}
	return painted(out, err.Error())
}

// Prints what went wrong while the program goes on
func (p *Program) complain(th *Thread, title, message string) {
	os.Stderr.WriteString(shown(p.explain(th, title, message)) + "\n")
}
