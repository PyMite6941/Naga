// Stage 3: tree -> something that runs. Every piece of code becomes one small Go function
package main

import (
	"context"
	"os"
	"slices"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

// Frame holds the variables of one function call
type Frame struct {
	v      []Value
	th     *Thread
	fn     *Func
	at     int // the place of what it's doing now
	result Value
	each   func(x Value) bool // gets what yield gives. False means that nobody wants more
}

type flow uint8

const (
	goOn flow = iota
	goBreak
	goContinue
	goReturn
)

type Expr func(f *Frame) Value
type Test func(f *Frame) bool
type Stmt func(f *Frame) flow

// Step is one statement, and its place in the file
type Step struct {
	run Stmt
	at  int
}

type Func struct {
	name       string
	word       string   // for a method, its name without the class
	file       string   // the library that it's from, or nothing
	parameters int      // -1 for any amount
	least      int      // how many it can't do without
	inputs     []string // for a method, what its values are called
	small      bool     // x => x * 2
	slots      int
	names      map[string]int // variable -> its slot
	body       []Step
	native     func(th *Thread, a []Value) Value
	id         int // for python

	self   *Object // for a method that was taken from its object
	method *Func
}

func (fn *Func) said() string {
	if fn.word != "" {
		return fn.word
	}
	return fn.name
}

// Stops if this isn't how many values it takes
func (fn *Func) check(amount int) {
	if fn.parameters >= 0 && (amount < fn.least || amount > fn.parameters) {
		name := "'" + fn.said() + "'"
		if fn.small {
			name = "this func"
		}
		fail(name + " needs " + amounts(fn.least, fn.parameters, "argument"))
	}
}

// Marks the values from there on as left out, so they get the ones after the = in the func
func fillUp(v []Value, from, to int) {
	for ; from < to; from++ {
		v[from] = missing
	}
}

type Global struct{ v Value }

// Program is a program that's ready to run.
//
// Only one thread runs Naga code at a time, so two visitors can't break the same list. It lets go of
// the lock while it waits for a file, the internet or Python, and now and then in long loops.
type Program struct {
	lock        sync.Mutex
	shared      bool // is there more than one thread?
	interrupted atomic.Bool
	functions   map[string]*Func
	streams     map[string]bool // the functions with yield
	globals     map[string]*Global
	mine        map[string]func(th *Thread) Value // a private let -> what makes its first value
	visitors    map[string]*Visitor
	classes     map[string]*Class
	linker      *Linker
	name        string // of the file
	source      string
	values      bool // can a mistake show what's in the variables?
	folder      string
	words       []string
	bridge      Bridge
	private     bool   // can't it send anything out?
	page        bool   // is there a page?
	testing     string // the folder for tables and accounts while a test runs, or nothing
	saved       Saved
	generation  int64         // goes up each time some code could have changed something
	wake        chan struct{} // closed when that happens, if a page is waiting for it
	watchers    atomic.Int32
	unpack      func() (python, folder string, err error) // for a built program with Python inside
}

func newProgram(linker *Linker, folder string, words []string) *Program {
	return &Program{linker: linker, folder: folder, words: words, functions: map[string]*Func{}, streams: map[string]bool{}, globals: map[string]*Global{}, mine: map[string]func(*Thread) Value{}, visitors: map[string]*Visitor{}, classes: map[string]*Class{}, wake: make(chan struct{})}
}

// Unlocks, and tells the pages that something could have changed
func (p *Program) release() {
	p.generation++
	if p.watchers.Load() > 0 {
		close(p.wake)
		p.wake = make(chan struct{})
	}
	p.lock.Unlock()
}

// Thread is one visitor's request, or the main program
type Thread struct {
	program *Program
	frames  []*Frame
	depth   int
	ticks   int
	line    *Line           // the connection to python, if it was used
	context context.Context // ends when the visitor leaves, or nil
	saving  bool            // is this for the file with saved variables?
	failure *Fail           // the last mistake that attempt found
	visitor *Visitor        // whose request this is, or nil
}

const maxCalls = 10_000

func (th *Thread) enter(slots int) *Frame {
	if th.depth == maxCalls {
		fail("a function keeps calling itself")
	}
	if th.depth == len(th.frames) {
		th.frames = append(th.frames, &Frame{th: th})
	}
	f := th.frames[th.depth]
	th.depth++
	if cap(f.v) < slots {
		f.v = make([]Value, slots)
	}
	f.v = f.v[:slots]
	f.at = 0
	return f
}

func (th *Thread) leave(f *Frame) {
	clear(f.v)
	f.result = Value{}
	th.depth--
}

func (th *Thread) tick() {
	th.ticks++
	if th.ticks&1023 == 0 {
		th.rest()
	}
}

func (th *Thread) rest() {
	if th.program.interrupted.Load() {
		panic(stopped{})
	}
	if th.program.shared {
		th.program.release()
		th.program.lock.Lock()
	}
}

// Ctrl+C in the shell
type stopped struct{}

// Runs something slow while other visitors go on. It can't touch any Naga values
func (th *Thread) wait(work func()) {
	th.program.release()
	defer th.program.lock.Lock()
	work()
}

// Runs work, and gives back the error message if there was one
func (th *Thread) attempt(work func()) (message string, failed bool) {
	return th.try(work, true)
}

// With explain, it also remembers where the mistake was
func (th *Thread) try(work func(), explain bool) (message string, failed bool) {
	depth := th.depth
	defer func() {
		if problem := recover(); problem != nil {
			found, ok := problem.(*Fail)
			if !ok {
				panic(problem)
			}
			if explain {
				if found.calls == nil {
					found.calls = th.trace(0)
				}
				th.failure = found
			}
			th.depth = depth
			message, failed = found.message, true
		}
	}()
	work()
	return "", false
}

// Runs work, and gives back what stopped it, so something else can run before that goes on
func (th *Thread) hold(work func()) (problem any) {
	depth := th.depth
	defer func() {
		if problem = recover(); problem != nil {
			if found, ok := problem.(*Fail); ok && found.calls == nil {
				found.calls = th.trace(0)
			}
			th.depth = depth
		}
	}()
	work()
	return nil
}

func (fn *Func) run(f *Frame) Value {
	f.th.tick()
	result := null
	f.fn = fn
	for i := range fn.body {
		s := &fn.body[i]
		f.at = s.at
		if s.run(f) == goReturn {
			result = f.result
			break
		}
	}
	f.th.leave(f)
	return result
}

func (th *Thread) call(function Value, a []Value) Value {
	switch fn := function.p.(type) {
	case *Func:
		fn.check(len(a))
		if fn.native != nil {
			return fn.native(th, a)
		}
		f := th.enter(fn.slots)
		fillUp(f.v, copy(f.v, a), fn.parameters)
		return fn.run(f)
	case *PyObject:
		return th.python("call", "", append([]Value{function}, a...)...)
	}
	fail("this isn't a function, so it can't be called")
	return null
}

// Runs a function with yield. work gets every value, and gives back false to stop
func (th *Thread) stream(fn *Func, a []Value, work func(x Value) bool) {
	f := th.enter(max(fn.slots, len(a)))
	fillUp(f.v, copy(f.v, a), fn.parameters)
	problem, failed := "", false
	f.each = func(x Value) bool {
		more := false
		// A mistake in the loop isn't a mistake in the function, so a try inside the function can't catch it
		problem, failed = th.attempt(func() { more = work(x) })
		return more && !failed
	}
	fn.run(f)
	f.each = nil
	if failed {
		if th.failure != nil && th.failure.message == problem {
			panic(th.failure) // it still knows where it was
		}
		fail(problem)
	}
}

// Loading

func (p *Program) load(th *Thread, tree *Tree) {
	for _, item := range tree.functions {
		if item.side == "server" {
			p.functions[item.name] = &Func{name: item.name, parameters: len(item.parameters), least: item.least()}
			p.streams[item.name] = item.yields
		}
	}
	for _, items := range [][]*Item{tree.imports, tree.shared} {
		for _, item := range items {
			if item.isPrivate() {
				p.mine[item.name] = func(th *Thread) Value { return p.evaluate(th, item.value, item.file) }
			} else if item.kind == iPython || item.kind == iShared && item.side != "client" {
				p.globals[item.name] = &Global{}
			}
		}
	}
	p.defineClasses(tree.classes)
	for _, item := range tree.functions {
		if item.side == "server" {
			p.define(item)
		}
	}
	for _, item := range tree.imports {
		if item.kind == iPython {
			p.globals[item.name].v = th.python("import", item.pkg)
		}
	}
	for _, item := range tree.shared {
		if item.side != "client" && !item.isPrivate() {
			if old := p.saved.old; item.side == "saved" && old != nil && old.find(item.name) >= 0 {
				p.globals[item.name].v = th.revive(old.values[old.find(item.name)], true)
			} else {
				p.globals[item.name].v = p.evaluate(th, item.value, item.file)
			}
		}
	}
}

// Starts the background work of every. It takes turns with everything else
func (p *Program) startTimers(tree *Tree) {
	for _, item := range timers(tree, "server") {
		p.shared = true
		fn, wait := p.functions[item.name], time.Duration(numberOf(item.body[0].typ).n*float64(time.Second))
		go func() {
			defer stopOnExit()
			th := &Thread{program: p}
			for {
				time.Sleep(wait)
				p.lock.Lock()
				message, failed := th.attempt(func() { th.call(Value{p: fn}, nil) })
				if problem, broken := th.attempt(func() { p.keep(th, wait) }); broken && !failed {
					message, failed = problem, true
				}
				p.release()
				if failed {
					p.complain(th, "error in 'every'", message)
				}
			}
		}()
	}
}

func (p *Program) define(item *Item) {
	c := &compiler{program: p, slots: map[string]int{}}
	for _, name := range item.parameters {
		c.slot(name)
	}
	fn := p.functions[item.name]
	fn.parameters, fn.least = len(item.parameters), item.least()
	if native := nativeStreams[item.name]; native != nil && p.linker.hasNative(item.name) {
		amount := len(item.parameters)
		fn.body = []Step{{run: func(f *Frame) flow { native(f.th, f.v[:amount], f.each); return goReturn }}}
	} else if native := natives[item.name]; native != nil && p.linker.hasNative(item.name) {
		amount := len(item.parameters)
		for _, n := range item.body {
			if n.kind == nType || n.kind == nDefault {
				fn.body = append(fn.body, Step{run: c.statement(n)})
			}
		}
		fn.body = append(fn.body, Step{run: func(f *Frame) flow {
			f.result = native(f.th, f.v[:amount])
			return goReturn
		}})
	} else {
		fn.body = c.block(item.body)
	}
	fn.slots, fn.names, fn.file = len(c.slots), c.slots, item.file
}

func (p *Program) evaluate(th *Thread, n *Node, file string) Value {
	c := &compiler{program: p, slots: map[string]int{}}
	work := c.expr(n)
	f := th.enter(len(c.slots))
	f.fn, f.at = &Func{file: file, names: c.slots}, n.line
	result := work(f)
	th.leave(f)
	return result
}

// Compiling

type compiler struct {
	program *Program
	slots   map[string]int // variable -> its place in the frame
	class   *Class         // the class that this code is in
}

func (c *compiler) slot(name string) int {
	i, found := c.slots[name]
	if !found {
		i = len(c.slots)
		c.slots[name] = i
	}
	return i
}

func (c *compiler) block(body []*Node) []Step {
	result := make([]Step, len(body))
	for i, n := range body {
		result[i] = Step{c.statement(n), n.line}
	}
	return result
}

func runAll(body []Step, f *Frame) flow {
	for i := range body {
		s := &body[i]
		f.at = s.at
		if next := s.run(f); next != goOn {
			return next
		}
	}
	return goOn
}

func (c *compiler) statement(n *Node) Stmt {
	switch n.kind {
	case nLet:
		value, slot := c.expr(n.a), c.slot(n.text)
		return func(f *Frame) flow { f.v[slot] = value(f); return goOn }
	case nReturn:
		if n.a == nil {
			return func(f *Frame) flow { f.result = null; return goReturn }
		}
		value := c.expr(n.a)
		return func(f *Frame) flow { f.result = value(f); return goReturn }
	case nYield:
		value := c.expr(n.a)
		return func(f *Frame) flow {
			if !f.each(value(f)) {
				return goReturn
			}
			return goOn
		}
	case nIf:
		test, then, other := c.test(n.a), c.block(n.items), c.block(n.other)
		return func(f *Frame) flow {
			if test(f) {
				return runAll(then, f)
			}
			return runAll(other, f)
		}
	case nWhile:
		test, body, at := c.test(n.a), c.block(n.items), n.a.line
		return func(f *Frame) flow {
			for ; test(f); f.at = at {
				f.th.tick()
				if next := runAll(body, f); next == goBreak {
					break
				} else if next == goReturn {
					return next
				}
			}
			return goOn
		}
	case nFor:
		return c.loop(n)
	case nAssign:
		return c.assign(n)
	case nTry:
		body := c.block(n.items)
		slot := -1
		if n.text != "" {
			slot = c.slot(n.text)
		}
		caught := c.block(n.other)
		if n.c != nil {
			last, catches := c.block(n.c.items), n.yes
			return func(f *Frame) flow {
				next := goOn
				problem := f.th.hold(func() { next = runAll(body, f) })
				if found, ok := problem.(*Fail); ok && catches {
					if slot >= 0 {
						f.v[slot] = text(found.message)
					}
					problem = f.th.hold(func() { next = runAll(caught, f) })
				}
				runAll(last, f)
				if problem != nil {
					panic(problem)
				}
				return next
			}
		}
		return func(f *Frame) flow {
			next := goOn
			message, failed := f.th.try(func() { next = runAll(body, f) }, false)
			if !failed {
				return next
			}
			if slot >= 0 {
				f.v[slot] = text(message)
			}
			return runAll(caught, f)
		}
	case nType:
		slot, kind, name := c.slot(n.text), n.typ, strings.TrimSuffix(n.text, ".")
		return func(f *Frame) flow { needType(f.th, f.v[slot], kind, name); return goOn }
	case nDefault:
		value, slot := c.expr(n.a), c.slot(n.text)
		return func(f *Frame) flow {
			if f.v[slot] == missing {
				f.v[slot] = value(f)
			}
			return goOn
		}
	case nEvery:
		return func(f *Frame) flow { return goOn }
	case nBreak:
		return func(f *Frame) flow { return goBreak }
	case nContinue:
		return func(f *Frame) flow { return goContinue }
	}
	value := c.expr(n.a)
	return func(f *Frame) flow { value(f); return goOn }
}

func (c *compiler) loop(n *Node) Stmt {
	if isRange(n.a) {
		// Counting doesn't need the whole list in memory
		limits := c.all(n.a.items)
		slot, body := c.slot(n.text), c.block(n.items)
		return func(f *Frame) flow {
			var space [3]Value
			for i, limit := range limits {
				space[i] = limit(f)
			}
			start, stop, step := steps(f.th, space[:len(limits)])
			for x := start; step > 0 && x < stop || step < 0 && x > stop; x += step {
				f.th.tick()
				f.v[slot] = number(x)
				if next := runAll(body, f); next == goBreak {
					break
				} else if next == goReturn {
					return next
				}
			}
			return goOn
		}
	}
	var over Expr
	var stream *Func
	var arguments []Expr
	if n.a.kind == nCall && n.a.a.kind == nName && c.program.streams[n.a.a.text] {
		stream, arguments = c.program.functions[n.a.a.text], c.all(n.a.items)
	} else {
		over = c.expr(n.a)
	}
	slot, body, at := c.slot(n.text), c.block(n.items), n.a.line
	return func(f *Frame) flow {
		result := goOn
		work := func(x Value) bool {
			f.v[slot] = x
			next := runAll(body, f)
			f.at = at
			if next == goReturn {
				result = next
			}
			return next != goBreak && next != goReturn
		}
		if stream != nil {
			f.th.stream(stream, collect(f, arguments), work)
		} else {
			each(f.th, over(f), work)
		}
		return result
	}
}

// Gives every item to work, until work gives back false
func each(th *Thread, box Value, work func(x Value) bool) {
	switch b := box.p.(type) {
	case *List:
		// The list can change while it's being used, like in Python
		for i := 0; i < len(b.items); i++ {
			th.tick()
			if !work(b.items[i]) {
				return
			}
		}
	case string:
		for _, c := range b {
			th.tick()
			if !work(text(string(c))) {
				return
			}
		}
	case *Set:
		for _, x := range append([]Value{}, b.items...) {
			th.tick()
			if !work(x) {
				return
			}
		}
	case *Dict:
		for _, key := range append([]string{}, b.keys...) {
			th.tick()
			if !work(text(key)) {
				return
			}
		}
	case *PyObject:
		steps := th.python("iter", "", box)
		for {
			th.tick()
			// One item in a list, or an empty list at the end
			next := th.python("next", "", steps).p.(*List)
			if len(next.items) == 0 || !work(next.items[0]) {
				return
			}
		}
	default:
		fail("for needs a list, a string or a dictionary")
	}
}

func (c *compiler) assign(n *Node) Stmt {
	value := c.expr(n.b)
	switch n.a.kind {
	case nName:
		if slot, local := c.slots[n.a.text]; local {
			return func(f *Frame) flow { f.v[slot] = value(f); return goOn }
		}
		if name := n.a.text; c.program.mine[name] != nil {
			return func(f *Frame) flow { v := value(f); f.th.visit(name).values[name] = v; return goOn }
		}
		global := c.program.globals[n.a.text]
		return func(f *Frame) flow { global.v = value(f); return goOn }
	case nAttr:
		box, name := c.expr(n.a.a), n.a.text
		if i := c.ownField(n.a); i >= 0 {
			return func(f *Frame) flow { v := value(f); f.v[0].p.(*Object).fields[i] = v; return goOn }
		}
		return func(f *Frame) flow {
			b, v := box(f), value(f)
			switch b := b.p.(type) {
			case *Object:
				b.set(name, v)
				return goOn
			}
			switch b.p.(type) {
			case *PyObject:
				f.th.python("setattr", name, b, v)
			case *Dict:
				fail(`use ["` + name + `"] to change a dictionary`)
			default:
				fail("." + name + " can't be changed here")
			}
			return goOn
		}
	}
	box, key := c.expr(n.a.a), c.expr(n.a.b)
	return func(f *Frame) flow {
		b, k := box(f), key(f)
		set(f.th, b, k, value(f))
		return goOn
	}
}

// The place of self.name, or -1. A class that extends this one has its own fields after these, so it's always the same
func (c *compiler) ownField(n *Node) int {
	if c.class != nil && n.a.kind == nName && n.a.text == "self" {
		if i, found := c.class.places[n.text]; found {
			return i
		}
	}
	return -1
}

func (c *compiler) all(items []*Node) []Expr {
	result := make([]Expr, len(items))
	for i, n := range items {
		result[i] = c.expr(n)
	}
	return result
}

func (c *compiler) test(n *Node) Test {
	at := n.line
	switch n.kind {
	case nNot:
		inner := c.test(n.a)
		return func(f *Frame) bool { return !inner(f) }
	case nBin:
		switch n.text {
		case "and":
			a, b := c.test(n.a), c.test(n.b)
			return func(f *Frame) bool { return a(f) && b(f) }
		case "or":
			a, b := c.test(n.a), c.test(n.b)
			return func(f *Frame) bool { return a(f) || b(f) }
		case "in":
			a, b := c.expr(n.a), c.expr(n.b)
			return func(f *Frame) bool { x, y := a(f), b(f); f.at = at; return has(f.th, x, y) }
		case "==", "!=":
			a, b, same := c.expr(n.a), c.expr(n.b), n.text == "=="
			return func(f *Frame) bool {
				x, y := a(f), b(f)
				if x.p == nil && y.p == nil {
					return (x.n == y.n) == same
				}
				if isPython(x) || isPython(y) {
					return isTrue(f.th, compareInPython(f.th, n.text, x, y))
				}
				return equal(f.th, x, y, 0) == same
			}
		case "<":
			a, b := c.expr(n.a), c.expr(n.b)
			return func(f *Frame) bool {
				x, y := a(f), b(f)
				if x.p == nil && y.p == nil {
					return x.n < y.n
				}
				f.at = at
				return compare(f.th, "<", x, y)
			}
		case ">", "<=", ">=":
			a, b, symbol := c.expr(n.a), c.expr(n.b), n.text
			return func(f *Frame) bool { x, y := a(f), b(f); f.at = at; return compare(f.th, symbol, x, y) }
		}
	}
	value := c.expr(n)
	return func(f *Frame) bool {
		v := value(f)
		if _, is := v.p.(boolKind); is {
			return v.n != 0
		}
		return isTrue(f.th, v)
	}
}

func constant(v Value) Expr { return func(*Frame) Value { return v } }

func (c *compiler) expr(n *Node) Expr {
	at := n.line
	switch n.kind {
	case nNum:
		return constant(numberOf(n.text))
	case nStr:
		return constant(text(n.text))
	case nBool:
		return constant(truth(n.yes))
	case nNull:
		return constant(null)
	case nName:
		if slot, local := c.slots[n.text]; local {
			return func(f *Frame) Value { return f.v[slot] }
		}
		if fn := c.program.functions[n.text]; fn != nil {
			return constant(Value{p: fn})
		}
		if name := n.text; c.program.mine[name] != nil {
			return func(f *Frame) Value { f.at = at; return f.th.mine(name) }
		}
		global := c.program.globals[n.text]
		return func(*Frame) Value { return global.v }
	case nList:
		items := c.all(n.items)
		return func(f *Frame) Value {
			result := make([]Value, len(items))
			for i, item := range items {
				result[i] = item(f)
			}
			return list(result)
		}
	case nDict:
		keys, items, worked := n.keys, c.all(n.items), make([]Expr, len(n.items))
		for i, key := range n.other {
			if key != nil {
				worked[i] = c.expr(key)
			}
		}
		return func(f *Frame) Value {
			result := &Dict{keys: make([]string, 0, len(keys)), values: make([]Value, 0, len(keys))}
			for i, item := range items {
				key := keys[i]
				if worked[i] != nil {
					found := worked[i](f)
					f.at = at
					key = keyOf(found)
				}
				result.set(key, item(f))
			}
			return Value{p: result}
		}
	case nNot:
		test := c.test(n.a)
		return func(f *Frame) Value { return truth(!test(f)) }
	case nNeg:
		value := c.expr(n.a)
		return func(f *Frame) Value { v := value(f); f.at = at; return neg(f.th, v) }
	case nIndex:
		box, key := c.expr(n.a), c.expr(n.b)
		return func(f *Frame) Value { b, k := box(f), key(f); f.at = at; return get(f.th, b, k) }
	case nSlice:
		box, start, stop := c.expr(n.a), constant(null), constant(null)
		if n.b != nil {
			start = c.expr(n.b)
		}
		if n.c != nil {
			stop = c.expr(n.c)
		}
		return func(f *Frame) Value {
			b, from, to := box(f), start(f), stop(f)
			f.at = at
			return slice(f.th, b, from, to)
		}
	case nMine, nNamed:
		return c.expr(n.a)
	case nPick:
		test, then, other := c.test(n.a), c.expr(n.b), c.expr(n.c)
		return func(f *Frame) Value {
			if test(f) {
				return then(f)
			}
			return other(f)
		}
	case nComp:
		return c.listOf(n)
	case nMissing:
		return constant(missing)
	case nSmall:
		return c.small(n)
	case nAttr:
		if i := c.ownField(n); i >= 0 {
			return func(f *Frame) Value { return f.v[0].p.(*Object).fields[i] }
		}
		box, name := c.expr(n.a), n.text
		return func(f *Frame) Value { b := box(f); f.at = at; return attribute(f.th, b, name) }
	case nCall:
		return c.call(n)
	}
	return c.binary(n)
}

// x => x * 2. It remembers the variables around it as they are when it's made
func (c *compiler) small(n *Node) Expr {
	inner := &compiler{program: c.program, slots: map[string]int{}, class: c.class}
	if c.class != nil {
		inner.slot("self") // always the first one
	}
	names, around := strings.Fields(n.text), strings.Fields(n.typ)
	first := len(inner.slots)
	for _, name := range names {
		inner.slot(name)
	}
	from := make([]int, len(around))
	to := len(inner.slots)
	for i, name := range around {
		from[i] = c.slots[name]
		inner.slot(name)
	}
	body, at := inner.expr(n.a), n.a.line
	inside := &Func{name: "a small func", names: inner.slots, slots: len(inner.slots)}
	return func(f *Frame) Value {
		inside.file = f.fn.file
		kept := make([]Value, len(from))
		for i, slot := range from {
			kept[i] = f.v[slot]
		}
		self := null
		if first == 1 {
			self = f.v[0]
		}
		return Value{p: &Func{name: "small", small: true, parameters: len(names), least: len(names), native: func(th *Thread, a []Value) Value {
			th.tick()
			g := th.enter(inside.slots)
			g.fn, g.at = inside, at
			if first == 1 {
				g.v[0] = self
			}
			copy(g.v[first:], a)
			copy(g.v[to:], kept)
			result := body(g)
			th.leave(g)
			return result
		}}}
	}
}

// [value for names in list if test]
func (c *compiler) listOf(n *Node) Expr {
	over, names := c.expr(n.b), strings.Split(n.text, " ")
	slots := make([]int, len(names))
	for i, name := range names {
		slots[i] = c.slot(name)
	}
	test := func(*Frame) bool { return true }
	if n.c != nil {
		test = c.test(n.c)
	}
	value := c.expr(n.a)
	return func(f *Frame) Value {
		box, result := over(f), &List{}
		one := func(x Value) bool {
			if len(slots) == 1 {
				f.v[slots[0]] = x
			} else {
				for i, part := range x.p.(*List).items {
					f.v[slots[i]] = part
				}
			}
			if test(f) {
				result.items = append(result.items, value(f))
			}
			return true
		}
		if len(slots) > 1 {
			// Every item is taken apart before the first value, so a wrong one stops it at the start
			items := &List{}
			each(f.th, box, func(x Value) bool { items.items = append(items.items, parts(f.th, x, len(slots))); return true })
			box = Value{p: items}
		}
		each(f.th, box, one)
		return Value{p: result}
	}
}

func (c *compiler) binary(n *Node) Expr {
	at := n.line
	switch n.text {
	case "and":
		a, b := c.expr(n.a), c.expr(n.b)
		return func(f *Frame) Value {
			if left := a(f); !isTrue(f.th, left) {
				return left
			}
			return b(f)
		}
	case "or":
		a, b := c.expr(n.a), c.expr(n.b)
		return func(f *Frame) Value {
			if left := a(f); isTrue(f.th, left) {
				return left
			}
			return b(f)
		}
	case "in":
		test := c.test(n)
		return func(f *Frame) Value { return truth(test(f)) }
	}
	a, b := c.expr(n.a), c.expr(n.b)
	switch n.text {
	case "==", "!=", "<", ">", "<=", ">=":
		symbol := n.text
		return func(f *Frame) Value {
			x, y := a(f), b(f)
			f.at = at
			if isPython(x) || isPython(y) {
				return compareInPython(f.th, symbol, x, y)
			}
			if symbol == "==" || symbol == "!=" {
				return truth(equal(f.th, x, y, 0) == (symbol == "=="))
			}
			return truth(compare(f.th, symbol, x, y))
		}
	}
	// The most common ones look for two numbers first
	switch n.text {
	case "+":
		return func(f *Frame) Value {
			x, y := a(f), b(f)
			if x.p == nil && y.p == nil {
				return Value{n: x.n + y.n}
			}
			f.at = at
			return add(f.th, x, y)
		}
	case "+=":
		return func(f *Frame) Value {
			x, y := a(f), b(f)
			if x.p == nil && y.p == nil {
				return Value{n: x.n + y.n}
			}
			f.at = at
			return grow(f.th, x, y)
		}
	case "-":
		return func(f *Frame) Value {
			x, y := a(f), b(f)
			if x.p == nil && y.p == nil {
				return Value{n: x.n - y.n}
			}
			f.at = at
			return sub(f.th, x, y)
		}
	}
	work := map[string]func(th *Thread, a, b Value) Value{"*": mul, "/": div, "%": mod, "//": floor, "**": pow}[n.text]
	return func(f *Frame) Value { x, y := a(f), b(f); f.at = at; return work(f.th, x, y) }
}

func (c *compiler) call(n *Node) Expr {
	arguments, at := c.all(n.items), n.line
	if n.a.kind == nAttr {
		return c.callMethod(n, arguments)
	}
	if n.a.kind == nName {
		if _, found := builtins[n.a.text]; found {
			work := callBuiltin(n.a.text, arguments, at)
			return work
		}
		if c.program.classes[n.a.text] != nil {
			name := n.a.text // looked up each time, because the shell can replace it
			return func(f *Frame) Value {
				values := collect(f, arguments)
				f.at = at
				return f.th.make(f.th.program.classes[name], values)
			}
		}
		if fn := c.program.functions[n.a.text]; fn != nil {
			return func(f *Frame) Value {
				if fn.parameters != len(arguments) {
					fn.check(len(arguments))
				}
				inner := f.th.enter(max(fn.slots, len(arguments)))
				for i, argument := range arguments {
					inner.v[i] = argument(f)
				}
				fillUp(inner.v, len(arguments), fn.parameters)
				f.at = at
				return fn.run(inner)
			}
		}
	}
	function := c.expr(n.a)
	return func(f *Frame) Value {
		fn, values := function(f), collect(f, arguments)
		f.at = at
		return f.th.call(fn, values)
	}
}

func collect(f *Frame, arguments []Expr) []Value {
	values := make([]Value, len(arguments))
	for i, argument := range arguments {
		values[i] = argument(f)
	}
	return values
}

func (c *compiler) callMethod(n *Node, arguments []Expr) Expr {
	at := n.line
	if n.a.a.kind == nName && n.a.a.text == "super" {
		above, name := c.class.above, n.a.text
		return func(f *Frame) Value {
			values := collect(f, arguments)
			f.at = at
			return f.th.callOn(f.v[0], above.method(name), values)
		}
	}
	box, name := c.expr(n.a.a), n.a.text
	var named Expr
	if last := len(n.items) - 1; last >= 0 && n.items[last].kind == nNamed {
		all := &Node{kind: nDict, line: n.line}
		for i, item := range n.items {
			if item.kind == nNamed {
				arguments = arguments[:min(i, len(arguments))]
				all.keys, all.other, all.items = append(all.keys, item.text), append(all.other, nil), append(all.items, item.a)
			}
		}
		named = c.expr(all)
	}
	return func(f *Frame) Value {
		b := box(f)
		if named != nil && !isPython(b) {
			values, given := collect(f, arguments), named(f).p.(*Dict)
			f.at = at
			return f.th.callNamed(b, name, values, given)
		}
		if isPython(b) {
			if named != nil {
				values := collect(f, arguments)
				values = append([]Value{b, named(f)}, values...)
				f.at = at
				return f.th.python("named", name, values...)
			}
			values := append([]Value{b}, collect(f, arguments)...)
			f.at = at
			return f.th.python("method", name, values...)
		}
		if object, is := b.p.(*Object); is {
			if fn := object.class.method(name); fn != nil {
				if fn.parameters != len(arguments) {
					fn.check(len(arguments))
				}
				inner := f.th.enter(fn.slots)
				inner.v[0] = b
				for i, argument := range arguments {
					inner.v[i+1] = argument(f)
				}
				fillUp(inner.v[1:], len(arguments), fn.parameters)
				f.at = at
				return fn.run(inner)
			}
			f.at = at
			function, values := object.get(name), collect(f, arguments)
			f.at = at
			return f.th.call(function, values)
		}
		method := findMethod(b, name)
		values := collect(f, arguments)
		f.at = at
		return method(f.th, b, values)
	}
}

// dog.say(word="hi"), or people.sort(key=age)
func (th *Thread) callNamed(box Value, name string, values []Value, named *Dict) Value {
	if object, is := box.p.(*Object); is {
		if fn := object.class.method(name); fn != nil {
			return th.callOn(box, fn, fn.arrange(name, values, named))
		}
	}
	people, is := box.p.(*List)
	if !is || name != "sort" {
		fail("values with a name only work for your own funcs, and functions from Python packages")
	}
	key, reverse := null, no
	for i, word := range named.keys {
		switch word {
		case "key":
			key = named.values[i]
		case "reverse":
			reverse = named.values[i]
		default:
			fail("'sort' doesn't have '" + word + "'. It has key and reverse.")
		}
	}
	if len(values) > 0 {
		fail("'sort' needs 0 arguments")
	}
	people.items = sortedBy(th, box, key, reverse)
	return null
}

func (fn *Func) arrange(word string, values []Value, named *Dict) []Value {
	before, last := len(values), -1
	names := make([]string, len(fn.inputs))
	for i, name := range fn.inputs {
		names[i] = strings.TrimSuffix(name, ".")
	}
	for _, name := range named.keys {
		i := slices.Index(names, name)
		if i < 0 {
			has := strings.Join(names, ", ")
			if has == "" {
				has = "no values"
			}
			fail("'" + word + "' doesn't have '" + name + "'. It has " + has + ".")
		}
		if i < before {
			fail("'" + name + "' already has a value, because the values without a name are used first.")
		}
		last = max(last, i)
	}
	for i := before; i <= last; i++ {
		if at := named.find(names[i]); at >= 0 {
			values = append(values, named.values[at])
		} else if i < fn.least {
			fail("'" + word + "' needs a value for '" + names[i] + "' too.")
		} else {
			values = append(values, missing)
		}
	}
	return values
}

func callBuiltin(name string, arguments []Expr, at int) Expr {
	switch name {
	case "print":
		return func(f *Frame) Value {
			said := make([]string, len(arguments))
			for i, value := range collect(f, arguments) {
				said[i] = str(f.th, value)
			}
			os.Stdout.WriteString(painted(os.Stdout, strings.Join(said, " ")) + "\n")
			return null
		}
	case "input":
		return func(f *Frame) Value {
			question := ""
			for _, value := range collect(f, arguments) {
				question = str(f.th, value)
			}
			return ask(f.th, painted(os.Stdout, question))
		}
	}
	if work := spares[name]; work != nil {
		return func(f *Frame) Value { values := collect(f, arguments); f.at = at; return work(f.th, values) }
	}
	first := arguments[0]
	switch name {
	case "len":
		return func(f *Frame) Value { v := first(f); f.at = at; return length(f.th, v) }
	case "str":
		return func(f *Frame) Value { v := first(f); f.at = at; return text(str(f.th, v)) }
	case "push":
		second := arguments[1]
		return func(f *Frame) Value { b, v := first(f), second(f); f.at = at; return push(f.th, b, v) }
	case "fail":
		return func(f *Frame) Value { v := first(f); f.at = at; fail(str(f.th, v)); return null }
	}
	return func(f *Frame) Value { values := collect(f, arguments); f.at = at; return makeRange(f.th, values) }
}
