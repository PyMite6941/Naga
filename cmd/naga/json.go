package main

import (
	"bytes"
	"encoding/json"
	"math"
	"strconv"
)

const cannotSend = "only numbers, strings, true/false, null, lists and dictionaries can be sent to the client"

// Reads JSON. Dictionaries keep their order
func readJSON(data []byte) (value Value, ok bool) {
	if !json.Valid(data) {
		return null, false
	}
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.UseNumber()
	ok = true
	var read func(token json.Token) Value
	next := func() json.Token {
		token, err := decoder.Token()
		if err != nil {
			ok = false
		}
		return token
	}
	read = func(token json.Token) Value {
		switch x := token.(type) {
		case json.Number:
			n, err := strconv.ParseFloat(string(x), 64)
			if err != nil {
				ok = false
			}
			return number(n)
		case string:
			return text(x)
		case bool:
			return truth(x)
		case json.Delim:
			if x == '[' {
				items := []Value{}
				for ok && decoder.More() {
					items = append(items, read(next()))
				}
				next()
				return list(items)
			}
			result := &Dict{}
			for ok && decoder.More() {
				key, _ := next().(string)
				result.set(key, read(next()))
			}
			next()
			return Value{p: result}
		}
		return null
	}
	value = read(next())
	return value, ok
}

func writeJSON(th *Thread, out []byte, v Value, depth int) []byte {
	tooDeep(depth)
	switch x := v.p.(type) {
	case nil:
		if math.IsNaN(v.n) || math.IsInf(v.n, 0) {
			fail(cannotSend)
		}
	case *List:
		out = append(out, '[')
		for i, item := range x.items {
			if i > 0 {
				out = append(out, ", "...)
			}
			out = writeJSON(th, out, item, depth+1)
		}
		return append(out, ']')
	case *Set:
		return append(writeJSON(th, append(out, `{"naga set": `...), Value{p: &List{x.items}}, depth), '}')
	case *Dict:
		out = append(out, '{')
		for i, key := range x.keys {
			if i > 0 {
				out = append(out, ", "...)
			}
			out = append(quote(out, key), ": "...)
			out = writeJSON(th, out, x.values[i], depth+1)
		}
		return append(out, '}')
	case *PyObject:
		answer, ok := th.python("json", "", v).p.(string)
		if !ok {
			fail(cannotSend)
		}
		return append(out, answer...)
	case *Object:
		return writeObject(th, out, x, depth)
	case *Func:
		fail(cannotSend)
	}
	return inside(th, out, v, depth)
}
