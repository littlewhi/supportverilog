module conditional_bus (
    input logic clk,
`ifdef TRACE
    output logic trace_valid
`elsif SIM
    output logic sim_valid
`else
    output logic hw_valid
`endif
);
endmodule

module conditional_demo;
  conditional_bus dut();
  // Try completing dut. here on a new line.
endmodule
