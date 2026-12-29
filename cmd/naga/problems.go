// Everything about mistakes: where they are, what else to say about them, and how they're shown
package main

import (
	"encoding/json"
	"fmt"
	"os"
	"regexp"
	"slices"
	"sort"
	"strconv"
	"strings"
	"sync"
	"unicode"
	"unicode/utf8"
)

// A place is a line, where the text starts in the file, and how long it is, all in one number. So it can be used
// everywhere a line can, and it costs nothing. A plain line number is a place too, without the exact spot
const lineBits, startBits, sizeBits = 20, 28, 15

func spot(line, start, size int) int {
	return min(line, 1<<lineBits-1) | min(start, 1<<startBits-1)<<lineBits | min(size, 1<<sizeBits-1)<<(lineBits+startBits)
}
func lineOf(place int) int  { return place & (1<<lineBits - 1) }
func startAt(place int) int { return place >> lineBits & (1<<startBits - 1) }
func sizeOf(place int) int  { return place >> (lineBits + startBits) }

// The better place, unless it's on another line. The line of a mistake never changes, because both versions of Naga say the same one
func near(place, better int) int {
	if lineOf(place) == lineOf(better) && sizeOf(better) > 0 {
		return better
	}
	return place
}

// From the start of one place to the end of another, on the line of the one in the middle
func span(from, middle, to int) int {
	start := min(startAt(from), startAt(middle))
	end := max(startAt(middle)+sizeOf(middle), startAt(to)+sizeOf(to))
	return spot(lineOf(middle), start, end-start)
}

// NagaError is a mistake in the user's .naga file
type NagaError struct {
	at      int
	message string
	warning bool
	notes   []note       // other places that have to do with it
	guess   string       // a name that was probably meant
	word    string       // a word at the start of the line that looks like a misspelled Naga word
	fix     *fix         // what to write instead
	inner   *NagaError   // the mistake inside a library
	library string       // the file of that library
	source  string       // and what's in it
	more    []*NagaError // the ones after this one
}

type note struct {
	at   int
	text string
}

// fix changes the text at a place. sure means that naga fix can do it
type fix struct {
	at   int
	text string
	sure bool
}

func (e *NagaError) Error() string {
	return fmt.Sprintf("error on line %d: %s", lineOf(e.at), e.message)
}

func (e *NagaError) and(more []*NagaError) *NagaError {
	e.more = append(e.more, more...)
	return e
}

func (e *NagaError) note(at int, text string) *NagaError {
	e.notes = append(e.notes, note{at, text})
	return e
}

// Points at something the program made. What's in a library has places of another file
func (e *NagaError) noteIn(item *Item, text string) *NagaError {
	if item.file != "" {
		return e
	}
	return e.note(item.line, text)
}

func (e *NagaError) stop() { panic(e) }

func problem(at int, format string, values ...any) *NagaError {
	if len(values) > 0 {
		format = fmt.Sprintf(format, values...)
	}
	return &NagaError{at: at, message: format}
}

// mistake stops this part of the compiler by panicking. guard turns that back into an error
func mistake(at int, format string, values ...any) { panic(problem(at, format, values...)) }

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

func (item *Item) parameterAt(i int) int {
	if i < len(item.at) {
		return item.at[i]
	}
	return item.line
}

// Did you mean...?

// How many letters have to be added, removed, changed or swapped
func distance(a, b string) int {
	x, y := []rune(a), []rune(b)
	older, last := make([]int, len(y)+1), make([]int, len(y)+1)
	for j := range last {
		last[j] = j
	}
	for i := range x {
		now := make([]int, len(y)+1)
		now[0] = i + 1
		for j := range y {
			cost := 1
			if x[i] == y[j] {
				cost = 0
			}
			now[j+1] = min(last[j+1]+1, now[j]+1, last[j]+cost)
			if i > 0 && j > 0 && x[i] == y[j-1] && x[i-1] == y[j] {
				now[j+1] = min(now[j+1], older[j-1]+1)
			}
		}
		older, last = last, now
	}
	return last[len(y)]
}

// The name that's the most like word, or nothing if none of them is close
func closest(word string, names []string) string {
	limit := 0
	if n := utf8.RuneCountInString(word); n > 5 {
		limit = 2
	} else if n > 2 {
		limit = 1
	}
	plain := func(name string) string { return strings.ToLower(strings.ReplaceAll(name, "_", "")) }
	best, found := limit+1, ""
	names = slices.Clone(names)
	sort.Strings(names)
	for _, name := range names {
		if name == word || strings.ContainsAny(name, ". ") {
			continue
		}
		far := distance(word, name)
		if plain(name) == plain(word) {
			far = 0
		}
		if far < best {
			best, found = far, name
		}
	}
	return found
}

var statementWords = []string{"let", "func", "return", "if", "elif", "else", "while", "for", "break", "continue", "try", "catch", "yield", "import"}
var valueWords = []string{"true", "false", "null", "not"}

// For a line that starts with something like whle or retrun
func (e *NagaError) misspelled(from Token) {
	if word := closest(from.text, statementWords); word != "" {
		e.word = from.text
		e.guess = word
		e.fix = &fix{at: from.at, text: word}
	}
}

// A name that doesn't exist. Each one is only said once
func (c *Checker) noName(name string, at int, format string, values ...any) {
	if c.missing[name] {
		panic(quiet)
	}
	c.missing[name] = true
	known := append(slices.Clone(statementWords), valueWords...)
	for _, scope := range c.scopes {
		for name := range scope {
			known = append(known, name)
		}
	}
	for name, item := range c.top {
		if item.side == c.side || item.side == "both" || item.side == "" || item.isLive() || item.kind == iFn && c.side == "client" {
			known = append(known, name)
		}
	}
	for _, item := range c.made {
		if item.side == c.side {
			known = append(known, item.name)
		}
	}
	for name := range builtins {
		known = append(known, strings.TrimPrefix(name, "."))
	}
	known = slices.DeleteFunc(known, func(name string) bool { return starts[name] != "" || name == "parts" })
	found := problem(at, format, values...)
	found.guess = closest(name, known)
	if rule := builtins[found.guess]; rule.sides != "" && rule.sides != "both" && rule.sides != c.side {
		found.guess = map[string]string{"print": "show", "show": "print"}[found.guess]
	}
	if found.guess != "" {
		found.fix = &fix{at: at, text: found.guess}
	} else if !strings.Contains(format, "Create it first") {
		// Something with this name on the other side explains a lot
		if item := c.top[name]; item != nil {
			found.noteIn(item, "made here")
		}
	}
	found.stop()
}

// Finds a } that isn't lined up with the line of its {, because that's usually next to the one that's missing
func explainBraces(tokens []Token, problems []*NagaError) {
	i := slices.IndexFunc(problems, func(e *NagaError) bool {
		return e.message == neverClosed || strings.HasPrefix(e.message, "a func can't be in here")
	})
	if i < 0 {
		return
	}
	wrong := problems[i]
	type open struct{ at, indent int }
	var opened []open
	starts := map[int]int{} // line -> where its first token starts
	for _, token := range tokens {
		if _, found := starts[token.line]; !found {
			starts[token.line] = startAt(token.at)
		}
	}
	for i, token := range tokens {
		if token.kind != tSymbol || token.text != "{" && token.text != "}" {
			continue
		}
		first := i == 0 || tokens[i-1].line < token.line
		indent := starts[token.line]
		if token.text == "{" {
			opened = append(opened, open{token.at, indent})
		} else if len(opened) > 0 {
			last := opened[len(opened)-1]
			opened = opened[:len(opened)-1]
			if first && token.line > lineOf(last.at) && (wrong.message == neverClosed || token.line < lineOf(wrong.at)) {
				wrong.pairs(last.at, token.at)
			}
		}
	}
}

// Remembers a { and its }, until the source is there to compare how far they're from the left
func (e *NagaError) pairs(opening, closing int) {
	e.notes = append(e.notes, note{opening, "\x00"}, note{closing, "\x00"})
}

// Report is what's shown: the mistakes in one file
type Report struct {
	name, source string
	list         []*NagaError
}

func newReport(name, source string, err *NagaError) *Report {
	r := &Report{name: name, source: source}
	for _, e := range append([]*NagaError{err}, err.more...) {
		e.complete(source)
		r.list = append(r.list, e)
	}
	return r
}

// The plain text of the first one, for the shell, the tests and a program without a terminal
func (r *Report) Error() string { return r.list[0].Error() }

func (r *Report) sorted() []*NagaError {
	list := slices.Clone(r.list)
	sort.SliceStable(list, func(i, j int) bool {
		a, b := list[i].at, list[j].at
		return lineOf(a) < lineOf(b) || lineOf(a) == lineOf(b) && startAt(a) < startAt(b)
	})
	return list
}

// Made when they're needed, so a program without mistakes starts sooner
func lazily(pattern string) func() *regexp.Regexp {
	return sync.OnceValue(func() *regexp.Regexp { return regexp.MustCompile(pattern) })
}

var (
	useInstead  = lazily(`^use '([^']+)' instead of '([^']+)'`)
	useWord     = lazily(`^'(\w+)' doesn't exist in Naga\. Use (\w+)\.$`)
	useHere     = lazily(`^'(\w+)' doesn't work in .*Use (\w+)\(x\) here\.$`)
	createFirst = lazily(`^'(\w+)' doesn't exist here\. Create it first`)
	notMain     = lazily(`^a program doesn't start in main\. Call it (\w+)`)
	mainWords   = lazily(`((server|client)\s+)?(func|fn)\s+main\b`)
	wantedFound = lazily(`^expected (.+?), but found (.+)\.$`)
	needsAmount = lazily(`needs .*, but (?:got|this button gives it) (\d+)`)
	leaveOut    = lazily(`so leave out '(\w+)'`)
	doesntHave  = lazily(`^'[^']+' doesn't have '(\w+)'\. (?:It has:? (.+)\.$)?`)
)

// Works out the fix, from the message and the source
func (e *NagaError) complete(source string) {
	if e.inner != nil {
		return
	}
	start, size := startAt(e.at), sizeOf(e.at)
	text := ""
	if size > 0 && start+size <= len(source) {
		text = source[start : start+size]
	}
	e.comparePairs(source)
	if e.fix != nil || text == "" {
		return
	}
	instead := func(new string) { e.fix = &fix{e.at, new, true} }
	if found := useInstead().FindStringSubmatch(e.message); found != nil && strings.HasPrefix(text, found[2]) {
		new := found[1]
		switch found[2] {
		case "++":
			new = " += 1"
		case "!":
			new = "not "
		}
		e.fix = &fix{spot(lineOf(e.at), start, len(found[2])), new, true}
	} else if found := useWord().FindStringSubmatch(e.message); found != nil && text == found[1] {
		instead(found[2])
	} else if found := useHere().FindStringSubmatch(e.message); found != nil && strings.HasPrefix(text, found[1]) {
		e.fix = &fix{spot(lineOf(e.at), start, len(found[1])), found[2], true}
	} else if createFirst().MatchString(e.message) {
		e.fix = &fix{spot(lineOf(e.at), start, 0), "let ", true}
	} else if found := leaveOut().FindStringSubmatch(e.message); found != nil && text == found[1] {
		end := start + size
		for end < len(source) && source[end] == ' ' {
			end++
		}
		e.fix = &fix{spot(lineOf(e.at), start, end-start), "", true}
	} else if found := notMain().FindStringSubmatch(e.message); found != nil {
		from := strings.LastIndexByte(source[:start], '\n') + 1
		if old := mainWords().FindStringIndex(source[from : start+size]); old != nil {
			e.fix = &fix{spot(lineOf(e.at), from+old[0], old[1]-old[0]), "func " + found[1], true}
		}
	} else if found := doesntHave().FindStringSubmatch(e.message); found != nil && found[2] != "" {
		if e.guess = closest(found[1], strings.Split(found[2], ", ")); e.guess != "" {
			if i := strings.LastIndex(text, found[1]); i >= 0 {
				e.fix = &fix{at: spot(lineOf(e.at), start+i, len(found[1])), text: e.guess}
			}
		}
	} else if strings.HasPrefix(e.message, "Naga has no semicolons") {
		instead("")
	} else if strings.HasPrefix(e.message, "comments start with #") && (text == "//") {
		instead("#")
	} else if strings.HasPrefix(e.message, "dictionary keys need quotes") && isLetter(text[0]) {
		instead(strconv.Quote(text))
	} else if strings.Contains(e.message, "is a file of yours, not a library") {
		// import naga shapes -> import "shapes.naga" as shapes
		if words := strings.Fields(text); len(words) > 2 {
			instead(`import "` + words[2] + `.naga" as ` + words[len(words)-1])
		}
	} else if e.message == "expected '{' to start a block, but found '='." {
		instead("==")
	}
}

func (e *NagaError) comparePairs(source string) {
	var kept []note
	for i := 0; i < len(e.notes); i++ {
		if e.notes[i].text != "\x00" {
			kept = append(kept, e.notes[i])
			continue
		}
		opening, closing := e.notes[i].at, e.notes[i+1].at
		i++
		if len(kept) == 0 && indentAt(source, startAt(opening)) != indentAt(source, startAt(closing)) {
			kept = append(kept, note{opening, "this one is closed"}, note{closing, "here, but they aren't lined up. Is a } missing in between?"})
		}
	}
	e.notes = kept
}

func indentAt(source string, at int) string {
	line := source[strings.LastIndexByte(source[:min(at, len(source))], '\n')+1:]
	return line[:len(line)-len(strings.TrimLeft(line, " \t"))]
}

// Splits "what's wrong. How to fix it." in two
func (e *NagaError) parts() (what, help string) {
	message := strings.TrimSuffix(e.message, ".")
	for i := 0; i+2 < len(message); i++ {
		if message[i] == '\n' {
			return strings.TrimSuffix(message[:i], "."), message[i+1:]
		}
		if (message[i] == '.' || message[i] == '?') && message[i+1] == ' ' && unicode.IsUpper(rune(message[i+2])) {
			return strings.TrimSuffix(message[:i+1], "."), message[i+2:]
		}
	}
	return message, ""
}

// Showing

const (
	red, yellow, blue, cyan, bold, normal = "\x1b[1;31m", "\x1b[1;33m", "\x1b[1;34m", "\x1b[1;36m", "\x1b[1m", "\x1b[0m"
	mostShown                             = 20
)

// How wide a character is in a terminal
func wide(c rune) int {
	switch {
	case unicode.Is(unicode.Mn, c) || c == 0x200d || c >= 0xfe00 && c <= 0xfe0f:
		return 0
	case c == '\t':
		return 4
	case c >= 0x1100 && c <= 0x115f, c >= 0x2e80 && c <= 0xa4cf, c >= 0xac00 && c <= 0xd7a3, c >= 0xf900 && c <= 0xfaff,
		c >= 0xfe30 && c <= 0xfe6f, c >= 0xff00 && c <= 0xff60, c >= 0xffe0 && c <= 0xffe6, c >= 0x1f300 && c <= 0x1faff, c >= 0x20000 && c <= 0x3fffd:
		return 2
	}
	return 1
}

func widthOf(text string) (width int) {
	for _, c := range text {
		width += wide(c)
	}
	return
}

// A control character in a file could change what the terminal shows
func clean(text string) string {
	return strings.Map(func(c rune) rune {
		if c < ' ' || c >= 0x7f && c < 0xa0 || c >= 0x202a && c <= 0x202e || c >= 0x2066 && c <= 0x2069 {
			return '?'
		}
		return c
	}, strings.ReplaceAll(text, "\t", "    "))
}

type drawing struct {
	out    strings.Builder
	source string
	margin int
}

func (d *drawing) line(parts ...string) {
	d.out.WriteString(strings.TrimRight(strings.Join(parts, ""), " "))
	d.out.WriteByte('\n')
}

func (d *drawing) bar(number string) string {
	return blue + strings.Repeat(" ", d.margin-len(number)) + number + " |" + normal + " "
}

// Cuts source into the line of a place. from is where the line starts in the file
func (d *drawing) lineAt(at int) (text string, from int) {
	start := startAt(at)
	if sizeOf(at) == 0 && start == 0 { // only the line is known
		for range lineOf(at) - 1 {
			next := strings.IndexByte(d.source[from:], '\n')
			if next < 0 {
				break
			}
			from += next + 1
		}
	} else {
		from = strings.LastIndexByte(d.source[:min(start, len(d.source))], '\n') + 1
	}
	text, _, _ = strings.Cut(d.source[from:], "\n")
	return text, from
}

// Where the marks under a line go: how many columns to skip, and how many marks
func (d *drawing) marks(at int, text string, from int) (skip, size int) {
	start := startAt(at) - from
	end := start + sizeOf(at)
	if sizeOf(at) == 0 && startAt(at) == 0 {
		start, end = len(text)-len(strings.TrimLeft(text, " \t")), len(strings.TrimRight(text, " \t"))
	}
	start = max(0, min(start, len(text)))
	end = max(start, min(end, len(text)))
	return widthOf(text[:start]), max(1, widthOf(text[start:end]))
}

const mostWidth = 110

// Draws the lines with these places, with marks under them
func (d *drawing) places(main int, label, colour string, notes []note) {
	type mark struct {
		at     int
		label  string
		colour string
		symbol string
	}
	all := []mark{{main, label, colour, "^"}}
	for _, n := range notes {
		all = append(all, mark{n.at, n.text, blue, "-"})
	}
	sort.SliceStable(all, func(i, j int) bool { return lineOf(all[i].at) < lineOf(all[j].at) })
	last := 0
	for _, m := range all {
		text, from := d.lineAt(m.at)
		skip, size := d.marks(m.at, text, from)
		cut := 0
		if widthOf(text) > mostWidth && skip+size > mostWidth-20 {
			cut = max(0, skip-40)
		}
		if line := lineOf(m.at); line != last {
			if last != 0 && line > last+1 {
				d.line(blue, "...", normal)
			}
			d.line(d.bar(strconv.Itoa(line)), window(clean(text), cut))
			last = line
		}
		if cut > 0 {
			skip -= cut - 1
		}
		size = min(size, max(1, mostWidth-skip))
		d.line(d.bar(""), strings.Repeat(" ", skip), m.colour, strings.TrimSpace(strings.Repeat(m.symbol, size)+" "+m.label), normal)
	}
}

func window(text string, cut int) string {
	if widthOf(text) <= mostWidth {
		return text
	}
	var out strings.Builder
	at := 0
	if cut > 0 {
		out.WriteString("…")
	}
	for _, c := range text {
		if at += wide(c); at > cut && at <= cut+mostWidth {
			out.WriteRune(c)
		}
	}
	if at > cut+mostWidth {
		out.WriteString("…")
	}
	return out.String()
}

func (d *drawing) help(text string) {
	for i, line := range strings.Split(text, "\n") {
		word := "help: "
		if i > 0 {
			word = "      "
		}
		d.line(strings.Repeat(" ", d.margin), " ", cyan, word, normal, line)
	}
}

// Shows one mistake
func (r *Report) draw(e *NagaError) string {
	d := &drawing{source: r.source}
	deepest := lineOf(e.at)
	for _, n := range e.notes {
		deepest = max(deepest, lineOf(n.at))
	}
	d.margin = len(strconv.Itoa(deepest)) + 1
	word, colour := "error", red
	if e.warning {
		word, colour = "warning", yellow
	}
	what, help := e.parts()
	if e.inner != nil {
		what, help = "there's a mistake in "+e.library+", which this program imports", ""
	}
	if e.word != "" {
		what, help = "'"+e.word+"' isn't a Naga word", ""
	}
	code := ""
	if about := explanationOf(e); about != nil && !e.warning {
		code = "[" + about.code + "]"
	}
	d.line(colour, word, code, normal, bold, ": ", what, normal)
	column := 1
	if text, from := d.lineAt(e.at); true {
		start := startAt(e.at) - from
		if sizeOf(e.at) == 0 && startAt(e.at) == 0 {
			start = len(text) - len(strings.TrimLeft(text, " \t"))
		}
		column += utf8.RuneCountInString(text[:max(0, min(start, len(text)))])
	}
	d.line(strings.Repeat(" ", d.margin-1), blue, "--> ", normal, r.name, ":", strconv.Itoa(lineOf(e.at)), ":", strconv.Itoa(column))
	d.line(d.bar(""))
	main := e.at
	if e.word != "" {
		main = e.fix.at
	}
	d.places(main, e.label(), colour, e.notes)
	d.line(d.bar(""))
	if e.guess != "" && strings.HasPrefix(help, "Check the spelling") {
		help = ""
	}
	if help != "" {
		d.help(strings.ToLower(help[:1]) + help[1:])
	}
	if e.fix != nil {
		r.drawFix(d, e.fix)
	}
	text := d.out.String()
	if e.inner != nil {
		inside := &Report{name: e.library, source: e.source}
		for _, one := range append([]*NagaError{e.inner}, e.inner.more...) {
			one.complete(inside.source)
			text += "\n" + inside.draw(one)
		}
	}
	return text
}

// The words next to the marks
func (e *NagaError) label() string {
	if e.guess != "" {
		return "did you mean '" + e.guess + "'?"
	}
	if found := wantedFound().FindStringSubmatch(e.message); found != nil {
		return "expected " + found[1]
	}
	if found := needsAmount().FindStringSubmatch(e.message); found != nil {
		return "this gives it " + found[1]
	}
	if strings.Contains(e.message, "is never closed") {
		return "it starts here"
	}
	return ""
}

// Shows the line as it should be
func (r *Report) drawFix(d *drawing, f *fix) {
	text, from := d.lineAt(spot(lineOf(f.at), max(startAt(f.at), 1), max(sizeOf(f.at), 1)))
	start := startAt(f.at) - from
	if start < 0 || start+sizeOf(f.at) > len(text) || widthOf(text) > mostWidth {
		return
	}
	d.line(strings.Repeat(" ", d.margin), " ", cyan, "fix: ", normal, "write it like this")
	d.line(d.bar(strconv.Itoa(lineOf(f.at))), clean(text[:start]), "\x1b[32m", f.text, normal, clean(text[start+sizeOf(f.at):]))
	if f.text != "" {
		spaces := len(f.text) - len(strings.TrimLeft(f.text, " "))
		d.line(d.bar(""), strings.Repeat(" ", widthOf(text[:start])+spaces), "\x1b[32m", strings.Repeat("~", widthOf(strings.TrimSpace(f.text))), normal)
	}
}

// Shows all of them
func (r *Report) show() string {
	var out []string
	list := r.sorted()
	errors, warnings, fixes := 0, 0, 0
	codes := []string{}
	for i, e := range list {
		if e.warning {
			warnings++
		} else {
			errors++
		}
		if e.fix != nil && e.fix.sure {
			fixes++
		}
		if about := explanationOf(e); about != nil && !e.warning && i < mostShown && !slices.Contains(codes, about.code) {
			codes = append(codes, about.code)
		}
		if i < mostShown {
			out = append(out, r.draw(e))
		}
	}
	total := count(errors, "error")
	if errors == 0 {
		total = count(warnings, "warning")
	} else if warnings > 0 {
		total += " and " + count(warnings, "warning")
	}
	last := bold + r.name + " has " + total + "." + normal
	if len(list) > mostShown {
		last += fmt.Sprintf(" These are the first %d.", mostShown)
	}
	if fixes > 0 {
		them := "it"
		if fixes > 1 || len(list) > 1 {
			them = fmt.Sprintf("%d of them", fixes)
		}
		last += "\nTo fix " + them + ": naga fix " + r.name
	}
	if len(codes) > 0 {
		last += "\nTo learn more: naga explain " + codes[0]
	}
	return strings.Join(append(out, last), "\n")
}

// For editors: one object for each mistake
func (r *Report) json() string {
	type where struct {
		Line    int    `json:"line"`
		Column  int    `json:"column"`
		Length  int    `json:"length"`
		Message string `json:"message,omitempty"`
	}
	type change struct {
		where
		Text string `json:"text"`
		Sure bool   `json:"sure"`
	}
	type entry struct {
		where
		File  string  `json:"file"`
		Kind  string  `json:"kind"`
		Code  string  `json:"code,omitempty"`
		Notes []where `json:"notes,omitempty"`
		Fix   *change `json:"fix,omitempty"`
	}
	d := &drawing{source: r.source}
	find := func(at int, message string) where {
		text, from := d.lineAt(at)
		start := max(0, min(startAt(at)-from, len(text)))
		end := max(start, min(start+sizeOf(at), len(text)))
		return where{lineOf(at), utf8.RuneCountInString(text[:start]) + 1, utf8.RuneCountInString(text[start:end]), message}
	}
	entries := []entry{}
	for _, e := range r.sorted() {
		one := entry{where: find(e.at, e.message), File: r.name, Kind: "error"}
		if about := explanationOf(e); e.warning {
			one.Kind = "warning"
		} else if about != nil {
			one.Code = about.code
		}
		for _, n := range e.notes {
			one.Notes = append(one.Notes, find(n.at, n.text))
		}
		if e.fix != nil {
			at := find(spot(lineOf(e.fix.at), startAt(e.fix.at), max(sizeOf(e.fix.at), 1)), "")
			if sizeOf(e.fix.at) == 0 {
				at.Length = 0
			}
			one.Fix = &change{at, e.fix.text, e.fix.sure}
		}
		entries = append(entries, one)
	}
	out, _ := json.MarshalIndent(entries, "", "  ")
	return string(out)
}

// Warnings: things that work, but probably aren't what was meant

func warnings(tree *Tree) (found []*NagaError) {
	warn := func(at int, format string, values ...any) {
		e := problem(at, format, values...)
		e.warning = true
		found = append(found, e)
	}
	used := map[string]bool{}
	read := func(into map[string]bool) func(n *Node) {
		return func(n *Node) {
			if n.kind == nName {
				into[n.text] = true
			}
		}
	}
	var stops func(items []*Node)
	stops = func(items []*Node) {
		for i, n := range items {
			if (n.kind == nReturn || n.kind == nBreak || n.kind == nContinue) && i+1 < len(items) {
				warn(items[i+1].line, "this never runs, because the line above it always leaves first.")
			}
			stops(n.items)
			if n.kind == nIf || n.kind == nTry {
				stops(n.other)
			}
			if n.kind == nTry && n.c != nil {
				stops(n.c.items)
			}
		}
	}
	look := func(body []*Node) {
		// Giving a variable a value isn't using it
		assigned := map[*Node]bool{}
		walk(body, func(n *Node) {
			if n.kind == nAssign && n.a.kind == nName {
				assigned[n.a] = true
				if n.b.kind == nBin && n.b.a == n.a {
					assigned[n.b.a] = true
				}
			}
		})
		mine := map[string]bool{}
		walk(body, func(n *Node) {
			if n.kind == nName && !assigned[n] {
				mine[n.text] = true
			}
		})
		walk(body, func(n *Node) {
			if n.kind == nLet && !mine[n.text] && !strings.Contains(n.text, ".") && n.text[0] != '_' {
				warn(n.line, "'%s' is never used. Remove it, or call it _%s if that's on purpose.", n.text, n.text)
			}
		})
		for name := range mine {
			used[name] = true
		}
		stops(body)
	}
	for _, item := range append(slices.Clone(tree.functions), tree.tests...) {
		look(item.body)
	}
	for _, item := range tree.classes {
		walk([]*Node{item.base}, read(used))
		for _, field := range item.fields {
			walk([]*Node{field.a}, read(used))
		}
		for _, method := range item.methods {
			look(method.body)
		}
	}
	for _, item := range tree.shared {
		walk([]*Node{item.value}, read(used))
	}
	for _, items := range tree.all() {
		for _, item := range items {
			if used[item.name] || starts[item.name] != "" || strings.HasPrefix(item.name, "every.") || item.kind == iPrivate || item.name[0] == '_' {
				continue
			}
			if item.kind == iPython || item.kind == iJS || item.kind == iNaga {
				warn(item.line, "'%s' is never used. Remove this line.", item.name)
				continue
			}
			warn(item.line, "'%s' is never used. Remove it, or call it _%s if that's on purpose.", item.name, item.name)
		}
	}
	return found
}

// The commands

func (app *App) report(err *NagaError) *Report {
	return newReport(app.Name, app.Source, err)
}

// What works, but probably isn't what was meant. The program has to be fine
func (app *App) warnings() (report *Report) {
	guard(func() {
		if found := warnings(parse(app.Source, false)); len(found) > 0 {
			report = app.report(found[0].and(found[1:]))
		}
	})
	return
}

// naga check: finds mistakes, and runs nothing
func (app *App) check(asJSON bool) error {
	_, _, err := app.compile()
	report, _ := err.(*Report)
	if err != nil && report == nil {
		return err
	}
	if report == nil {
		report = app.warnings()
	}
	if asJSON {
		if report == nil {
			fmt.Println("[]")
		} else {
			fmt.Println(report.json())
		}
	} else if report == nil {
		fmt.Println(app.Name, "is fine")
	} else if err == nil {
		fmt.Println(painted(os.Stdout, report.show()))
	}
	if err != nil {
		if asJSON {
			return errSaid
		}
		return report
	}
	return nil
}

// errSaid means that everything is already printed
var errSaid = fmt.Errorf("")

// naga fix: makes every change that's certain, and says which
func (app *App) fix() error {
	original, err := os.ReadFile(app.Name)
	if err != nil {
		return err
	}
	changes := 0
	var problems error
	for range 20 {
		_, _, problems = app.compile()
		report, _ := problems.(*Report)
		if report == nil {
			break
		}
		list := report.sorted()
		end, before := len(app.Source)+1, app.Source
		var said []string
		for i := len(list) - 1; i >= 0; i-- {
			f := list[i].fix
			if f == nil || !f.sure || startAt(f.at)+sizeOf(f.at) > end {
				continue
			}
			end = startAt(f.at)
			old := app.Source[end : end+sizeOf(f.at)]
			app.Source = app.Source[:end] + f.text + app.Source[end+sizeOf(f.at):]
			switch {
			case old == "":
				said = append(said, fmt.Sprintf("line %d: added '%s'", lineOf(f.at), strings.TrimSpace(f.text)))
			case f.text == "":
				said = append(said, fmt.Sprintf("line %d: removed '%s'", lineOf(f.at), strings.TrimSpace(old)))
			default:
				said = append(said, fmt.Sprintf("line %d: '%s' is now '%s'", lineOf(f.at), old, strings.TrimSpace(f.text)))
			}
		}
		if app.Source == before {
			break
		}
		slices.Reverse(said)
		for _, line := range said {
			fmt.Println(clean(line))
		}
		changes += len(said)
	}
	if changes > 0 {
		text := app.Source
		if strings.Contains(string(original), "\r\n") {
			text = strings.ReplaceAll(text, "\n", "\r\n")
		}
		if strings.HasPrefix(string(original), "\ufeff") {
			text = "\ufeff" + text
		}
		if err := os.WriteFile(app.Name, []byte(text), 0o666); err != nil {
			return err
		}
		fmt.Printf("%s in %s\n", count(changes, "change"), app.Name)
	} else if problems == nil {
		fmt.Println(app.Name, "is fine, so there's nothing to fix")
	}
	if problems != nil {
		if changes == 0 {
			fmt.Println("nothing here can be fixed for sure, so nothing was changed")
		}
		fmt.Println()
		return problems
	}
	return nil
}

// naga explain N201
func explain(words []string) error {
	if len(words) == 0 {
		fmt.Println("Every mistake that Naga can find has a code. See one with: naga explain N201")
		for _, about := range explanations {
			fmt.Printf("  %s  %s\n", about.code, about.title)
		}
		return nil
	}
	for _, about := range explanations {
		if strings.EqualFold(about.code, words[0]) {
			text := bold + about.code + ": " + about.title + normal + "\n\n" + about.text + "\n\n" + red + "Wrong" + normal + "\n\n" +
				indented(about.wrong) + "\n\n\x1b[1;32mRight" + normal + "\n\n" + indented(about.right)
			fmt.Println(painted(os.Stdout, text))
			return nil
		}
	}
	return fmt.Errorf("there's no code %s. See all of them with: naga explain", words[0])
}

func indented(text string) string { return "    " + strings.ReplaceAll(text, "\n", "\n    ") }
