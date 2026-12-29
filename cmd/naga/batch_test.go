package main

import (
	"encoding/json"
	"fmt"
	"os"
	"testing"
)

// Compiles every program in a JSON list, for tests/fuzz_native.py
func TestBatch(t *testing.T) {
	path := os.Getenv("NAGA_BATCH")
	if path == "" {
		t.Skip("only for fuzz_native.py")
	}
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	var programs []string
	if err := json.Unmarshal(data, &programs); err != nil {
		t.Fatal(err)
	}
	results := make([][2]string, len(programs))
	for i, source := range programs {
		func() {
			defer func() {
				if problem := recover(); problem != nil {
					results[i] = [2]string{"crash", fmt.Sprint(problem)}
				}
			}()
			app := &App{Name: "a.naga", Source: source, folder: os.Getenv("NAGA_FOLDER")}
			linker, tree, err := app.compile()
			if err != nil {
				results[i] = [2]string{"error", err.Error()}
				return
			}
			results[i] = [2]string{"ok", ""}
			for _, page := range tree.pages() {
				results[i][1] += writeJS(page, nil)
			}
			for _, item := range tree.imports {
				if item.kind == iPython {
					return
				}
			}
			// Only the functions, because running a random program could do anything
			program := newProgram(linker, ".", nil)
			tree.shared = nil
			program.lock.Lock()
			program.load(&Thread{program: program}, tree)
		}()
	}
	out, _ := json.Marshal(results)
	if err := os.WriteFile(path+".out", out, 0o666); err != nil {
		t.Fatal(err)
	}
}
