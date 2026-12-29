// Live variables, and the variables that every visitor has their own of
package main

import (
	"fmt"
	"net/http"
	"slices"
	"strconv"
	"strings"
	"time"
	"unicode/utf16"
	"unicode/utf8"

	"crypto/rand"
	"encoding/hex"
)

const (
	bigValue    = 2000 // for values longer than this, only the part that changed is sent
	keepVisitor = 24 * time.Hour
	mostVisitor = 10_000
)

// Visitor is one browser. Its cookie says who it is
type Visitor struct {
	values map[string]Value
	live   map[string]*LiveValue
	used   time.Time
}

// LiveValue has the last texts of a value. Every text has the number of its change, so a page only gets
// what's new to it
type LiveValue struct {
	history []liveText
	at      int64 // the program's generation when we looked
	python  bool  // is it kept by Python, which can change it without telling us?
}

type liveText struct {
	version int64
	text    string
}

// asked is what a page wants to know: what changed after the last version that it has
type asked struct {
	page  *Page
	since int64
}

func (s *Server) askedFrom(address, since string) (asked, *refusal) {
	if address == "" {
		address = "/"
	}
	page := s.pages[address]
	if page == nil {
		return asked{}, &refusal{404, "no such page"}
	}
	number, err := strconv.ParseInt(since, 10, 64)
	if err != nil || number < 0 {
		number = 0
	}
	return asked{page, number}, nil
}

func (s *Server) liveValue(th *Thread, name string) *LiveValue {
	all := s.live
	if s.program.mine[name] != nil {
		all = th.visit(name).live
	}
	if all[name] == nil {
		all[name] = &LiveValue{at: -1}
	}
	return all[name]
}

// What changed, as JSON, or nothing if nothing did. The program has to be locked. With ran, code of this
// thread ran just now, so every value could be different
func (s *Server) news(th *Thread, from asked, ran bool) string {
	out := []byte{}
	for _, name := range from.page.live {
		live := s.liveValue(th, name)
		if ran || live.python || live.at != s.program.generation {
			before := s.program.generation
			value := Value{}
			if s.program.mine[name] != nil {
				value = th.mine(name)
			} else {
				value = s.program.globals[name].v
			}
			text := string(writeJSON(th, nil, value, 0))
			// Asking Python for a value lets go of the lock, so this shows if we did
			live.at, live.python = s.program.generation, s.program.generation != before
			if last := len(live.history) - 1; last < 0 || live.history[last].text != text {
				s.liveVersion++
				live.history = append(live.history, liveText{s.liveVersion, text})
				keep := 1
				if len(text) > bigValue {
					keep = 5
				}
				live.history = slices.Clone(live.history[max(0, len(live.history)-keep):])
			}
		}
		if now := live.history[len(live.history)-1]; now.version > from.since {
			if len(out) > 0 {
				out = append(out, ", "...)
			}
			out = append(out, fmt.Sprintf(`%s: {"version": %d, `, quoteJS(name), now.version)...)
			out = append(live.change(out, from.since), '}')
		}
	}
	if len(out) == 0 {
		return ""
	}
	return fmt.Sprintf(`{"version": %d, "values": {%s}}`, s.liveVersion, out)
}

func (s *Server) anyPython(th *Thread, page *Page) bool {
	for _, name := range page.live {
		if s.program.mine[name] != nil && th.visitor == nil {
			continue
		}
		if s.liveValue(th, name).python {
			return true
		}
	}
	return false
}

func (live *LiveValue) change(out []byte, since int64) []byte {
	last := len(live.history) - 1
	text := live.history[last].text
	if len(text) <= bigValue {
		return append(append(out, `"value": `...), text...)
	}
	// The page still has the older text, so it can use the parts that are the same
	for i := last - 1; i >= 0; i-- {
		older := live.history[i]
		if older.version > since || len(older.text) <= bigValue {
			continue
		}
		start, most := 0, min(len(older.text), len(text))
		for start < most && older.text[start] == text[start] {
			start++
		}
		for start > 0 && start < len(text) && !utf8.RuneStart(text[start]) || start < len(older.text) && !utf8.RuneStart(older.text[start]) {
			start--
		}
		end := 0
		for end < most-start && older.text[len(older.text)-1-end] == text[len(text)-1-end] {
			end++
		}
		for end > 0 && !utf8.RuneStart(text[len(text)-end]) {
			end--
		}
		// JavaScript counts letters in another way than Go
		out = append(out, fmt.Sprintf(`"from": %d, "start": %d, "end": %d, "text": `, older.version, unitsJS(text[:start]), unitsJS(text[len(text)-end:]))...)
		return append(out, quoteJS(text[start:len(text)-end])...)
	}
	return append(append(out, `"text": `...), quoteJS(text)...)
}

func unitsJS(text string) (units int) {
	for _, letter := range text {
		units += utf16.RuneLen(letter)
	}
	return units
}

// Visitors

// The visitor that this thread works for
func (th *Thread) visit(name string) *Visitor {
	if th.visitor == nil {
		fail("every visitor has their own '" + name + "', and nobody is visiting here. Use it in a func that the page calls, and allow cookies in the browser.")
	}
	return th.visitor
}

func (th *Thread) mine(name string) Value {
	visitor := th.visit(name)
	if value, found := visitor.values[name]; found {
		return value
	}
	first := th.program.mine[name](th)
	// Another request of the same visitor could have been quicker
	if value, found := visitor.values[name]; found {
		return value
	}
	visitor.values[name] = first
	return first
}

const visitorCookie = "naga_visitor"

func cookieOf(r *http.Request) string {
	cookie, err := r.Cookie(visitorCookie)
	if err != nil || len(cookie.Value) != 32 || strings.Trim(cookie.Value, "0123456789abcdef") != "" {
		return ""
	}
	return cookie.Value
}

// The program has to be locked
func (p *Program) visitorOf(r *http.Request) *Visitor {
	id := cookieOf(r)
	if len(p.mine) == 0 || id == "" {
		return nil
	}
	visitor := p.visitors[id]
	if visitor == nil {
		p.forget()
		visitor = &Visitor{values: map[string]Value{}, live: map[string]*LiveValue{}}
		p.visitors[id] = visitor
	}
	visitor.used = time.Now()
	return visitor
}

// Makes room for a new visitor
func (p *Program) forget() {
	oldest := ""
	for id, visitor := range p.visitors {
		if time.Since(visitor.used) > keepVisitor {
			delete(p.visitors, id)
		} else if oldest == "" || visitor.used.Before(p.visitors[oldest].used) {
			oldest = id
		}
	}
	if len(p.visitors) >= mostVisitor {
		delete(p.visitors, oldest)
	}
}

func (s *Server) giveCookie(w http.ResponseWriter, r *http.Request) {
	id := cookieOf(r)
	if id == "" {
		random := make([]byte, 16)
		rand.Read(random)
		id = hex.EncodeToString(random)
	}
	http.SetCookie(w, &http.Cookie{Name: visitorCookie, Value: id, Path: "/", MaxAge: int(keepVisitor.Seconds()), HttpOnly: true,
		SameSite: http.SameSiteLaxMode, Secure: s.online && r.Header.Get("X-Forwarded-Proto") == "https"})
}
