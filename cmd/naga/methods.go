// The methods of text, lists and dictionaries. They have Python's names and do what Python's do
package main

import (
	"slices"
	"sort"
	"strings"
	"unicode"
	"unicode/utf8"
)

type Method func(th *Thread, box Value, a []Value) Value

// JavaScript's names, and what to write instead
var methodHabits = map[string]string{
	"push": ".append(x)", "length": "len(x)", "size": "len(x)", "toUpperCase": ".upper()", "toLowerCase": ".lower()", "trim": ".strip()",
	"includes": "in, like this: x in list", "indexOf": ".index(x)", "startsWith": ".startswith(x)", "endsWith": ".endswith(x)",
	"concat": "+", "slice": "[ ], like this: list[1:3]", "substring": "[ ], like this: text[1:3]", "shift": ".pop(0)",
	"unshift": ".insert(0, x)", "map": "a list like this: [x * 2 for x in list]", "filter": "a list like this: [x for x in list if x > 1]",
	"forEach": "a loop: for x in list { }",
}

func findMethod(box Value, name string) Method {
	var method Method
	switch box.p.(type) {
	case string:
		method = textMethods[name]
	case *List:
		method = listMethods[name]
	case *Dict:
		method = dictMethods[name]
	case *Set:
		method = setMethods[name]
	}
	if method == nil {
		if fix := methodHabits[name]; fix != "" {
			fail("." + name + " doesn't exist here. Use " + fix)
		}
		fail("." + name + " doesn't exist here")
	}
	return method
}

func attribute(th *Thread, box Value, name string) Value {
	if isPython(box) {
		return th.python("attr", name, box)
	}
	if object, is := box.p.(*Object); is {
		return object.get(name)
	}
	method := findMethod(box, name)
	return Value{p: &Func{name: name, parameters: -1, native: func(th *Thread, a []Value) Value { return method(th, box, a) }}}
}

// Checks what a method was given

func needs(a []Value, least, most int) {
	if len(a) < least || len(a) > most {
		fail("this needs " + count(least, "argument"))
	}
}

func textAt(a []Value, i int) string {
	s, ok := a[i].p.(string)
	if !ok {
		fail("this needs text")
	}
	return s
}

func wholeAt(a []Value, i int) int {
	if !whole(a[i]) {
		fail("this needs a whole number")
	}
	return int(min(max(a[i].n, -tooBig), tooBig))
}

// Text

func plain(work func(s string) string) Method {
	return func(_ *Thread, box Value, a []Value) Value {
		needs(a, 0, 0)
		return text(work(box.p.(string)))
	}
}

// True if there is at least one character, and all of them fit
func every(fits func(c rune) bool) Method {
	return func(_ *Thread, box Value, a []Value) Value {
		needs(a, 0, 0)
		s := box.p.(string)
		return truth(s != "" && strings.IndexFunc(s, func(c rune) bool { return !fits(c) }) < 0)
	}
}

func trim(work func(s string, fits func(c rune) bool) string) Method {
	return func(_ *Thread, box Value, a []Value) Value {
		needs(a, 0, 1)
		fits := isSpace
		if len(a) == 1 && a[0].p != any(nullKind{}) {
			characters := textAt(a, 0)
			fits = func(c rune) bool { return strings.ContainsRune(characters, c) }
		}
		return text(work(box.p.(string), fits))
	}
}

func isSpace(c rune) bool { return unicode.IsSpace(c) || c >= 0x1c && c <= 0x1f }

func texts(parts []string) Value {
	items := make([]Value, len(parts))
	for i, part := range parts {
		items[i] = text(part)
	}
	return list(items)
}

func ends(work func(s, part string) bool) Method {
	return func(_ *Thread, box Value, a []Value) Value {
		needs(a, 1, 1)
		return truth(work(box.p.(string), textAt(a, 0)))
	}
}

// Finds text, counting in characters. missing is the error, or empty to give back -1
func search(work func(s, part string) int, missing string) Method {
	return func(_ *Thread, box Value, a []Value) Value {
		needs(a, 1, 1)
		s := box.p.(string)
		i := work(s, textAt(a, 0))
		if i < 0 {
			if missing != "" {
				fail(missing)
			}
			return number(-1)
		}
		return number(float64(utf8.RuneCountInString(s[:i])))
	}
}

func pad(left, right bool) Method {
	return func(_ *Thread, box Value, a []Value) Value {
		needs(a, 1, 2)
		s, fill := box.p.(string), " "
		if len(a) == 2 {
			if fill = textAt(a, 1); utf8.RuneCountInString(fill) != 1 {
				fail("the character to fill with has to be one character")
			}
		}
		width := wholeAt(a, 0)
		missing := max(width-utf8.RuneCountInString(s), 0)
		before := 0
		if left && right {
			before = missing/2 + missing&width&1
		} else if left {
			before = missing
		}
		return text(strings.Repeat(fill, before) + s + strings.Repeat(fill, missing-before))
	}
}

func capitalize(s string) string {
	first, size := utf8.DecodeRuneInString(s)
	if size == 0 {
		return s
	}
	return string(unicode.ToTitle(first)) + strings.ToLower(s[size:])
}

func title(s string) string {
	inWord := false
	return strings.Map(func(c rune) rune {
		old := inWord
		inWord = unicode.IsLetter(c)
		if old {
			return unicode.ToLower(c)
		}
		return unicode.ToTitle(c)
	}, s)
}

func splitLines(s string) []string {
	parts := strings.Split(strings.ReplaceAll(strings.ReplaceAll(s, "\r\n", "\n"), "\r", "\n"), "\n")
	if parts[len(parts)-1] == "" {
		parts = parts[:len(parts)-1]
	}
	return parts
}

func split(s string, a []Value, fromRight bool) []string {
	needs(a, 0, 2)
	limit := -1
	if len(a) == 2 {
		limit = wholeAt(a, 1)
	}
	if len(a) == 0 || a[0].p == any(nullKind{}) {
		if limit < 0 {
			return strings.FieldsFunc(s, isSpace)
		}
		var parts []string
		if fromRight {
			for s = strings.TrimRightFunc(s, isSpace); s != ""; s = strings.TrimRightFunc(s, isSpace) {
				i := strings.LastIndexFunc(s, isSpace)
				if len(parts) == limit || i < 0 {
					parts = append(parts, s)
					break
				}
				_, size := utf8.DecodeRuneInString(s[i:])
				parts = append(parts, s[i+size:])
				s = s[:i]
			}
			slices.Reverse(parts)
			return parts
		}
		for s = strings.TrimLeftFunc(s, isSpace); s != ""; s = strings.TrimLeftFunc(s, isSpace) {
			i := strings.IndexFunc(s, isSpace)
			if len(parts) == limit || i < 0 {
				parts = append(parts, s)
				break
			}
			parts = append(parts, s[:i])
			s = s[i:]
		}
		return parts
	}
	by := textAt(a, 0)
	if by == "" {
		fail("empty separator")
	}
	if limit < 0 {
		return strings.Split(s, by)
	}
	if !fromRight {
		return strings.SplitN(s, by, limit+1)
	}
	var parts []string
	for len(parts) < limit {
		i := strings.LastIndex(s, by)
		if i < 0 {
			break
		}
		parts = append(parts, s[i+len(by):])
		s = s[:i]
	}
	parts = append(parts, s)
	slices.Reverse(parts)
	return parts
}

var textMethods = map[string]Method{
	"lower": plain(strings.ToLower), "upper": plain(strings.ToUpper), "title": plain(title), "capitalize": plain(capitalize),
	"strip": trim(strings.TrimFunc), "lstrip": trim(strings.TrimLeftFunc), "rstrip": trim(strings.TrimRightFunc),
	"startswith": ends(strings.HasPrefix), "endswith": ends(strings.HasSuffix),
	"find": search(strings.Index, ""), "rfind": search(strings.LastIndex, ""),
	"index": search(strings.Index, "substring not found"), "rindex": search(strings.LastIndex, "substring not found"),
	"isdigit": every(unicode.IsDigit), "isalpha": every(unicode.IsLetter), "isspace": every(isSpace),
	"isalnum": every(func(c rune) bool { return unicode.IsLetter(c) || unicode.IsNumber(c) }),
	"center":  pad(true, true), "ljust": pad(false, true), "rjust": pad(true, false),
	"isupper": func(_ *Thread, box Value, a []Value) Value {
		s := box.p.(string)
		return truth(strings.ToUpper(s) == s && strings.ToLower(s) != s)
	},
	"islower": func(_ *Thread, box Value, a []Value) Value {
		s := box.p.(string)
		return truth(strings.ToLower(s) == s && strings.ToUpper(s) != s)
	},
	"splitlines": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 0, 0)
		return texts(splitLines(box.p.(string)))
	},
	"split":  func(_ *Thread, box Value, a []Value) Value { return texts(split(box.p.(string), a, false)) },
	"rsplit": func(_ *Thread, box Value, a []Value) Value { return texts(split(box.p.(string), a, true)) },
	"count": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 1, 1)
		return number(float64(strings.Count(box.p.(string), textAt(a, 0))))
	},
	"join": func(th *Thread, box Value, a []Value) Value {
		needs(a, 1, 1)
		var parts []string
		size := 0
		each(th, a[0], func(x Value) bool {
			part, ok := x.p.(string)
			if !ok {
				fail("join needs a list with only text in it")
			}
			size += len(part)
			if size > tooBig {
				fail("that's too big")
			}
			parts = append(parts, part)
			return true
		})
		return text(strings.Join(parts, box.p.(string)))
	},
	"replace": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 2, 3)
		s, old, with, limit := box.p.(string), textAt(a, 0), textAt(a, 1), -1
		if len(a) == 3 {
			limit = wholeAt(a, 2)
		}
		if (float64(strings.Count(s, old)))*float64(len(with)) > tooBig {
			fail("that's too big")
		}
		return text(strings.Replace(s, old, with, limit))
	},
	"removeprefix": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 1, 1)
		return text(strings.TrimPrefix(box.p.(string), textAt(a, 0)))
	},
	"removesuffix": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 1, 1)
		return text(strings.TrimSuffix(box.p.(string), textAt(a, 0)))
	},
	"partition": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 1, 1)
		s, by := box.p.(string), textAt(a, 0)
		if by == "" {
			fail("empty separator")
		}
		if i := strings.Index(s, by); i >= 0 {
			return texts([]string{s[:i], by, s[i+len(by):]})
		}
		return texts([]string{s, "", ""})
	},
	"rpartition": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 1, 1)
		s, by := box.p.(string), textAt(a, 0)
		if by == "" {
			fail("empty separator")
		}
		if i := strings.LastIndex(s, by); i >= 0 {
			return texts([]string{s[:i], by, s[i+len(by):]})
		}
		return texts([]string{"", "", s})
	},
	"zfill": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 1, 1)
		s, sign := box.p.(string), ""
		missing := max(wholeAt(a, 0)-utf8.RuneCountInString(s), 0)
		if missing > 0 && s != "" && (s[0] == '-' || s[0] == '+') {
			sign, s = s[:1], s[1:]
		}
		return text(sign + strings.Repeat("0", missing) + s)
	},
}

// Lists

func indexIn(th *Thread, items []Value, x Value) int {
	for i, item := range items {
		if equal(th, item, x, 0) {
			return i
		}
	}
	return -1
}

func sorted(th *Thread, items []Value) {
	sort.SliceStable(items, func(i, j int) bool { return before(th, items[i], items[j], 0) })
}

// What a key func says about every item
func withKeys(th *Thread, box, key Value) (all, keys []Value) {
	all = items(th, box)
	switch key.p.(type) {
	case nullKind:
		return all, all
	case *Func, *PyObject:
	default:
		fail("key needs a func")
	}
	for _, x := range all {
		keys = append(keys, th.call(key, []Value{x}))
	}
	return all, keys
}

func sortedBy(th *Thread, box, key, reverse Value) []Value {
	all, keys := withKeys(th, box, key)
	order, result := make([]int, len(all)), make([]Value, len(all))
	for i := range order {
		order[i] = i
	}
	back := isTrue(th, reverse)
	sort.SliceStable(order, func(i, j int) bool {
		if back {
			i, j = j, i
		}
		return before(th, keys[order[i]], keys[order[j]], 0)
	})
	for i, at := range order {
		result[i] = all[at]
	}
	return result
}

func bestBy(th *Thread, word string, box, key Value) Value {
	if single(box) {
		fail(word + " needs a list, or more than one value")
	}
	all, keys := withKeys(th, box, key)
	if len(all) == 0 {
		fail(word + " needs at least one value")
	}
	best := 0
	for i := range all {
		if word == "max" && before(th, keys[best], keys[i], 0) || word == "min" && before(th, keys[i], keys[best], 0) {
			best = i
		}
	}
	return all[best]
}

// Like <, but lists work too: the first items that differ decide
func before(th *Thread, a, b Value, depth int) bool {
	tooDeep(depth)
	x, left := a.p.(*List)
	y, right := b.p.(*List)
	if !left || !right {
		return compare(th, "<", a, b)
	}
	for i := 0; i < len(x.items) && i < len(y.items); i++ {
		if !equal(th, x.items[i], y.items[i], 0) {
			return before(th, x.items[i], y.items[i], depth+1)
		}
	}
	return len(x.items) < len(y.items)
}

var listMethods = map[string]Method{
	"append": func(th *Thread, box Value, a []Value) Value {
		needs(a, 1, 1)
		return push(th, box, a[0])
	},
	"extend": func(th *Thread, box Value, a []Value) Value {
		needs(a, 1, 1)
		b := box.p.(*List)
		var more []Value
		each(th, a[0], func(x Value) bool { more = append(more, x); return true })
		b.items = append(b.items, more...)
		return null
	},
	"insert": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 2, 2)
		b, i := box.p.(*List), wholeAt(a, 0)
		if i < 0 {
			i += len(b.items)
		}
		b.items = slices.Insert(b.items, min(max(i, 0), len(b.items)), a[1])
		return null
	},
	"remove": func(th *Thread, box Value, a []Value) Value {
		needs(a, 1, 1)
		b := box.p.(*List)
		i := indexIn(th, b.items, a[0])
		if i < 0 {
			fail("list.remove(x): x not in list")
		}
		b.items = slices.Delete(b.items, i, i+1)
		return null
	},
	"pop": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 0, 1)
		b, key := box.p.(*List), number(-1)
		if len(b.items) == 0 {
			fail("pop from empty list")
		}
		if len(a) == 1 {
			key = a[0]
		}
		i := place(len(b.items), key)
		x := b.items[i]
		b.items = slices.Delete(b.items, i, i+1)
		return x
	},
	"index": func(th *Thread, box Value, a []Value) Value {
		needs(a, 1, 1)
		i := indexIn(th, box.p.(*List).items, a[0])
		if i < 0 {
			fail(str(th, a[0]) + " is not in list")
		}
		return number(float64(i))
	},
	"count": func(th *Thread, box Value, a []Value) Value {
		needs(a, 1, 1)
		total := 0.0
		for _, item := range box.p.(*List).items {
			if equal(th, item, a[0], 0) {
				total++
			}
		}
		return number(total)
	},
	"sort": func(th *Thread, box Value, a []Value) Value {
		needs(a, 0, 0)
		sorted(th, box.p.(*List).items)
		return null
	},
	"reverse": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 0, 0)
		slices.Reverse(box.p.(*List).items)
		return null
	},
	"copy": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 0, 0)
		return list(append([]Value{}, box.p.(*List).items...))
	},
	"clear": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 0, 0)
		box.p.(*List).items = nil
		return null
	},
}

// Dictionaries

func keyAt(a []Value, i int) string { return keyOf(a[i]) }

func keyOf(v Value) string {
	s, ok := v.p.(string)
	if !ok {
		fail("dictionary keys must be strings")
	}
	return s
}

func otherwise(a []Value) Value {
	if len(a) > 1 {
		return a[1]
	}
	return null
}

var dictMethods = map[string]Method{
	"get": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 1, 2)
		b := box.p.(*Dict)
		if i := b.find(keyAt(a, 0)); i >= 0 {
			return b.values[i]
		}
		return otherwise(a)
	},
	"setdefault": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 1, 2)
		b, key := box.p.(*Dict), keyAt(a, 0)
		if i := b.find(key); i >= 0 {
			return b.values[i]
		}
		b.set(key, otherwise(a))
		return otherwise(a)
	},
	"pop": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 1, 2)
		b, key := box.p.(*Dict), keyAt(a, 0)
		i := b.find(key)
		if i < 0 {
			if len(a) == 1 {
				fail("key not found: " + key)
			}
			return a[1]
		}
		value := b.values[i]
		b.remove(i)
		return value
	},
	"keys": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 0, 0)
		return box.p.(*Dict).keyList()
	},
	"values": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 0, 0)
		return list(append([]Value{}, box.p.(*Dict).values...))
	},
	"items": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 0, 0)
		b := box.p.(*Dict)
		pairs := make([]Value, len(b.keys))
		for i, key := range b.keys {
			pairs[i] = list([]Value{text(key), b.values[i]})
		}
		return list(pairs)
	},
	"update": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 1, 1)
		more, ok := a[0].p.(*Dict)
		if !ok {
			fail("update needs a dictionary")
		}
		for i, key := range append([]string{}, more.keys...) {
			box.p.(*Dict).set(key, more.values[i])
		}
		return null
	},
	"copy": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 0, 0)
		result := &Dict{}
		for i, key := range box.p.(*Dict).keys {
			result.set(key, box.p.(*Dict).values[i])
		}
		return Value{p: result}
	},
	"clear": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 0, 0)
		*box.p.(*Dict) = Dict{}
		return null
	},
}
