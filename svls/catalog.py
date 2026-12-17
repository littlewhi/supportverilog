"""Static completion data. Snippets are offered alongside plain keywords."""

KEYWORDS = frozenset("""
accept_on alias always always_comb always_ff always_latch and assert assign
assume automatic before begin bind bins binsof bit break buf bufif0 bufif1
byte case casex casez cell chandle checker class clocking cmos config const
constraint context continue cover covergroup coverpoint cross deassign default
defparam design disable dist do edge else end endcase endchecker endclass
endclocking endconfig endfunction endgenerate endgroup endinterface endmodule
endpackage endprimitive endprogram endproperty endspecify endsequence endtable
endtask enum event eventually expect export extends extern final first_match
for force foreach forever fork forkjoin function generate genvar global highz0
highz1 if iff ifnone ignore_bins illegal_bins implements implies import incdir
include initial inout input inside instance int integer interconnect interface
intersect join join_any join_none large let liblist library local localparam
logic longint macromodule matches medium modport module nand negedge nettype new
nexttime nmos nor noshowcancelled not notif0 notif1 null or output package
packed parameter pmos posedge primitive priority program property protected
pull0 pull1 pulldown pullup pulsestyle_ondetect pulsestyle_onevent pure
rand randc randcase randsequence rcmos real realtime ref reg reject_on release
repeat restrict return rnmos rpmos rtran rtranif0 rtranif1 s_always
s_eventually s_nexttime s_until s_until_with scalared sequence shortint
shortreal showcancelled signed small solve specify specparam static string
strong strong0 strong1 struct super supply0 supply1 sync_accept_on
sync_reject_on table tagged task this throughout time timeprecision timeunit
tran tranif0 tranif1 tri tri0 tri1 triand trior trireg type typedef union
unique unique0 unsigned until until_with untyped use uwire var vectored
virtual void wait wait_order wand weak weak0 weak1 while wildcard wire with
within wor xnor xor
""".split())

SYSTEM = """
$display $write $strobe $monitor $monitoron $monitoroff $sformat $sformatf
$finish $stop $exit $fatal $error $warning $info $time $stime $realtime
$timeformat $printtimescale $random $urandom $urandom_range $clog2 $bits
$signed $unsigned $cast $typename $size $left $right $low $high $increment
$dimensions $unpacked_dimensions $countbits $countones $onehot $onehot0
$isunknown $rose $fell $stable $changed $past $sampled
$test$plusargs $value$plusargs $fopen $fclose $fdisplay
$fwrite $fstrobe $fmonitor $fscanf $sscanf $fgets $fgetc $ungetc $fread
$feof $ferror $fflush $ftell $fseek $rewind $readmemh $readmemb $writememh
$writememb $dumpfile $dumpvars $dumpall $dumpon $dumpoff $dumplimit $dumpflush
$itor $rtoi $realtobits $bitstoreal $shortrealtobits $bitstoshortreal
$ln $log10 $exp $sqrt $pow $floor $ceil $sin $cos $tan $hypot $atan2
$asserton $assertoff $assertkill $root $unit
""".split()

DIRECTIVES = """
define undef undefineall include ifdef ifndef elsif else endif timescale
default_nettype resetall line pragma begin_keywords end_keywords
celldefine endcelldefine unconnected_drive nounconnected_drive __FILE__ __LINE__
""".split()

CONDITIONAL_SNIPPETS = {
    "`ifdef": "`ifdef ${1:DEBUG}\n\t$0\n`endif",
    "`ifndef": "`ifndef ${1:DEBUG}\n\t$0\n`endif",
    "`ifdef else": "`ifdef ${1:DEBUG}\n\t${2}\n`else\n\t$0\n`endif",
    "`ifndef guard": "`ifndef ${1:HEADER_SVH}\n`define $1\n\n$0\n\n`endif",
}

SNIPPETS = {
    "module": "module ${1:name} (\n\tinput logic ${2:clk}\n);\n\t$0\nendmodule",
    "interface": "interface ${1:name};\n\t$0\nendinterface",
    "package": "package ${1:name};\n\t$0\nendpackage",
    "class": "class ${1:name};\n\t$0\nendclass",
    "function": "function automatic ${1:void} ${2:name}(${3});\n\t$0\nendfunction",
    "task": "task automatic ${1:name}(${2});\n\t$0\nendtask",
    "always_ff": "always_ff @(posedge ${1:clk}) begin\n\t$0\nend",
    "always_ff async reset": (
        "always_ff @(posedge ${1:clk} or negedge ${2:rst_n}) begin\n"
        "\tif (!$2) begin\n\t\t${3:q} <= ${4:'0};\n"
        "\tend else begin\n\t\t$3 <= ${5:d};\n\tend\nend$0"
    ),
    "always_comb": "always_comb begin\n\t$0\nend",
    "always_latch": "always_latch begin\n\t$0\nend",
    "initial": "initial begin\n\t$0\nend",
    "begin": "begin\n\t$0\nend",
    "if": "if (${1:condition}) begin\n\t$0\nend",
    "if else": "if (${1:condition}) begin\n\t${2}\nend else begin\n\t$0\nend",
    "assign": "assign ${1:out_data} = ${2:in_data};$0",
    "parameter": "parameter ${1:int} ${2:WIDTH} = ${3:8};$0",
    "localparam": "localparam ${1:int} ${2:DEPTH} = ${3:16};$0",
    "case": "case (${1:expr})\n\t${2:value}: $0\n\tdefault: ;\nendcase",
    "for": "for (int ${1:i} = 0; $1 < ${2:N}; $1++) begin\n\t$0\nend",
    "foreach": "foreach (${1:arr}[${2:i}]) begin\n\t$0\nend",
    "generate": "generate\n\t$0\nendgenerate",
    "generate for": (
        "generate\n\tfor (genvar ${1:i} = 0; $1 < ${2:N}; $1++) begin : ${3:gen_block}\n"
        "\t\t$0\n\tend\nendgenerate"
    ),
    "property": "property ${1:name};\n\t@(posedge ${2:clk}) ${3:req} |=> ${4:ack};\nendproperty$0",
    "sequence": "sequence ${1:name};\n\t${2:req} ##1 ${3:ack};\nendsequence$0",
    "assert": "assert property (@(posedge ${1:clk}) ${2:req} |=> ${3:ack});$0",
    "typedef enum": "typedef enum logic [${1:1}:0] { ${2:IDLE, RUN} } ${3:state_t};$0",
    "typedef struct": "typedef struct packed {\n\t${1:logic valid;}\n} ${2:data_t};$0",
    "struct": "struct {\n\t${1:logic valid;}\n} ${2:packet};$0",
    "struct packed": "struct packed {\n\t${1:logic valid;}\n\tlogic [${2:7}:0] ${3:data};\n} ${4:packet};$0",
}
