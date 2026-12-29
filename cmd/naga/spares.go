// The built-in functions whose names a program can also use itself: max, sum, round and so on
package main

import (
	"math"
	"math/big"
	"regexp"
	"strconv"
	"strings"
)

var spares map[string]func(th *Thread, a []Value) Value

func init() {
	spares = map[string]func(th *Thread, a []Value) Value{
		".max":       func(th *Thread, a []Value) Value { return best(th, "max", a) },
		".min":       func(th *Thread, a []Value) Value { return best(th, "min", a) },
		".parts":     func(th *Thread, a []Value) Value { return parts(th, a[0], int(a[1].n)) },
		".format":    func(th *Thread, a []Value) Value { return formatted(th, a[0], a[1].p.(string)) },
		".sorted_by": func(th *Thread, a []Value) Value { return list(sortedBy(th, a[0], a[1], a[2])) },
		".max_by":    func(th *Thread, a []Value) Value { return bestBy(th, "max", a[0], a[1]) },
		".min_by":    func(th *Thread, a []Value) Value { return bestBy(th, "min", a[0], a[1]) },
		".set": func(th *Thread, a []Value) Value {
			if len(a) == 0 {
				return Value{p: &Set{}}
			}
			return Value{p: setOf(th, a[0])}
		},
		".dict_of": func(th *Thread, a []Value) Value {
			result := &Dict{}
			for _, pair := range a[0].p.(*List).items {
				result.set(keyOf(pair.p.(*List).items[0]), pair.p.(*List).items[1])
			}
			return Value{p: result}
		},
		".sum": func(th *Thread, a []Value) Value {
			if isPython(a[0]) {
				return th.python("help", "_sum", a[0])
			}
			total := number(0)
			each(th, a[0], func(x Value) bool {
				if x.p != nil && !isPython(x) {
					fail("sum needs a list of numbers")
				}
				total = add(th, total, x)
				return true
			})
			return total
		},
		".abs": func(th *Thread, a []Value) Value {
			if isPython(a[0]) {
				return th.python("help", "_abs", a[0])
			}
			if a[0].p != nil {
				fail("abs needs a number")
			}
			return number(math.Abs(a[0].n))
		},
		".round": func(th *Thread, a []Value) Value {
			digits := number(0)
			if len(a) == 2 {
				digits = a[1]
			}
			if !whole(digits) || digits.n < -15 || digits.n > 15 {
				fail("round needs a whole number from -15 to 15 for the digits")
			}
			if isPython(a[0]) {
				return th.python("help", "_round", a[0], digits)
			}
			if a[0].p != nil {
				fail("round needs a number")
			}
			if digits.n < 0 && !math.IsInf(a[0].n, 0) && !math.IsNaN(a[0].n) {
				size, step := math.Abs(a[0].n), math.Round(math.Pow(10, -digits.n))
				rest := math.Mod(size, step)
				near := size - rest
				if rest > step/2 || rest == step/2 && math.Mod(near/step, 2) == 1 {
					near += step
				}
				return number(math.Copysign(near, a[0].n) + 0)
			}
			if !(math.Abs(a[0].n) < 1<<52) {
				return a[0]
			}
			// Exactly in the middle goes to the even one, like in Python
			x, _ := strconv.ParseFloat(strconv.FormatFloat(a[0].n, 'f', int(digits.n), 64), 64)
			return number(x + 0)
		},
		".sorted": func(th *Thread, a []Value) Value {
			if isPython(a[0]) {
				return th.python("help", "_sorted", a[0])
			}
			items := items(th, a[0])
			sorted(th, items)
			return list(items)
		},
		".reversed": func(th *Thread, a []Value) Value {
			items := items(th, a[0])
			for i, j := 0, len(items)-1; i < j; i, j = i+1, j-1 {
				items[i], items[j] = items[j], items[i]
			}
			return list(items)
		},
		".enumerate": func(th *Thread, a []Value) Value {
			start := number(0)
			if len(a) == 2 {
				start = a[1]
			}
			if !whole(start) {
				fail("enumerate needs a whole number to start at")
			}
			items := items(th, a[0])
			for i, item := range items {
				items[i] = list([]Value{number(start.n + float64(i)), item})
			}
			return list(items)
		},
		".zip": func(th *Thread, a []Value) Value {
			all, shortest := make([][]Value, len(a)), math.MaxInt
			for i, box := range a {
				all[i] = items(th, box)
				shortest = min(shortest, len(all[i]))
			}
			result := make([]Value, shortest)
			for i := range result {
				row := make([]Value, len(all))
				for j := range all {
					row[j] = all[j][i]
				}
				result[i] = list(row)
			}
			return list(result)
		},
		".list": func(th *Thread, a []Value) Value { return list(items(th, a[0])) },
		".any": func(th *Thread, a []Value) Value {
			found := false
			for _, x := range items(th, a[0]) {
				found = found || isTrue(th, x)
			}
			return truth(found)
		},
		".all": func(th *Thread, a []Value) Value {
			for _, x := range items(th, a[0]) {
				if !isTrue(th, x) {
					return no
				}
			}
			return yes
		},
		".int": func(th *Thread, a []Value) Value {
			x := a[0].n
			switch s := a[0].p.(type) {
			case nil:
			case string:
				s = strings.TrimFunc(s, isSpace)
				if !wholeText.MatchString(s) {
					fail(string(quote(nil, a[0].p.(string))) + " isn't a whole number")
				}
				exact, _ := new(big.Float).SetString(s)
				x, _ = exact.Float64()
			case *PyObject:
				return th.python("help", "_int", a[0])
			default:
				fail("int needs text or a number")
			}
			if math.IsInf(x, 0) || math.IsNaN(x) {
				fail("this number is too big for int")
			}
			return number(math.Trunc(x) + 0)
		},
		".float": func(th *Thread, a []Value) Value {
			switch s := a[0].p.(type) {
			case nil:
				return a[0]
			case string:
				s = strings.TrimFunc(s, isSpace)
				if !numberInText.MatchString(s) {
					fail(string(quote(nil, a[0].p.(string))) + " isn't a number")
				}
				x, _ := strconv.ParseFloat(s, 64)
				return number(x)
			case *PyObject:
				return th.python("help", "_float", a[0])
			}
			fail("float needs text or a number")
			return null
		},
	}
}

var wholeText = regexp.MustCompile(`^[+-]?[0-9]+$`)
var numberInText = regexp.MustCompile(`^[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?$`)

// Every item in a new list
func items(th *Thread, box Value) []Value {
	result := []Value{}
	each(th, box, func(x Value) bool { result = append(result, x); return true })
	return result
}

func single(v Value) bool {
	switch v.p.(type) {
	case string, *List, *Dict, *Set, *PyObject:
		return false
	}
	return true
}

func best(th *Thread, word string, a []Value) Value {
	if len(a) == 1 {
		if isPython(a[0]) {
			return th.python("help", "_"+word, a[0])
		}
		if single(a[0]) {
			fail(word + " needs a list, or more than one value")
		}
		a = items(th, a[0])
	}
	if len(a) == 0 {
		fail(word + " needs at least one value")
	}
	found := a[0]
	for _, x := range a[1:] {
		if word == "max" && before(th, found, x, 0) || word == "min" && before(th, x, found, 0) {
			found = x
		}
	}
	return found
}

// let a, b = pair
func parts(th *Thread, x Value, amount int) Value {
	if single(x) {
		fail("only a list can be split into " + strconv.Itoa(amount) + " names")
	}
	found := items(th, x)
	if len(found) != amount {
		fail("there are " + strconv.Itoa(amount) + " names, but " + count(len(found), "value"))
	}
	return list(found)
}
