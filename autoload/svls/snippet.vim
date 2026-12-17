" Vim adapter for the numbered placeholders emitted by svls.
" Keep text as literal strings and tab stops as numbers. Never execute snippet text.
function! s:parse(body) abort
  let parts = []
  let values = {'0': ''}
  let rest = a:body
  while 1
    let [token, start, end] = matchstrpos(rest, '\\\$\|\$\%(\d\+\|{\d\+\%(:[^}]*\)\?}\)')
    if start < 0
      call add(parts, rest)
      break
    endif
    call add(parts, strpart(rest, 0, start))
    let rest = strpart(rest, end)
    if token ==# '\$'
      call add(parts, '$')
      continue
    endif
    let id = str2nr(matchstr(token, '\d\+'))
    if !has_key(values, id) || token =~# ':'
      let values[id] = substitute(matchstr(token, ':\zs.*\ze}$'), '\\\$', '$', 'g')
    endif
    call add(parts, id)
  endwhile
  if index(parts, 0) < 0
    call add(parts, 0)
  endif
  let order = sort(map(keys(values), {_, key -> str2nr(key)}), 'n')
  call add(order, remove(order, 0))
  return #{parts: parts, values: values, order: order, step: -1, moving: 0}
endfunction

function! svls#snippet#stop() abort
  if !exists('b:svls_snippet') || b:svls_snippet.moving
    return
  endif
  for [mode, key, old] in b:svls_snippet.maps
    execute mode . 'unmap <buffer> ' . key
    if !empty(old) && old.buffer
      call mapset(mode, 0, old)
    endif
  endfor
  unlet b:svls_snippet
  autocmd! svls_snippet * <buffer>
endfunction

function! s:maps(state) abort
  let a:state.maps = []
  for mode in ['i', 's']
    for [key, delta] in [['<Tab>', 1], ['<S-Tab>', -1]]
      call add(a:state.maps, [mode, key, maparg(key, mode, 0, 1)])
      execute mode . 'noremap <silent><buffer> ' . key
            \ . ' <Cmd>call svls#snippet#move(' . delta . ')<CR>'
    endfor
  endfor
  call add(a:state.maps, ['s', '<Esc>', maparg('<Esc>', 's', 0, 1)])
  snoremap <silent><buffer> <Esc> <Cmd>call svls#snippet#stop()<CR><Esc>
  augroup svls_snippet
    autocmd! * <buffer>
    autocmd ModeChanged <buffer> if v:event.new_mode ==# 'n' | call svls#snippet#stop() | endif
    autocmd InsertLeave <buffer> call svls#snippet#stop()
    autocmd BufLeave <buffer> call svls#snippet#stop()
  augroup END
endfunction

function! svls#snippet#accept(item) abort
  let data = get(a:item, 'user_data', {})
  if type(data) != v:t_dict || !has_key(data, 'svls_snippet')
    return
  endif
  let line = getline('.')
  let start = col('.') - 1 - strlen(a:item.word)
  if start < 0 || strpart(line, start, strlen(a:item.word)) !=# a:item.word
    return
  endif
  call svls#snippet#stop()
  let indent = matchstr(line, '^\s*')
  let unit = &expandtab ? repeat(' ', shiftwidth()) : "\t"
  let body = substitute(data.svls_snippet, '\t', '\=unit', 'g')
  let body = join(split(body, "\n", 1), "\n" . indent)
  let state = s:parse(body)
  let state.prefix = strpart(line, 0, start)
  let state.suffix = strpart(line, col('.') - 1)
  let state.first = line('.')
  let state.trailing = line('$') - line('.')
  let b:svls_snippet = state
  call s:maps(state)
  call svls#snippet#move(1)
endfunction

function! svls#snippet#move(delta) abort
  let b:svls_snippet.moving = 1
  " Move from Insert or Select to Normal before making a new selection.
  call feedkeys("\<C-\>\<C-N>\<Cmd>call svls#snippet#jump(" . a:delta . ")\<CR>", 'ni')
endfunction

function! s:position(first, text) abort
  let lines = split(a:text, "\n", 1)
  return [a:first + len(lines) - 1, strlen(lines[-1]) + 1]
endfunction

function! svls#snippet#jump(delta) abort
  let state = b:svls_snippet
  let state.moving = 0
  let last = line('$') - state.trailing
  let old = getline(state.first, last)
  if state.step >= 0
    " Capture only the edited field. If anything else changed, preserve it and quit.
    let text = join(old, "\n")
    let size = strlen(text) - strlen(state.before) - strlen(state.after)
    if size < 0 || stridx(text, state.before) != 0
          \ || strpart(text, strlen(state.before) + size) !=# state.after
      call svls#snippet#stop()
      startinsert
      return
    endif
    let state.values[state.order[state.step]] = strpart(text, strlen(state.before), size)
  endif
  let state.step = max([0, state.step + a:delta])
  let id = state.order[state.step]
  let parts = map(copy(state.parts), {_, p -> type(p) == v:t_number ? state.values[p] : p})
  let slot = index(state.parts, id)
  let state.before = state.prefix . join(parts[:slot - 1], '')
  let state.after = join(parts[slot + 1:], '') . state.suffix
  let value = state.values[id]
  let lines = split(state.before . value . state.after, "\n", 1)
  if old !=# lines
    silent! undojoin
    if len(lines) > len(old)
      call append(last, lines[len(old):])
      undojoin
    elseif len(lines) < len(old)
      call deletebufline(bufnr(), state.first + len(lines), last)
      undojoin
    endif
    call setline(state.first, lines)
  endif
  let [lnum, col] = s:position(state.first, state.before)
  if id == 0
    call svls#snippet#stop()
  endif
  call cursor(lnum, col)
  if empty(value)
    if col > strlen(getline(lnum))
      startinsert!
    else
      startinsert
    endif
  else
    let [lastline, lastcol] = s:position(state.first, state.before . value)
    normal! v
    call cursor(lastline, lastcol - (&selection ==# 'exclusive' ? 0 : 1))
    execute "normal! \<C-G>"
  endif
endfunction
