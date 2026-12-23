// Puts Python inside a built program, so it runs on computers without Python.
// The first run unpacks it into this user's cache folder. pack.py decides what goes in
package main

import (
	"archive/zip"
	"bytes"
	"compress/flate"
	"crypto/sha256"
	_ "embed"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"sync/atomic"
)

//go:embed pack.py
var packSource string

func pythonImports(tree *Tree) (names []string) {
	for _, item := range tree.imports {
		if item.kind == iPython {
			names = append(names, item.pkg)
		}
	}
	return names
}

// Gives back a zip with Python and the packages, and the program's own .py files
func packPython(folder string, names []string) (packed []byte, modules map[string][]byte, err error) {
	python := findPython(folder)
	if python == "" {
		return nil, nil, errors.New(needPython)
	}
	command := exec.Command(python, append([]string{"-I", "-X", "utf8", "-c", packSource, folder}, names...)...)
	command.Stderr = os.Stderr
	out, err := command.Output()
	if err != nil {
		return nil, nil, fmt.Errorf("can't pack Python: %w", err)
	}
	var found struct {
		Error          string
		Files, Modules [][2]string
	}
	if err := json.Unmarshal(out, &found); err != nil {
		return nil, nil, fmt.Errorf("can't pack Python: %w", err)
	}
	if found.Error != "" {
		return nil, nil, errors.New(found.Error)
	}
	contents := make([][]byte, len(found.Files))
	if err := together(len(contents), func(i int) (err error) {
		contents[i], err = os.ReadFile(found.Files[i][1])
		if strings.HasSuffix(found.Files[i][0], ".pyc") && len(contents[i]) > 16 {
			// Says "don't compare me with the date of the .py file", because unpacking changes the dates
			copy(contents[i][4:16], []byte{1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0})
		}
		return err
	}); err != nil {
		return nil, nil, err
	}
	var buffer bytes.Buffer
	writer := zip.NewWriter(&buffer)
	writer.RegisterCompressor(zip.Deflate, func(out io.Writer) (io.WriteCloser, error) { return flate.NewWriter(out, flate.BestSpeed) })
	for i, file := range found.Files {
		// No dates, so the same files always give the same zip
		entry, err := writer.Create(file[0])
		if err != nil {
			return nil, nil, err
		}
		if _, err := entry.Write(contents[i]); err != nil {
			return nil, nil, err
		}
	}
	if err := writer.Close(); err != nil {
		return nil, nil, err
	}
	modules = map[string][]byte{}
	for _, file := range found.Modules {
		if modules[file[0]], err = os.ReadFile(file[1]); err != nil {
			return nil, nil, err
		}
	}
	return buffer.Bytes(), modules, nil
}

// Does many small jobs at the same time, because opening files one by one is slow on Windows
func together(count int, work func(i int) error) error {
	problems := make([]error, count)
	var next atomic.Int64
	var group sync.WaitGroup
	for range 8 {
		group.Add(1)
		go func() {
			defer group.Done()
			for i := int(next.Add(1)) - 1; i < count; i = int(next.Add(1)) - 1 {
				problems[i] = work(i)
			}
		}()
	}
	group.Wait()
	return errors.Join(problems...)
}

func shortHash(data []byte) string {
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:16])
}

// Fills a folder in the cache once. It only gets its real name when it's complete
func cached(kind, name string, fill func(folder string) error) (string, error) {
	cache, err := os.UserCacheDir()
	if err != nil {
		return "", err
	}
	parent := filepath.Join(cache, "Naga", kind)
	folder := filepath.Join(parent, name)
	if exists(folder) {
		return folder, nil
	}
	if err := os.MkdirAll(parent, 0o700); err != nil {
		return "", err
	}
	spare, err := os.MkdirTemp(parent, "new")
	if err != nil {
		return "", err
	}
	defer os.RemoveAll(spare)
	if err := fill(spare); err != nil {
		return "", err
	}
	// Another window of the same program may have been quicker
	if err := os.Rename(spare, folder); err != nil && !exists(folder) {
		return "", err
	}
	return folder, nil
}

func writeInside(folder, name string, from io.Reader) error {
	if !filepath.IsLocal(filepath.FromSlash(name)) {
		return fmt.Errorf("odd file name: %s", name)
	}
	path := filepath.Join(folder, filepath.FromSlash(name))
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return err
	}
	file, err := os.Create(path)
	if err != nil {
		return err
	}
	_, err = io.Copy(file, from)
	return errors.Join(err, file.Close())
}

// Gives back the Python inside this program, and the folder with the program's own .py files
func (app *App) unpackPython() (python, modules string, err error) {
	folder, err := cached("python", app.PythonHash, func(folder string) error {
		self, err := os.Executable()
		if err != nil {
			return err
		}
		file, err := os.Open(self)
		if err != nil {
			return err
		}
		defer file.Close()
		files, err := zip.NewReader(io.NewSectionReader(file, app.pythonStart, app.PythonSize), app.PythonSize)
		if err != nil {
			return err
		}
		return together(len(files.File), func(i int) error {
			contents, err := files.File[i].Open()
			if err != nil {
				return err
			}
			defer contents.Close()
			return writeInside(folder, files.File[i].Name, contents)
		})
	})
	if err != nil {
		return "", "", err
	}
	var names []string
	for name := range app.Modules {
		names = append(names, name)
	}
	sort.Strings(names)
	all, _ := json.Marshal(app.Modules) // sorts the names itself
	modules, err = cached("modules", shortHash(all), func(folder string) error {
		for _, name := range names {
			if err := writeInside(folder, name, bytes.NewReader(app.Modules[name])); err != nil {
				return err
			}
		}
		return nil
	})
	return filepath.Join(folder, "python.exe"), modules, err
}
