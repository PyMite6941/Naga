//go:build !windows

package main

import (
	"os"
	"os/exec"
	"syscall"
)

func useTerminal() bool          { return true }
func showProblem(message string) {}
func hideTerminal(c *exec.Cmd)   {}
func withoutTerminal(exe []byte) {}

// Only one program at a time can hold a file. It lets go when it stops, even after a crash
func holdFile(path string) bool {
	file, err := os.OpenFile(path, os.O_CREATE|os.O_RDWR, 0o600)
	if err != nil {
		return true // better to work without this than not at all
	}
	held = file
	return syscall.Flock(int(file.Fd()), syscall.LOCK_EX|syscall.LOCK_NB) == nil
}

var held *os.File // kept here, so Go doesn't close it

func showColours(out *os.File) bool { return true }
