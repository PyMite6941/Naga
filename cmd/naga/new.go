// naga new: a folder with everything a program needs to start
package main

import (
	"errors"
	"fmt"
	"io/fs"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"

	naga "github.com/PyMite6941/Naga"
)

var kinds = []struct{ name, about, run string }{
	{"app", "a window made of objects, with a form, a chart, a table and data that's kept", "naga run --window"},
	{"ai", "a private AI that answers questions about your own notes (needs Ollama)", "naga run --window"},
	{"python", "a window whose numbers come from a normal .py file (needs Python)", "naga run --window"},
	{"data", "tables, charts and pictures with pandas and matplotlib (needs Python)", "naga run --window"},
	{"terminal", "a program without a page", "naga run"},
}

const ignored = `# Made by Naga again when it's needed
build/
naga_env/
# Yours: what the program saved, and your keys
*.saved.json
*.table
accounts.json
visits.json
.env
`

var folderName = regexp.MustCompile(`^[\pL\pN_][\pL\pN_. -]*$`)

func newProject(words []string) error {
	list := ""
	for _, kind := range kinds {
		list += fmt.Sprintf("\n  naga new myapp %-10s %s", kind.name, kind.about)
	}
	if len(words) == 0 || len(words) > 2 {
		return errors.New("give it a name, and a kind if you like:" + list)
	}
	folder, wanted := words[0], "app"
	if len(words) == 2 {
		wanted = words[1]
	}
	run := ""
	for _, kind := range kinds {
		if kind.name == wanted {
			run = kind.run
		}
	}
	if run == "" {
		return fmt.Errorf("there is no kind called '%s'. There are:%s", wanted, list)
	}
	full, err := filepath.Abs(folder)
	if err != nil {
		return err
	}
	name := filepath.Base(full)
	if folder == "." {
		// The folder you're in, if nothing gets replaced
	} else if !folderName.MatchString(folder) || strings.HasSuffix(folder, ".") || strings.HasSuffix(folder, " ") {
		return fmt.Errorf("'%s' can't be a folder's name. Use letters, numbers, - and _", folder)
	} else if _, err := os.Lstat(full); err == nil {
		return fmt.Errorf("%s already exists. Pick another name", folder)
	}
	contents := map[string]string{
		".gitignore": ignored,
		"naga.json":  "{\n    \"python\": {},\n    \"js\": {}\n}\n",
	}
	var order []string
	packages := false
	from := "naga/new/" + wanted
	err = fs.WalkDir(naga.Files, from, func(path string, entry fs.DirEntry, err error) error {
		if err != nil || entry.IsDir() {
			return err
		}
		data, err := naga.Files.ReadFile(path)
		order = append(order, strings.TrimPrefix(path, from+"/"))
		if path == from+"/naga.json" { // in its usual place in the list
			order = order[:len(order)-1]
			contents["naga.json"] = strings.ReplaceAll(string(data), "\r\n", "\n")
			packages = true
			return err
		}
		contents[order[len(order)-1]] = strings.ReplaceAll(string(data), "\r\n", "\n")
		return err
	})
	if err != nil {
		return err
	}
	install, about := "", "The first one runs it. The second one"
	if packages {
		install, about = "naga install\n", "The first one gets the Python packages, and the second one runs it. The third one"
	}
	contents["README.md"] = "# " + name + "\n\nMade with [Naga](https://pymite6941.github.io/Naga/).\n\n```\n" + install + run + "\nnaga build\n```\n\n" +
		about + " makes one file in `build` that works on computers without Naga.\n"
	order = append(order, "naga.json", "README.md", ".gitignore")
	if folder == "." {
		for _, path := range order {
			if _, err := os.Lstat(path); err == nil {
				return fmt.Errorf("%s already exists here, and it won't be replaced. Use a new folder: naga new myapp", path)
			}
		}
	}
	for _, path := range order {
		place := filepath.Join(full, filepath.FromSlash(path))
		if err := os.MkdirAll(filepath.Dir(place), 0o777); err != nil {
			return err
		}
		if err := os.WriteFile(place, []byte(contents[path]), 0o666); err != nil {
			return err
		}
	}
	fmt.Println("made", name+":")
	for _, path := range order {
		fmt.Println("  " + path)
	}
	if startGit(full) {
		fmt.Println("  and a git repository, without commits yet")
	}
	fmt.Println("\nNow run it:")
	if folder != "." {
		if strings.Contains(folder, " ") {
			folder = `"` + folder + `"`
		}
		fmt.Println("  cd " + folder)
	}
	if packages {
		fmt.Println("  naga install")
	}
	fmt.Println("  " + run)
	return nil
}

// Only when git is there, and the folder isn't already part of a repository
func startGit(folder string) bool {
	if _, err := exec.LookPath("git"); err != nil {
		return false
	}
	if exec.Command("git", "-C", folder, "rev-parse", "--git-dir").Run() == nil {
		return false
	}
	return exec.Command("git", "init", "--quiet", folder).Run() == nil
}

// The program in this folder: app.naga, or the only one there is
func onlyProgram() (string, error) {
	if exists("app.naga") {
		return "app.naga", nil
	}
	found, _ := filepath.Glob("*.naga")
	if len(found) == 1 {
		return found[0], nil
	}
	if len(found) == 0 {
		return "", errors.New("there is no .naga file in this folder. Make a new project with: naga new myapp")
	}
	return "", errors.New("there is more than one .naga file here, so say which: naga run " + found[0])
}
