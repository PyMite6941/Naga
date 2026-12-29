// The values a running program uses, and the rules for them.
// These are the rules in naga/runtime/helpers.py and helpers.js. All three have to match, messages included.
package main

import (
	"math"
	"strconv"
	"strings"
	"unicode/utf8"
)

// Value is any Naga value. When p is nil it's the number n. Otherwise p says what it is:
// nullKind, boolKind (n is 1 for true), string, *List, *Dict, *Set, *Func, *Object or *PyObject.
type Value struct {
	n float64
	p any
}

type nullKind struct{}
type boolKind struct{}
type missingKind struct{}
type List struct{ items []Value }

var null = Value{p: nullKind{}}
var missing = Value{p: missingKind{}} // for a value that a call left out
var yes = Value{1, boolKind{}}
var no = Value{0, boolKind{}}

func number(n float64) Value { return Value{n: n} }
func text(s string) Value    { return Value{p: s} }
func list(items []Value) Value {
	return Value{p: &List{items}}
}
func truth(b bool) Value {
	if b {
		return yes
	}
	return no
}

// Dict remembers the order its keys were added in
type Dict struct {
	keys   []string
	values []Value
	index  map[string]int // only made for bigger ones
}

func (d *Dict) find(key string) int {
	if d.index != nil {
		if i, found := d.index[key]; found {
			return i
		}
		return -1
	}
	for i, k := range d.keys {
		if k == key {
			return i
		}
	}
	return -1
}

func (d *Dict) set(key string, value Value) {
	if i := d.find(key); i >= 0 {
		d.values[i] = value
		return
	}
	d.keys = append(d.keys, key)
	d.values = append(d.values, value)
	if d.index != nil {
		d.index[key] = len(d.keys) - 1
	} else if len(d.keys) > 8 {
		d.reindex()
	}
}

func (d *Dict) reindex() {
	d.index = make(map[string]int, len(d.keys)*2)
	for i, k := range d.keys {
		d.index[k] = i
	}
}

func (d *Dict) remove(i int) {
	last := len(d.keys) - 1
	if d.index != nil {
		delete(d.index, d.keys[i])
	}
	d.keys = append(d.keys[:i], d.keys[i+1:]...)
	d.values = append(d.values[:i], d.values[i+1:]...)
	if d.index != nil && i != last {
		d.reindex()
	}
}

func (d *Dict) keyList() Value {
	items := make([]Value, len(d.keys))
	for i, k := range d.keys {
		items[i] = text(k)
	}
	return list(items)
}

// Fail is an error while a program runs. try and catch can deal with it
type Fail struct {
	message string
	calls   []call // where it was
}

func fail(message string) { panic(&Fail{message: message}) }

// The biggest text or list that * and range make, so a typo can't use up all the memory
const tooBig = 1 << 28

func whole(v Value) bool { return v.p == nil && v.n == math.Trunc(v.n) && !math.IsInf(v.n, 0) }

func isPython(v Value) bool { _, is := v.p.(*PyObject); return is }

func isTrue(th *Thread, v Value) bool {
	switch p := v.p.(type) {
	case nil:
		return v.n != 0
	case boolKind:
		return v.n != 0
	case nullKind:
		return false
	case string:
		return p != ""
	case *List:
		return len(p.items) > 0
	case *Dict:
		return len(p.keys) > 0
	case *Set:
		return len(p.items) > 0
	case *PyObject:
		return th.python("true", "", v).n != 0
	}
	return true
}

func add(th *Thread, a, b Value) Value {
	if a.p == nil && b.p == nil {
		return number(a.n + b.n)
	}
	switch x := a.p.(type) {
	case string:
		if y, ok := b.p.(string); ok {
			return text(x + y)
		}
	case *List:
		if y, ok := b.p.(*List); ok {
			items := make([]Value, 0, len(x.items)+len(y.items))
			return list(append(append(items, x.items...), y.items...))
		}
	}
	if isPython(a) || isPython(b) {
		return th.python("help", "_add", a, b)
	}
	_, left := a.p.(string)
	_, right := b.p.(string)
	if left || right {
		fail("+ can't join text and something else. Use str(x) first")
	}
	fail("+ needs two numbers, two strings or two lists")
	return null
}

// += adds to the same list instead of making a new one
func grow(th *Thread, a, b Value) Value {
	if x, ok := a.p.(*List); ok {
		if y, ok := b.p.(*List); ok {
			x.items = append(x.items, y.items...)
			return a
		}
	}
	if isPython(a) || isPython(b) {
		return th.python("help", "_grow", a, b)
	}
	return add(th, a, b)
}

func numbers(th *Thread, helper, symbol string, a, b Value) (Value, bool) {
	if a.p == nil && b.p == nil {
		return null, false
	}
	if isPython(a) || isPython(b) {
		return th.python("help", helper, a, b), true
	}
	fail(symbol + " needs two numbers")
	return null, false
}

func sub(th *Thread, a, b Value) Value {
	if answer, done := numbers(th, "_sub", "-", a, b); done {
		return answer
	}
	return number(a.n - b.n)
}

func mul(th *Thread, a, b Value) Value {
	if a.p == nil && b.p == nil {
		return number(a.n * b.n)
	}
	if isPython(a) || isPython(b) {
		return th.python("help", "_mul", a, b)
	}
	switch b.p.(type) {
	case string, *List:
		a, b = b, a
	}
	if whole(b) {
		times := max(b.n, 0)
		switch x := a.p.(type) {
		case string:
			if times*float64(len(x)) > tooBig {
				fail("that's too big")
			}
			return text(strings.Repeat(x, int(times)))
		case *List:
			if times*float64(len(x.items)) > tooBig/16 {
				fail("that's too big")
			}
			items := make([]Value, 0, len(x.items)*int(times))
			if len(x.items) > 0 {
				for range int(times) {
					items = append(items, x.items...)
				}
			}
			return list(items)
		}
	}
	fail("* needs two numbers, or text or a list and a whole number")
	return null
}

func div(th *Thread, a, b Value) Value {
	if answer, done := numbers(th, "_div", "/", a, b); done {
		return answer
	}
	if b.n == 0 {
		fail("division by zero")
	}
	return number(a.n / b.n)
}

// Python's way: the rest has the same sign as b
func divide(a, b float64) (floor, rest float64) {
	if b == 0 {
		fail("division by zero")
	}
	// Whole numbers are the usual case, and much quicker
	if x, y := int64(a), int64(b); float64(x) == a && float64(y) == b && a < 1e15 && a > -1e15 && y != -1 {
		down, left := x/y, x%y
		if left != 0 && (left < 0) != (y < 0) {
			down--
			left += y
		}
		return float64(down), float64(left)
	}
	rest = math.Mod(a, b)
	floor = (a - rest) / b
	if rest != 0 && (b < 0) != (rest < 0) {
		rest += b
		floor--
	}
	down := math.Floor(floor)
	if floor-down > 0.5 {
		down++
	}
	return down, rest
}

func mod(th *Thread, a, b Value) Value {
	if answer, done := numbers(th, "_mod", "%", a, b); done {
		return answer
	}
	_, rest := divide(a.n, b.n)
	return number(rest)
}

func floor(th *Thread, a, b Value) Value {
	if answer, done := numbers(th, "_floor", "//", a, b); done {
		return answer
	}
	down, _ := divide(a.n, b.n)
	return number(down)
}

func pow(th *Thread, a, b Value) Value {
	if answer, done := numbers(th, "_pow", "**", a, b); done {
		return answer
	}
	if a.n == 0 && b.n < 0 {
		fail("division by zero")
	}
	result := 1.0
	if whole(b) {
		// Always in the same order, so the page gets exactly the same answer
		base := a.n
		for left := math.Abs(b.n); left > 0; left = math.Floor(left / 2) {
			if math.Mod(left, 2) == 1 {
				result *= base
			}
			if left > 1 {
				base *= base
			}
		}
		if b.n < 0 {
			result = 1 / result
		}
	} else if a.n < 0 {
		fail("a number below 0 can only have a whole number after **")
	} else if b.n == 0.5 {
		result = math.Sqrt(a.n)
	} else {
		result = math.Pow(a.n, b.n)
	}
	if math.IsInf(result, 0) || math.IsNaN(result) {
		fail("this number is too big")
	}
	return number(result)
}

func neg(th *Thread, a Value) Value {
	if isPython(a) {
		return th.python("help", "_neg", a)
	}
	if a.p != nil {
		fail("- needs a number")
	}
	return number(-a.n)
}

// A whole column compared with something is a column again
func compareInPython(th *Thread, symbol string, a, b Value) Value {
	name := helperNames[symbol]
	if symbol == "!=" {
		name = "_ne"
	}
	return th.python("help", name, a, b)
}

func compare(th *Thread, symbol string, a, b Value) bool {
	order := 0
	if a.p == nil && b.p == nil {
		switch symbol {
		case "<":
			return a.n < b.n
		case ">":
			return a.n > b.n
		case "<=":
			return a.n <= b.n
		}
		return a.n >= b.n
	}
	if isPython(a) || isPython(b) {
		return isTrue(th, compareInPython(th, symbol, a, b))
	}
	x, left := a.p.(string)
	y, right := b.p.(string)
	if !left || !right {
		fail("< and > need two numbers or two strings")
	}
	// Comparing UTF-8 bytes gives the same order as comparing whole characters
	order = strings.Compare(x, y)
	switch symbol {
	case "<":
		return order < 0
	case ">":
		return order > 0
	case "<=":
		return order <= 0
	}
	return order >= 0
}

// Lists can hold themselves, so anything that looks inside has to stop somewhere
const deepest = 2000

func tooDeep(depth int) {
	if depth > deepest {
		fail("this list or dictionary is nested too deeply")
	}
}

func equal(th *Thread, a, b Value, depth int) bool {
	tooDeep(depth)
	if a.p == nil || b.p == nil {
		if a.p == nil && b.p == nil {
			return a.n == b.n
		}
		if !isPython(a) && !isPython(b) {
			return false
		}
	}
	if isPython(a) || isPython(b) {
		return th.python("help", "_equal", a, b).n != 0
	}
	switch x := a.p.(type) {
	case nullKind:
		_, same := b.p.(nullKind)
		return same
	case boolKind:
		_, same := b.p.(boolKind)
		return same && a.n == b.n
	case string:
		y, same := b.p.(string)
		return same && x == y
	case *List:
		y, same := b.p.(*List)
		if !same || len(x.items) != len(y.items) {
			return false
		}
		if x == y {
			return true
		}
		for i := range x.items {
			if !equal(th, x.items[i], y.items[i], depth+1) {
				return false
			}
		}
		return true
	case *Set:
		y, same := b.p.(*Set)
		return same && len(x.items) == len(y.items) && x.within(y)
	case *Dict:
		y, same := b.p.(*Dict)
		if !same || len(x.keys) != len(y.keys) {
			return false
		}
		if x == y {
			return true
		}
		for i, key := range x.keys {
			j := y.find(key)
			if j < 0 || !equal(th, x.values[i], y.values[j], depth+1) {
				return false
			}
		}
		return true
	case *Func:
		y, same := b.p.(*Func)
		return same && (x == y || x.self != nil && x.self == y.self && x.method == y.method)
	case *Object:
		y, same := b.p.(*Object)
		return same && x == y
	}
	return false
}

func place(length int, key Value) int {
	if whole(key) && key.n >= -float64(length) && key.n < float64(length) {
		if key.n < 0 {
			return int(key.n) + length
		}
		return int(key.n)
	}
	fail("index out of range")
	return 0
}

// Most text is plain ASCII, where a character is a byte
func ascii(s string) bool {
	for i := 0; i < len(s); i++ {
		if s[i] >= utf8.RuneSelf {
			return false
		}
	}
	return true
}

func get(th *Thread, box, key Value) Value {
	switch x := box.p.(type) {
	case *List:
		if key.p == nil && key.n >= 0 && key.n < float64(len(x.items)) {
			if i := int(key.n); float64(i) == key.n {
				return x.items[i]
			}
		}
		if isPython(key) {
			key = th.python("index", "", key)
		}
		return x.items[place(len(x.items), key)]
	case *Dict:
		name, ok := key.p.(string)
		if !ok {
			fail("dictionary keys must be strings")
		}
		if i := x.find(name); i >= 0 {
			return x.values[i]
		}
		fail("key not found: " + name)
	case string:
		if ascii(x) {
			i := place(len(x), key)
			return text(x[i : i+1])
		}
		characters := []rune(x)
		return text(string(characters[place(len(characters), key)]))
	case *PyObject:
		return th.python("help", "_get", box, key)
	}
	fail("[ ] needs a list, a string or a dictionary")
	return null
}

func slice(th *Thread, box, start, stop Value) Value {
	if isPython(box) {
		return th.python("help", "_slice", box, start, stop)
	}
	for _, v := range [2]Value{start, stop} {
		if _, missing := v.p.(nullKind); !missing && !whole(v) {
			fail("[ : ] needs whole numbers")
		}
	}
	bounds := func(length int) (int, int) {
		fix := func(v Value, other int) int {
			if v.p != nil {
				return other
			}
			at := v.n
			if at < 0 {
				at += float64(length)
			}
			return int(min(max(at, 0), float64(length)))
		}
		from, to := fix(start, 0), fix(stop, length)
		return from, max(from, to)
	}
	switch x := box.p.(type) {
	case string:
		if ascii(x) {
			from, to := bounds(len(x))
			return text(x[from:to])
		}
		characters := []rune(x)
		from, to := bounds(len(characters))
		return text(string(characters[from:to]))
	case *List:
		from, to := bounds(len(x.items))
		return list(append([]Value{}, x.items[from:to]...))
	}
	fail("[ : ] needs a list or a string")
	return null
}

func has(th *Thread, x, box Value) bool {
	switch b := box.p.(type) {
	case *List:
		for _, item := range b.items {
			if equal(th, x, item, 0) {
				return true
			}
		}
		return false
	case string:
		if part, ok := x.p.(string); ok {
			return strings.Contains(b, part)
		}
		fail("only text can be in a string")
	case *Dict:
		key, ok := x.p.(string)
		return ok && b.find(key) >= 0
	case *Set:
		return b.has(x)
	case *PyObject:
		return th.python("help", "_has", x, box).n != 0
	}
	fail("in needs a list, a string or a dictionary")
	return false
}

func set(th *Thread, box, key, value Value) {
	switch b := box.p.(type) {
	case *List:
		b.items[place(len(b.items), key)] = value
	case *Dict:
		name, ok := key.p.(string)
		if !ok {
			fail("dictionary keys must be strings")
		}
		b.set(name, value)
	case *PyObject:
		th.python("help", "_set", box, key, value)
	default:
		fail("only a list or a dictionary can be changed with [ ]")
	}
}

func length(th *Thread, x Value) Value {
	switch b := x.p.(type) {
	case string:
		return number(float64(utf8.RuneCountInString(b)))
	case *List:
		return number(float64(len(b.items)))
	case *Dict:
		return number(float64(len(b.keys)))
	case *Set:
		return number(float64(len(b.items)))
	case *PyObject:
		return th.python("help", "_len", x)
	}
	fail("len needs a list, a string or a dictionary")
	return null
}

func push(th *Thread, box, x Value) Value {
	switch b := box.p.(type) {
	case *List:
		b.items = append(b.items, x)
	case *PyObject:
		th.python("help", "_push", box, x)
	default:
		fail("push needs a list")
	}
	return null
}

// Works out what range counts through
func steps(th *Thread, a []Value) (start, stop, step float64) {
	for i := range a {
		if isPython(a[i]) {
			a[i] = th.python("index", "", a[i])
		}
		if !whole(a[i]) {
			fail("range needs whole numbers")
		}
	}
	step = 1
	switch len(a) {
	case 1:
		stop = a[0].n
	case 2:
		start, stop = a[0].n, a[1].n
	default:
		start, stop, step = a[0].n, a[1].n, a[2].n
	}
	if step == 0 {
		fail("range can't move in steps of 0")
	}
	return
}

func makeRange(th *Thread, a []Value) Value {
	start, stop, step := steps(th, a)
	amount := max(math.Ceil((stop-start)/step), 0)
	if amount > tooBig/16 {
		fail("that's too big")
	}
	items := make([]Value, 0, int(amount))
	for i := range int(amount) {
		items = append(items, number(start+float64(i)*step))
	}
	return list(items)
}

// Writes numbers the way JavaScript does: 2 and not 2.0
func numberText(x float64) string {
	if x == math.Trunc(x) && math.Abs(x) < 1e15 {
		return strconv.FormatInt(int64(x), 10)
	}
	if math.IsNaN(x) {
		return "NaN"
	}
	if math.IsInf(x, 0) {
		if x > 0 {
			return "Infinity"
		}
		return "-Infinity"
	}
	if size := math.Abs(x); size >= 1e-6 && size < 1e21 {
		return strconv.FormatFloat(x, 'f', -1, 64)
	}
	// Go writes 1e-07 where JavaScript writes 1e-7
	head, power, _ := strings.Cut(strconv.FormatFloat(x, 'e', -1, 64), "e")
	return head + "e" + power[:1] + strings.TrimLeft(power[1:], "0")
}

func str(th *Thread, v Value) string {
	if s, ok := v.p.(string); ok {
		return s
	}
	if v.p == nil {
		return numberText(v.n)
	}
	return string(inside(th, nil, v, 0))
}

const hexDigits = "0123456789abcdef"

func quote(out []byte, s string) []byte {
	out = append(out, '"')
	from := 0
	for i := 0; i < len(s); i++ {
		c := s[i]
		if c >= ' ' && c != '"' && c != '\\' {
			continue
		}
		out = append(out, s[from:i]...)
		from = i + 1
		switch c {
		case '"', '\\':
			out = append(out, '\\', c)
		case '\n':
			out = append(out, '\\', 'n')
		case '\r':
			out = append(out, '\\', 'r')
		case '\t':
			out = append(out, '\\', 't')
		case '\b':
			out = append(out, '\\', 'b')
		case '\f':
			out = append(out, '\\', 'f')
		default:
			out = append(out, '\\', 'u', '0', '0', hexDigits[c>>4], hexDigits[c&15])
		}
	}
	return append(append(out, s[from:]...), '"')
}

// How a value looks inside a list
func inside(th *Thread, out []byte, v Value, depth int) []byte {
	return insideOf(th, out, v, depth, false)
}

// With short, an object is only its name. That's for objects inside another one, because they often know each other
func insideOf(th *Thread, out []byte, v Value, depth int, short bool) []byte {
	tooDeep(depth)
	switch x := v.p.(type) {
	case nil:
		return append(out, numberText(v.n)...)
	case nullKind:
		return append(out, "null"...)
	case boolKind:
		return strconv.AppendBool(out, v.n != 0)
	case string:
		return quote(out, x)
	case *List:
		out = append(out, '[')
		for i, item := range x.items {
			if i > 0 {
				out = append(out, ", "...)
			}
			out = insideOf(th, out, item, depth+1, short)
		}
		return append(out, ']')
	case *Dict:
		out = append(out, '{')
		for i, key := range x.keys {
			if i > 0 {
				out = append(out, ", "...)
			}
			out = append(quote(out, key), ": "...)
			out = insideOf(th, out, x.values[i], depth+1, short)
		}
		return append(out, '}')
	case *Set:
		if len(x.items) == 0 {
			return append(out, "set()"...)
		}
		for i, item := range x.items {
			out = insideOf(th, append(out, "{, "[min(i, 1):min(i, 1)*2+1]...), item, depth+1, short)
		}
		return append(out, '}')
	case *Object:
		out = append(out, x.class.name...)
		if short {
			return out
		}
		return insideOf(th, append(out, ' '), Value{p: &Dict{keys: x.class.fields, values: x.fields}}, depth+1, true)
	case *PyObject:
		return append(out, th.python("help", "_str", v).p.(string)...)
	case *Func:
		return append(out, "<function "+x.name+">"...)
	}
	return out
}

func kindName(th *Thread, v Value) string {
	switch x := v.p.(type) {
	case *Object:
		return x.class.name
	case nil:
		return "num"
	case nullKind:
		return "null"
	case boolKind:
		return "bool"
	case string:
		return "str"
	case *List:
		return "list"
	case *Dict:
		return "dict"
	case *Set:
		return "set"
	case *PyObject:
		return th.python("kind", "", v).p.(string)
	}
	return "something else"
}

func needType(th *Thread, v Value, kind, name string) {
	if found := kindName(th, v); found != kind {
		fail("'" + name + "' has to be a " + kind + ", but it got " + found)
	}
}
