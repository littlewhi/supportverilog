local M = {}

function M.start(cmd)
  local bufnr = vim.api.nvim_get_current_buf()
  local dir = vim.fs.dirname(vim.api.nvim_buf_get_name(bufnr))
  local root = vim.fs.root(bufnr, { '.svls.json', '.svls-root', '.git' }) or dir
  local id = vim.lsp.start({
    name = 'svls',
    cmd = cmd,
    root_dir = root,
    on_attach = function(client, buf)
      vim.bo[buf].omnifunc = 'v:lua.vim.lsp.omnifunc'
      if vim.lsp.completion and vim.lsp.completion.enable then
        vim.lsp.completion.enable(true, client.id, buf, {
          autotrigger = vim.g.svls_auto ~= 0,
        })
      end
    end,
  }, { bufnr = bufnr })
  if id then
    vim.b[bufnr].svls_attached = id
  end
end

return M
