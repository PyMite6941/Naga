package main

import (
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func try(p *Program, work func(th *Thread)) string {
	p.lock.Lock()
	defer p.lock.Unlock()
	th := &Thread{program: p}
	message, _ := th.attempt(func() { work(th) })
	return message
}

func TestPrivateRequests(t *testing.T) {
	away := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, "http://example.invalid/", http.StatusFound)
	}))
	defer away.Close()
	t.Setenv("HTTP_PROXY", "http://example.invalid:1")
	p := newProgram(newLinker(".", ""), ".", nil)
	p.private = true
	for _, address := range []string{"https://api.anthropic.com/v1/messages", "http://127.0.0.1.example.com/", "http://10.0.0.1/", "http://user@example.com:80/"} {
		if message := try(p, func(th *Thread) { fetch(th, address, &Dict{}, nil, 1) }); !strings.Contains(message, "private program can't talk to") {
			t.Error(address, message)
		}
		if message := try(p, func(th *Thread) { fetchLines(th, address, &Dict{}, "x", 1, nil) }); !strings.Contains(message, "private program can't talk to") {
			t.Error(address, message)
		}
	}
	message := try(p, func(th *Thread) {
		if status, _ := fetch(th, away.URL, &Dict{}, nil, 5); status != 302 {
			t.Error("followed a redirect:", status)
		}
	})
	if message != "" {
		t.Error(message)
	}
	for _, path := range []string{`\\computer\x`, `//computer/x`, `/\computer\x`} {
		if message := try(p, func(th *Thread) { th.place(text(path)) }); message == "" {
			t.Error(path)
		}
	}
}

// Runs the real ai library against a pretend Ollama
func TestPrivateAI(t *testing.T) {
	var asked []string
	ollama := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/api/tags":
			io.WriteString(w, `{"models": [{"name": "far", "size": 1, "remote_host": "https://ollama.com"}, {"name": "x:cloud", "size": 2}, {"name": "here", "size": 9000000000}]}`)
		case "/api/ps":
			io.WriteString(w, `{"models": []}`)
		default:
			var body struct{ Model string }
			json.NewDecoder(r.Body).Decode(&body)
			asked = append(asked, body.Model)
			io.WriteString(w, `{"message": {"content": "hi"}}`+"\n")
		}
	}))
	defer ollama.Close()
	for _, name := range []string{"ANTHROPIC_API_KEY", "GROQ_API_KEY"} {
		t.Setenv(name, "secret")
	}
	ask := func(model string) string {
		t.Setenv("NAGA_AI_MODEL", model)
		app := &App{Name: "a.naga", folder: ".", Source: "private\nimport naga ai\n" +
			"func backend() { let all = ai.ask('q') for x in ai.stream('q') { all += x } fail(all) }"}
		linker, tree, err := app.compile()
		if err != nil {
			t.Fatal(err)
		}
		for _, item := range tree.functions {
			walk(item.body, func(n *Node) {
				if n.kind == nStr {
					n.text = strings.Replace(n.text, "http://127.0.0.1:11434", ollama.URL, 1)
				}
			})
		}
		p := newProgram(linker, ".", nil)
		p.private = true
		return try(p, func(th *Thread) { p.load(th, tree); th.call(Value{p: p.functions["backend"]}, nil) })
	}
	if answer := ask(""); answer != "hihi" || strings.Join(asked, " ") != "here here" {
		t.Error(answer, asked)
	}
	for _, model := range []string{"far", "x:cloud", "claude-opus-5-6"} {
		if answer := ask(model); !strings.Contains(answer, "doesn't have "+model) {
			t.Error(answer)
		}
	}
}
