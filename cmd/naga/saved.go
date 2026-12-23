// saved let: variables that are still there the next time. They're kept in a JSON file next to the program
package main

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"time"
)

type Saved struct {
	names []string
	path  string
	old   *Dict  // what was in the file at the start
	text  string // what's in the file now
	at    time.Time
	ready bool // do the variables have their values? Before that, writing would lose the old ones
}

func (p *Program) openSaved(tree *Tree, path string) error {
	p.saved = Saved{path: path, old: &Dict{}}
	for _, item := range tree.shared {
		if item.kind == iShared && item.side == "saved" {
			p.saved.names = append(p.saved.names, item.name)
		}
	}
	if len(p.saved.names) == 0 {
		return nil
	}
	if !holdFile(filepath.Join(os.TempDir(), "naga-"+shortHash([]byte(path))+".lock")) {
		return errors.New("this program is already open. Two at the same time would overwrite each other's saved variables")
	}
	data, err := os.ReadFile(path)
	if errors.Is(err, os.ErrNotExist) {
		return nil
	}
	value, ok := readJSON(data)
	old, isDict := value.p.(*Dict)
	if err != nil || !ok || !isDict {
		return fmt.Errorf("can't read %s, where the saved variables are. Repair it, or delete it to start again", path)
	}
	p.saved.old, p.saved.text = old, string(data)
	return nil
}

// Writes the saved variables if they changed. The program has to be locked.
//
// often is the time until this is called again. Work that repeats every second shouldn't write every
// second, so then it waits until 5 seconds have passed
func (p *Program) keep(th *Thread, often time.Duration) {
	if !p.saved.ready || len(p.saved.names) == 0 || often > 0 && often < 5*time.Second && time.Since(p.saved.at) < 5*time.Second {
		return
	}
	th.saving = true
	defer func() { th.saving = false }()
	out := []byte("{")
	for i, name := range p.saved.names {
		if i > 0 {
			out = append(out, ",\n"...)
		}
		out = writeJSON(th, append(append(out, quoteJS(name)...), ": "...), p.globals[name].v, 0)
	}
	// What this program doesn't know stays, because it could be from a newer version of it
	for i, name := range p.saved.old.keys {
		if p.globals[name] == nil {
			out = writeJSON(th, append(append(append(out, ",\n"...), quoteJS(name)...), ": "...), p.saved.old.values[i], 0)
		}
	}
	out = append(out, "}\n"...)
	if string(out) == p.saved.text {
		return
	}
	file(writeFile(p.saved.path, string(out)))
	p.saved.text, p.saved.at = string(out), time.Now()
}
