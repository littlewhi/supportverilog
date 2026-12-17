const assert = require('node:assert/strict');
const path = require('node:path');
const vscode = require('vscode');

async function run() {
  const doc = await vscode.workspace.openTextDocument(path.resolve(__dirname, '../examples/top.sv'));
  assert.equal(doc.languageId, 'systemverilog');
  const ext = vscode.extensions.getExtension('local-svls.svls-systemverilog');
  assert(ext, 'SVLS extension not loaded');
  await ext.activate();
  // Only edit a disposable untitled document. The counter declaration stays on disk.
  const buffer = await vscode.workspace.openTextDocument({language: doc.languageId});
  const editor = await vscode.window.showTextDocument(buffer);

  async function query(prefix) {
    const body = 'module test;\n  counter dut();\n  ' + prefix;
    const end = buffer.positionAt(buffer.getText().length);
    assert(await editor.edit(edit => edit.replace(new vscode.Range(0, 0, end.line, end.character), body)));
    const cursor = buffer.positionAt(buffer.getText().length);
    const list = await vscode.commands.executeCommand('vscode.executeCompletionItemProvider', buffer.uri, cursor);
    return new Map(list.items.map(item => [typeof item.label === 'string' ? item.label : item.label.label, item]));
  }
  try {
    const words = await query('alw');
    assert(words.has('always_comb'));
    const ff = words.get('always_ff async reset …');
    assert(ff?.insertText instanceof vscode.SnippetString);
    assert.match(ff.insertText.value, /negedge/);
    const range = ff.range.replacing || ff.range;
    assert.equal(buffer.getText(range), 'alw');
    assert(await editor.insertSnippet(ff.insertText, range));
    assert.match(buffer.getText(), /always_ff @\(posedge clk or negedge rst_n\) begin/);
    assert.match(buffer.getText(), /if \(!rst_n\)/);
    assert.match(buffer.getText(), /q <= d;/);
    await vscode.commands.executeCommand('leaveSnippet');
    assert((await query('counter_pkg::I')).has('IDLE'));
    assert((await query('/* 中文😀 */ dut.co')).has('count'));
    assert((await query('counter #(.W')).has('WIDTH'));
    assert((await query('counter u (.rs')).has('rst_n'));
    const member = (await query('packet_pkg::packet_t pkts[4]; pkts[i].hdr.ta')).get('tag');
    assert.equal(member?.detail, 'logic [3:0]');
    assert.equal(member.kind, vscode.CompletionItemKind.Field);
    assert((await query('struct packed {logic full;} flags; flags.')).has('full'));
    assert((await query('str')).get('struct packed …')?.insertText instanceof vscode.SnippetString);
    const fields = await query("packet_pkg::packet_t p; p = '{hdr: '0, ");
    assert.equal(fields.get('data')?.insertText, 'data: ');
    assert(!fields.has('hdr'));
    assert((await query('$dis')).has('$display'));
    assert((await query('`if')).has('`ifdef'));
    assert((await query('`if')).get('`ifdef else …')?.insertText instanceof vscode.SnippetString);
    const conditional = '`ifdef FEATURE\nlogic opt_sim;\n`else\nlogic opt_hw;\n`endif\nopt_';
    const hardware = await query(conditional);
    assert(hardware.has('opt_hw') && !hardware.has('opt_sim'));
    const simulation = await query('`define FEATURE 0\n' + conditional);
    assert(simulation.has('opt_sim') && !simulation.has('opt_hw'));
    const command = name => vscode.commands.executeCommand('svls.' + name);
    await query(conditional);
    const legend = await vscode.commands.executeCommand('vscode.provideDocumentSemanticTokensLegend', buffer.uri);
    const mask = 1 << legend.tokenModifiers.indexOf('inactive');
    async function inactiveText() {
      const { data } = await vscode.commands.executeCommand('vscode.provideDocumentSemanticTokens', buffer.uri);
      let line = 0, column = 0;
      const inactive = [];
      for (let i = 0; i < data.length; i += 5) {
        line += data[i];
        column = (data[i] ? 0 : column) + data[i + 1];
        if (data[i + 4] & mask) {
          inactive.push(buffer.getText(new vscode.Range(line, column, line, column + data[i + 2])));
        }
      }
      return inactive;
    }
    assert.deepEqual(await inactiveText(), ['logic opt_sim;']);
    const projectOff = await command('toggleConditionalProject');
    assert.equal(projectOff.project, false);
    assert.deepEqual(await inactiveText(), []);
    const all = await query(conditional);
    assert(all.has('opt_sim') && all.has('opt_hw'));
    assert((await query('conditional_bus dev(); dev.')).has('trace_valid'));
    const fileOn = await command('toggleConditionalFile');
    assert(fileOn.file && fileOn.overridden && !fileOn.project);
    assert(!(await query(conditional)).has('opt_sim'));
    assert((await query('conditional_bus dev(); dev.')).has('sim_valid'));
    await command('resetConditionalFile');
    assert((await query(conditional)).has('opt_sim'));
    await command('resetConditionalProject');
    assert(!(await query(conditional)).has('opt_sim'));
    const inst = (await query('coun')).get('counter instance …');
    assert(inst?.insertText instanceof vscode.SnippetString);
    assert.match(inst.insertText.value, /\.rst_n\(/);
    assert(!(await query('// alw')).has('always_ff …'));
    console.log('SVLS: VS Code semantic highlighting, completion and snippets passed');
  } finally {
    if (vscode.window.activeTextEditor === editor) {
      await vscode.commands.executeCommand('workbench.action.revertAndCloseActiveEditor');
    }
  }
}

module.exports = { run };
