package packet_pkg;
  typedef struct packed {
    logic [3:0] tag;
    logic       valid;
  } header_t;

  typedef struct packed {
    header_t     hdr;
    logic [31:0] data;
  } packet_t;
endpackage

module packet_demo;
  packet_pkg::packet_t pkts [4];
  initial begin
    pkts[0] = '{hdr: '0, data: 32'h1234};
    pkts[0].hdr.valid = 1'b1;
    $display("tag=%0d", pkts[0].hdr.tag);
  end
endmodule
