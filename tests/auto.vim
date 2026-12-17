set nocompatible
set encoding=utf-8
set runtimepath^=.
runtime plugin/svls.vim
edit examples/top.sv
let s:cases = [['alw', 'always_ff'], ['u_counter.', 'count'], ['counter_pkg::', 'IDLE'], ['$dis', '$display']]

function! s:run(timer) abort
  if empty(s:cases)
    setlocal expandtab shiftwidth=2
    call setline(14, '')
    call cursor(14, 1)
    call feedkeys('ityp', 'nt')
    call timer_start(500, function('s:template'))
    return
  endif
  call setline(14, '')
  call cursor(14, 1)
  call feedkeys('i' . s:cases[0][0], 'nt')
  call timer_start(500, function('s:check'))
endfunction

function! s:template(timer) abort
  let names = map(complete_info().items, {_, v -> v.abbr})
  let idx = index(names, 'typedef struct …')
  if idx < 0
    echomsg 'Missing automatic struct template'
    cquit
  endif
  call feedkeys(repeat("\<C-n>", idx + 1) . "\<C-y>", 'nt')
  call timer_start(200, function('s:edit'))
endfunction

function! s:edit(timer) abort
  if mode() !=# 's' || getline(14) !=# 'typedef struct packed {'
    echomsg 'Template was not expanded or first field not selected: ' . mode() . string(getline(14, 16))
    cquit
  endif
  call feedkeys("logic request;\<Tab>req_t\<Tab>\<Esc>", 'mt')
  call timer_start(200, function('s:verify'))
endfunction

function! s:verify(timer) abort
  if getline(14, 16) !=# ['typedef struct packed {', '  logic request;', '} req_t;']
        \ || exists('b:svls_snippet')
    echomsg 'Unexpected template result: ' . string(getline(14, 16))
    cquit
  endif
  qa!
endfunction

function! s:check(timer) abort
  let [prefix, expected] = remove(s:cases, 0)
  let items = map(complete_info().items, {_, v -> v.word})
  if getline(14) !=# prefix || index(items, expected) < 0
    echomsg 'Missing automatic completion for ' . prefix . ' in ' . string(items)
    cquit
  endif
  call feedkeys("\<C-e>\<Esc>", 'nt')
  call timer_start(50, function('s:run'))
endfunction

call timer_start(1, function('s:run'))
call timer_start(10000, {-> execute('cquit')})
