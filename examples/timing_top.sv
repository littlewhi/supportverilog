module timing_top (
    input  logic       clk,
    input  logic [7:0] a, b, c,
    input  logic [2:0] shift,
    output logic [7:0] result
);
    logic [7:0] sum, product;
    timing_leaf u_add (.a(a), .b(b), .sum(sum));
    assign product = sum * c;
    always_ff @(posedge clk)
        result <= product >> shift;
endmodule
