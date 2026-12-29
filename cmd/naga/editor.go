// naga editor: puts the Naga plugin in VS Code. It comes with naga, so it needs no internet
package main

import (
	"archive/zip"
	"bytes"
	"encoding/json"
	"fmt"
	"io/fs"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"

	naga "github.com/PyMite6941/Naga"
)

const contentTypes = `<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension=".json" ContentType="application/json"/><Default Extension=".js" ContentType="application/javascript"/><Default Extension=".md" ContentType="text/markdown"/><Default Extension=".txt" ContentType="text/plain"/><Default Extension=".vsixmanifest" ContentType="text/xml"/></Types>
`

const manifest = `<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
  <Metadata>
    <Identity Language="en-US" Id="%s" Version="%s" Publisher="%s"/>
    <DisplayName>%s</DisplayName>
    <Description xml:space="preserve">%s</Description>
    <Categories>Programming Languages,Linters</Categories>
    <Properties><Property Id="Microsoft.VisualStudio.Code.Engine" Value="%s"/></Properties>
    <License>extension/LICENSE.txt</License>
  </Metadata>
  <Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation>
  <Dependencies/>
  <Assets>
    <Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/>
    <Asset Type="Microsoft.VisualStudio.Services.Content.Details" Path="extension/README.md" Addressable="true"/>
    <Asset Type="Microsoft.VisualStudio.Services.Content.License" Path="extension/LICENSE.txt" Addressable="true"/>
  </Assets>
</PackageManifest>
`

// The plugin as a .vsix file, which is a zip with a list of what's in it
func editorPlugin() ([]byte, error) {
	const folder = "editors/vscode"
	data, err := naga.Files.ReadFile(folder + "/package.json")
	if err != nil {
		return nil, err
	}
	var about struct {
		Name, DisplayName, Description, Version, Publisher string
		Engines                                            struct{ Vscode string }
	}
	if err := json.Unmarshal(data, &about); err != nil {
		return nil, err
	}
	out := &bytes.Buffer{}
	files := zip.NewWriter(out)
	add := func(name string, data []byte) error {
		file, err := files.CreateHeader(&zip.FileHeader{Name: name, Method: zip.Deflate, Modified: time.Date(2020, 1, 1, 0, 0, 0, 0, time.UTC)})
		if err == nil {
			_, err = file.Write(data)
		}
		return err
	}
	if err := add("[Content_Types].xml", []byte(contentTypes)); err != nil {
		return nil, err
	}
	text := fmt.Sprintf(manifest, about.Name, about.Version, about.Publisher, about.DisplayName, about.Description, about.Engines.Vscode)
	if err := add("extension.vsixmanifest", []byte(text)); err != nil {
		return nil, err
	}
	err = fs.WalkDir(naga.Files, folder, func(path string, entry fs.DirEntry, err error) error {
		if err != nil || entry.IsDir() {
			return err
		}
		data, err := naga.Files.ReadFile(path)
		if err != nil {
			return err
		}
		return add("extension"+strings.TrimPrefix(path, folder), data)
	})
	if err != nil {
		return nil, err
	}
	err = files.Close()
	return out.Bytes(), err
}

func editor(words []string) error {
	options, rest, err := splitWords(words, false)
	if err != nil {
		return err
	}
	if len(rest) > 0 {
		return fmt.Errorf("didn't expect '%s'. Try: naga editor", rest[0])
	}
	plugin, err := editorPlugin()
	if err != nil {
		return err
	}
	if out := options["--out"]; out != "" {
		if err := os.WriteFile(out, plugin, 0o666); err != nil {
			return err
		}
		fmt.Println("made", out)
		return nil
	}
	// VS Code, and editors that are made from it
	installed := false
	for _, name := range []string{"code", "code-insiders", "codium", "cursor"} {
		path, err := exec.LookPath(name)
		if err != nil {
			continue
		}
		folder, err := os.MkdirTemp("", "naga-editor-")
		if err != nil {
			return err
		}
		defer os.RemoveAll(folder)
		file := filepath.Join(folder, "naga.vsix")
		if err := os.WriteFile(file, plugin, 0o666); err != nil {
			return err
		}
		command := exec.Command(path, "--install-extension", file, "--force")
		if said, err := command.CombinedOutput(); err != nil {
			return fmt.Errorf("%s couldn't install the plugin: %s", name, strings.TrimSpace(string(said)))
		}
		fmt.Printf("the Naga plugin is in %s now. Open a .naga file to see it\n", name)
		installed = true
	}
	if !installed {
		return fmt.Errorf("can't find VS Code on this computer. If you do have it, do this:\n" +
			"  1. naga editor --out naga.vsix\n" +
			"  2. in VS Code, open the command list with Ctrl+Shift+P, choose 'Extensions: Install from VSIX', and pick that file")
	}
	return nil
}
