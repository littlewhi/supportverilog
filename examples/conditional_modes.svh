// Include twice in one compilation unit to exercise the guard.
`ifndef SVLS_DEMO_MODES_SVH
`define SVLS_DEMO_MODES_SVH
  `ifdef FPGA
    `ifndef SMALL
      `define SVLS_DEMO_FAST
    `endif
  `endif
`endif
