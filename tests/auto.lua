-- Run under --headless -c "luafile tests/auto.lua" so insert mode gets an event loop.
vim.opt.runtimepath:prepend(".")
vim.cmd("runtime plugin/svls.vim")
vim.cmd("edit examples/top.sv")
local client = assert(vim.lsp.get_client_by_id(vim.b.svls_attached))
assert(vim.wait(5000, function() return client.initialized end))
local cases = {
  { "alw", "always_ff" },
  { "u_counter.", "count" },
  { "counter_pkg::", "IDLE" },
  { "$dis", "$display" },
}
local function check_snippet()
  vim.api.nvim_buf_set_lines(0, 13, 14, false, {""})
  vim.api.nvim_win_set_cursor(0, {14, 0})
  vim.api.nvim_input("ialways_f")
  vim.defer_fn(function()
    local info = vim.fn.complete_info()
    for index, item in ipairs(info.items) do
      if item.abbr == "always_ff …" then
        vim.api.nvim_input(string.rep("<C-n>", index) .. "<C-y>")
        vim.defer_fn(function()
          local lines = vim.api.nvim_buf_get_lines(0, 13, 16, false)
          if lines[1] ~= "always_ff @(posedge clk) begin" or lines[3] ~= "end" then
            print("Snippet did not expand", vim.inspect(lines))
            vim.cmd("cquit")
          end
          vim.cmd("qa!")
        end, 150)
        return
      end
    end
    print("Missing snippet", vim.inspect(info))
    vim.cmd("cquit")
  end, 500)
end
local function check(n)
  local case = cases[n]
  if not case then
    check_snippet()
    return
  end
  vim.api.nvim_buf_set_lines(0, 13, 14, false, {""})
  vim.api.nvim_win_set_cursor(0, {14, 0})
  vim.api.nvim_input("i" .. case[1])
  vim.defer_fn(function()
    local info = vim.fn.complete_info()
    for _, item in ipairs(info.items) do
      if item.word == case[2] and vim.api.nvim_get_current_line() == case[1] then
        vim.api.nvim_input("<C-e><Esc>")
        vim.defer_fn(function() check(n + 1) end, 50)
        return
      end
    end
    print("Missing automatic completion for " .. case[1], vim.inspect(info))
    vim.cmd("cquit")
  end, 500)
end
vim.schedule(function() check(1) end)
vim.defer_fn(function() vim.cmd("cquit") end, 10000)
