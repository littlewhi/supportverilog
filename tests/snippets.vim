set nocompatible encoding=utf-8
set runtimepath^=.
filetype plugin on
runtime plugin/svls.vim
edit examples/top.sv
setlocal expandtab shiftwidth=2 completeopt=menu,menuone,noselect
inoremap <buffer> <Tab> OLD_TAB

function! s:accept(prefix, label, keys) abort
  call setline(14, '  ' . a:prefix . ' ')
  call cursor(14, strlen(getline(14)))
  let start = svls#complete(1, '')
  let names = map(svls#complete(0, a:prefix), {_, item -> item.abbr})
  let idx = index(names, a:label)
  call assert_true(idx >= 0, string(names))
  call setline(14, '  ' . a:prefix)
  let keys = "14GA\<C-X>\<C-O>" . repeat("\<C-N>", idx+1) . "\<C-Y>"
  call feedkeys(keys . a:keys . "\<Esc>", 'xt')
  call assert_equal('OLD_TAB', maparg('<Tab>', 'i'))
  call assert_false(exists('b:svls_snippet'))
endfunction

call s:accept('`if', '`ifndef guard …', "FIFO_SVH\<Tab>logic ready;")
call assert_equal(['  `ifndef FIFO_SVH', '  `define FIFO_SVH', '  ', '  logic ready;', '  ', '  `endif'], getline(14, 19))
call s:accept('typ', 'typedef struct …', "logic ready;\<Tab>packet_t\<Tab>")
call assert_equal(['  typedef struct packed {', '    logic ready;', '  } packet_t;'], getline(14, 16))

call s:accept('always_f', 'always_ff …', "sys_clk\<Tab>q <= d;")
call assert_equal(['  always_ff @(posedge sys_clk) begin', '    q <= d;', '  end'], getline(14, 16))

call s:accept('for', 'for …', "idx\<Tab>DEPTH\<Tab>work();")
call assert_equal(['  for (int idx = 0; idx < DEPTH; idx++) begin', '    work();', '  end'], getline(14, 16))

call s:accept('assign', 'assign …', "dest\<Tab>source\<S-Tab>result\<Tab>\<Tab>")
call assert_equal('  assign result = source;', getline(14))

call s:accept('always_f', 'always_ff async reset …', "clk_i\<Tab>reset_n\<Tab>out_q\<Tab>\<Tab>in_d\<Tab>")
call assert_equal(['  always_ff @(posedge clk_i or negedge reset_n) begin',
      \ '    if (!reset_n) begin', "      out_q <= '0;", '    end else begin',
      \ '      out_q <= in_d;', '    end', '  end'], getline(14, 20))

call s:accept('coun', 'counter instance …', "u_test\<Tab>clk_i\<Tab>\<Tab>\<Tab>")
call assert_equal(['  counter u_test (', '    .clk(clk_i),', '    .rst_n(rst_n),',
      \ '    .count(count)', '  );'], getline(14, 18))

call s:accept('always_c', 'always_comb …', 'a = b;')
call assert_equal(['  always_comb begin', '    a = b;', '  end'], getline(14, 16))

call s:accept('mod', 'module …', '')
call assert_equal('  module name (', getline(14))
call setline(14, '  always_f')
call feedkeys("14GA\<C-X>\<C-O>\<C-N>\<C-N>\<C-E>\<Esc>", 'xt')
call assert_equal('  always_f', getline(14))
call assert_false(exists('b:svls_snippet'))

if len(v:errors)
  echomsg string(v:errors)
  cquit
endif
echomsg 'SVLS Vim snippet tests passed'
qa!
