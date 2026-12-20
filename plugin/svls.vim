if exists('g:loaded_svls') || &compatible
  finish
endif
let g:loaded_svls = 1
let s:server = expand('<sfile>:p:h:h') . '/svls.py'
let s:python = has('win32') || has('win32unix') || !executable('python3') ? 'python' : 'python3'

function! s:trigger(buf, tick, pos, timer) abort
  if bufnr() != a:buf || b:changedtick != a:tick || getpos('.') != a:pos
        \ || mode() !=# 'i' || pumvisible()
    return
  endif
  if has('nvim')
    lua vim.lsp.completion.get()
  else
    call svls#trigger()
  endif
endfunction

function! s:changed() abort
  let before = strpart(getline('.'), 0, col('.') - 1)
  let punctuation = before =~# '\%([.$`]\|::\|''{\|''{[^}]*,\)$'
  " Neovim handles trigger characters through its native LSP client.
  if (punctuation && has('nvim')) || (!punctuation && before !~# '[a-zA-Z_][a-zA-Z_0-9]\+$')
    return
  endif
  if exists('b:svls_timer')
    call timer_stop(b:svls_timer)
  endif
  let Callback = function('s:trigger', [bufnr(), b:changedtick, getpos('.')])
  let b:svls_timer = timer_start(punctuation ? 25 : 100, Callback)
endfunction

function! s:switch(feature, scope, arg) abort
  let action = empty(a:arg) ? 'toggle' : tolower(a:arg)
  if index(['on', 'off', 'toggle', 'reset', 'status'], action) < 0
    echoerr 'SVLS: use on, off, toggle, reset or status'
    return
  endif
  let params = #{feature: a:feature, scope: a:scope, action: action}
  let result = has('nvim') ? luaeval("require('svls').switch(_A)", params)
        \ : svls#switch(params)
  if empty(result)
    echoerr 'SVLS: no reply from the language server'
    return
  endif
  echo printf('SVLS %s: project %s, file %s%s', a:feature,
        \ result.project ? 'on' : 'off', result.file ? 'on' : 'off',
        \ result.overridden ? ' (override)' : '')
endfunction

function! s:attach() abort
  if &buftype !=# '' || exists('b:svls_attached')
    return
  endif
  let cmd = [get(g:, 'svls_python', s:python), s:server]
  if has('nvim')
    call luaeval("require('svls').start(_A)", cmd)
  else
    call svls#attach(cmd)
  endif
  command! -buffer -nargs=? SVLSConditional call <SID>switch('conditionalCompilation', 'project', <q-args>)
  command! -buffer -nargs=? SVLSConditionalFile call <SID>switch('conditionalCompilation', 'file', <q-args>)
  command! -buffer -nargs=? SVLSDiagnostics call <SID>switch('diagnostics', 'project', <q-args>)
  command! -buffer -nargs=? SVLSDiagnosticsFile call <SID>switch('diagnostics', 'file', <q-args>)
  command! -buffer -nargs=? SVLSTiming call svls#analyze(<q-args>)
  command! -buffer -nargs=? SVLSResources call svls#analyze(<q-args>, 1)
  if get(g:, 'svls_auto', 1) && (!has('nvim') || has('nvim-0.11'))
    setlocal completeopt+=menuone,noselect
    autocmd svls TextChangedI <buffer> call s:changed()
  endif
endfunction

augroup svls
  autocmd!
  autocmd FileType systemverilog,verilog call s:attach()
  autocmd BufRead,BufNewFile *.sv,*.svh,*.v,*.vh call s:attach()
augroup END
