package main

import (
	"encoding/binary"
	"os"
	"os/exec"
	"syscall"
	"unsafe"
)

var kernel = syscall.NewLazyDLL("kernel32.dll")

// A program with a window has no terminal of its own. If it was started from one, this uses that one.
// Gives back false if there is nowhere to print
func useTerminal() bool {
	if handle, err := syscall.GetStdHandle(syscall.STD_ERROR_HANDLE); err == nil && handle != 0 && handle != syscall.InvalidHandle {
		return true
	}
	const parent = ^uintptr(0)
	if done, _, _ := kernel.NewProc("AttachConsole").Call(parent); done == 0 {
		return false
	}
	if out, err := os.OpenFile("CONOUT$", os.O_RDWR, 0); err == nil {
		os.Stdout, os.Stderr = out, out
	}
	if in, err := os.OpenFile("CONIN$", os.O_RDWR, 0); err == nil {
		os.Stdin = in
	}
	return true
}

func showProblem(message string) {
	text, err := syscall.UTF16PtrFromString(message)
	if err != nil {
		return
	}
	title, _ := syscall.UTF16PtrFromString("Naga")
	const errorIcon = 0x10
	syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW").Call(0, uintptr(unsafe.Pointer(text)), uintptr(unsafe.Pointer(title)), errorIcon)
}

// Without this, Python would open a black window next to the real one
func hideTerminal(command *exec.Cmd) {
	if handle, _, _ := kernel.NewProc("GetConsoleWindow").Call(); handle == 0 {
		const noWindow = 0x08000000
		command.SysProcAttr = &syscall.SysProcAttr{CreationFlags: noWindow}
	}
}

// Changes the part of an .exe that makes Windows open a terminal for it
func withoutTerminal(exe []byte) {
	const window = 2
	start := binary.LittleEndian.Uint32(exe[0x3c:])
	binary.LittleEndian.PutUint16(exe[start+0x5c:], window)
}

// Only one program at a time can hold a file. It lets go when it stops, even after a crash
func holdFile(path string) bool {
	name, err := syscall.UTF16PtrFromString(path)
	if err != nil {
		return true // better to work without this than not at all
	}
	const deleteAtEnd, inUse = 0x04000000, syscall.Errno(32)
	_, err = syscall.CreateFile(name, syscall.GENERIC_WRITE, 0, nil, syscall.CREATE_ALWAYS, deleteAtEnd, 0)
	return err != inUse && err != syscall.ERROR_ACCESS_DENIED
}

// Old Windows terminals need to be told about colours
func showColours(out *os.File) bool {
	const colours = 4
	var mode uint32
	handle := syscall.Handle(out.Fd())
	if syscall.GetConsoleMode(handle, &mode) != nil {
		return false
	}
	if mode&colours != 0 {
		return true
	}
	done, _, _ := kernel.NewProc("SetConsoleMode").Call(uintptr(handle), uintptr(mode|colours))
	return done != 0
}
