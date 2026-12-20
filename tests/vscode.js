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
    async function waitForLoop(expected) {
      for (let i = 0; i < 100; i++) {
        const found = vscode.languages.getDiagnostics(buffer.uri).some(d => d.code === 'comb-loop');
        if (found === expected) return;
        await new Promise(resolve => setTimeout(resolve, 40));
      }
      assert.fail('Expected comb-loop warning present = ' + expected);
    }
    await query('logic loop_a; assign loop_a = ~loop_a; endmodule');
    await waitForLoop(true);
    await query('logic loop_a; assign loop_a = 0; endmodule');
    await waitForLoop(false);
    if (process.env.SVLS_TEST_YOSYS) {
      const leaf = await vscode.workspace.openTextDocument(path.resolve(__dirname, '../examples/timing_leaf.sv'));
      await vscode.window.showTextDocument(leaf, { viewColumn: vscode.ViewColumn.One, preview: false });
      console.log('SVLS: starting Yosys integration on ' + vscode.window.activeTextEditor.document.uri.scheme);
      const single = await command('analyzeModule');
      assert.equal(single?.scheme, 'svls-timing');
      assert.match(vscode.window.activeTextEditor.document.getText(), /timing_leaf[\s\S]*\d+\.\d+ ns/);
      console.log('SVLS: single module timing passed');
      await vscode.window.showTextDocument(leaf, vscode.ViewColumn.One);
      const top = await vscode.commands.executeCommand('svls.analyzeTop', 'timing_top');
      assert.equal(top?.scheme, 'svls-timing');
      const report = vscode.window.activeTextEditor.document;
      assert.match(report.getText(), /timing_top\.u_add/);
      const links = await vscode.commands.executeCommand('vscode.executeLinkProvider', top);
      assert(links.some(link => link.target?.path.endsWith('/timing_leaf.sv') && link.target.fragment === 'L5'));
      console.log('SVLS: top timing links passed');
      await vscode.window.showTextDocument(leaf, vscode.ViewColumn.One);
      const localResources = await command('analyzeResources');
      assert(localResources);
      assert.match(vscode.window.activeTextEditor.document.getText(), /timing_leaf[\s\S]*LUT\s+8\b/);
      console.log('SVLS: single module resources passed');
      await vscode.window.showTextDocument(leaf, vscode.ViewColumn.One);
      const resources = await vscode.commands.executeCommand('svls.analyzeTopResources', 'timing_top');
      assert(resources);
      const summary = vscode.window.activeTextEditor.document.getText();
      assert.match(summary, /Xilinx 7[\s\S]*FF\s+8\b[\s\S]*SKY130 HD[\s\S]*μm²/);
      assert.match(summary, /timing_top\.u_add/);
      const sources = await vscode.commands.executeCommand('vscode.executeLinkProvider', resources);
      assert(sources.some(link => link.target?.path.endsWith('/timing_top.sv') && link.target.fragment === 'L8'));
      assert(sources.some(link => link.target?.path.endsWith('/timing_leaf.sv') && link.target.fragment === 'L1'));
      console.log('SVLS: FPGA and ASIC resource reports and source links passed');
      await vscode.window.showTextDocument(buffer, vscode.ViewColumn.One);
      console.log('SVLS: Yosys module, hierarchy, delay and source links passed');
    }
    console.log('SVLS: VS Code highlighting, completion, snippets and timing diagnostics passed');
  } finally {
    if (vscode.window.activeTextEditor === editor) {
      await vscode.commands.executeCommand('workbench.action.revertAndCloseActiveEditor');
    }
  }
}

module.exports = { run };
