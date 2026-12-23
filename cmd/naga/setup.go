// naga setup: puts naga on this computer, so it works in every terminal
package main

import (
	"errors"
	"fmt"
	"io/fs"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"time"

	naga "github.com/PyMite6941/Naga"
)

func setup(words []string) error {
	options, rest, err := splitWords(words, false)
	if err != nil {
		return err
	}
	if len(rest) > 0 {
		return fmt.Errorf("didn't expect '%s'. Try: naga help", rest[0])
	}
	folder := options["--folder"]
	if folder == "" {
		if folder, err = homeFolder(); err != nil {
			return err
		}
	}
	if folder, err = filepath.Abs(folder); err != nil {
		return err
	}
	path, err := installTo(folder)
	if err != nil {
		return err
	}
	fmt.Println("installed", path)
	if options["--no-path"] == "" && !onPath(folder) {
		if err := addToPath(folder); err != nil {
			fmt.Printf("couldn't add it to your PATH (%v). Add this folder yourself: %s\n", err, folder)
		} else {
			fmt.Println("added it to your PATH. Open a new terminal, and type: naga")
		}
	}
	fmt.Println("\nNaga needs nothing else. These are extras:")
	report("Python packages", findPython("") != "", "ready", "needs Python, from https://python.org")
	_, noNPM := exec.LookPath("npm")
	report("npm packages", noNPM == nil, "ready", "needs Node.js, from https://nodejs.org")
	connection, noOllama := net.DialTimeout("tcp", "127.0.0.1:11434", 300*time.Millisecond)
	if noOllama == nil {
		connection.Close()
	}
	report("AI", noOllama == nil || os.Getenv("ANTHROPIC_API_KEY") != "" || os.Getenv("GROQ_API_KEY") != "", "ready",
		"put a key in .env, or start Ollama, from https://ollama.com")
	return nil
}

func report(name string, ready bool, good, bad string) {
	state := bad
	if ready {
		state = good
	}
	fmt.Printf("  %-16s %s\n", name, state)
}

func homeFolder() (string, error) {
	if runtime.GOOS == "windows" {
		if folder := os.Getenv("LOCALAPPDATA"); folder != "" {
			return filepath.Join(folder, "Programs", "Naga"), nil
		}
	}
	home, err := os.UserHomeDir()
	return filepath.Join(home, ".local", "bin"), err
}

func installTo(folder string) (string, error) {
	self, err := os.Executable()
	if err != nil {
		return "", err
	}
	path := filepath.Join(folder, "naga")
	if runtime.GOOS == "windows" {
		path += ".exe"
	}
	if here, err := os.Stat(self); err == nil {
		if there, err := os.Stat(path); err == nil && os.SameFile(here, there) {
			return path, nil
		}
	}
	data, err := os.ReadFile(self)
	if err != nil {
		return "", err
	}
	if err := os.MkdirAll(folder, 0o755); err != nil {
		return "", err
	}
	if err := os.WriteFile(path+".new", data, 0o755); err != nil {
		return "", err
	}
	// Windows can't replace a program that's running, but it can rename it
	old := path + ".old"
	os.Remove(old)
	if exists(path) {
		if err := os.Rename(path, old); err != nil {
			return "", err
		}
	}
	if err := os.Rename(path+".new", path); err != nil {
		os.Rename(old, path)
		return "", err
	}
	os.Remove(old)
	return path, nil
}

func onPath(folder string) bool {
	for _, place := range filepath.SplitList(os.Getenv("PATH")) {
		if place != "" && samePath(place, folder) {
			return true
		}
	}
	return false
}

func samePath(a, b string) bool {
	a, b = filepath.Clean(a), filepath.Clean(b)
	return a == b || runtime.GOOS == "windows" && strings.EqualFold(a, b)
}

// Reads PATH without filling in things like %USERPROFILE%, and writes it back the same way.
// The last line tells other programs that it changed
const pathScript = `$ErrorActionPreference = 'Stop'
$key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey($env:NAGA_KEY)
$old = [string]$key.GetValue('Path', '', 'DoNotExpandEnvironmentNames')
$kind = 'ExpandString'
if ($key.GetValueNames() -contains 'Path') { $kind = $key.GetValueKind('Path') }
if (($old -split ';') -notcontains $env:NAGA_FOLDER) {
    $key.SetValue('Path', (($old.TrimEnd(';'), $env:NAGA_FOLDER) -ne '' -join ';'), $kind)
}
[Environment]::SetEnvironmentVariable('NAGA_SETUP', $null, 'User')`

func addToPath(folder string) error {
	if runtime.GOOS == "windows" {
		key := os.Getenv("NAGA_TEST_KEY") // the tests use a spare place
		if key == "" {
			key = "Environment"
		}
		command := exec.Command("powershell", "-NoProfile", "-NonInteractive", "-Command", pathScript)
		command.Env = append(os.Environ(), "NAGA_KEY="+key, "NAGA_FOLDER="+folder)
		if out, err := command.CombinedOutput(); err != nil {
			return errors.New(strings.TrimSpace(string(out)))
		}
		return nil
	}
	home, err := os.UserHomeDir()
	if err != nil {
		return err
	}
	if strings.ContainsAny(folder, "'\n") {
		return errors.New("the folder has a ' in its name")
	}
	line := "\nexport PATH='" + folder + "':\"$PATH\" # added by naga setup\n"
	name := ".profile"
	switch filepath.Base(os.Getenv("SHELL")) {
	case "zsh":
		name = ".zshrc"
	case "bash":
		name = ".bashrc"
	case "fish":
		return errors.New("fish does this its own way: fish_add_path '" + folder + "'")
	}
	path := filepath.Join(home, name)
	old, err := os.ReadFile(path)
	if err != nil && !errors.Is(err, fs.ErrNotExist) {
		return err
	}
	if strings.Contains(string(old), strings.TrimSpace(line)) {
		return nil
	}
	file, err := os.OpenFile(path, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o644)
	if err != nil {
		return err
	}
	_, err = file.WriteString(line)
	return errors.Join(err, file.Close())
}

// Writes the Python version of Naga into a folder, for the converter
func unpackPython(folder string) error {
	return fs.WalkDir(naga.Files, ".", func(path string, entry fs.DirEntry, err error) error {
		if err != nil || entry.IsDir() {
			return err
		}
		data, err := naga.Files.ReadFile(path)
		if err != nil {
			return err
		}
		out := filepath.Join(folder, filepath.FromSlash(path))
		if err := os.MkdirAll(filepath.Dir(out), 0o777); err != nil {
			return err
		}
		return os.WriteFile(out, data, 0o666)
	})
}
