// Classes and their objects. See "Classes" in COMPILER.md
package main

import (
	"fmt"
	"slices"
	"strconv"
	"strings"
)

// Class is a class that's ready to make objects
type Class struct {
	name, side string
	above      *Class
	fields     []string // with the ones from the class above in front
	places     map[string]int
	firsts     []Expr // what each field starts as, or nil
	slots      []int  // how many variables that needs
	methods    map[string]*Func
}

type Object struct {
	class  *Class
	fields []Value
}

func (c *Class) method(name string) *Func {
	for ; c != nil; c = c.above {
		if fn := c.methods[name]; fn != nil {
			return fn
		}
	}
	return nil
}

func (o *Object) place(name string) int {
	if i, found := o.class.places[name]; found {
		return i
	}
	return -1
}

// The classes, with each one after the class that it extends
func inOrder(classes []*Item) (result []*Item) {
	byName, done := map[string]*Item{}, map[string]bool{}
	for _, item := range classes {
		byName[item.name] = item
	}
	var add func(item *Item)
	add = func(item *Item) {
		if !done[item.name] {
			done[item.name] = true
			if item.base != nil && byName[item.base.text] != nil {
				add(byName[item.base.text])
			}
			result = append(result, item)
		}
	}
	for _, item := range classes {
		add(item)
	}
	return result
}

func (p *Program) defineClasses(classes []*Item) {
	ordered := inOrder(classes)
	for _, item := range ordered {
		if item.side != "client" {
			p.classes[item.name] = &Class{name: item.name, side: item.side, places: map[string]int{}, methods: map[string]*Func{}}
		}
	}
	for _, item := range ordered {
		made := p.classes[item.name]
		if made == nil {
			continue
		}
		if item.base != nil {
			made.above = p.classes[item.base.text]
			made.fields = append(made.fields, made.above.fields...)
			made.firsts = append(made.firsts, made.above.firsts...)
			made.slots = append(made.slots, made.above.slots...)
		}
		for _, field := range item.fields {
			c := &compiler{program: p, slots: map[string]int{}}
			var first Expr
			if field.a != nil {
				first = c.expr(field.a)
			}
			made.fields, made.firsts, made.slots = append(made.fields, field.text), append(made.firsts, first), append(made.slots, len(c.slots))
		}
		for i, name := range made.fields {
			made.places[name] = i
		}
		for _, method := range item.methods {
			c := &compiler{program: p, slots: map[string]int{}, class: made}
			c.slot("self")
			for _, name := range method.parameters {
				c.slot(name)
			}
			fn := &Func{name: item.name + "." + method.name, word: method.name, file: item.file, inputs: method.parameters,
				parameters: len(method.parameters), least: method.least(), body: c.block(method.body)}
			fn.slots, fn.names = len(c.slots), c.slots
			made.methods[method.name] = fn
		}
	}
}

// Gives every field its first value, or the one that given has for it
func (th *Thread) fill(made *Class, given func(i int, name string) (Value, bool)) *Object {
	object := &Object{made, make([]Value, len(made.fields))}
	for i, name := range made.fields {
		value, found := given(i, name)
		if !found {
			value = null
			if first := made.firsts[i]; first != nil {
				f := th.enter(made.slots[i])
				value = first(f)
				th.leave(f)
			}
		}
		object.fields[i] = value
	}
	return object
}

func (th *Thread) make(made *Class, values []Value) Value {
	first := made.method("init")
	object := th.fill(made, func(i int, name string) (Value, bool) {
		if first != nil || i >= len(values) || values[i] == missing {
			return null, false
		}
		return values[i], true
	})
	result := Value{p: object}
	if first != nil {
		th.callOn(result, first, values)
	}
	return result
}

func (th *Thread) callOn(self Value, fn *Func, values []Value) Value {
	fn.check(len(values))
	f := th.enter(fn.slots)
	f.v[0] = self
	fillUp(f.v[1:], copy(f.v[1:], values), fn.parameters)
	return fn.run(f)
}

// Gives back a field, or a method that remembers its object
func (o *Object) get(name string) Value {
	if i := o.place(name); i >= 0 {
		return o.fields[i]
	}
	if fn := o.class.method(name); fn != nil {
		self := Value{p: o}
		return Value{p: &Func{name: name, parameters: fn.parameters, least: fn.least, self: o, method: fn,
			native: func(th *Thread, values []Value) Value { return th.callOn(self, fn, values) }}}
	}
	fail("." + name + " doesn't exist here")
	return null
}

func (o *Object) set(name string, value Value) {
	i := o.place(name)
	if i < 0 {
		if o.class.method(name) != nil {
			fail("." + name + " can't be changed here")
		}
		fail("." + name + " doesn't exist here")
	}
	o.fields[i] = value
}

// Objects cross the network, and are saved, as a dictionary with the name of their class in it
const objectMark = "naga class"

func writeObject(th *Thread, out []byte, o *Object, depth int) []byte {
	if o.class.side != "both" && !th.saving {
		fail(fmt.Sprintf("'%s' belongs to %s, so its objects can't be sent. A class outside func frontend() and func backend() works on both sides.",
			o.class.name, places[o.class.side]))
	}
	out = quote(append(quote(append(out, '{'), objectMark), ": "...), o.class.name)
	for i, name := range o.class.fields {
		out = append(quote(append(out, ", "...), name), ": "...)
		out = writeJSON(th, out, o.fields[i], depth+1)
	}
	return append(out, '}')
}

const setMark, missingMark = "naga set", "naga missing"

func setIn(x *Dict) (items Value, is bool) {
	if len(x.keys) == 1 && x.keys[0] == setMark {
		_, is = x.values[0].p.(*List)
		return x.values[0], is
	}
	return null, false
}

// Makes objects again out of what came in. Only needed for text with "naga in it
func (th *Thread) revive(v Value, saved bool) Value {
	switch x := v.p.(type) {
	case *List:
		for i := range x.items {
			x.items[i] = th.revive(x.items[i], saved)
		}
	case *Dict:
		for i := range x.values {
			x.values[i] = th.revive(x.values[i], saved)
		}
		if more, is := setIn(x); is {
			return Value{p: setOf(th, more)}
		}
		at := x.find(objectMark)
		if at < 0 {
			return v
		}
		name, _ := x.values[at].p.(string)
		made := th.program.classes[name]
		if made == nil || made.side != "both" && !saved {
			return v
		}
		return Value{p: th.fill(made, func(_ int, field string) (Value, bool) {
			if i := x.find(field); i >= 0 {
				return x.values[i], true
			}
			return null, false
		})}
	}
	return v
}

// The parser

// class only means something special in front of a name, so it still works as a name itself
func (p *Parser) isClass() bool {
	if p.now.kind != tName || p.now.text != "class" {
		return false
	}
	after := p.tokens[min(p.position+1, len(p.tokens)-1)]
	return after.kind == tName || after.kind == tKeyword
}

func (p *Parser) class(side string, line int) *Item {
	p.next()
	item := &Item{kind: iClass, line: near(line, p.now.at), side: side, name: p.needName("a class name")}
	if p.now.kind == tName && p.now.text == "extends" {
		p.next()
		item.base = &Node{kind: nName, line: p.now.at, depth: 1}
		item.base.text = p.needName("a class name")
		if p.take(".") {
			item.base = sized(&Node{kind: nAttr, line: item.base.line, a: item.base, text: p.needName("a class name")})
		}
	}
	opening := p.need("{", "to start the class")
	for !p.take("}") {
		start := p.now.at
		switch {
		case p.now.kind == tEnd:
			mistake(opening.at, "this '{' is never closed. Add a '}'.")
		case p.take("let"):
			field := &Node{kind: nLet, line: near(start, p.now.at), text: p.needName("a variable name")}
			if p.take("=") {
				field.a = p.expr()
			}
			item.fields = append(item.fields, field)
		case p.isFunc():
			p.next()
			at := near(start, p.now.at)
			method := &Item{kind: iFn, line: at, side: side, name: p.needName("a function name")}
			p.inputs(method)
			item.methods = append(item.methods, method)
		default:
			mistake(start, "a class only has 'let' and 'func' in it, but found %s.", p.found())
		}
	}
	return item
}

// The checker

// Finds a field or a method, in the class or in one that it extends
func (c *Checker) member(item *Item, name string) (field *Node, method *Item) {
	for item != nil {
		for _, field := range item.fields {
			if field.text == name {
				return field, nil
			}
		}
		for _, method := range item.methods {
			if method.name == name {
				return nil, method
			}
		}
		item = c.above(item)
	}
	return nil, nil
}

func (c *Checker) above(item *Item) *Item {
	if item == nil || item.base == nil {
		return nil
	}
	return c.top[item.base.text]
}

// Checks a class from the outside: what it extends, and its names
func (c *Checker) shape(item *Item) {
	if item.base != nil {
		seen := map[string]bool{item.name: true}
		for one := item; one.base != nil; {
			wanted := one.base.text
			if one.base.kind == nAttr { // a library that isn't imported
				wanted = one.base.a.text + "." + wanted
			}
			if one = c.top[wanted]; one == nil || one.kind != iClass {
				mistake(item.base.line, "'%s' isn't a class, so '%s' can't extend it.", wanted, item.name)
			}
			if seen[wanted] {
				mistake(item.line, "'%s' ends up extending itself.", item.name)
			}
			seen[wanted] = true
		}
		if above := c.above(item); above.side != "both" && above.side != item.side {
			mistake(item.base.line, "'%s' belongs to %s, so '%s' has to be in %s too.", above.name, places[above.side], item.name, places[above.side])
		}
	}
	seen := map[string]int{}
	each := func(look func(word string, line int, method *Item)) {
		for _, field := range item.fields {
			look(field.text, field.line, nil)
		}
		for _, method := range item.methods {
			look(method.name, method.line, method)
		}
	}
	each(func(word string, line int, _ *Item) {
		if word == "constructor" || word == "__init__" {
			mistake(line, "use 'init' instead of '%s'.", word)
		}
		if word == "then" || word == "prototype" || word == "self" || word == "super" || strings.HasPrefix(word, "__") || strings.Contains(pythonWords, " "+word+" ") {
			mistake(line, "'%s' means something else in Python or JavaScript. Pick another name.", word)
		}
		if seen[word] != 0 {
			problem(line, "'%s' was already created on line %d. Pick another name.", word, lineOf(seen[word])).note(seen[word], "the first one").stop()
		}
		seen[word] = line
	})
	if item.base == nil {
		return
	}
	each(func(word string, line int, method *Item) {
		field, older := c.member(c.above(item), word)
		if field == nil && older == nil {
			return
		}
		if field != nil || method == nil {
			mistake(line, "'%s' already has '%s', and '%s' gets everything it has. Pick another name.", item.base.text, word, item.name)
		}
		if word != "init" && !(method.least() <= older.least() && len(method.parameters) >= len(older.parameters)) {
			mistake(line, "'%s' needs %s, like the one in '%s'.", word, older.needs("argument"), item.base.text)
		}
	})
}

func (c *Checker) class(item *Item) {
	c.enter(item.side)
	c.inside = item
	for _, field := range item.fields {
		c.scopes = []map[string]int{{}}
		if field.a != nil {
			c.expr(field.a)
		}
	}
	for _, method := range item.methods {
		c.scopes = []map[string]int{{"self": method.line}}
		c.parameters(method)
		c.drawing = method.name == "draw" && c.side == "client"
		c.block(method.body, "", 0)
		c.drawing = false
	}
	c.inside = nil
}

// The values that an object is made with, and which of them it can't do without
func (c *Checker) fields(item *Item) (names, needed []string) {
	if _, first := c.member(item, "init"); first != nil {
		for _, name := range first.parameters {
			names = append(names, strings.TrimSuffix(name, ".")) // see stepAside
		}
		return names, names[:first.least()]
	}
	if above := c.above(item); above != nil {
		names, needed = c.fields(above)
	}
	for _, field := range item.fields {
		names = append(names, field.text)
		if field.a == nil {
			needed = append(needed, field.text)
		}
	}
	return names, needed
}

func (c *Checker) canMake(item *Item, line int) {
	if item.side == "both" || item.side == c.side {
		return
	}
	if c.side == "both" {
		c.cannotShare(item.name, line)
	}
	mistake(line, "'%s' belongs to %s, so %s can't use it. A class outside func frontend() and func backend() works on both sides.",
		item.name, places[item.side], places[c.side])
}

// Checks how many values an object is made with
func (c *Checker) makes(item *Item, n *Node) {
	names, needed := c.fields(item)
	arrange(item.name, names, func(name string) bool { return slices.Contains(needed, name) }, n)
	line, amount := n.line, len(n.items)
	least := 0
	for i, name := range names {
		if len(needed) > 0 && name == needed[len(needed)-1] {
			least = i + 1
			break
		}
	}
	if amount < least || amount > len(names) {
		wanted, has := amounts(least, len(names), "argument"), ""
		if len(names) > 0 {
			has = " (" + strings.Join(names, ", ") + ")"
		}
		problem(line, "'%s' needs %s%s, but got %d.", item.name, wanted, has, amount).noteIn(item, "made here").stop()
	}
}

// Is it self.name or super.name, inside a class? Gives back the word in front
func (c *Checker) ofSelf(n *Node) string {
	if c.inside == nil || n.kind != nAttr {
		return ""
	}
	box := n.a
	if box.kind == nMine {
		box = box.a
	}
	if box.kind == nName && (box.text == "self" || box.text == "super") {
		return box.text
	}
	return ""
}

// Checks self.name(...) and super.name(...)
func (c *Checker) ownMethod(n, call *Node, thing string) {
	item, line := c.inside, call.line
	if c.ofSelf(n) == "super" {
		if _, method := c.member(c.above(item), n.text); method == nil {
			mistake(line, "'%s' doesn't extend a class with a func called '%s'.", item.name, n.text)
		}
		item = c.above(item)
	}
	_, method := c.member(item, n.text)
	if method == nil {
		unnamed(n.text, call.items)
		return
	}
	arrange(n.text, method.parameters, method.wants, call)
	if !method.fits(len(call.items)) {
		problem(line, "'%s' needs %s, but got %d.", n.text, method.needs(thing), len(call.items)).noteIn(method, "made here").stop()
	}
}

func (c *Checker) cannotShare(name string, line int) {
	mistake(line, "a class for both sides can't use '%s', because it can only use its own values and other classes "+
		"for both sides. Pass the value in, or move the class into func frontend() or func backend().", name)
}

// The JavaScript writer

func (w *jsWriter) class(item *Item) string {
	above, name := "_Object", mangle(item.name)
	if item.base != nil {
		above = mangle(item.base.text)
	}
	var out strings.Builder
	add := func(parts ...string) {
		for _, part := range parts {
			out.WriteString(part)
		}
		out.WriteByte('\n')
	}
	add("class ", name, " extends ", above, " {")
	var names, inputs []string
	if len(item.fields) > 0 {
		w.temporary = 0
		var firsts []string
		for _, field := range item.fields {
			word, first := quoteJS(field.text), "null"
			if field.a != nil {
				first = w.expr(field.a)
			}
			names = append(names, word)
			firsts = append(firsts, "        _self["+word+"] = Object.hasOwn(_given, "+word+") ? _given["+word+"] : "+first+";")
		}
		add("    static async _fill(_self, _given) {")
		out.WriteString(w.temporaries("        "))
		add("        await super._fill(_self, _given);")
		add(strings.Join(firsts, "\n"))
		add("    }")
	}
	for _, method := range item.methods {
		parameters := make([]string, len(method.parameters))
		for i, parameter := range method.parameters {
			parameters[i] = mangle(parameter)
		}
		add("    async ", method.name, "(", strings.Join(parameters, ", "), ") {")
		add(fmt.Sprintf("        _count(\"%s\", arguments, %s);", method.name, method.amount()))
		if len(parameters) > 0 {
			words := []string{strconv.Itoa(method.least())}
			for _, name := range method.parameters {
				words = append(words, quoteJS(strings.TrimSuffix(name, ".")))
			}
			inputs = append(inputs, quoteJS(method.name)+": ["+strings.Join(words, ", ")+"]")
		}
		add("        const self_ = this;")
		w.temporary = 0
		w.out.Reset()
		w.marks = w.marks[:0]
		w.block(method.body, "        ")
		out.WriteString(w.temporaries("        "))
		if item.file == "" {
			w.keepMarks(strings.Count(out.String(), "\n"))
		}
		out.WriteString(w.out.String())
		add("        return null;")
		add("    }")
	}
	add("}")
	out.WriteString("_class(" + name + ", " + quoteJS(item.name) + ", \"" + item.side + "\", [" + strings.Join(names, ", ") + "], {" + strings.Join(inputs, ", ") + "});")
	return out.String()
}
