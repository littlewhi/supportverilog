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
  registerSwitches(context, 'Conditional', 'conditionalCompilation', 'conditional compilation');
  registerSwitches(context, 'Diagnostics', 'diagnostics', 'diagnostics');
  registerReports(context);
}

function registerReports(context) {
  const reports = new Map();
  const scheme = 'svls-timing';
  let serial = 0;
  context.subscriptions.push(
    vscode.workspace.registerTextDocumentContentProvider(scheme, {
      provideTextDocumentContent(uri) {
        return reports.get(uri.toString())?.map(row => row.text).join('\n') || '';
      },
    }),
    vscode.languages.registerDocumentLinkProvider({ scheme }, {
      provideDocumentLinks(doc) {
        const links = [];
        const rows = reports.get(doc.uri.toString()) || [];
        rows.forEach((row, i) => {
          if (!row.path) return;
          const start = row.text.lastIndexOf('    ') + 4;
          const range = new vscode.Range(i, start, i, row.text.length);
          links.push(new vscode.DocumentLink(range, vscode.Uri.file(row.path).with({ fragment: 'L' + row.line })));
        });
        return links;
      },
    }),
    vscode.workspace.onDidCloseTextDocument(doc => reports.delete(doc.uri.toString())),
  );
  async function analyze(selectTop, name, resources = false) {
    const editor = vscode.window.activeTextEditor;
    if (!editor || editor.document.uri.scheme !== 'file') {
      return vscode.window.showWarningMessage('请打开工程中的 Verilog 或 SystemVerilog 文件。');
    }
    const uri = editor.document.uri.toString();
    const { line, character } = editor.selection.active;
    try {
      const params = { uri, position: { line, character } };
      if (selectTop) {
        const names = await client.sendRequest('svls/timingModules', { uri });
        if (!names.length) throw new Error('当前工程中没有可综合的模块。');
        params.top = typeof name === 'string' ? name : await vscode.window.showQuickPick(names, {
          title: 'SVLS · 选择综合顶层模块', placeHolder: '输入模块名查找',
        });
        if (!params.top) return;
      }
      const result = await vscode.window.withProgress({
        location: vscode.ProgressLocation.Notification,
        title: 'SVLS · Yosys 正在综合 ' + (params.top || '当前模块'),
      }, () => client.sendRequest(resources ? 'svls/analyzeResources' : 'svls/analyzeTiming', params));
      const title = resources ? '资源' : '时序';
      const report = vscode.Uri.from({ scheme, path: '/' + result.top + ' · ' + title + ' ' + (++serial) + '.txt' });
      reports.set(report.toString(), result.rows);
      const doc = await vscode.workspace.openTextDocument(report);
      await vscode.window.showTextDocument(doc, { viewColumn: vscode.ViewColumn.Beside, preview: true });
      if (result.overBudget?.length) {
        vscode.window.showWarningMessage('SVLS · ' + result.top + ' 超出预算的项目有 ' + result.overBudget.join(', '));
      }
      return report;
    } catch (error) {
      vscode.window.showErrorMessage('SVLS · 综合失败。' + error.message);
    }
  }
  context.subscriptions.push(
    vscode.commands.registerCommand('svls.analyzeModule', () => analyze(false)),
    vscode.commands.registerCommand('svls.analyzeTop', name => analyze(true, name)),
    vscode.commands.registerCommand('svls.analyzeResources', () => analyze(false, undefined, true)),
    vscode.commands.registerCommand('svls.analyzeTopResources', name => analyze(true, name, true)),
  );
}

function registerSwitches(context, feature, method, label) {
  for (const action of ['toggle', 'reset']) {
    for (const scope of ['Project', 'File']) {
      const id = 'svls.' + action + feature + scope;
      context.subscriptions.push(vscode.commands.registerCommand(id, async () => {
        const doc = vscode.window.activeTextEditor?.document;
        if (!doc || !['systemverilog', 'verilog'].includes(doc.languageId)) return;
        const result = await client.sendRequest('svls/' + method, {
          uri: doc.uri.toString(), scope: scope.toLowerCase(), action,
        });
        const project = result.project ? 'on' : 'off';
        const file = result.file ? 'on' : 'off';
        vscode.window.setStatusBarMessage(
          'SVLS ' + label + ': project ' + project + ', file ' + file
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
