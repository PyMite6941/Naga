//go:build !windows

package main

import "os/exec"

func useTerminal() bool          { return true }
func showProblem(message string) {}
func hideTerminal(c *exec.Cmd)   {}
func withoutTerminal(exe []byte) {}
