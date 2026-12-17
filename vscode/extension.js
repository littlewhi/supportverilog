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
  context.subscriptions.push(watcher);
  client = new LanguageClient('svls', 'SystemVerilog (SVLS)', server, {
    documentSelector: ['systemverilog', 'verilog'].flatMap(language =>
      ['file', 'untitled'].map(scheme => ({ scheme, language }))),
    synchronize: { fileEvents: watcher },
  });
  try {
    await client.start();
  } catch (err) {
    vscode.window.showErrorMessage(
      'SVLS 启动失败。请在 svls.pythonPath 中指定 Python 3.10+ 的路径并重新加载窗口。' + err.message
    );
    throw err;
  }
}

async function deactivate() {
  if (client?.isRunning()) await client.stop();
}

module.exports = { activate, deactivate };
