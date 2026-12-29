// Package naga holds the files that the native compiler and the Python version share.
package naga

import "embed"

//go:embed naga/*.py naga/library/*.naga naga/runtime/*.py naga/runtime/*.js naga/runtime/*.svg naga/convert/*.py naga/new editors/vscode
var Files embed.FS
