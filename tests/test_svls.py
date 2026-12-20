import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from svls.completion import complete
from svls.index import Document
from svls.server import Workspace, local_path, receive, send

ROOT = Path(__file__).resolve().parents[1]
LIB = """
`define BUS_WIDTH 8
package defs;
    typedef enum logic {IDLE, BUSY} state_t;
    typedef struct packed { logic valid; logic [7:0] payload; } packet_t;
    function int plus_one(input int n); return n+1; endfunction
endpackage
interface bus_if; logic request, grant; endinterface
module fifo #(parameter int WIDTH=8, DEPTH=16)
    (input logic clk, rst_n, output logic [WIDTH-1:0] data);
    wire ready;
    localparam int MASK = 1;
endmodule
"""


def position(text):
    return {"line": text.count("\n"),
            "character": len(text.split("\n")[-1].encode("utf-16-le")) // 2}


def options(text, snippets=False):
    doc = Document(text)
    items = complete(doc, position(text), [Document(LIB), doc], snippets)
    return {item["label"]: item for item in items}


class CompletionTests(unittest.TestCase):
    def test_instance_template(self):
        item = options("fif", True)["fifo instance …"]
        self.assertIn("fifo ${1:u_fifo}", item["insertText"])
        self.assertIn(".clk(${2:clk})", item["insertText"])
        self.assertIn(".data(${4:data})", item["insertText"])
        self.assertNotIn("ready", item["insertText"])
        self.assertNotIn("fifo instance …", options("fif"))

    def test_vscode_encoded_drive(self):
        self.assertEqual(local_path("file:///c%3A/test%20dir/core.sv"),
                         local_path("file:///c:/test%20dir/core.sv"))

    def test_snippet_capability(self):
        self.assertIn("always_comb", options("alw"))
        self.assertNotIn("always_ff …", options("alw"))
        item = options("always_f", True)["always_ff …"]
        self.assertEqual(item["insertTextFormat"], 2)
        self.assertIn("posedge ${1:clk}", item["textEdit"]["newText"])

    def test_system_and_macro_prefixes(self):
        for prefix, name in [("$dis", "$display"), ("$cl", "$clog2"),
                             ("`if", "`ifdef"), ("`BU", "`BUS_WIDTH")]:
            with self.subTest(prefix=prefix):
                item = options(prefix)[name]
                self.assertEqual(item["textEdit"]["range"]["start"]["character"], 0)
                self.assertEqual(item["insertText"], name)

    def test_ignored_regions(self):
        for source in ["// alw", "/* alw", 'initial $display("alw', '/*\nfoo']:
            self.assertFalse(options(source))
        self.assertIn("always_ff", options('/* alw */ alw'))
        self.assertNotIn("ghost", options('// logic ghost;\ngh'))

    def test_scopes(self):
        source = "module a; logic secret; endmodule\nmodule b; logic [7:0] sum, second; "
        self.assertEqual(set(options(source + "se")) & {"secret", "second"}, {"second"})
        self.assertIn("sum", options(source + "su"))
        self.assertIn("plus_one", options("import defs::*; plu"))
        self.assertNotIn("plus_one", options("import defs::state_t; plu"))
        self.assertIn("BUSY", options("defs::B"))

    def test_member_types(self):
        self.assertEqual(set(options("defs::packet_t pkt; pkt.")), {"payload", "valid"})
        self.assertEqual(set(options("import defs::*; packet_t pkt; pkt.")), {"payload", "valid"})
        self.assertEqual(set(options("bus_if bus(); bus.")), {"request", "grant"})
        self.assertEqual(set(options("fifo #(.WIDTH(4)) dut(); dut.re")), {"ready"})
        self.assertEqual(set(options("class C; int value; endclass C obj; obj.v")), {"value"})

    def test_struct_fields_and_arrays(self):
        fields = options("defs::packet_t packets[4]; packets[index[i+1]].")
        self.assertEqual(set(fields), {"valid", "payload"})
        self.assertEqual(fields["payload"]["detail"], "logic [7:0]")
        self.assertEqual(fields["payload"]["kind"], 5)
        src = "struct packed { logic v; struct packed { int x, y; } pos; } a, b;"
        self.assertEqual(set(options(src + " a.")), {"v", "pos"})
        self.assertEqual(set(options(src + " b.pos.")), {"x", "y"})
        self.assertNotIn("pos", options(src + " po"))

    def test_struct_alias_package_and_port(self):
        src = """package net_pkg;
            typedef struct packed {logic [3:0] tag;} hdr_t;
            typedef struct packed {hdr_t hdr; logic valid;} frame_t;
            typedef frame_t frames_t [4];
        endpackage
        module receiver(input net_pkg::frames_t frames);
        """
        self.assertEqual(set(options(src + "frames[i].hdr.")), {"tag"})
        self.assertEqual(set(options(src + "frames[i].")), {"hdr", "valid"})
        self.assertFalse(options("typedef b_t a_t; typedef a_t b_t; a_t a; a."))

    def test_struct_patterns_and_snippets(self):
        src = "defs::packet_t pkt; pkt = '{"
        self.assertEqual(set(options(src)), {"payload", "valid"})
        items = options(src + "valid: f(1, 2), pa")
        self.assertEqual(items["payload"]["insertText"], "payload: ")
        self.assertNotIn("valid", options(src + "valid: 1, "))
        self.assertIn("struct packed …", options("str", True))
        self.assertIn("typedef struct …", options("typ", True))
        self.assertNotIn("struct packed …", options("str"))

    def test_named_connections(self):
        self.assertEqual(set(options("fifo #(.")), {"WIDTH", "DEPTH"})
        self.assertEqual(set(options("fifo #(.WIDTH(2), .")), {"DEPTH"})
        self.assertEqual(set(options("fifo #(.WIDTH(2)) u(.clk(f(a,b)), .")), {"data", "rst_n"})
        self.assertEqual(set(options("fifo u(.rs")), {"rst_n"})

    def test_utf16_edits(self):
        prefix = "// 中文\r\n/* 😀 */ "
        item = options(prefix + "alw")["always_ff"]
        self.assertEqual(item["textEdit"]["range"]["start"], position(prefix))
        self.assertEqual(item["textEdit"]["range"]["end"], position(prefix + "alw"))

    def test_incremental_change(self):
        workspace = Workspace()
        prefix = "/* 😀 */ "
        workspace.update("test", [{"text": prefix + "alw"}])
        workspace.update("test", [{"range": {"start": position(prefix),
                                             "end": position(prefix + "alw")}, "text": "$dis"}])
        self.assertEqual(workspace.open["test"], prefix + "$dis")

    def test_unsaved_dependency_and_close(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "lib.svh")
            path.write_text("package p; int saved; endpackage", encoding="utf8")
            workspace = Workspace()
            workspace.scan(Path(tmp))
            workspace.update("test", [{"text": "p::"}])

            def names():
                return [i["label"] for i in workspace.completion("test", position("p::"), False)]

            self.assertEqual(names(), ["saved"])
            workspace.update(path, [{"text": "package p; int unsaved; endpackage"}])
            self.assertEqual(names(), ["unsaved"])
            workspace.open.pop(path)
            workspace.read(path)
            self.assertEqual(names(), ["saved"])


class ProtocolTests(unittest.TestCase):
    def test_stdio_session(self):
        data = io.BytesIO()
        doc = {"uri": "untitled:top.sv"}
        text = "/* 中文😀 */ $dis"
        messages = [
            ("initialize", {"capabilities": {"workspace": {"semanticTokens": {"refreshSupport": True}}}}, 0),
            ("initialized", {}, None),
            ("textDocument/didOpen", {"textDocument": dict(doc, text="")}, None),
            ("textDocument/didChange", {"textDocument": doc, "contentChanges": [{"text": text}]}, None),
            ("textDocument/completion", {"textDocument": doc, "position": position(text)}, "c"),
            ("textDocument/semanticTokens/full", {"textDocument": doc}, "tokens"),
            ("svls/conditionalCompilation", {"uri": doc["uri"], "scope": "file", "action": "off"}, "toggle"),
            ("textDocument/didClose", {"textDocument": doc}, None),
            ("unknown", {}, 2), ("shutdown", {}, 3), ("exit", {}, None),
        ]
        for method, params, req_id in messages:
            msg = {"jsonrpc": "2.0", "method": method, "params": params}
            if req_id is not None:
                msg["id"] = req_id
            send(data, msg)
        result = subprocess.run([sys.executable, str(ROOT / "svls.py")],
                                input=data.getvalue(), capture_output=True, timeout=5, check=True)
        self.assertFalse(result.stderr)
        out = io.BytesIO(result.stdout)
        caps = receive(out)["result"]["capabilities"]
        self.assertIn("completionProvider", caps)
        self.assertTrue(caps["semanticTokensProvider"]["full"])
        self.assertEqual(receive(out)["params"], {"uri": doc["uri"], "diagnostics": []})
        reply = receive(out)
        self.assertEqual(reply["id"], "c")
        self.assertEqual(reply["result"][0]["label"], "$display")
        tokens = receive(out)
        self.assertEqual(tokens["id"], "tokens")
        self.assertEqual(len(tokens["result"]["data"]), 10)
        self.assertEqual(receive(out)["method"], "workspace/semanticTokens/refresh")
        self.assertFalse(receive(out)["result"]["file"])
        self.assertEqual(receive(out)["error"]["code"], -32601)
        self.assertIsNone(receive(out)["result"])
        self.assertIsNone(receive(out))


if __name__ == "__main__":
    unittest.main()
