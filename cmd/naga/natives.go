// The parts of Naga's own libraries that Naga can't do by itself.
// Each one replaces the function with the same name in naga/library, and has to do the same thing.
package main

import (
	"bufio"
	"context"
	"crypto/hmac"
	"crypto/pbkdf2"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"io"
	"io/fs"
	"math"
	"math/big"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"
	"unicode/utf8"
)

var natives map[string]func(th *Thread, a []Value) Value

// The ones with yield. each gets every value, and gives back false when nobody wants more
var nativeStreams map[string]func(th *Thread, a []Value, each func(x Value) bool)

func numberOf(s string) Value {
	n, _ := strconv.ParseFloat(s, 64)
	return number(n)
}

var stdin = bufio.NewReader(os.Stdin)
var tableName = lazily(`^[A-Za-z0-9_-]{1,100}$`)

var accounts, databases sync.Mutex

// Says what went wrong with a file in plain words
func file(err error) {
	if err == nil {
		return
	}
	var problem *fs.PathError
	path := ""
	if errors.As(err, &problem) {
		path = " " + problem.Path
	}
	switch {
	case errors.Is(err, fs.ErrNotExist):
		fail("can't find" + path)
	case errors.Is(err, fs.ErrPermission):
		fail("not allowed to use" + path)
	case problem != nil:
		fail("can't use" + path + ": " + problem.Err.Error())
	}
	fail(err.Error())
}

func writeFile(path, contents string) error {
	// Written next to it first, so a crash can't leave half a file
	spare := path + ".new"
	if err := os.WriteFile(spare, []byte(contents), 0o666); err != nil {
		return err
	}
	err := os.Rename(spare, path)
	// A virus scanner or a sync program can be holding it for a moment
	for i := 0; i < 20 && errors.Is(err, fs.ErrPermission); i++ {
		time.Sleep(20 * time.Millisecond)
		err = os.Rename(spare, path)
	}
	return err
}

func readText(data []byte) string {
	if !utf8.Valid(data) {
		fail("this isn't UTF-8 text")
	}
	return string(data)
}

// The path of a file. \\computer\folder is on another computer
func (th *Thread) place(v Value) string {
	path := v.p.(string)
	if th.program.private && len(path) > 1 && strings.Contains(`/\`, path[:1]) && strings.Contains(`/\`, path[1:2]) {
		fail("a private program can't use files on another computer")
	}
	return path
}

// Where Naga keeps a file of its own. A test has a folder for that, so it never touches the real one
func (th *Thread) kept(name string) Value {
	if th.program.testing != "" {
		name = filepath.Join(th.program.testing, name)
	}
	return text(name)
}

func isHere(host string) bool {
	address := net.ParseIP(host)
	return strings.EqualFold(host, "localhost") || address != nil && address.IsLoopback()
}

// body is nil to only read
func (th *Thread) request(address string, headers *Dict, body any) *http.Request {
	var send io.Reader
	method := "GET"
	if contents, ok := body.(string); ok {
		send, method = strings.NewReader(contents), "POST"
	}
	request, err := http.NewRequest(method, address, send)
	if err != nil {
		fail("that isn't a web address")
	}
	for i, name := range headers.keys {
		request.Header.Set(name, str(th, headers.values[i]))
	}
	if th.program.private && !isHere(request.URL.Hostname()) {
		fail("a private program can't talk to " + request.URL.Host)
	}
	return request
}

// A private program goes straight to this computer, and doesn't follow anyone somewhere else
var direct = &http.Transport{IdleConnTimeout: 30 * time.Second}

func (th *Thread) client(seconds int) *http.Client {
	client := &http.Client{Timeout: time.Duration(seconds) * time.Second}
	if th.program.private {
		client.Transport = direct
		client.CheckRedirect = func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }
	}
	return client
}

// Sends a request, and gives back the status and the text
func fetch(th *Thread, address string, headers *Dict, body any, seconds int) (int, string) {
	request := th.request(address, headers, body)
	status, answer := 0, []byte(nil)
	var err error
	th.wait(func() {
		client := th.client(seconds)
		var reply *http.Response
		if reply, err = client.Do(request); err != nil {
			return
		}
		defer reply.Body.Close()
		status = reply.StatusCode
		answer, err = io.ReadAll(io.LimitReader(reply.Body, tooBig))
	})
	if err != nil {
		fail("can't reach " + request.URL.Host)
	}
	return status, readText(answer)
}

// Sends a request, and gives the status and then every line as soon as it arrives.
// It stops when there's no news for some seconds, or when the visitor leaves
func fetchLines(th *Thread, address string, headers *Dict, body any, seconds int, each func(x Value) bool) {
	request := th.request(address, headers, body)
	start := th.context
	if start == nil {
		start = context.Background()
	}
	ctx, stop := context.WithCancel(start)
	defer stop()
	longest := time.Duration(seconds) * time.Second
	timer := time.AfterFunc(longest, stop)
	defer timer.Stop()
	var reply *http.Response
	var err error
	th.wait(func() { reply, err = th.client(0).Do(request.WithContext(ctx)) })
	if err != nil {
		fail("can't reach " + request.URL.Host)
	}
	defer reply.Body.Close()
	timer.Stop()
	if !each(text(strconv.Itoa(reply.StatusCode))) {
		return
	}
	reader := bufio.NewReader(io.LimitReader(reply.Body, tooBig))
	for err == nil {
		var line string
		th.wait(func() {
			timer.Reset(longest)
			line, err = reader.ReadString('\n')
			timer.Stop()
		})
		if err != nil && err != io.EOF {
			fail(request.URL.Host + " stopped answering")
		}
		if line = strings.TrimRight(line, "\r\n"); line != "" && !each(text(readText([]byte(line)))) {
			return
		}
	}
}

var csvNumber = regexp.MustCompile(`^-?(0|[1-9][0-9]{0,14})([.][0-9]{1,15})?$`)

// The rows of a .csv file, split like Python's csv module does it
func readRows(source string) Value {
	var names []string
	var line []string
	var cell []byte
	rows := []Value{}
	quoted, any := false, false // inside " "? does the line have something in it?
	end := func() {
		if !any {
			return
		}
		line, cell, any = append(line, string(cell)), nil, false
		if names == nil {
			names, line = line, nil
			return
		}
		row := &Dict{}
		for i, name := range names {
			value := null
			if i < len(line) && line[i] != "" {
				value = text(line[i])
				if csvNumber.MatchString(line[i]) {
					amount, _ := strconv.ParseFloat(line[i], 64)
					value = number(amount)
				}
			}
			row.set(name, value)
		}
		rows, line = append(rows, Value{p: row}), nil
	}
	begun := true // is this the start of a cell? Only there, a " means something
	for i := 0; i < len(source); i++ {
		c := source[i]
		switch {
		case quoted && c == '"' && i+1 < len(source) && source[i+1] == '"':
			cell = append(cell, c)
			i++
		case quoted && c == '"':
			quoted = false
		case quoted:
			cell = append(cell, c)
		case c == '"' && begun:
			quoted, any, begun = true, true, false
		case c == ',':
			line, cell, any, begun = append(line, string(cell)), nil, true, true
		case c == '\n' || c == '\r':
			end()
			begun = true
		default:
			cell, any, begun = append(cell, c), true, false
		}
	}
	end()
	return list(rows)
}

// Tables and pictures from Python packages. bridge.py knows what to do with them
func plainData(th *Thread, a []Value) Value {
	if !isPython(a[0]) {
		fail("this needs something from a Python package, like a pandas table")
	}
	value, ok := readJSON(writeJSON(th, nil, a[0], 0))
	if !ok {
		fail(cannotSend)
	}
	return value
}

// Asks a question in the terminal, and waits for the answer
func ask(th *Thread, question string) Value {
	os.Stdout.WriteString(question)
	var line string
	var err error
	th.wait(func() { line, err = stdin.ReadString('\n') })
	if err != nil && line == "" {
		fail("there is nothing more to read")
	}
	return text(strings.TrimRight(line, "\r\n"))
}

func said(a []Value, i int) string { return a[i].p.(string) }

func init() {
	natives = map[string]func(th *Thread, a []Value) Value{
		"json.read": func(th *Thread, a []Value) Value {
			value, ok := readJSON([]byte(said(a, 0)))
			if !ok {
				fail("that isn't JSON")
			}
			return value
		},
		"json.write": func(th *Thread, a []Value) Value { return text(string(writeJSON(th, nil, a[0], 0))) },

		"data.rows":    plainData,
		"data.picture": plainData,

		"files.read": func(th *Thread, a []Value) Value {
			place := th.place(a[0])
			var data []byte
			var err error
			th.wait(func() { data, err = os.ReadFile(place) })
			file(err)
			// Text files from Windows have \r\n. Python hides that too
			return text(strings.ReplaceAll(strings.ReplaceAll(readText(data), "\r\n", "\n"), "\r", "\n"))
		},
		"files.rows": func(th *Thread, a []Value) Value {
			place := th.place(a[0])
			var data []byte
			var err error
			th.wait(func() { data, err = os.ReadFile(place) })
			file(err)
			return readRows(strings.TrimPrefix(readText(data), "\ufeff"))
		},
		"files.write": func(th *Thread, a []Value) Value { file(writeFile(th.place(a[0]), said(a, 1))); return null },
		"files.append": func(th *Thread, a []Value) Value {
			out, err := os.OpenFile(th.place(a[0]), os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o666)
			file(err)
			_, err = out.WriteString(said(a, 1))
			file(errors.Join(err, out.Close()))
			return null
		},
		"files.exists": func(th *Thread, a []Value) Value { _, err := os.Stat(th.place(a[0])); return truth(err == nil) },
		"files.names": func(th *Thread, a []Value) Value {
			entries, err := os.ReadDir(th.place(a[0]))
			file(err)
			names := make([]string, len(entries))
			for i, entry := range entries {
				names[i] = entry.Name()
			}
			sort.Strings(names)
			return texts(names)
		},
		"files.delete": func(th *Thread, a []Value) Value {
			info, err := os.Lstat(th.place(a[0]))
			file(err)
			if info.IsDir() {
				fail("files.delete doesn't delete folders")
			}
			file(os.Remove(said(a, 0)))
			return null
		},

		"internet._fetch": func(th *Thread, a []Value) Value {
			status, answer := fetch(th, said(a, 0), a[2].p.(*Dict), a[1].p, 30)
			if status < 200 || status > 299 {
				fail("HTTP Error " + strconv.Itoa(status) + ": " + http.StatusText(status))
			}
			return text(answer)
		},
		"ai._fetch": func(th *Thread, a []Value) Value {
			status, answer := fetch(th, said(a, 0), a[1].p.(*Dict), a[2].p, 600)
			return list([]Value{number(float64(status)), text(answer)})
		},
		"ai._private": func(th *Thread, a []Value) Value { return truth(th.program.private) },

		"search._files": searchFiles,
		"search._best":  searchBest,

		"system.words":   func(th *Thread, a []Value) Value { return texts(th.program.words) },
		"system.ask":     func(th *Thread, a []Value) Value { return ask(th, said(a, 0)) },
		"system.setting": func(th *Thread, a []Value) Value { return text(os.Getenv(said(a, 0))) },

		"time.now": func(th *Thread, a []Value) Value { return number(float64(time.Now().UnixMicro()) / 1e6) },
		"time.sleep": func(th *Thread, a []Value) Value {
			if a[0].n < 0 {
				fail("can't wait less than 0 seconds")
			}
			th.wait(func() { time.Sleep(time.Duration(min(a[0].n, 1e9) * 1e9)) })
			return null
		},
		"time.date":  func(th *Thread, a []Value) Value { return text(time.Now().Format("2006-01-02")) },
		"time.clock": func(th *Thread, a []Value) Value { return text(time.Now().Format("15:04")) },

		"random._below": func(th *Thread, a []Value) Value {
			n, err := rand.Int(rand.Reader, big.NewInt(int64(a[0].n)))
			if err != nil {
				fail(err.Error())
			}
			return number(float64(n.Int64()))
		},
		"math._work": func(th *Thread, a []Value) Value {
			x, answer := a[1].n, 0.0
			switch said(a, 0) {
			case "sqrt":
				answer = math.Sqrt(x)
			case "pow":
				answer = math.Pow(x, a[2].n)
			case "sin":
				answer = math.Sin(x)
			case "cos":
				answer = math.Cos(x)
			case "tan":
				answer = math.Tan(x)
			default:
				answer = math.Log(x)
			}
			if math.IsNaN(answer) || math.IsInf(answer, 0) {
				fail("that has no answer")
			}
			return number(answer)
		},

		"accounts._hold":    func(th *Thread, a []Value) Value { th.wait(accounts.Lock); return null },
		"accounts._free":    func(th *Thread, a []Value) Value { accounts.Unlock(); return null },
		"database._hold":    func(th *Thread, a []Value) Value { th.wait(databases.Lock); return null },
		"database._free":    func(th *Thread, a []Value) Value { databases.Unlock(); return null },
		"database._file":    func(th *Thread, a []Value) Value { return th.kept(said(a, 0) + ".table") },
		"accounts._file":    func(th *Thread, a []Value) Value { return th.kept("accounts.json") },
		"database._is_name": func(th *Thread, a []Value) Value { return truth(tableName().MatchString(said(a, 0))) },
		"accounts._scramble": func(th *Thread, a []Value) Value {
			password, salt := said(a, 0), []byte(said(a, 1))
			var key []byte
			var err error
			th.wait(func() { key, err = pbkdf2.Key(sha256.New, password, salt, 600_000, 32) })
			if err != nil {
				fail(err.Error())
			}
			return text(hex.EncodeToString(key))
		},
		"accounts._short": func(th *Thread, a []Value) Value {
			sum := sha256.Sum256([]byte(said(a, 0)))
			return text(hex.EncodeToString(sum[:]))
		},
		"accounts._secret": func(th *Thread, a []Value) Value {
			secret := make([]byte, 32)
			rand.Read(secret)
			return text(hex.EncodeToString(secret))
		},
		"accounts._same": func(th *Thread, a []Value) Value {
			return truth(hmac.Equal([]byte(said(a, 0)), []byte(said(a, 1))))
		},
	}
	nativeStreams = map[string]func(th *Thread, a []Value, each func(x Value) bool){
		"ai._lines": func(th *Thread, a []Value, each func(x Value) bool) {
			fetchLines(th, said(a, 0), a[1].p.(*Dict), a[2].p, 300, each)
		},
	}
}
