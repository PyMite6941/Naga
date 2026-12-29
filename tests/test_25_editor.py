# The plugin for VS Code, and naga editor, which installs it
import json
import os
import zipfile

import pytest

from tests.test_11_native import ROOT, WINDOWS, needs_go, run
from tests.test_11_native import naga as naga  # the fixture that builds the native version
from tests.tools import needs_node, node

PLUGIN = ROOT / "editors" / "vscode"

# Just enough of VS Code to run the plugin
FAKE = """
import { createRequire } from "node:module";
import fs from "node:fs";
const require = createRequire(import.meta.url);
const Module = require("node:module");
class Range { constructor(a, b, c, d) { this.all = [a, b, c, d]; } }
const said = [], tasks = [], events = {}, commands = {}, shown = new Map();
let provider;
const hear = name => work => { events[name] = work; return {}; };
const vscode = {
    Range, Diagnostic: class { constructor(range, message, severity) { Object.assign(this, { range, message, severity }); } },
    DiagnosticSeverity: { Error: 0, Warning: 1 }, DiagnosticRelatedInformation: class { constructor(at, message) { this.message = message; } }, Location: class {},
    CodeAction: class { constructor(title) { this.title = title; } }, CodeActionKind: { QuickFix: "fix" },
    WorkspaceEdit: class { replace(uri, range, text) { this.change = [range.all, text]; } },
    ShellExecution: class { constructor(command, words, options) { Object.assign(this, { command, words, options }); } },
    Task: class { constructor(kind, place, name, source, work) { Object.assign(this, { name, work }); } }, TaskScope: { Workspace: 2 }, TaskRevealKind: { Always: 1 },
    languages: { createDiagnosticCollection: () => ({ set: (uri, all) => shown.set(uri, all), delete: uri => shown.delete(uri) }), registerCodeActionsProvider: (_, one) => (provider = one, {}) },
    commands: { registerCommand: (name, work) => { commands[name] = work; return {}; } },
    tasks: { executeTask: task => tasks.push([task.name, task.work.command, task.work.words]) },
    window: { showWarningMessage: text => said.push(text), activeTextEditor: null },
    workspace: { getConfiguration: () => ({ get: () => settings.path }), onDidOpenTextDocument: hear("open"), onDidSaveTextDocument: hear("save"),
        onDidCloseTextDocument: hear("close"), textDocuments: [], getWorkspaceFolder: () => undefined },
};
const load = Module._load;
Module._load = (name, ...rest) => name === "vscode" ? vscode : load(name, ...rest);
const open = file => { const lines = fs.readFileSync(file, "utf8").split("\\n"); return {
    languageId: "naga", uri: { scheme: "file", fsPath: file }, version: 1, isClosed: false, lineCount: lines.length, lineAt: i => ({ text: lines[i] }), save: async () => true }; };
const wait = async test => { for (let i = 0; i < 200 && !test(); i++) await new Promise(done => setTimeout(done, 50)); };
"""


def test_the_files_fit_together():
    about = json.loads((PLUGIN / "package.json").read_text(encoding="utf-8"))
    gives = about["contributes"]
    for file in [about["main"], gives["languages"][0]["configuration"], gives["grammars"][0]["path"], "README.md", "LICENSE.txt"]:
        assert (PLUGIN / file).is_file()
    json.loads((PLUGIN / "language.json").read_text(encoding="utf-8"))
    parts = json.loads((PLUGIN / "naga.tmLanguage.json").read_text(encoding="utf-8"))["repository"]
    text = json.dumps(parts)
    assert all(f'"#{name}"' in text for name in parts if name != "code")
    from naga.lexer import KEYWORDS

    assert all(word in text for word in KEYWORDS)


@needs_go
@needs_node
def test_mistakes_and_fixes(naga, tmp_path):  # noqa: F811
    file = tmp_path / "a.naga"
    file.write_text('func backend() {\n    print("😀") let a = true && false\n    print(a, nope)\n}', encoding="utf-8")
    script = FAKE + f"""
    const settings = {{ path: {json.dumps(str(naga))} }};
    require({json.dumps(str(PLUGIN / "extension.js"))}).activate({{ subscriptions: [] }});
    const page = open({json.dumps(str(file))});
    events.open(page);
    await wait(() => shown.has(page.uri));
    const all = shown.get(page.uri);
    const fixes = provider.provideCodeActions(page, null, {{ diagnostics: all }});
    vscode.window.activeTextEditor = {{ document: page }};
    await commands["naga.test"]();
    settings.path = "/nowhere/naga";
    events.save(page); events.save(page);
    await wait(() => said.length);
    console.log(JSON.stringify([all.map(x => [x.range.all, x.message, x.severity, x.code]), fixes.map(x => [x.title, ...x.edit.change, x.isPreferred]), tasks, said.length]));"""
    all_, fixes, tasks, said = node(script)
    at = len('    print("xx") let a = true ')  # VS Code counts the emoji as two
    assert all_[0][0] == [1, at, 1, at + 2] and "'and' instead of '&&'" in all_[0][1] and all_[0][2:] == [0, "N101"]
    assert fixes[0] == ["Write 'and'", [1, at, 1, at + 2], "and", True]
    assert tasks == [["test a.naga", str(naga), ["test", str(file)]]] and said == 1


@needs_go
def test_installing(naga, tmp_path):  # noqa: F811
    assert run(naga, "editor", "--out", "naga.vsix", folder=tmp_path) == ("made naga.vsix\n", "")
    with zipfile.ZipFile(tmp_path / "naga.vsix") as files:
        names = files.namelist()
        assert {"[Content_Types].xml", "extension.vsixmanifest", "extension/package.json", "extension/extension.js"} <= {*names}
        assert files.read("extension/extension.js") == (PLUGIN / "extension.js").read_bytes().replace(b"\r\n", b"\n")
    assert "can't find VS Code" in run(naga, "editor", folder=tmp_path, PATH=str(tmp_path))[1]


@needs_go
@pytest.mark.skipif(WINDOWS, reason="uses a shell script as VS Code")
def test_installing_in_an_editor(naga, tmp_path):  # noqa: F811
    code = tmp_path / "code"
    code.write_text(f'#!/bin/sh\necho "$1 $3" > "{tmp_path}/said"\n[ -s "$2" ]\n')
    code.chmod(0o755)
    out, err = run(naga, "editor", folder=tmp_path, PATH=f"{tmp_path}{os.pathsep}/bin")
    assert "is in code now" in out and not err and (tmp_path / "said").read_text() == "--install-extension --force\n"
