// Sets: {1, 2}. They keep their order, and 1 and true are different in them
package main

type setKey struct {
	kind byte
	n    float64
	s    string
}

type Set struct {
	items []Value
	index map[setKey]int
}

func inSet(v Value) (key setKey, ok bool) {
	switch x := v.p.(type) {
	case nil:
		return setKey{kind: 'n', n: v.n + 0}, true
	case string:
		return setKey{kind: 's', s: x}, true
	case boolKind:
		return setKey{kind: 'b', n: v.n}, true
	case nullKind:
		return setKey{kind: '0'}, true
	}
	return setKey{}, false
}

func (s *Set) has(v Value) bool {
	key, ok := inSet(v)
	_, found := s.index[key]
	return ok && found
}

func (s *Set) add(v Value) {
	key, ok := inSet(v)
	if !ok {
		fail("a set can only have numbers, text, true, false and null in it")
	}
	if _, found := s.index[key]; !found {
		if s.index == nil {
			s.index = map[setKey]int{}
		}
		s.index[key] = len(s.items)
		s.items = append(s.items, v)
	}
}

func (s *Set) remove(v Value) bool {
	if !s.has(v) {
		return false
	}
	key, _ := inSet(v)
	at := s.index[key]
	delete(s.index, key)
	s.items = append(s.items[:at:at], s.items[at+1:]...)
	for i := at; i < len(s.items); i++ {
		key, _ := inSet(s.items[i])
		s.index[key] = i
	}
	return true
}

func (s *Set) within(other *Set) bool {
	for _, x := range s.items {
		if !other.has(x) {
			return false
		}
	}
	return true
}

func setOf(th *Thread, box Value) *Set {
	result := &Set{}
	for _, x := range items(th, box) {
		result.add(x)
	}
	return result
}

func (s *Set) copy() *Set {
	result := &Set{}
	for _, x := range s.items {
		result.add(x)
	}
	return result
}

func setMethod(most int, work func(s, other *Set) Value) Method {
	return func(th *Thread, box Value, a []Value) Value {
		needs(a, most, most)
		var other *Set
		if most == 1 {
			other = setOf(th, a[0])
		}
		return work(box.p.(*Set), other)
	}
}

func keepIf(s *Set, fits func(x Value) bool) Value {
	result := &Set{}
	for _, x := range s.items {
		if fits(x) {
			result.add(x)
		}
	}
	return Value{p: result}
}

func addAll(s, more *Set) {
	for _, x := range more.items {
		s.add(x)
	}
}

var setMethods = map[string]Method{
	"add":     func(_ *Thread, box Value, a []Value) Value { needs(a, 1, 1); box.p.(*Set).add(a[0]); return null },
	"discard": func(_ *Thread, box Value, a []Value) Value { needs(a, 1, 1); box.p.(*Set).remove(a[0]); return null },
	"remove": func(_ *Thread, box Value, a []Value) Value {
		needs(a, 1, 1)
		if !box.p.(*Set).remove(a[0]) {
			fail("set.remove(x): x not in set")
		}
		return null
	},
	"union": setMethod(1, func(s, other *Set) Value {
		result := s.copy()
		addAll(result, other)
		return Value{p: result}
	}),
	"intersection": setMethod(1, func(s, other *Set) Value { return keepIf(s, other.has) }),
	"difference":   setMethod(1, func(s, other *Set) Value { return keepIf(s, func(x Value) bool { return !other.has(x) }) }),
	"issubset":     setMethod(1, func(s, other *Set) Value { return truth(s.within(other)) }),
	"issuperset":   setMethod(1, func(s, other *Set) Value { return truth(other.within(s)) }),
	"update":       setMethod(1, func(s, other *Set) Value { addAll(s, other); return null }),
	"copy":         setMethod(0, func(s, _ *Set) Value { return Value{p: s.copy()} }),
	"clear":        setMethod(0, func(s, _ *Set) Value { *s = Set{}; return null }),
}
