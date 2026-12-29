// Lets a Naga program use Python packages. Python only starts if the program imports one.
// The other end is bridge.py
package main

import (
	"crypto/hmac"
	"crypto/rand"
	_ "embed"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"io"
	"math"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strconv"
	"sync"
	"time"
)

//go:embed bridge.py
var bridgeSource string

// PyObject is something that lives in Python, like a module or an array
type PyObject struct{ id int }

// Line is one connection. Every thread keeps its own, because some packages want to be used from one thread
type Line struct{ connection net.Conn }

type Bridge struct {
	token     string
	port      int
	spare     []*Line
	functions []*Func
	lock      sync.Mutex
	forgotten []int // things that Naga doesn't use anymore
}

const needPython = "this program uses a Python package, so it needs Python. Get it from https://python.org"

func environmentPython(folder string) string {
	path := filepath.Join(folder, "naga_env", "venv", "bin", "python")
	if runtime.GOOS == "windows" {
		path = filepath.Join(folder, "naga_env", "venv", "Scripts", "python.exe")
	}
	if _, err := os.Stat(path); err == nil {
		return path
	}
	return ""
}

func findPython(folder string) string {
	if path := os.Getenv("NAGA_PYTHON"); path != "" {
		return path
	}
	if path := environmentPython(folder); path != "" {
		return path
	}
	names := []string{"python3", "python"}
	if runtime.GOOS == "windows" {
		names = []string{"python", "py"} // python3 opens the Microsoft Store
	}
	for _, name := range names {
		if path, err := exec.LookPath(name); err == nil {
			return path
		}
	}
	return ""
}

func (th *Thread) startPython() {
	p := th.program
	python, folder, words := "", p.folder, []string{}
	if p.unpack != nil {
		var err error
		if python, folder, err = p.unpack(); err != nil {
			fail("can't unpack Python: " + err.Error())
		}
		words = append(words, "-I") // only what came with the program, and nothing from this computer
	} else if python = findPython(folder); python == "" {
		fail(needPython)
	}
	server, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		fail("can't talk to Python: " + err.Error())
	}
	defer server.Close()
	secret := make([]byte, 16)
	rand.Read(secret)
	p.bridge.token = hex.EncodeToString(secret)
	code := `import os,socket,sys
t=os.environ.pop("NAGA_BRIDGE")
c=socket.create_connection(("127.0.0.1",int(sys.argv[1])))
c.sendall(t.encode())
f=c.makefile("rb")
def r():return f.read(int(f.readline())).decode()
s={"SOURCE":r(),"__name__":"naga_bridge"}
exec(compile(r(),"bridge.py","exec"),s)
import json
s["start"](c,t,*json.loads(r()))`
	command := exec.Command(python, append(words, "-c", code, strconv.Itoa(server.Addr().(*net.TCPAddr).Port))...)
	hideTerminal(command)
	command.Env = append(os.Environ(), "NAGA_BRIDGE="+p.bridge.token)
	if p.page && os.Getenv("MPLBACKEND") == "" {
		command.Env = append(command.Env, "MPLBACKEND=Agg") // pictures go to the page, not into a window
	}
	command.Stdin, command.Stdout, command.Stderr = os.Stdin, os.Stdout, os.Stderr
	if err := command.Start(); err != nil {
		fail(needPython)
	}
	go func() {
		command.Wait()
		server.Close() // stops the waiting below if Python couldn't start
	}()
	var connection net.Conn
	for {
		if connection, err = server.Accept(); err != nil {
			fail(needPython)
		}
		// Another program on this computer could connect too, so Python has to prove itself
		given := make([]byte, len(p.bridge.token))
		connection.SetReadDeadline(time.Now().Add(10 * time.Second))
		_, err := io.ReadFull(connection, given)
		connection.SetReadDeadline(time.Time{})
		if err == nil && hmac.Equal(given, []byte(p.bridge.token)) {
			break
		}
		connection.Close()
	}
	settings, _ := json.Marshal([]any{append([]string{p.linker.name}, p.words...), folder})
	var hello []byte
	for _, part := range []string{own("runtime/helpers.py"), bridgeSource, string(settings)} {
		hello = append(append(append(hello, strconv.Itoa(len(part))...), '\n'), part...)
	}
	connection.Write(hello)
	th.line = &Line{connection}
	port, _ := th.line.receive()["port"].(float64)
	p.bridge.port = int(port)
}

func (th *Thread) connect() {
	bridge := &th.program.bridge
	if bridge.port == 0 {
		th.startPython()
		return
	}
	if last := len(bridge.spare) - 1; last >= 0 {
		th.line = bridge.spare[last]
		bridge.spare = bridge.spare[:last]
		return
	}
	connection, err := net.Dial("tcp", "127.0.0.1:"+strconv.Itoa(bridge.port))
	if err != nil {
		fail("Python has stopped")
	}
	connection.Write([]byte(bridge.token))
	th.line = &Line{connection}
}

// Gives the connection back when a visitor's request is done
func (th *Thread) finish() {
	if th.line != nil {
		th.program.bridge.spare = append(th.program.bridge.spare, th.line)
		th.line = nil
	}
}

func (l *Line) receive() map[string]any {
	var size [4]byte
	var message map[string]any
	_, err := io.ReadFull(l.connection, size[:])
	if err == nil {
		data := make([]byte, binary.BigEndian.Uint32(size[:]))
		if _, err = io.ReadFull(l.connection, data); err == nil {
			err = json.Unmarshal(data, &message)
		}
	}
	if err != nil {
		return map[string]any{"e": "Python has stopped"}
	}
	return message
}

func (l *Line) send(message []byte) {
	l.connection.Write(append(binary.BigEndian.AppendUint32(nil, uint32(len(message))), message...))
}

// packer turns values into the message format that bridge.py explains
type packer struct {
	bridge *Bridge
	boxes  []any
	places map[any]int
}

func (k *packer) add(out []byte, v Value) []byte {
	open := func(kind byte, box any) ([]byte, bool) {
		if place, again := k.places[box]; again {
			return append(strconv.AppendInt(append(out, `["r",`...), int64(place), 10), ']'), false
		}
		if k.places == nil {
			k.places = map[any]int{}
		}
		k.places[box] = len(k.boxes)
		k.boxes = append(k.boxes, box)
		return append(strconv.AppendInt(append(out, '[', '"', kind, '"', ','), int64(len(k.boxes)-1), 10), ",["...), true
	}
	switch x := v.p.(type) {
	case nil:
		switch {
		case math.IsNaN(v.n):
			return append(out, `["n","nan"]`...)
		case math.IsInf(v.n, 1):
			return append(out, `["n","inf"]`...)
		case math.IsInf(v.n, -1):
			return append(out, `["n","-inf"]`...)
		case v.n == math.Trunc(v.n) && math.Abs(v.n) <= biggestNumber && !(v.n == 0 && math.Signbit(v.n)):
			return strconv.AppendInt(out, int64(v.n), 10)
		}
		return strconv.AppendFloat(out, v.n, 'e', -1, 64)
	case nullKind:
		return append(out, "null"...)
	case boolKind:
		return strconv.AppendBool(out, v.n != 0)
	case string:
		return quote(out, x)
	case *List:
		out, first := open('l', x)
		if !first {
			return out
		}
		for i, item := range x.items {
			if i > 0 {
				out = append(out, ',')
			}
			out = k.add(out, item)
		}
		return append(out, "]]"...)
	case *Dict:
		out, first := open('d', x)
		if !first {
			return out
		}
		for i, key := range x.keys {
			if i > 0 {
				out = append(out, ',')
			}
			out = k.add(append(quote(append(out, '['), key), ','), x.values[i])
			out = append(out, ']')
		}
		return append(out, "]]"...)
	case *Set:
		out, first := open('s', x)
		if !first {
			return out
		}
		for i, item := range x.items {
			if i > 0 {
				out = append(out, ',')
			}
			out = k.add(out, item)
		}
		return append(out, "]]"...)
	case *PyObject:
		out = append(strconv.AppendInt(append(out, `["o",`...), int64(x.id), 10), ']')
		return out
	case *Object:
		fail("an object can't be given to Python. Give it the values it needs")
	case *Func:
		if x.id == 0 {
			k.bridge.functions = append(k.bridge.functions, x)
			x.id = len(k.bridge.functions)
		}
		return append(strconv.AppendInt(append(out, `["f",`...), int64(x.id), 10), ']')
	}
	return append(out, "null"...)
}

func (k *packer) unpack(x any) Value {
	switch x := x.(type) {
	case float64:
		return number(x)
	case string:
		return text(x)
	case bool:
		return truth(x)
	case []any:
		switch x[0].(string) {
		case "o":
			object := &PyObject{int(x[1].(float64))}
			bridge := k.bridge
			runtime.SetFinalizer(object, func(object *PyObject) {
				bridge.lock.Lock()
				bridge.forgotten = append(bridge.forgotten, object.id)
				bridge.lock.Unlock()
			})
			return Value{p: object}
		case "r":
			return Value{p: k.boxes[int(x[1].(float64))]}
		case "f":
			return Value{p: k.bridge.functions[int(x[1].(float64))-1]}
		case "n":
			n, _ := strconv.ParseFloat(x[1].(string), 64)
			return number(n)
		case "l":
			return list(k.items(x[2].([]any)))
		case "d":
			return Value{p: k.dictionary(x[2].([]any))}
		case "s":
			result := &Set{}
			for _, x := range k.items(x[2].([]any)) {
				result.add(x)
			}
			return Value{p: result}
		}
	}
	return null
}

func (k *packer) items(from []any) []Value {
	result := make([]Value, len(from))
	for i, x := range from {
		result[i] = k.unpack(x)
	}
	return result
}

func (k *packer) dictionary(from []any) *Dict {
	result := &Dict{}
	for _, pair := range from {
		pair := pair.([]any)
		result.set(pair[0].(string), k.unpack(pair[1]))
	}
	return result
}

// Asks Python to do something. bridge.py has the list of what it can do
func (th *Thread) python(op, name string, a ...Value) Value {
	if th.line == nil {
		th.connect()
	}
	bridge := &th.program.bridge
	k := &packer{bridge: bridge}
	out := append(quote(append(quote([]byte(`{"op":`), op), `,"name":`...), name), `,"a":[`...)
	for i, v := range a {
		if i > 0 {
			out = append(out, ',')
		}
		out = k.add(out, v)
	}
	out = append(out, `],"x":[`...)
	bridge.lock.Lock()
	for i, id := range bridge.forgotten {
		if i > 0 {
			out = append(out, ',')
		}
		out = strconv.AppendInt(out, int64(id), 10)
	}
	bridge.forgotten = bridge.forgotten[:0]
	bridge.lock.Unlock()
	out = append(out, "]}"...)
	line := th.line
	for {
		var answer map[string]any
		th.wait(func() { line.send(out); answer = line.receive() })
		// Python wants to call a Naga function that it was given
		if id, ok := answer["f"].(float64); ok {
			out = th.answerPython(bridge.functions[int(id)-1], answer["v"].([]any))
			continue
		}
		if code, ok := answer["exit"].(float64); ok {
			panic(exit(code))
		}
		// Copies what Python changed in the lists and dictionaries that it was given
		changes, _ := answer["w"].([]any)
		for _, change := range changes {
			pair := change.([]any)
			contents := pair[1].([]any)[2].([]any)
			switch box := k.boxes[int(pair[0].(float64))].(type) {
			case *List:
				box.items = k.items(contents)
			case *Dict:
				*box = *k.dictionary(contents)
			case *Set:
				*box = Set{}
				for _, x := range k.items(contents) {
					box.add(x)
				}
			}
		}
		runtime.KeepAlive(a)
		if message, failed := answer["e"].(string); failed {
			fail(message)
		}
		return k.unpack(answer["v"])
	}
}

func (th *Thread) answerPython(fn *Func, values []any) []byte {
	k := &packer{bridge: &th.program.bridge}
	var result Value
	message, failed := th.attempt(func() { result = th.call(Value{p: fn}, k.items(values)) })
	if failed {
		return append(quote([]byte(`{"e":`), message), '}')
	}
	return append((&packer{bridge: k.bridge}).add([]byte(`{"v":`), result), '}')
}

// exit is Python's sys.exit
type exit int
