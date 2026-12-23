// Shows a page in a window of its own. Edge or Chrome draws it, without tabs or an address bar.
// The program stops when the window is closed
package main

import (
	"errors"
	"fmt"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"time"
)

func findBrowser() string {
	if path := os.Getenv("NAGA_BROWSER"); path != "" {
		return path
	}
	var places []string
	switch runtime.GOOS {
	case "windows":
		for _, name := range []string{`Microsoft\Edge\Application\msedge.exe`, `Google\Chrome\Application\chrome.exe`} {
			for _, start := range []string{"ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"} {
				if folder := os.Getenv(start); folder != "" {
					places = append(places, filepath.Join(folder, name))
				}
			}
		}
	case "darwin":
		for _, name := range []string{"Google Chrome", "Microsoft Edge", "Chromium", "Brave Browser"} {
			places = append(places, "/Applications/"+name+".app/Contents/MacOS/"+name)
		}
	default:
		for _, name := range []string{"google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser"} {
			if path, err := exec.LookPath(name); err == nil {
				return path
			}
		}
	}
	for _, path := range places {
		if exists(path) {
			return path
		}
	}
	return ""
}

// Every open window needs a browser folder of its own, or closing one wouldn't tell us anything.
// The folders are used again, because making a new one is slow
func windowFolder(browser, name string, port int) (string, error) {
	cache, err := os.UserCacheDir()
	if err != nil {
		return "", err
	}
	for i := 1; ; i++ {
		folder := filepath.Join(cache, "Naga", "windows", shortHash([]byte(browser + "\n" + name))[:12]+"-"+strconv.Itoa(i))
		if err := os.MkdirAll(folder, 0o700); err != nil {
			return "", err
		}
		// It's in use if the program that wrote this port is still there
		note := filepath.Join(folder, "naga-port")
		if old, err := os.ReadFile(note); err == nil {
			if connection, err := net.DialTimeout("tcp", "127.0.0.1:"+strings.TrimSpace(string(old)), 200*time.Millisecond); err == nil {
				connection.Close()
				continue
			}
		}
		return folder, os.WriteFile(note, []byte(strconv.Itoa(port)), 0o600)
	}
}

// Waits until the window is closed
func showWindow(browser, name string, port int) error {
	folder, err := windowFolder(browser, name, port)
	if err != nil {
		return err
	}
	command := exec.Command(browser, fmt.Sprintf("--app=http://127.0.0.1:%d/", port), "--user-data-dir="+folder, "--window-size=1000,720",
		"--no-first-run", "--no-default-browser-check", "--disable-background-mode", "--disable-sync", "--disable-extensions",
		// Without these, the browser also starts its own updates and extras, which uses about 100 MB more the first time
		"--disable-background-networking", "--disable-component-update", "--disable-component-extensions-with-background-pages",
		"--disable-default-apps", "--disable-domain-reliability", "--disable-breakpad", "--no-pings")
	if err := command.Run(); err != nil {
		return fmt.Errorf("the window stopped: %w", err)
	}
	return nil
}

var errNoBrowser = errors.New("a window needs Edge or Chrome. Without them, add --port 8000 and open http://127.0.0.1:8000 in any browser")
