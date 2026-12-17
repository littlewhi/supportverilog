vim.opt.runtimepath:prepend(".")
vim.cmd("runtime plugin/svls.vim")
vim.cmd("edit examples/top.sv")
local id = vim.b.svls_attached
assert(id, "svls did not start")
local client = assert(vim.lsp.get_client_by_id(id))
assert(vim.wait(5000, function() return client.initialized end), "initialize timeout")
assert(vim.bo.omnifunc == "v:lua.vim.lsp.omnifunc")
local function check(prefix, expected)
  vim.api.nvim_buf_set_lines(0, 13, 14, false, {prefix})
  local params = {
    textDocument = {uri = vim.uri_from_bufnr(0)},
    position = {line = 13, character = vim.str_utfindex(prefix, "utf-16")},
  }
  local buf = vim.api.nvim_get_current_buf()
  local reply = assert(client:request_sync("textDocument/completion", params, 5000, buf))
  assert(not reply.err, vim.inspect(reply.err))
  for _, item in ipairs(reply.result) do
    if item.label == expected then return item end
  end
  error("missing completion " .. expected .. " for " .. prefix)
end
check("  alw", "always_ff")
assert(check("  alw", "always_ff …").insertTextFormat == 2)
check("  $dis", "$display")
check("  counter_pkg::I", "IDLE")
check("  /* 中文😀 */ u_counter.co", "count")
check("  counter dut (.rs", "rst_n")
check("  packet_pkg::packet_t pkts[4]; pkts[i].hdr.va", "valid")
check("  struct packed {logic full;} flags; flags.", "full")
assert(check("  packet_pkg::packet_t p; p = '{hdr: '0, da", "data").insertText == "data: ")
assert(check("  str", "struct packed …").insertTextFormat == 2)
vim.cmd("qa!")
