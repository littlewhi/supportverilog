" Vim 9.1+ adapter using its built-in LSP channel.
let s:jobs = {}

function! s:uri(path) abort
  let path = substitute(a:path, '\\', '/', 'g')
  if has('win32unix')
    let path = substitute(path, '^/\([a-zA-Z]\)/', '/\1:/', '')
  elseif path =~# '^\a:'
    let path = '/' . path
  endif
  let path = substitute(path, '[% #?]', '\=printf("%%%02X", char2nr(submatch(0)))', 'g')
  return 'file://' . path
endfunction

function! s:root(dir) abort
  let dir = a:dir
  while 1
    if isdirectory(dir . '/.git') || filereadable(dir . '/.git')
          \ || filereadable(dir . '/.svls-root') || filereadable(dir . '/.svls.json')
      return dir
    endif
    let parent = fnamemodify(dir, ':h')
    if parent ==# dir
      return a:dir
    endif
    let dir = parent
  endwhile
endfunction

function! s:notify(job, method, params) abort
  call ch_sendexpr(a:job, #{method: a:method, params: a:params})
endfunction

function! s:open() abort
  let root = b:svls_root
  if !has_key(s:jobs, root) || job_status(s:jobs[root]) !=# 'run'
    let job = job_start(b:svls_cmd, #{in_mode: 'lsp', out_mode: 'lsp', err_io: 'null'})
    let caps = #{textDocument: #{completion: #{completionItem: #{snippetSupport: v:true}}}}
    let params = #{processId: getpid(), rootUri: s:uri(root), capabilities: caps}
    let reply = ch_evalexpr(job, #{method: 'initialize', params: params}, #{timeout: 3000})
    if !has_key(reply, 'result')
      call job_stop(job)
      echoerr 'svls: cannot start ' . string(b:svls_cmd)
      return
    endif
    call s:notify(job, 'initialized', {})
    let s:jobs[root] = job
  endif
  let b:svls_job = s:jobs[root]
  let b:svls_uri = s:uri(expand('%:p'))
  let b:svls_tick = b:changedtick
  let doc = #{uri: b:svls_uri, languageId: 'systemverilog',
        \ version: b:svls_tick, text: join(getline(1, '$'), "\n")}
  call s:notify(b:svls_job, 'textDocument/didOpen', #{textDocument: doc})
endfunction

function! s:sync() abort
  if !exists('b:svls_job') || job_status(b:svls_job) !=# 'run' || !get(b:, 'svls_attached', 0)
    call s:open()
    let b:svls_attached = 1
  elseif b:svls_tick != b:changedtick
    let b:svls_tick = b:changedtick
    let doc = #{uri: b:svls_uri, version: b:svls_tick}
    let changes = [#{text: join(getline(1, '$'), "\n")}]
    call s:notify(b:svls_job, 'textDocument/didChange', #{textDocument: doc, contentChanges: changes})
  endif
endfunction

function! s:close(buf) abort
  let job = getbufvar(a:buf, 'svls_job')
  if type(job) == v:t_job && job_status(job) ==# 'run'
    let doc = #{uri: getbufvar(a:buf, 'svls_uri')}
    call s:notify(job, 'textDocument/didClose', #{textDocument: doc})
    call setbufvar(a:buf, 'svls_attached', 0)
  endif
endfunction

function! s:request() abort
  call s:sync()
  let pos = #{line: line('.') - 1, character: utf16idx(getline('.'), col('.') - 1)}
  let params = #{textDocument: #{uri: b:svls_uri}, position: pos}
  return #{method: 'textDocument/completion', params: params}
endfunction

function! svls#conditional(params) abort
  call s:sync()
  let req = #{method: 'svls/conditionalCompilation', params: extend(a:params, #{uri: b:svls_uri})}
  return get(ch_evalexpr(b:svls_job, req, #{timeout: 3000}), 'result', {})
endfunction

function! s:word(item) abort
  let entry = #{word: a:item.insertText, abbr: a:item.label, menu: a:item.detail}
  if get(a:item, 'insertTextFormat', 1) == 2
    " CompleteDone expands the body only after the user accepts this candidate.
    let entry.word = a:item.label
    let entry.user_data = #{svls_snippet: a:item.insertText}
  endif
  return entry
endfunction

function! s:words(reply) abort
  return map(get(a:reply, 'result', []), {_, item -> s:word(item)})
endfunction

function! s:startcol() abort
  return match(strpart(getline('.'), 0, col('.') - 1), '[`$a-zA-Z0-9_]*$')
endfunction

function! svls#complete(findstart, base) abort
  if a:findstart
    " Vim temporarily removes the prefix before the second omnifunc call.
    let b:svls_request = s:request()
    return s:startcol()
  endif
  return s:words(ch_evalexpr(b:svls_job, b:svls_request, #{timeout: 1500}))
endfunction

function! s:show(buf, tick, pos, start, channel, reply) abort
  if mode() ==# 'i' && bufnr() == a:buf && b:changedtick == a:tick
        \ && getpos('.') == a:pos && !pumvisible()
    let words = s:words(a:reply)
    if !empty(words)
      call complete(a:start + 1, words)
    endif
  endif
endfunction

function! svls#trigger() abort
  let req = s:request()
  let Callback = function('s:show', [bufnr(), b:changedtick, getpos('.'), s:startcol()])
  call ch_sendexpr(b:svls_job, req, #{callback: Callback})
endfunction

function! svls#attach(cmd) abort
  if !has('job') || !has('channel') || !exists('*utf16idx')
    echoerr 'svls requires Vim with +job, +channel and utf16idx()'
    return
  endif
  let b:svls_cmd = a:cmd
  let b:svls_root = s:root(expand('%:p:h'))
  call s:open()
  let b:svls_attached = 1
  setlocal omnifunc=svls#complete
  augroup svls_buffers
    autocmd! * <buffer>
    autocmd BufLeave,BufWritePost <buffer> call s:sync()
    autocmd CompleteDone <buffer> call svls#snippet#accept(v:completed_item)
    autocmd BufUnload <buffer> call s:close(str2nr(expand('<abuf>')))
  augroup END
endfunction
