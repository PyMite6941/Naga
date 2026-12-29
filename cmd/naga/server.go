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
	client   string
	packages func(name string) []byte
	hosts    []string
	online   bool
	title    string
	private  bool
	live     []string // the live variables that the page uses

	busy        atomic.Int32
	lock        sync.Mutex
	liveText    string
	liveVersion int64 // goes up each time a value changes
	liveMessage string
	liveAt      int64 // the program's generation when the message was made
	livePython  bool  // is one of them kept by Python, which can change it without telling us?
	minute      int64
	visits      map[string]int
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
		s.streamCall(w, r, fn, values.items)
		return nil, nil
	}
	return s.run(fn, values.items)
}

func (s *Server) run(fn *Func, values []Value) (answer []byte, no *refusal) {
	th := &Thread{program: s.program}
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
		if len(s.live) > 0 {
			answer = append(append(answer, `, "live": `...), s.liveNow(th)...)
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
func (s *Server) streamCall(w http.ResponseWriter, r *http.Request, fn *Func, values []Value) {
	control := http.NewResponseController(w)
	control.SetReadDeadline(time.Time{})
	s.headers(w, "application/x-ndjson")
	th := &Thread{program: s.program, context: r.Context()}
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
		if len(s.live) > 0 {
			last = append(append(last, `"live": `...), s.liveNow(th)...)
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

// The program has to be locked
func (s *Server) liveNow(th *Thread) string {
	before := s.program.generation
	text := []byte("{")
	for i, name := range s.live {
		if i > 0 {
			text = append(text, ", "...)
		}
		text = append(append(text, quoteJS(name)...), ": "...)
		text = writeJSON(th, text, s.program.globals[name].v, 0)
	}
	if text = append(text, '}'); string(text) != s.liveText {
		s.liveText = string(text)
		s.liveVersion++
	}
	s.liveMessage = fmt.Sprintf(`{"version": %d, "values": %s}`, s.liveVersion, s.liveText)
	// Asking Python for a value lets go of the lock, so this shows if we did
	s.liveAt, s.livePython = s.program.generation, s.program.generation != before
	return s.liveMessage
}

// Stays open, and sends the live values whenever they change. It sleeps until some code has run, so an
// open page costs nothing while nothing happens
func (s *Server) stream(w http.ResponseWriter, r *http.Request) {
	control := http.NewResponseController(w)
	control.SetReadDeadline(time.Time{})
	s.headers(w, "text/event-stream")
	w.Header().Set("X-Accel-Buffering", "no") // some hosting companies collect answers before sending them
	th := &Thread{program: s.program}
	s.program.watchers.Add(1)
	defer s.program.watchers.Add(-1)
	sent := ""
	for {
		now, message, failed := "", "", false
		s.program.lock.Lock()
		if s.liveAt == s.program.generation && !s.livePython {
			now = s.liveMessage // another page already asked
		} else {
			message, failed = th.attempt(func() { now = s.liveNow(th) })
			th.finish()
		}
		wake, longest := s.program.wake, 15*time.Second
		if s.livePython {
			wake, longest = nil, 100*time.Millisecond
		}
		s.program.lock.Unlock()
		if failed && message != sent {
			s.program.complain(th, "error in a live let", message)
			sent = message
		}
		control.SetWriteDeadline(time.Now().Add(maxSeconds * time.Second))
		if !failed && now != sent {
			fmt.Fprintf(w, "data: %s\n\n", now)
			sent = now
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
	switch path {
	case "/":
		text := strings.Replace(page, "<title>Naga<", "<title>"+html.EscapeString(s.title)+"<", 1)
		if s.private {
			// Some browsers send what you type to their maker, to suggest words
			text = strings.Replace(text, "<html", `<html spellcheck="false" writingsuggestions="false"`, 1)
		}
		return "text/html", []byte(text)
	case "/icon.svg":
		return "image/svg+xml", []byte(own("runtime/icon.svg"))
	case "/client.js":
		return "text/javascript", []byte(s.client)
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
			if r.URL.Path == "/live" && len(s.live) > 0 {
				s.stream(w, r)
				return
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
