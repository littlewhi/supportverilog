const vscode = require('vscode');
const { LanguageClient } = require('vscode-languageclient/node');

let client;

async function activate(context) {
  const python = vscode.workspace.getConfiguration('svls').get('pythonPath')
    || (process.platform === 'win32' ? 'python' : 'python3');
  const server = {
    command: python,
    args: ['-B', context.asAbsolutePath('svls.py')],
    options: { cwd: context.extensionPath, windowsHide: true },
  };
  const watcher = vscode.workspace.createFileSystemWatcher('**/*.{sv,svh,v,vh}');
  const configWatcher = vscode.workspace.createFileSystemWatcher('**/.svls.json');
  const inactive = vscode.window.createTextEditorDecorationType({
    color: new vscode.ThemeColor('disabledForeground'),
  });
  context.subscriptions.push(watcher, configWatcher, inactive);
  client = new LanguageClient('svls', 'SystemVerilog (SVLS)', server, {
    documentSelector: ['systemverilog', 'verilog'].flatMap(language =>
      ['file', 'untitled'].map(scheme => ({ scheme, language }))),
    synchronize: { fileEvents: [watcher, configWatcher] },
    middleware: {
      async provideDocumentSemanticTokens(document, token, next) {
        const version = document.version;
        const tokens = await next(document, token);
        if (!tokens || token.isCancellationRequested || version !== document.version) return tokens;
        const legend = client.initializeResult.capabilities.semanticTokensProvider.legend;
        const mask = 1 << legend.tokenModifiers.indexOf('inactive');
        const ranges = [];
        const data = tokens.data;
        let line = 0, column = 0;
        for (let i = 0; i < data.length; i += 5) {
          line += data[i];
          column = (data[i] ? 0 : column) + data[i + 1];
          if (data[i + 4] & mask) {
            ranges.push(new vscode.Range(line, column, line, column + data[i + 2]));
          }
        }
        for (const editor of vscode.window.visibleTextEditors) {
          if (editor.document === document) editor.setDecorations(inactive, ranges);
        }
        return tokens;
      },
    },
  });
  try {
    await client.start();
  } catch (err) {
    vscode.window.showErrorMessage(
      'SVLS 启动失败。请在 svls.pythonPath 中指定 Python 3.10+ 的路径并重新加载窗口。' + err.message
    );
    throw err;
  }
  for (const action of ['toggle', 'reset']) {
    for (const scope of ['Project', 'File']) {
      const id = 'svls.' + action + 'Conditional' + scope;
      context.subscriptions.push(vscode.commands.registerCommand(id, async () => {
        const doc = vscode.window.activeTextEditor?.document;
        if (!doc || !['systemverilog', 'verilog'].includes(doc.languageId)) return;
        const result = await client.sendRequest('svls/conditionalCompilation', {
          uri: doc.uri.toString(), scope: scope.toLowerCase(), action,
        });
        const project = result.project ? 'on' : 'off';
        const file = result.file ? 'on' : 'off';
        vscode.window.setStatusBarMessage(
          'SVLS conditional compilation: project ' + project + ', file ' + file
          + (result.overridden ? ' (override)' : ''), 5000
        );
        return result;
      }));
    }
  }
}

async function deactivate() {
  if (client?.isRunning()) await client.stop();
}

module.exports = { activate, deactivate };
