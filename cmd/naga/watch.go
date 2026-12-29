// naga watch: runs a program, and starts it again each time one of its files changes
package main

import (
	"errors"
	"fmt"
	"net/http"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"strconv"
	"strings"
	"sync/atomic"
	"syscall"
	"time"
)

const watchName = "NAGA_WATCH" // tells the program that it's being watched

// The browser connects again by itself. If it finds another program there, the page starts again too
const watchScript = `let first = null;
new EventSource("/watch").onmessage = event => {
    if (first !== null && first !== event.data) location.reload();
    first = event.data;
};
`

func (s *Server) streamWatch(w http.ResponseWriter, r *http.Request) {
	control := http.NewResponseController(w)
	control.SetReadDeadline(time.Time{})
	s.headers(w, "text/event-stream")
	for {
		control.SetWriteDeadline(time.Now().Add(maxSeconds * time.Second))
		fmt.Fprintf(w, "retry: 300\ndata: %s\n\n", s.watch)
		if control.Flush() != nil {
			return
		}
		select {
		case <-time.After(15 * time.Second):
		case <-r.Context().Done():
			return
		}
	}
}

// When the files of a program changed. A file that's gone has nothing there
func (app *App) times(keys []string) map[string]string {
	files := []string{app.Name, filepath.Join(app.folder, ".env")}
	for _, key := range keys {
		files = append(files, filepath.Join(app.folder, filepath.FromSlash(key)))
	}
	python, _ := filepath.Glob(filepath.Join(app.folder, "*.py"))
	times := map[string]string{}
	for _, file := range append(files, python...) {
		times[file] = ""
		if info, err := os.Stat(file); err == nil {
			times[file] = fmt.Sprint(info.ModTime().UnixNano(), " ", info.Size())
		}
	}
	return times
}

type running struct {
	command *exec.Cmd
	ended   chan struct{}
	killed  atomic.Bool
}

func (r *running) stop() {
	if r != nil {
		r.killed.Store(true)
		r.command.Process.Kill()
		<-r.ended
	}
}

func watch(path string, options map[string]string, words []string) error {
	if options["--window"] != "" {
		return errors.New("naga watch shows the page in your browser, so leave --window out")
	}
	self, err := os.Executable()
	if err != nil {
		return err
	}
	command := []string{"run", path}
	for _, name := range []string{"--port", "--online"} {
		if options[name] != "" {
			command = append(command, name, options[name])
		}
	}
	if len(words) > 0 {
		command = append(append(command, "--"), words...)
	}
	var now *running
	stopped := make(chan os.Signal, 1)
	signal.Notify(stopped, os.Interrupt, syscall.SIGTERM)
	var keys []string
	for {
		app, err := openApp(path)
		if err != nil {
			now.stop()
			return err
		}
		before := app.times(keys) // before reading them, so a change right now isn't missed
		app.testing = true        // a mistake in a test counts too
		linker, tree, problem := app.compile()
		if problem == nil {
			keys = nil
			for key := range linker.sources {
				if !strings.HasPrefix(key, "own:") {
					keys = append(keys, key)
				}
			}
			if now != nil {
				fmt.Println("changed, so it starts again")
			}
			now.stop()
			now = &running{command: exec.Command(self, command...), ended: make(chan struct{})}
			now.command.Env = append(os.Environ(), watchName+"="+strconv.FormatInt(time.Now().UnixNano(), 36))
			now.command.Stdin, now.command.Stdout, now.command.Stderr = os.Stdin, os.Stdout, os.Stderr
			if err := now.command.Start(); err != nil {
				return err
			}
			go func(one *running) {
				one.command.Wait()
				if !one.killed.Load() && !app.isPage(tree) {
					fmt.Println("(done. It runs again when you save a file, and Ctrl+C stops it)")
				}
				close(one.ended)
			}(now)
		} else {
			fmt.Fprintln(os.Stderr, shown(problem))
			if now != nil {
				fmt.Fprintln(os.Stderr, "(the version from before this mistake is still running)")
			}
		}
		for file, time := range app.times(keys) {
			if _, known := before[file]; !known {
				before[file] = time // it wasn't imported before
			}
		}
		for same := true; same; {
			select {
			case <-stopped:
				now.stop()
				return nil
			case <-time.After(200 * time.Millisecond):
			}
			for file, time := range app.times(keys) {
				same = same && before[file] == time
			}
		}
		// Some editors remove the file first, and then write the new one
		for i := 0; i < 20; i++ {
			time.Sleep(50 * time.Millisecond)
			if _, err := os.Stat(path); err == nil {
				break
			}
		}
	}
}
