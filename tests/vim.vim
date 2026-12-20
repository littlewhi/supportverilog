set nocompatible
set encoding=utf-8
set runtimepath^=.
filetype plugin on
runtime plugin/svls.vim
edit examples/top.sv
call assert_equal('svls#complete', &omnifunc)
function! AwaitProperty(kind, col)
  for attempt in range(100)
    for prop in prop_list(14)
      if prop.type ==# 'svls_' . a:kind && prop.col == a:col
        return
      endif
    endfor
    sleep 20m
  endfor
  call assert_report('Missing ' . a:kind . ' at ' . a:col . ': ' . string(prop_list(14)))
endfunction
let s:lead = '/* 中😀 */ `ifdef MISSING'
call setline(14, s:lead . ' logic opt_sim; `else logic opt_hw; `endif')
SVLSConditionalFile on
call AwaitProperty('inactive', strlen(s:lead) + 1)
SVLSConditionalFile off
call AwaitProperty('type', strlen(s:lead) + 2)
call assert_false(index(map(prop_list(14), {_, p -> p.type}), 'svls_inactive') >= 0)
SVLSConditionalFile reset
call AwaitProperty('inactive', strlen(s:lead) + 1)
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
call setline(14, '  logic loop_a; assign loop_a = ~loop_a;')
SVLSDiagnosticsFile on
for attempt in range(100)
  if !empty(filter(copy(get(b:, 'svls_problems', [])), {_, d -> d.text =~# 'combinational loop'}))
    break
  endif
  sleep 20m
endfor
call assert_match('combinational loop', string(get(b:, 'svls_problems', [])))
call AwaitProperty('problem', match(getline(14), 'loop_a =') + 1)
SVLSDiagnosticsFile off
sleep 100m
call assert_equal([], get(b:, 'svls_problems', []))
if !empty($SVLS_TEST_YOSYS)
  SVLSTiming timing_top
  for attempt in range(750)
    if exists('b:svls_rows')
      break
    endif
    sleep 20m
  endfor
  call assert_true(exists('b:svls_rows'), 'missing timing report')
  if exists('b:svls_rows')
    call assert_true(search('timing_top\.u_add') > 0)
    call svls#timing_jump()
    call assert_equal('timing_leaf.sv', expand('%:t'))
    call assert_equal(5, line('.'))
    SVLSResources timing_top
    for attempt in range(1500)
      if exists('b:svls_rows')
        break
      endif
      sleep 20m
    endfor
    call assert_true(exists('b:svls_rows'), 'missing resource report')
    if exists('b:svls_rows')
      call assert_true(search('Xilinx 7') > 0 && search('SKY130 HD') > 0)
      call assert_true(search('timing_top\.u_add') > 0)
      call svls#timing_jump()
      call assert_equal('timing_top.sv', expand('%:t'))
      call assert_equal(8, line('.'))
    endif
  endif
endif
if len(v:errors)
  echomsg string(v:errors)
  cquit
endif
qa!
