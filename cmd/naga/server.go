// Stage 6: the web server for programs with a page
package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"html"
	"io"
	"net"
	"net/http"
	"os"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

const page = `<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>Naga</title>
<link rel="icon" type="image/svg+xml" href="/icon.svg">
<style>
:root { color-scheme: light dark }
body { font: 1rem/1.5 system-ui, sans-serif; max-width: 40rem; margin: 2rem auto; padding: 0 1rem }
button, input { font: inherit; padding: .3rem .7rem }
label { display: block; margin: .5rem 0 }
p { white-space: pre-wrap }
.error { color: light-dark(#b00020, #ff8a9a) }
</style>
<body></body>
<script type="module" src="/client.js"></script>
</html>
`

const (
	maxRequest     = 1_000_000
	maxSeconds     = 30
	maxVisitors    = 200
	callsPerMinute = 120 // for each visitor, when online
)

type Server struct {
	program  *Program
	calls    map[string]*Func // only what the frontend calls can be reached over the network
	pages    map[string]*Page // address -> page
	packages func(name string) []byte
	hosts    []string
	online   bool
	title    string
	private  bool
	watch    string // different each time naga watch starts the program, or nothing

	busy        atomic.Int32
	lock        sync.Mutex
	live        map[string]*LiveValue
	liveVersion int64 // goes up each time a value changes
	minute      int64
	visits      map[string]int
}

type Page struct {
	script, client string   // the name of its JavaScript file, and what's in it
	live           []string // the live variables that it uses
}

// "/shop/new-books" -> "client.shop.new-books.js"
func clientFile(address string) string {
	return "client" + strings.ReplaceAll(strings.TrimRight(address, "/"), "/", ".") + ".js"
}

func (s *Server) hasLive() bool {
	for _, page := range s.pages {
		if len(page.live) > 0 {
			return true
		}
	}
	return false
}

func calledFunctions(tree *Tree) map[string]bool {
	found := map[string]bool{}
	for _, items := range [][]*Item{tree.functions, tree.classes} {
		for _, item := range items {
			if item.side == "client" {
				walk(item.code(), func(n *Node) {
					if n.kind == nName {
						found[n.text] = true
					}
				})
			}
		}
	}
	for _, item := range tree.shared {
		if item.side == "client" {
			walk([]*Node{item.value}, func(n *Node) {
				if n.kind == nName {
					found[n.text] = true
				}
			})
		}
	}
	return found
}

type refusal struct {
	status  int
	message string
}

func (s *Server) checkVisitor(r *http.Request) *refusal {
	// Stops another website pointing its own address at this server
	host := r.Host
	if i := strings.LastIndexByte(host, ':'); i >= 0 {
		host = host[:i]
	}
	known := false
	for _, name := range s.hosts {
		known = known || strings.EqualFold(name, host)
	}
	if !known {
		return &refusal{403, "wrong host"}
	}
	if s.online {
		visitor, _, _ := net.SplitHostPort(r.RemoteAddr)
		// The hosting company's server adds the visitor's address at the end
		if given := r.Header.Values("X-Forwarded-For"); len(given) > 0 {
			addresses := strings.Split(given[len(given)-1], ",")
			visitor = strings.TrimSpace(addresses[len(addresses)-1])
		}
		minute := time.Now().Unix() / 60
		s.lock.Lock()
		defer s.lock.Unlock()
		if s.minute != minute {
			s.minute, s.visits = minute, map[string]int{}
		}
		s.visits[visitor]++
		if s.visits[visitor] > callsPerMinute {
			return &refusal{429, "too many requests. Wait a minute"}
		}
	}
	return nil
}

func (s *Server) call(w http.ResponseWriter, r *http.Request) ([]byte, *refusal) {
	kind, _, _ := strings.Cut(r.Header.Get("Content-Type"), ";")
	if !strings.EqualFold(strings.TrimSpace(kind), "application/json") {
		return nil, &refusal{415, "send application/json"}
	}
	// The name is only ever looked up in this table
	name, isCall := strings.CutPrefix(r.URL.Path, "/call/")
	fn := s.calls[name]
	if !isCall || fn == nil {
		return nil, &refusal{404, "no such server function"}
	}
	from, problem := s.askedFrom(r.Header.Get("Naga-Page"), r.Header.Get("Naga-Since"))
	if problem != nil {
		return nil, problem
	}
	if r.ContentLength < 0 || r.ContentLength > maxRequest || r.ContentLength == 0 {
		// Closing while the browser is still sending would lose the answer, so a bit too much is read and dropped
		if r.ContentLength > 0 && r.ContentLength < 10*maxRequest {
			io.Copy(io.Discard, r.Body)
		}
		return nil, &refusal{413, "the request is too big"}
	}
	body, err := io.ReadAll(http.MaxBytesReader(w, r.Body, maxRequest))
	if err != nil {
		return nil, &refusal{400, "the request stopped halfway"}
	}
	s.program.lock.Lock()
	defer s.program.release()
	visitor := s.program.visitorOf(r)
	given, ok := readJSON(body)
	if !ok {
		return nil, &refusal{400, "that isn't JSON"}
	}
	values, ok := given.p.(*List)
	if !ok || len(values.items) < fn.least || len(values.items) > fn.parameters {
		return nil, &refusal{400, "this function needs " + amounts(fn.least, fn.parameters, "value")}
	}
	if marked := bytes.Contains(body, []byte(`"naga `)); marked {
		for i, x := range values.items {
			if box, is := x.p.(*Dict); is && len(box.keys) == 1 && box.keys[0] == missingMark && box.values[0] == yes {
				if i < fn.least {
					return nil, &refusal{400, "this function needs that value"}
				}
				values.items[i] = missing
			}
		}
	}
	if s.program.streams[fn.name] {
		s.streamCall(w, r, fn, values.items, visitor, from)
		return nil, nil
	}
	return s.run(fn, values.items, visitor, from)
}

func (s *Server) run(fn *Func, values []Value, visitor *Visitor, from asked) (answer []byte, no *refusal) {
	th := &Thread{program: s.program, visitor: visitor}
	defer th.finish()
	defer func() {
		// A mistake in Naga itself, or sys.exit in Python. It stops this request, but not the server
		if problem := recover(); problem != nil {
			fmt.Fprintf(os.Stderr, "error in the backend: %v\n", problem)
			answer, no = nil, &refusal{500, "something went wrong on the server"}
		}
	}()
	message, failed := th.attempt(func() {
		for i := range values {
			values[i] = th.revive(values[i], false)
		}
		result := th.call(Value{p: fn}, values)
		answer = writeJSON(th, []byte(`{"result": `), result, 0)
		if news := s.news(th, from, true); news != "" {
			answer = append(append(answer, `, "live": `...), news...)
		}
		answer = append(answer, '}')
	})
	if problem, broken := th.attempt(func() { s.program.keep(th, 0) }); broken && !failed {
		message, failed = problem, true
	}
	if failed {
		s.program.complain(th, "error in the backend", message)
		return nil, &refusal{500, message}
	}
	return answer, nil
}

// Sends every value that a function yields as a line of JSON. The last line has no value in it
func (s *Server) streamCall(w http.ResponseWriter, r *http.Request, fn *Func, values []Value, visitor *Visitor, from asked) {
	control := http.NewResponseController(w)
	control.SetReadDeadline(time.Time{})
	s.headers(w, "application/x-ndjson")
	th := &Thread{program: s.program, context: r.Context(), visitor: visitor}
	defer th.finish()
	send := func(line []byte) (more bool) {
		th.wait(func() {
			control.SetWriteDeadline(time.Now().Add(maxSeconds * time.Second))
			_, err := w.Write(append(line, "}\n"...))
			more = err == nil && control.Flush() == nil && r.Context().Err() == nil
		})
		return more
	}
	last := []byte("{")
	defer func() {
		if problem := recover(); problem != nil {
			fmt.Fprintf(os.Stderr, "error in the backend: %v\n", problem)
			send([]byte(`{"error": "something went wrong on the server"`))
		}
	}()
	message, failed := th.attempt(func() {
		for i := range values {
			values[i] = th.revive(values[i], false)
		}
		th.stream(fn, values, func(x Value) bool { return send(writeJSON(th, []byte(`{"value": `), x, 0)) })
	})
	if problem, broken := th.attempt(func() {
		s.program.keep(th, 0)
		if news := s.news(th, from, true); news != "" {
			last = append(append(last, `"live": `...), news...)
		}
	}); broken && !failed {
		message, failed = problem, true
	}
	if r.Context().Err() != nil {
		return // the visitor left, which isn't a mistake
	}
	if failed {
		s.program.complain(th, "error in the backend", message)
		last = append([]byte(`{"error": `), quoteJS(message)...)
	}
	send(last)
}

// Stays open, and sends the live values whenever they change. It sleeps until some code has run, so an
// open page costs nothing while nothing happens
func (s *Server) stream(w http.ResponseWriter, r *http.Request) {
	question := r.URL.Query()
	since := r.Header.Get("Last-Event-ID") // a browser that lost the connection says what it got last
	if since == "" {
		since = question.Get("since")
	}
	from, problem := s.askedFrom(question.Get("page"), since)
	if problem != nil {
		http.Error(w, problem.message, problem.status)
		return
	}
	control := http.NewResponseController(w)
	control.SetReadDeadline(time.Time{})
	s.headers(w, "text/event-stream")
	w.Header().Set("X-Accel-Buffering", "no") // some hosting companies collect answers before sending them
	th := &Thread{program: s.program}
	s.program.watchers.Add(1)
	defer s.program.watchers.Add(-1)
	first, said := true, ""
	for {
		s.program.lock.Lock()
		if th.visitor == nil {
			th.visitor = s.program.visitorOf(r)
		} else {
			th.visitor.used = time.Now()
		}
		now := ""
		message, failed := th.attempt(func() { now = s.news(th, from, false) })
		th.finish()
		version, wake, longest := s.liveVersion, s.program.wake, 15*time.Second
		if s.anyPython(th, from.page) {
			wake, longest = nil, 100*time.Millisecond
		}
		s.program.lock.Unlock()
		if failed && message != said {
			s.program.complain(th, "error in a live let", message)
			said = message
		}
		if first && !failed && now == "" {
			now = fmt.Sprintf(`{"version": %d, "values": {}}`, version) // the page waits for the first one
		}
		control.SetWriteDeadline(time.Now().Add(maxSeconds * time.Second))
		if !failed && now != "" {
			fmt.Fprintf(w, "id: %d\ndata: %s\n\n", version, now)
			first, from.since = false, version
		} else if longest > time.Second {
			io.WriteString(w, ":\n\n") // keeps the connection open
		}
		if control.Flush() != nil {
			return
		}
		select {
		case <-wake:
			time.Sleep(100 * time.Millisecond) // many changes right after each other become one message
		case <-time.After(longest):
		case <-r.Context().Done():
			return
		}
	}
}

func (s *Server) file(path string) (kind string, contents []byte) {
	if at := s.pages[path]; at != nil {
		text := strings.Replace(page, "/client.js", "/"+at.script, 1)
		if s.watch != "" {
			text = strings.Replace(text, "</html>", `<script type="module" src="/watch.js"></script>`+"\n</html>", 1)
		}
		text = strings.Replace(text, "<title>Naga<", "<title>"+html.EscapeString(s.title)+"<", 1)
		if s.private {
			// Some browsers send what you type to their maker, to suggest words
			text = strings.Replace(text, "<html", `<html spellcheck="false" writingsuggestions="false"`, 1)
		}
		return "text/html", []byte(text)
	}
	if path == "/icon.svg" {
		return "image/svg+xml", []byte(own("runtime/icon.svg"))
	}
	if path == "/watch.js" && s.watch != "" {
		return "text/javascript", []byte(watchScript)
	}
	for _, page := range s.pages {
		if path == "/"+page.script {
			return "text/javascript", []byte(page.client)
		}
	}
	if name, found := strings.CutPrefix(path, "/packages/"); found {
		if contents := s.packages(name); contents != nil {
			return "text/javascript", contents
		}
	}
	return "", nil
}

func (s *Server) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	defer s.busy.Add(-1)
	kind, status := "application/json", 200
	var contents []byte
	var problem *refusal
	if s.busy.Add(1) > maxVisitors {
		problem = &refusal{503, "the server is busy"}
	} else if problem = s.checkVisitor(r); problem == nil {
		switch r.Method {
		case "GET":
			if r.URL.Path == "/watch" && s.watch != "" {
				s.streamWatch(w, r)
				return
			}
			if r.URL.Path == "/live" && s.hasLive() {
				s.stream(w, r)
				return
			}
			// A page has only one address
			if right := "/" + strings.Trim(strings.ToLower(r.URL.Path), "/"); right != r.URL.Path && s.pages[right] != nil {
				http.Redirect(w, r, right, http.StatusFound)
				return
			}
			if s.pages[r.URL.Path] != nil && len(s.program.mine) > 0 {
				s.giveCookie(w, r)
			}
			if kind, contents = s.file(r.URL.Path); contents == nil {
				problem = &refusal{404, "not found"}
			}
		case "POST":
			if contents, problem = s.call(w, r); contents == nil && problem == nil {
				return // it was sent piece by piece
			}
		default:
			problem = &refusal{405, "use GET or POST"}
		}
	}
	if problem != nil {
		kind, status = "application/json", problem.status
		contents, _ = json.Marshal(map[string]string{"error": problem.message})
	}
	http.NewResponseController(w).SetWriteDeadline(time.Now().Add(maxSeconds * time.Second))
	s.headers(w, kind)
	w.Header().Set("Content-Length", strconv.Itoa(len(contents)))
	w.WriteHeader(status)
	w.Write(contents)
}

func (s *Server) headers(w http.ResponseWriter, kind string) {
	header := w.Header()
	header.Set("Content-Type", kind+"; charset=utf-8")
	header.Set("X-Content-Type-Options", "nosniff")
	header.Set("X-Frame-Options", "DENY")
	header.Set("Referrer-Policy", "no-referrer")
	header.Set("Cache-Control", "no-cache")
	if s.private {
		// The browser itself refuses to talk to anything but this program
		header.Set("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; img-src 'self' data:; "+
			"connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")
	}
}

func (s *Server) start(port int, window string) error {
	address := "127.0.0.1"
	if s.online {
		address = "0.0.0.0"
	}
	listener, err := net.Listen("tcp", net.JoinHostPort(address, strconv.Itoa(port)))
	if err != nil {
		return fmt.Errorf("port %d is already used. Stop the other program, or pick another: --port %d", port, port+1)
	}
	port = listener.Addr().(*net.TCPAddr).Port
	s.liveVersion = time.Now().UnixMilli() // more than before, for pages that were open when the program stopped
	if window == "" {
		fmt.Printf("running at http://127.0.0.1:%d (Ctrl+C to stop)\n", port)
	}
	server := &http.Server{
		Handler:           s,
		ReadHeaderTimeout: 10 * time.Second,
		ReadTimeout:       maxSeconds * time.Second,
		IdleTimeout:       60 * time.Second,
		MaxHeaderBytes:    32_000,
	}
	s.program.shared = true
	s.program.release() // the requests take turns from here
	if window == "" {
		return server.Serve(listener)
	}
	go server.Serve(listener)
	err = showWindow(window, s.title, port)
	// Lets a function that's running get to a safe place first, but doesn't wait forever
	for range 20 {
		if s.program.lock.TryLock() {
			th := &Thread{program: s.program}
			if problem, failed := th.attempt(func() { s.program.keep(th, 0) }); failed {
				return errors.New(problem)
			}
			break
		}
		time.Sleep(100 * time.Millisecond)
	}
	return err
}
