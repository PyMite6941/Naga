// Environments: one folder that holds a program's Python packages and its npm packages.
// naga/env.py makes the same folder, and explains what's in it
package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"slices"
	"sort"
	"strings"
)

const envFolder = "naga_env"

var pythonPackage = `^[A-Za-z0-9][A-Za-z0-9._-]*(\[[A-Za-z0-9,._-]+\])?(==[A-Za-z0-9.+!-]+)?$`
var npmPackage = `^(@[a-z0-9~][a-z0-9._~-]*/)?[a-z0-9~][a-z0-9._~-]*(@[A-Za-z0-9.+-]+)?$`

type Needs struct {
	JS     map[string]string `json:"js"`
	Python map[string]string `json:"python"`
}

func exists(path string) bool { _, err := os.Stat(path); return err == nil }

func environment(command string, words []string) error {
	if command != "add" && len(words) > 0 {
		return fmt.Errorf("didn't expect '%s'. Try: naga help", words[0])
	}
	needs, err := readNeeds()
	if err != nil {
		return err
	}
	switch command {
	case "env":
		if err := makeEnvironment(); err != nil {
			return err
		}
		if !exists("naga.json") {
			if err := writeNeeds(needs); err != nil {
				return err
			}
		}
		fmt.Println("made " + envFolder + ". Add packages with: naga add python requests, or: naga add js three")
		return nil
	case "install":
		if !exists("naga.json") {
			return errors.New("there is no naga.json here. Start with: naga env")
		}
		if err := makeEnvironment(); err != nil {
			return err
		}
		if len(needs.Python) > 0 {
			if err := addPython(needs, nil); err != nil {
				return err
			}
		}
		if len(needs.JS) > 0 {
			if err := addJS(needs, nil); err != nil {
				return err
			}
		}
		fmt.Println(envFolder + " has everything in naga.json")
		return nil
	}
	if len(words) < 2 || words[0] != "python" && words[0] != "js" {
		return errors.New("say where it comes from: naga add python requests, or: naga add js three")
	}
	names, pattern, add := words[1:], pythonPackage, addPython
	if words[0] == "js" {
		pattern, add = npmPackage, addJS
	}
	for _, name := range names {
		if !regexp.MustCompile(pattern).MatchString(name) {
			return fmt.Errorf("'%s' isn't a package name. A version goes like this: requests==2.32.0, or three@0.170.0", name)
		}
	}
	if err := makeEnvironment(); err != nil {
		return err
	}
	// Everything is installed together, so the versions fit each other
	if err := add(needs, names); err != nil {
		return err
	}
	if err := writeNeeds(needs); err != nil {
		return err
	}
	for _, name := range names {
		fmt.Println("added", name)
	}
	return nil
}

func readNeeds() (*Needs, error) {
	needs := &Needs{map[string]string{}, map[string]string{}}
	data, err := os.ReadFile("naga.json")
	if errors.Is(err, os.ErrNotExist) {
		return needs, nil
	}
	if err != nil {
		return nil, err
	}
	if err := json.Unmarshal([]byte(strings.TrimPrefix(string(data), "\ufeff")), needs); err != nil {
		return nil, fmt.Errorf("naga.json has a mistake: %w", err)
	}
	good := func(packages map[string]string, pattern, join string) bool {
		rule := regexp.MustCompile(pattern)
		for name, version := range packages {
			if !rule.MatchString(name + join + version) {
				return false
			}
		}
		return packages != nil
	}
	if !good(needs.Python, pythonPackage, "==") || !good(needs.JS, npmPackage, "@") {
		return nil, errors.New(`naga.json has a mistake: "python" and "js" need to look like {"name": "1.2.3"}`)
	}
	return needs, nil
}

func writeNeeds(needs *Needs) error {
	data, err := json.MarshalIndent(needs, "", "    ")
	if err != nil {
		return err
	}
	return os.WriteFile("naga.json", append(data, '\n'), 0o666)
}

func runTool(folder, name string, words ...string) (string, error) {
	command := exec.Command(name, words...)
	command.Dir = folder
	var out, problems strings.Builder
	command.Stdout, command.Stderr = &out, &problems
	if err := command.Run(); err != nil {
		message := strings.TrimSpace(problems.String())
		if message == "" {
			message = strings.TrimSpace(out.String())
		}
		if message == "" {
			message = "can't start " + name + ": " + err.Error()
		}
		return "", errors.New(message[max(len(message)-2000, 0):])
	}
	return out.String(), nil
}

func makeEnvironment() error {
	if err := os.MkdirAll(filepath.Join(envFolder, "libraries"), 0o777); err != nil {
		return err
	}
	ignore := filepath.Join(envFolder, ".gitignore")
	if exists(ignore) {
		return nil
	}
	// Libraries are the one part that can't be downloaded again
	return os.WriteFile(ignore, []byte("*\n!.gitignore\n!libraries/\n!libraries/**\n"), 0o666)
}

// Python

// Only made when it's needed, so programs without Python packages don't need Python
func makePython() (string, error) {
	if python := environmentPython("."); python != "" {
		// It stops working when the Python it was made from is updated or removed
		if _, err := runTool("", python, "-c", ""); err == nil {
			return python, nil
		}
	}
	base := findPython("")
	if base == "" {
		return "", errors.New("Python packages need Python. Get it from https://python.org")
	}
	fmt.Println("making a Python environment...")
	venv := filepath.Join(envFolder, "venv")
	var err error
	if uv, missing := exec.LookPath("uv"); missing == nil {
		_, err = runTool("", uv, "venv", "--quiet", "--clear", "--python", base, venv)
	} else {
		_, err = runTool("", base, "-m", "venv", "--clear", venv)
	}
	return environmentPython("."), err
}

// Scikit_Learn and scikit-learn are the same package
func pythonKey(name string) string {
	name, _, _ = strings.Cut(name, "==")
	name, _, _ = strings.Cut(name, "[")
	return strings.ToLower(regexp.MustCompile(`[-_.]+`).ReplaceAllString(name, "-"))
}

func sortedKeys(from map[string]string) []string {
	var keys []string
	for key := range from {
		keys = append(keys, key)
	}
	sort.Strings(keys)
	return keys
}

func addPython(needs *Needs, names []string) error {
	python, err := makePython()
	if err != nil {
		return err
	}
	var plain, found, wanted []string
	for _, name := range names {
		plain = append(plain, pythonKey(name))
		name, _, _ = strings.Cut(name, "==")
		found = append(found, name)
	}
	for _, name := range sortedKeys(needs.Python) {
		// A new name replaces the version we had
		if !slices.Contains(plain, pythonKey(name)) {
			wanted = append(wanted, name+"=="+needs.Python[name])
		}
	}
	fmt.Println("getting the Python packages...")
	wanted = append(wanted, names...)
	if uv, missing := exec.LookPath("uv"); missing == nil {
		_, err = runTool("", uv, append([]string{"pip", "install", "--quiet", "--python", python}, wanted...)...)
	} else {
		_, err = runTool("", python, append([]string{"-m", "pip", "install", "--quiet", "--disable-pip-version-check"}, wanted...)...)
	}
	if err != nil || len(names) == 0 {
		return err
	}
	code := "import sys, importlib.metadata as m\nfor name in sys.argv[1:]: print(m.version(name.split('[')[0]))"
	answer, err := runTool("", python, append([]string{"-c", code}, found...)...)
	if err != nil {
		return err
	}
	versions := strings.Fields(answer)
	for _, name := range sortedKeys(needs.Python) {
		if slices.Contains(plain, pythonKey(name)) {
			delete(needs.Python, name)
		}
	}
	for i, name := range found {
		needs.Python[name] = versions[i]
	}
	return nil
}

// npm

func npmName(name string) string {
	head, _, _ := strings.Cut(name[1:], "@")
	return name[:1] + head
}

func addJS(needs *Needs, names []string) error {
	npm, err := exec.LookPath("npm")
	if err != nil {
		return errors.New("npm packages need Node.js. Get it from https://nodejs.org")
	}
	list := filepath.Join(envFolder, "package.json")
	if !exists(list) {
		if err := os.WriteFile(list, []byte("{\"private\": true}\n"), 0o666); err != nil {
			return err
		}
	}
	// esbuild turns each package into one file for the page.
	// Install scripts are off, because they run code from every package before you've used it
	words := []string{"install", "--save-exact", "--ignore-scripts", "--no-audit", "--no-fund", "--loglevel=error", "esbuild@^0.25"}
	var plain []string
	for _, name := range names {
		plain = append(plain, npmName(name))
	}
	for _, name := range sortedKeys(needs.JS) {
		if !slices.Contains(plain, name) {
			words = append(words, name+"@"+needs.JS[name])
		}
	}
	fmt.Println("getting the npm packages...")
	if _, err := runTool(envFolder, npm, append(words, names...)...); err != nil {
		return err
	}
	for _, name := range plain {
		var about struct{ Version string }
		data, err := os.ReadFile(filepath.Join(envFolder, "node_modules", filepath.FromSlash(name), "package.json"))
		if err == nil {
			err = json.Unmarshal(data, &about)
		}
		if err != nil {
			return err
		}
		needs.JS[name] = about.Version
	}
	return bundle(needs.JS)
}

func bundle(packages map[string]string) error {
	// Built in a spare folder first, so a mistake leaves the old one working
	source, spare, web := filepath.Join(envFolder, "entry"), filepath.Join(envFolder, "web.new"), filepath.Join(envFolder, "web")
	defer os.RemoveAll(source)
	for _, folder := range []string{source, spare} {
		if err := errors.Join(os.RemoveAll(folder), os.MkdirAll(folder, 0o777)); err != nil {
			return err
		}
	}
	words := []string{filepath.Join("node_modules", "esbuild", "bin", "esbuild")}
	names := ""
	for _, name := range sortedKeys(packages) {
		path := quoteJS(name)
		entry := "export * from " + path + ";\nimport * as all from " + path + ";\nexport default all.default ?? all;\n"
		if err := os.WriteFile(filepath.Join(source, packageFile(name)), []byte(entry), 0o666); err != nil {
			return err
		}
		words = append(words, "entry/"+packageFile(name))
		names += name + "\n" + name + "@" + packages[name] + "\n"
	}
	// Splitting keeps one copy of anything two packages share, like react and react-dom
	words = append(words, "--bundle", "--splitting", "--format=esm", "--minify", "--outdir=web.new", "--log-level=error",
		`--define:process.env.NODE_ENV="production"`)
	if _, err := runTool(envFolder, "node", words...); err != nil {
		return err
	}
	if err := os.WriteFile(filepath.Join(spare, "packages.txt"), []byte(names), 0o666); err != nil {
		return err
	}
	return errors.Join(os.RemoveAll(web), os.Rename(spare, web))
}

// Converting. The converter is written in Python, because only Python can read Python properly

func convert(path string, options map[string]string) error {
	python := findPython("")
	if python == "" {
		return errors.New("converting needs Python. Get it from https://python.org")
	}
	folder, err := os.MkdirTemp("", "naga")
	if err != nil {
		return err
	}
	defer os.RemoveAll(folder)
	if err := unpackPython(folder); err != nil {
		return err
	}
	words := []string{"-c", "import sys; sys.path.insert(0, sys.argv.pop(1)); from naga.main import main; sys.exit(main(sys.argv[1:]))", folder, "convert", path}
	if out := options["--out"]; out != "" {
		words = append(words, "--out", out)
	}
	if options["--force"] != "" {
		words = append(words, "--force")
	}
	command := exec.Command(python, words...)
	command.Stdout, command.Stderr = os.Stdout, os.Stderr
	command.Env = append(os.Environ(), "PYTHONDONTWRITEBYTECODE=1")
	if err := command.Run(); err != nil {
		var problem *exec.ExitError
		if errors.As(err, &problem) {
			os.RemoveAll(folder)
			os.Exit(problem.ExitCode())
		}
		return err
	}
	return nil
}
