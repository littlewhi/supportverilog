module top;
  import counter_pkg::*;
  logic clk, rst_n;
  logic [7:0] count;
  state_t state;

  counter #(.WIDTH(8)) u_counter (
    .clk(clk),
    .rst_n(rst_n),
    .count(count)
  );

  initial begin
    state = IDLE;
    $display("count=%0d", u_counter.count);
  end
endmodule
