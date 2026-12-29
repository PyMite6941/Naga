// Naga for VS Code. The naga program does the thinking: this only shows what `naga check --json` says
const vscode = require("vscode");
const path = require("path");
const { execFile } = require("child_process");

const fixes = new WeakMap(); // a mistake -> what to write instead
let mistakes, missingSaid = false;

const program = () => vscode.workspace.getConfiguration("naga").get("path") || "naga";

// Naga counts letters. VS Code counts some letters, like most emoji, as two
function placeOf(document, { line, column, length }) {
    const at = Math.min(Math.max(line - 1, 0), document.lineCount - 1);
    const letters = Array.from(document.lineAt(at).text);
    const start = letters.slice(0, column - 1).join("").length;
    return new vscode.Range(at, start, at, start + letters.slice(column - 1, column - 1 + length).join("").length);
}

function toMistake(document, one) {
    const kind = one.kind === "warning" ? vscode.DiagnosticSeverity.Warning : vscode.DiagnosticSeverity.Error;
    const mistake = new vscode.Diagnostic(placeOf(document, one), one.message, kind);
    mistake.source = "naga";
    if (one.code) mistake.code = one.code;
    mistake.relatedInformation = (one.notes ?? []).map(
        note => new vscode.DiagnosticRelatedInformation(new vscode.Location(document.uri, placeOf(document, note)), note.message),
    );
    if (one.fix) fixes.set(mistake, { range: placeOf(document, one.fix), text: one.fix.text, sure: one.fix.sure });
    return mistake;
}

function check(document) {
    if (document.languageId !== "naga" || document.uri.scheme !== "file") return;
    const file = document.uri.fsPath;
    const version = document.version;
    // It only reads the program, and runs nothing
    execFile(program(), ["check", file, "--json"], { cwd: path.dirname(file), maxBuffer: 10_000_000 }, (problem, out, words) => {
        if (problem?.code === "ENOENT") {
            if (!missingSaid) vscode.window.showWarningMessage("Can't find the naga program. Get it from pymite6941.github.io/Naga, or say where it is in the setting naga.path.");
            missingSaid = true;
            return;
        }
        if (document.isClosed || document.version !== version) return; // it's already different
        let found;
        try {
            found = JSON.parse(out);
        } catch {
            const all = new vscode.Diagnostic(new vscode.Range(0, 0, 0, 1), (words || out || "naga check didn't work").trim());
            return mistakes.set(document.uri, [all]);
        }
        mistakes.set(document.uri, found.map(one => toMistake(document, one)));
    });
}

function actionsFor(document, range, context) {
    const actions = [];
    for (const mistake of context.diagnostics) {
        const fix = fixes.get(mistake);
        if (!fix) continue;
        const action = new vscode.CodeAction(fix.text.trim() ? `Write '${fix.text.trim()}'` : "Remove this", vscode.CodeActionKind.QuickFix);
        action.edit = new vscode.WorkspaceEdit();
        action.edit.replace(document.uri, fix.range, fix.text);
        action.diagnostics = [mistake];
        action.isPreferred = fix.sure;
        actions.push(action);
    }
    return actions;
}

// Each one gets a terminal of its own, so the program can ask for something there
async function start(word) {
    const document = vscode.window.activeTextEditor?.document;
    if (document?.languageId !== "naga" || document.uri.scheme !== "file") return vscode.window.showWarningMessage("Open a .naga file first.");
    await document.save();
    const file = document.uri.fsPath;
    const work = new vscode.ShellExecution(program(), [word, file], { cwd: path.dirname(file) });
    const place = vscode.workspace.getWorkspaceFolder(document.uri) ?? vscode.TaskScope.Workspace;
    const task = new vscode.Task({ type: "naga", word, file }, place, `${word} ${path.basename(file)}`, "naga", work, []);
    task.presentationOptions = { reveal: vscode.TaskRevealKind.Always, focus: true, clear: true };
    return vscode.tasks.executeTask(task);
}

exports.activate = context => {
    mistakes = vscode.languages.createDiagnosticCollection("naga");
    context.subscriptions.push(
        mistakes,
        vscode.workspace.onDidOpenTextDocument(check),
        vscode.workspace.onDidSaveTextDocument(check),
        vscode.workspace.onDidCloseTextDocument(document => mistakes.delete(document.uri)),
        vscode.languages.registerCodeActionsProvider("naga", { provideCodeActions: actionsFor }, { providedCodeActionKinds: [vscode.CodeActionKind.QuickFix] }),
        ...["run", "watch", "test"].map(word => vscode.commands.registerCommand("naga." + word, () => start(word))),
    );
    vscode.workspace.textDocuments.forEach(check);
};
