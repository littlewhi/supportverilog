vim.opt.runtimepath:prepend(".")
vim.cmd("runtime plugin/svls.vim")
vim.cmd("edit examples/top.sv")
local id = vim.b.svls_attached
assert(id, "svls did not start")
local client = assert(vim.lsp.get_client_by_id(id))
assert(vim.wait(5000, function() return client.initialized end), "initialize timeout")
assert(vim.bo.omnifunc == "v:lua.vim.lsp.omnifunc")
local function highlighted(inactive)
  return vim.wait(4000, function()
    for _, token in ipairs(vim.lsp.semantic_tokens.get_at_pos(0, 3, 14) or {}) do
      if inactive and token.modifiers.inactive or not inactive and token.type == 'type' then
        return true
      end
    end
  end)
end
vim.api.nvim_buf_set_lines(0, 3, 4, false, {'  `ifdef OFF logic opt; `endif'})
assert(highlighted(true), 'missing inactive token')
vim.cmd('SVLSConditionalFile off')
assert(highlighted(false), 'expected active type on toggle')
vim.cmd('SVLSConditionalFile reset')
assert(highlighted(true), 'expected inactive token on reset')
local function check(prefix, expected, excluded)
  vim.api.nvim_buf_set_lines(0, 13, 14, false, {prefix})
  local params = {
    textDocument = {uri = vim.uri_from_bufnr(0)},
    position = {line = 13, character = vim.str_utfindex(prefix, "utf-16")},
  }
  local buf = vim.api.nvim_get_current_buf()
  local reply = assert(client:request_sync("textDocument/completion", params, 5000, buf))
  assert(not reply.err, vim.inspect(reply.err))
  local result = {}
  for _, item in ipairs(reply.result) do result[item.label] = item end
  if excluded then assert(not result[excluded], "inactive declaration " .. excluded) end
  return assert(result[expected], "missing completion " .. expected .. " for " .. prefix)
end
check("  alw", "always_ff")
assert(check("  alw", "always_ff …").insertTextFormat == 2)
check("  $dis", "$display")
assert(check("  `if", "`ifdef else …").insertTextFormat == 2)
check("  `ifdef FEATURE logic opt_sim; `else logic opt_hw; `endif opt_", "opt_hw", "opt_sim")
check("  conditional_bus dev(); dev.", "hw_valid", "trace_valid")
local branch = "  `ifdef FEATURE logic opt_sim; `else logic opt_hw; `endif opt_"
vim.cmd("SVLSConditional off")
check("  conditional_bus dev(); dev.", "trace_valid")
check(branch, "opt_sim")
vim.cmd("SVLSConditionalFile on")
check(branch, "opt_hw", "opt_sim")
check("  conditional_bus dev(); dev.", "sim_valid")
vim.cmd("SVLSConditionalFile reset")
check(branch, "opt_sim")
vim.cmd("SVLSConditional reset")
check(branch, "opt_hw", "opt_sim")
check("  counter_pkg::I", "IDLE")
check("  /* 中文😀 */ u_counter.co", "count")
check("  counter dut (.rs", "rst_n")
check("  packet_pkg::packet_t pkts[4]; pkts[i].hdr.va", "valid")
check("  struct packed {logic full;} flags; flags.", "full")
local function has_loop()
  for _, diagnostic in ipairs(vim.diagnostic.get(0)) do
    if diagnostic.code == 'comb-loop' and diagnostic.lnum == 13 then return true end
  end
  return false
end
vim.api.nvim_buf_set_lines(0, 13, 14, false, {'  logic loop_a; assign loop_a = ~loop_a;'})
assert(vim.wait(4000, has_loop), 'missing timing warning')
vim.api.nvim_buf_set_lines(0, 13, 14, false, {'  logic loop_a; assign loop_a = 0;'})
assert(vim.wait(4000, function() return not has_loop() end), 'stale timing warning')
assert(check("  packet_pkg::packet_t p; p = '{hdr: '0, da", "data").insertText == "data: ")
assert(check("  str", "struct packed …").insertTextFormat == 2)
if vim.env.SVLS_TEST_YOSYS then
  vim.cmd('SVLSTiming timing_top')
  assert(vim.wait(15000, function() return vim.b.svls_rows ~= nil end), 'missing timing report')
  local idx = vim.fn.search('timing_top\\.u_add')
  assert(idx > 0, 'missing instance')
  vim.fn['svls#timing_jump']()
  assert(vim.fn.expand('%:t') == 'timing_leaf.sv' and vim.fn.line('.') == 5, 'wrong source')
  vim.cmd('SVLSResources timing_top')
  assert(vim.wait(30000, function() return vim.b.svls_rows ~= nil end), 'missing resource report')
  assert(vim.fn.search('Xilinx 7') > 0 and vim.fn.search('SKY130 HD') > 0)
  assert(vim.fn.search('timing_top\\.u_add') > 0)
  vim.fn['svls#timing_jump']()
  assert(vim.fn.expand('%:t') == 'timing_top.sv' and vim.fn.line('.') == 8, 'wrong instance')
end
vim.cmd("qa!")
