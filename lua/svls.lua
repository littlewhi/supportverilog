local M = {}

local function highlights()
  for _, ft in ipairs({ 'verilog', 'systemverilog' }) do
    vim.api.nvim_set_hl(0, '@lsp.typemod.comment.inactive.' .. ft, { default = true, link = 'NonText' })
    vim.api.nvim_set_hl(0, '@lsp.typemod.parameter.readonly.' .. ft, { default = true, link = 'Constant' })
  end
end

highlights()
vim.api.nvim_create_autocmd('ColorScheme', { callback = highlights })

function M.conditional(params)
  local buf = vim.api.nvim_get_current_buf()
  local client = vim.lsp.get_client_by_id(vim.b[buf].svls_attached)
  if not client or not client.initialized then return nil end
  params.uri = vim.uri_from_bufnr(buf)
  local reply = client:request_sync('svls/conditionalCompilation', params, 3000, buf)
  return reply and reply.result
end

function M.start(cmd)
  local bufnr = vim.api.nvim_get_current_buf()
  local dir = vim.fs.dirname(vim.api.nvim_buf_get_name(bufnr))
  local root = vim.fs.root(bufnr, { '.svls.json', '.svls-root', '.git' }) or dir
  local id = vim.lsp.start({
    name = 'svls',
    cmd = cmd,
    root_dir = root,
    on_attach = function(client, buf)
      if vim.bo[buf].filetype == '' then
        vim.bo[buf].filetype = 'systemverilog'
      end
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
