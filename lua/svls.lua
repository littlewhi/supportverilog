local M = {}

local function highlights()
  for _, ft in ipairs({ 'verilog', 'systemverilog' }) do
    vim.api.nvim_set_hl(0, '@lsp.typemod.comment.inactive.' .. ft, { default = true, link = 'NonText' })
    vim.api.nvim_set_hl(0, '@lsp.typemod.parameter.readonly.' .. ft, { default = true, link = 'Constant' })
  end
end

highlights()
vim.api.nvim_create_autocmd('ColorScheme', { callback = highlights })

function M.switch(params)
  local buf = vim.api.nvim_get_current_buf()
  local client = vim.lsp.get_client_by_id(vim.b[buf].svls_attached)
  if not client or not client.initialized then return nil end
  params.uri = vim.uri_from_bufnr(buf)
  local reply = client:request_sync('svls/' .. params.feature, params, 3000, buf)
  return reply and reply.result
end

function M.analyze(params)
  local buf = vim.api.nvim_get_current_buf()
  local client = vim.lsp.get_client_by_id(vim.b[buf].svls_attached)
  if not client or not client.initialized then
    vim.notify('SVLS is not ready', vim.log.levels.WARN)
    return
  end
  params.uri = vim.uri_from_bufnr(buf)
  client:request('svls/analyzeTiming', params, function(err, result)
    if err then vim.notify(err.message, vim.log.levels.ERROR) return end
    vim.fn['svls#show_timing'](0, { result = result })
  end, buf)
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
