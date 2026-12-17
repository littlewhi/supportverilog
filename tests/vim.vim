set nocompatible
set encoding=utf-8
set runtimepath^=.
filetype plugin on
runtime plugin/svls.vim
edit examples/top.sv
call assert_equal('svls#complete', &omnifunc)
function! Check(prefix, expected, ...)
  call setline(14, a:prefix . ' ')
  call cursor(14, strlen(a:prefix) + 1)
  let start = svls#complete(1, '')
  let items = svls#complete(0, strpart(a:prefix, start))
  call assert_true(index(map(items, {_, v -> v.word}), a:expected) >= 0, a:prefix)
  if a:0
    call assert_equal(-1, index(items, a:1), a:prefix)
  endif
endfunction
call Check('  alw', 'always_ff')
call Check('  $dis', '$display')
call Check('  `if', '`ifdef else …')
call Check('  `ifdef FEATURE logic opt_sim; `else logic opt_hw; `endif opt_', 'opt_hw', 'opt_sim')
call Check('  conditional_bus dev(); dev.', 'hw_valid', 'trace_valid')
let s:branch = '  `ifdef FEATURE logic opt_sim; `else logic opt_hw; `endif opt_'
SVLSConditional off
call Check('  conditional_bus dev(); dev.', 'trace_valid')
call Check(s:branch, 'opt_sim')
SVLSConditionalFile on
call Check(s:branch, 'opt_hw', 'opt_sim')
call Check('  conditional_bus dev(); dev.', 'sim_valid')
SVLSConditionalFile reset
call Check(s:branch, 'opt_sim')
SVLSConditional reset
call Check(s:branch, 'opt_hw', 'opt_sim')
call Check('  counter_pkg::I', 'IDLE')
call Check('  /* 中文😀 */ u_counter.co', 'count')
call Check('  counter dut (.rs', 'rst_n')
call Check('  packet_pkg::packet_t pkts[4]; pkts[i].hdr.va', 'valid')
call Check('  struct packed {logic full;} flags; flags.', 'full')
call Check("  packet_pkg::packet_t p; p = '{hdr: '0, da", 'data: ')
set completeopt=menu,menuone
call setline(14, '  u_counter.co')
call feedkeys("14GA\<C-X>\<C-O>\<Esc>", 'xt')
call assert_equal('  u_counter.count', getline(14))
call setline(14, '  $dis')
call feedkeys("14GA\<C-X>\<C-O>\<Esc>", 'xt')
call assert_equal('  $display', getline(14))
if len(v:errors)
  echomsg string(v:errors)
  cquit
endif
qa!
