// Joins a program and the libraries it imports into one tree. See "Libraries" in COMPILER.md
package main

import (
	"os"
	"path"
	"path/filepath"
	"slices"
	"sort"
	"strconv"
	"strings"
	"unicode/utf8"

	naga "github.com/PyMite6941/Naga"
)

// A page can't call these directly. Otherwise a visitor could pick any file or address
var serverOnly = map[string]bool{"data": true, "database": true, "files": true, "internet": true, "search": true, "system": true, "time": true}

// What a private program can use from something on the page. Anything else could reach the whole browser
const harmless = " append capitalize center checked clear copy count endswith extend find get index insert isalnum isalpha isdigit islower " +
	"isspace isupper items join keys ljust lower lstrip partition pop push remove removeprefix removesuffix replace reverse rfind " +
	"rindex rjust rpartition rsplit rstrip setdefault sort split splitlines startswith strip textContent title update upper value values zfill "

func own(path string) string {
	data, err := naga.Files.ReadFile("naga/" + path)
	if err != nil {
		panic(err)
	}
	return strings.ReplaceAll(string(data), "\r\n", "\n")
}

func ownLibraries() []string {
	entries, _ := naga.Files.ReadDir("naga/library")
	var names []string
	for _, entry := range entries {
		names = append(names, strings.TrimSuffix(entry.Name(), ".naga"))
	}
	sort.Strings(names)
	return names
}

// Cleans up what was read from a .naga file
func decode(name string, data []byte) string {
	if !utf8.Valid(data) {
		mistake(1, "%s isn't saved as UTF-8 text.", name)
	}
	return strings.ReplaceAll(strings.TrimPrefix(string(data), "\ufeff"), "\r\n", "\n")
}

const packages = "naga_env/libraries"

type Library struct {
	name    string // what everything in it starts with. It's in the output, so it only has letters, digits and _
	key     string // own:math, or the path of its file from the program's folder
	builtIn bool
	tree    *Tree
}

type Linker struct {
	name      string // of the program
	program   string // its file
	folder    string
	packed    map[string]string // the libraries inside a built program
	libraries []*Library
	loading   []string
	names     map[string]string // name -> key, for every library
	problems  []*NagaError      // the ones that didn't stop it
	private   bool              // can't the program send anything out?
	sources   map[string]string // key -> text, for every library that isn't Naga's own
}

func newLinker(folder, program string) *Linker {
	l := &Linker{folder: folder, program: filepath.Base(program), sources: map[string]string{}, names: map[string]string{}}
	for _, name := range ownLibraries() {
		l.names[name] = "own:" + name
	}
	return l
}

func (l *Linker) find(pkg string, line int, folder string) (key string) {
	if strings.HasSuffix(pkg, ".naga") {
		return l.findFile(pkg, line, folder)
	}
	if strings.Contains(pkg, "__") {
		mistake(line, "a library name can't have two _ in a row.")
	}
	known := ownLibraries()
	if slices.Contains(known, pkg) {
		return "own:" + pkg
	}
	file := pkg + ".naga"
	if key := packages + "/" + file; l.exists(key) {
		return key
	}
	if mine := path.Join(folder, file); mine != l.program && l.exists(mine) {
		mistake(line, `'%s' is a file of yours, not a library. Write it like this: import "%s" as %s`, pkg, file, pkg)
	}
	found := problem(line, `there is no library called '%s'. Naga has %s. For a file of yours, write import "%s" as %s.`, pkg, strings.Join(known, ", "), file, pkg)
	found.guess = closest(pkg, known)
	found.stop()
	return
}

func (l *Linker) findFile(pkg string, line int, folder string) string {
	if strings.Contains(pkg, `\`) {
		mistake(line, `write / between folders, on Windows too: "%s".`, strings.ReplaceAll(pkg, `\`, "/"))
	}
	key := path.Clean(path.Join(folder, pkg))
	if strings.HasPrefix(pkg, "/") || strings.HasPrefix(key, "..") || strings.Contains(key, ":") {
		mistake(line, "can't import '%s', because it isn't in the program's folder. Copy it there, or into a folder inside it.", pkg)
	}
	if !l.exists(key) {
		found := problem(line, "can't find '%s'. The path starts at the folder of the file that this import is in.", pkg)
		found.guess = l.closestFile(key)
		found.stop()
	}
	return key
}

// Capital letters have to be right, so a program from Windows works on Linux too
func (l *Linker) exists(key string) bool {
	if l.packed != nil {
		_, found := l.packed[key]
		return found
	}
	place := l.folder
	for _, part := range strings.Split(key, "/") {
		entries, err := os.ReadDir(place)
		if err != nil || !slices.ContainsFunc(entries, func(entry os.DirEntry) bool { return entry.Name() == part }) {
			return false
		}
		place = filepath.Join(place, part)
	}
	info, err := os.Stat(place)
	return err == nil && info.Mode().IsRegular()
}

// A file in the same folder with almost the same name
func (l *Linker) closestFile(key string) string {
	var known []string
	entries, _ := os.ReadDir(filepath.Join(l.folder, filepath.FromSlash(path.Dir(key))))
	for _, entry := range entries {
		if strings.HasSuffix(entry.Name(), ".naga") && entry.Name() != l.program {
			known = append(known, entry.Name())
		}
	}
	return closest(path.Base(key), known)
}

func (l *Linker) nameOf(key string) string {
	name := strings.Trim(plainName(strings.TrimSuffix(path.Base(key), ".naga")), "_")
	if name == "" {
		name = "file"
	}
	found := name
	for number := 2; l.names[found] != "" && l.names[found] != key; number++ {
		found = name + strconv.Itoa(number)
	}
	l.names[found] = key
	return found
}

func (l *Linker) library(pkg string, line int, folder string) *Library {
	key := l.find(pkg, line, folder)
	for _, library := range l.libraries {
		if library.key == key {
			return library
		}
	}
	if key == l.program || slices.Contains(l.loading, key) {
		mistake(line, "'%s' ends up importing itself.", pkg)
	}
	l.loading = append(l.loading, key)
	name, builtIn := strings.CutPrefix(key, "own:")
	inside := ""
	if !builtIn {
		name, inside = l.nameOf(key), path.Dir(key)
	}
	var tree *Tree
	text := ""
	if err := guard(func() {
		if builtIn {
			text = own("library/" + name + ".naga")
		} else if packed, found := l.packed[key]; found {
			text = packed
		} else {
			data, err := os.ReadFile(filepath.Join(l.folder, filepath.FromSlash(key)))
			if err != nil {
				mistake(1, "it can't be opened.")
			}
			text = decode(path.Base(key), data)
		}
		parsed := parse(text, true)
		if l.private && !builtIn {
			l.keepPrivate(parsed)
		}
		tree = l.link(parsed, name, inside)
		check(l.combine(tree, false), false)
	}); err != nil {
		found := problem(line, "in %s, %s", key, err)
		found.inner, found.library, found.source = err.(*NagaError), key, text
		found.stop()
	}
	l.loading = l.loading[:len(l.loading)-1]
	if !builtIn {
		l.sources[key] = text
	}
	library := &Library{name, key, builtIn, tree}
	l.libraries = append(l.libraries, library)
	return library
}

// Everything a library offers, functions first
func (l *Library) inside() []*Item {
	return append(append(append([]*Item{}, l.tree.functions...), l.tree.shared...), l.tree.classes...)
}

// Gives back the tree with every library name written in full
func (l *Linker) link(tree *Tree, prefix, folder string) *Tree {
	if prefix != "" {
		for _, item := range tree.functions {
			if strings.HasPrefix(item.name, "every.") {
				mistake(item.line, "a library can't use 'every'. Put it in the program.")
			}
		}
	}
	for _, item := range tree.imports {
		if item.kind == iPrivate {
			if prefix != "" {
				mistake(item.line, "'private' belongs in the program, not in a library.")
			}
			l.private = true
			l.keepPrivate(tree)
			break
		}
	}
	rename := &Renamer{prefix: prefix, own: map[string]bool{}, names: map[string]*Library{}, linker: l}
	var kept []*Item
	for _, item := range tree.imports {
		if item.kind == iNaga {
			rename.names[item.name] = l.library(item.pkg, item.line, folder)
		} else {
			kept = append(kept, item)
		}
	}
	if l.private && !(prefix != "" && l.isOwn(prefix)) {
		l.keepPage(tree, rename.names)
	}
	if len(rename.names) == 0 && prefix == "" {
		return tree
	}
	if prefix != "" {
		for _, items := range tree.all() {
			for _, item := range items {
				// self and super mean something else in a class
				if rename.names[item.name] == nil && item.name != "self" && item.name != "super" {
					rename.own[item.name] = true
				}
			}
		}
	}
	for _, items := range [][]*Item{kept, tree.functions, tree.shared, tree.classes, tree.tests} {
		for _, item := range items {
			rename.checkNew(item.name, item.line, false)
		}
	}
	inputs := append([]*Item{}, tree.functions...)
	for _, item := range tree.classes {
		inputs = append(inputs, item.methods...)
	}
	for _, item := range inputs {
		for i, parameter := range item.parameters {
			rename.checkNew(parameter, item.parameterAt(i), true)
		}
	}
	result := &Tree{made: tree.made, addresses: tree.addresses}
	for _, item := range kept {
		result.imports = append(result.imports, rename.item(item))
	}
	for _, item := range tree.functions {
		result.functions = append(result.functions, rename.item(item))
	}
	for _, item := range tree.tests {
		result.tests = append(result.tests, rename.item(item))
	}
	for _, item := range tree.shared {
		result.shared = append(result.shared, rename.item(item))
	}
	for _, item := range tree.classes {
		result.classes = append(result.classes, rename.item(item))
	}
	return result
}

// Refuses everything that could send something to another computer
func (l *Linker) keepPrivate(tree *Tree) {
	for _, item := range tree.imports {
		switch item.kind {
		case iPython:
			mistake(item.line, "a private program can't use Python packages, because '%s' could go online by itself.", item.pkg)
		case iJS:
			mistake(item.line, "a private program can't use js imports, because they could go online by themselves.")
		case iNaga:
			if item.pkg == "internet" {
				mistake(item.line, "a private program can't use the internet.")
			}
		}
	}
}

func (l *Linker) isOwn(name string) bool { return strings.HasPrefix(l.names[name], "own:") }

// Only lets the page's code use harmless names after a dot, and what the program's own objects have
func (l *Linker) keepPage(tree *Tree, names map[string]*Library) {
	members := map[string]bool{}
	note := func(classes []*Item) {
		for _, item := range classes {
			for _, field := range item.fields {
				members[field.text] = true
			}
			for _, method := range item.methods {
				members[method.name] = true
			}
		}
	}
	note(tree.classes)
	for _, library := range l.libraries {
		note(library.tree.classes)
	}
	look := func(n *Node) {
		if n.kind == nTag {
			keepTag(n)
		}
		if n.kind != nAttr || strings.Contains(harmless, " "+n.text+" ") || n.a.kind == nName && (names[n.a.text] != nil || n.a.text == "super") {
			return
		}
		if !members[n.text] {
			mistake(n.line, "a private program can't use .%s on the page, because it could reach the whole browser.", n.text)
		}
		// Checked again when it runs, because something from the browser could have the same name
		n.a = &Node{kind: nMine, line: n.a.line, depth: n.a.depth, a: n.a}
	}
	for _, items := range [][]*Item{tree.functions, tree.shared, tree.classes} {
		for _, item := range items {
			if item.side == "client" || item.side == "both" {
				walk(item.code(), look)
			}
		}
	}
}

// Adds the parts of the libraries that this tree uses, and nothing else.
//
// That keeps the program small. It also keeps server fns it never asked for off the network.
// With native, the parts that Naga has its own code for don't bring in what their Naga version needs.
func (l *Linker) combine(tree *Tree, native bool) *Tree {
	if len(l.libraries) == 0 {
		return tree
	}
	everything := map[string]*Item{}
	for _, library := range l.libraries {
		for _, items := range library.tree.all() {
			for _, item := range items {
				everything[item.name] = item
			}
		}
	}
	wanted := map[string]bool{}
	var visit func(n *Node)
	var visitItem func(item *Item)
	visit = func(n *Node) {
		if n == nil {
			return
		}
		if n.kind == nName {
			if item := everything[n.text]; item != nil && !wanted[n.text] {
				wanted[n.text] = true
				visitItem(item)
			}
			return
		}
		visit(n.a)
		visit(n.b)
		visit(n.c)
		for _, part := range n.items {
			visit(part)
		}
		for _, part := range n.other {
			visit(part)
		}
	}
	visitItem = func(item *Item) {
		if native && item.kind == iFn && l.hasNative(item.name) {
			return
		}
		for _, part := range item.code() {
			visit(part)
		}
	}
	for _, items := range tree.all() {
		for _, item := range items {
			visitItem(item)
		}
	}
	result := &Tree{made: tree.made, addresses: tree.addresses, tests: tree.tests}
	keep := func(items []*Item, to *[]*Item) {
		for _, item := range items {
			if wanted[item.name] {
				*to = append(*to, item)
			}
		}
	}
	for _, library := range l.libraries {
		keep(library.tree.imports, &result.imports)
		keep(library.tree.functions, &result.functions)
		keep(library.tree.shared, &result.shared)
		keep(library.tree.classes, &result.classes)
	}
	// A library's own variables can't get in the way of the program's names
	taken := map[string]bool{}
	for _, items := range tree.all() {
		for _, item := range items {
			taken[item.name] = true
		}
	}
	for _, items := range result.all() {
		for i, item := range items {
			items[i] = item.stepAside(taken)
		}
	}
	result.imports = append(result.imports, tree.imports...)
	result.functions = append(result.functions, tree.functions...)
	result.shared = append(result.shared, tree.shared...)
	result.classes = append(result.classes, tree.classes...)
	return result
}

// Adds a . to the end of every variable with a taken name. No program can write that, so it's always free
func (item *Item) stepAside(taken map[string]bool) *Item {
	free := func(name string) string {
		if taken[name] {
			return name + "."
		}
		return name
	}
	result := *item
	result.parameters = nil
	for _, name := range item.parameters {
		result.parameters = append(result.parameters, free(name))
	}
	var visit func(n *Node) *Node
	all := func(items []*Node) []*Node {
		if items == nil {
			return nil
		}
		moved := make([]*Node, len(items))
		for i, n := range items {
			moved[i] = visit(n)
		}
		return moved
	}
	visit = func(n *Node) *Node {
		if n == nil {
			return nil
		}
		moved := *n
		switch n.kind {
		case nName, nLet, nFor, nTry, nType, nDefault:
			moved.text = free(n.text)
		case nComp, nSmall:
			names := strings.Split(n.text, " ")
			for i, name := range names {
				names[i] = free(name)
			}
			moved.text = strings.Join(names, " ")
		}
		moved.a, moved.b, moved.c = visit(n.a), visit(n.b), visit(n.c)
		moved.items, moved.other = all(n.items), all(n.other)
		return &moved
	}
	result.body, result.value, result.base = all(item.body), visit(item.value), visit(item.base)
	result.fields, result.methods = nil, nil
	for _, field := range item.fields {
		moved := *field
		moved.a = visit(field.a)
		result.fields = append(result.fields, &moved)
	}
	for _, method := range item.methods {
		result.methods = append(result.methods, method.stepAside(taken))
	}
	return &result
}

// Only Naga's own libraries can have native parts. Someone's own files.naga stays theirs
func (l *Linker) hasNative(name string) bool {
	library, _, found := strings.Cut(name, ".")
	if !found || natives[name] == nil && nativeStreams[name] == nil {
		return false
	}
	return l.isOwn(library)
}

type Renamer struct {
	prefix string
	own    map[string]bool
	names  map[string]*Library // what a library is called here -> the library
	linker *Linker
	side   string
}

func (r *Renamer) checkNew(name string, line int, andOwn bool) {
	if name != "" && (r.names[name] != nil || andOwn && r.own[name]) {
		mistake(line, "'%s' was already created or imported in this file. Pick another name.", name)
	}
}

func (r *Renamer) full(name string) string {
	if r.own[name] {
		return r.prefix + "." + name
	}
	return name
}

func (r *Renamer) item(item *Item) *Item {
	r.side = item.side
	result := *item
	result.name, result.file = r.full(item.name), r.linker.names[r.prefix]
	result.body = r.all(item.body)
	result.value = r.visit(item.value)
	result.base = r.visit(item.base)
	result.fields, result.methods = nil, nil
	for _, field := range item.fields {
		renamed := *field
		renamed.a = r.visit(field.a)
		result.fields = append(result.fields, &renamed)
	}
	for _, method := range item.methods {
		renamed := *method
		renamed.body, renamed.file = r.all(method.body), result.file
		result.methods = append(result.methods, &renamed)
	}
	return &result
}

func (r *Renamer) all(items []*Node) []*Node {
	if items == nil {
		return nil
	}
	result := make([]*Node, len(items))
	for i, item := range items {
		result[i] = r.visit(item)
	}
	return result
}

func short(name string) string { return name[strings.LastIndexByte(name, '.')+1:] }

func (r *Renamer) visit(n *Node) *Node {
	if n == nil {
		return nil
	}
	switch n.kind {
	case nName:
		if library := r.names[n.text]; library != nil {
			example := "name"
			for _, item := range library.inside() {
				if !strings.HasPrefix(short(item.name), "_") {
					example = short(item.name)
					break
				}
			}
			mistake(n.line, "'%s' is a library. Use something from it, like %s.%s", n.text, n.text, example)
		}
		if !r.own[n.text] {
			return n
		}
	case nAttr:
		if n.a.kind == nName && r.names[n.a.text] != nil {
			return r.member(n)
		}
	case nLet, nFor, nTry:
		r.checkNew(n.text, n.line, true)
	case nComp, nSmall:
		for _, name := range strings.Split(n.text, " ") {
			r.checkNew(name, n.line, true)
		}
	}
	result := *n
	if n.kind == nName {
		result.text = r.full(n.text)
	}
	result.a, result.b, result.c = r.visit(n.a), r.visit(n.b), r.visit(n.c)
	result.items, result.other = r.all(n.items), r.all(n.other)
	return &result
}

func (r *Renamer) member(n *Node) *Node {
	library := r.names[n.a.text]
	full := library.name + "." + n.text
	found := false
	var has []string
	for _, item := range library.inside() {
		found = found || item.name == full
		if !strings.HasPrefix(short(item.name), "_") {
			has = append(has, short(item.name))
		}
	}
	if !found || strings.HasPrefix(n.text, "_") {
		sort.Strings(has)
		found := problem(n.line, "'%s' doesn't have '%s'. It has %s.", n.a.text, n.text, strings.Join(has, ", "))
		if r.prefix != "" {
			found.stop()
		}
		r.linker.problems = append(r.linker.problems, found)
		return &Node{kind: nName, line: n.line, depth: 1, text: alreadySaid}
	}
	if library.builtIn && serverOnly[library.name] && r.side == "client" {
		mistake(n.line, "%s.%s can't be used from the page, because a visitor could change what it's given.\n"+
			"Put it in a func in the backend, and call that.", n.a.text, n.text)
	}
	return &Node{kind: nName, line: n.line, depth: 1, text: full}
}
