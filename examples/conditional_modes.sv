`include "conditional_modes.svh"

module conditional_modes (
    input logic clk,
`ifdef SIM
  `ifdef TRACE
    output logic wave_valid
  `else
    output logic sim_valid
  `endif
`elsif SVLS_DEMO_FAST
    output logic fast_valid
`elsif FPGA
    output logic small_valid
`else
    output logic generic_valid
`endif
);
  typedef struct packed {
    logic valid;
  `ifdef TRACE
    logic [7:0] trace_id;
  `else
    logic [3:0] channel;
  `endif
  } sample_t;

  sample_t sample;
  // Try sample. here to compare the fields with and without TRACE.
endmodule

module modes_tb;
  conditional_modes dut();
  // Try dut. here. With SIM and TRACE, the selected output is wave_valid.
endmodule
