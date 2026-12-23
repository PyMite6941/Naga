// Stage 6: the web server for programs with a page
package main

import (
	"encoding/json"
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
	calls    map[string]*Func // only what a client fn calls can be reached over the network
	client   string
	packages func(name string) []byte
	hosts    []string
	online   bool
	title    string
	live     []string // the live variables that the page uses

	busy        atomic.Int32
	lock        sync.Mutex
	liveText    string
	liveVersion int64 // goes up each time a value changes
	minute      int64
	visits      map[string]int
}

func calledFunctions(tree *Tree) map[string]bool {
	found := map[string]bool{}
	var visit func(n *Node)
	visit = func(n *Node) {
		if n == nil {
			return
		}
		if n.kind == nCall && n.a.kind == nName {
			found[n.a.text] = true
		}
		visit(n.a)
		visit(n.b)
		visit(n.c)
		for _, items := range [][]*Node{n.items, n.other} {
			for _, item := range items {
				visit(item)
			}
		}
	}
	for _, item := range tree.functions {
		if item.side == "client" {
			for _, n := range item.body {
				visit(n)
			}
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
	defer s.program.lock.Unlock()
	given, ok := readJSON(body)
	if !ok {
		return nil, &refusal{400, "that isn't JSON"}
	}
	values, ok := given.p.(*List)
	if !ok || len(values.items) != fn.parameters {
		return nil, &refusal{400, fmt.Sprintf("this function needs %d values", fn.parameters)}
	}
	return s.run(fn, values.items)
}

func (s *Server) run(fn *Func, values []Value) (answer []byte, no *refusal) {
	th := &Thread{program: s.program}
	defer th.finish()
	defer func() {
		// A mistake in Naga itself, or sys.exit in Python. It stops this request, but not the server
		if problem := recover(); problem != nil {
			fmt.Fprintf(os.Stderr, "error in a server fn: %v\n", problem)
			answer, no = nil, &refusal{500, "something went wrong on the server"}
		}
	}()
	message, failed := th.attempt(func() {
		result := th.call(Value{p: fn}, values)
		answer = writeJSON(th, []byte(`{"result": `), result, 0)
		if len(s.live) > 0 {
			answer = append(append(answer, `, "live": `...), s.liveNow(th)...)
		}
		answer = append(answer, '}')
	})
	if failed {
		fmt.Fprintln(os.Stderr, "error in a server fn:", message)
		return nil, &refusal{500, message}
	}
	return answer, nil
}

// The program has to be locked
func (s *Server) liveNow(th *Thread) string {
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
	return fmt.Sprintf(`{"version": %d, "values": %s}`, s.liveVersion, s.liveText)
}

// Stays open, and sends the live values whenever they change
func (s *Server) stream(w http.ResponseWriter, r *http.Request) {
	control := http.NewResponseController(w)
	control.SetReadDeadline(time.Time{})
	header := w.Header()
	header.Set("Content-Type", "text/event-stream; charset=utf-8")
	header.Set("X-Content-Type-Options", "nosniff")
	header.Set("Cache-Control", "no-cache")
	header.Set("X-Accel-Buffering", "no") // some hosting companies collect answers before sending them
	th := &Thread{program: s.program}
	sent, quiet := "", 0
	for r.Context().Err() == nil {
		now := ""
		s.program.lock.Lock()
		message, failed := th.attempt(func() { now = s.liveNow(th) })
		th.finish()
		s.program.lock.Unlock()
		if failed && message != sent {
			fmt.Fprintln(os.Stderr, "error in a live let:", message)
			sent = message
		}
		control.SetWriteDeadline(time.Now().Add(maxSeconds * time.Second))
		if !failed && now != sent {
			fmt.Fprintf(w, "data: %s\n\n", now)
			sent, quiet = now, 0
		} else if quiet++; quiet > 150 {
			io.WriteString(w, ":\n\n") // finds out if the visitor left
			quiet = 0
		}
		if control.Flush() != nil {
			return
		}
		time.Sleep(100 * time.Millisecond)
	}
}

func (s *Server) file(path string) (kind string, contents []byte) {
	switch path {
	case "/":
		return "text/html", []byte(strings.Replace(page, "<title>Naga<", "<title>"+html.EscapeString(s.title)+"<", 1))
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
			contents, problem = s.call(w, r)
		default:
			problem = &refusal{405, "use GET or POST"}
		}
	}
	if problem != nil {
		kind, status = "application/json", problem.status
		contents, _ = json.Marshal(map[string]string{"error": problem.message})
	}
	http.NewResponseController(w).SetWriteDeadline(time.Now().Add(maxSeconds * time.Second))
	header := w.Header()
	header.Set("Content-Type", kind+"; charset=utf-8")
	header.Set("Content-Length", strconv.Itoa(len(contents)))
	header.Set("X-Content-Type-Options", "nosniff")
	header.Set("X-Frame-Options", "DENY")
	header.Set("Referrer-Policy", "no-referrer")
	header.Set("Cache-Control", "no-cache")
	w.WriteHeader(status)
	w.Write(contents)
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
	s.program.lock.Unlock() // the requests take turns from here
	if window == "" {
		return server.Serve(listener)
	}
	go server.Serve(listener)
	err = showWindow(window, s.title, port)
	// Lets a function that's running get to a safe place first, but doesn't wait forever
	for i := 0; i < 20 && !s.program.lock.TryLock(); i++ {
		time.Sleep(100 * time.Millisecond)
	}
	return err
}
