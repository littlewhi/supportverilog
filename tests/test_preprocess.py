from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from svls.completion import complete
from svls.index import Document
from svls.server import Workspace


def position(text):
    return {"line": text.count("\n"),
            "character": len(text.split("\n")[-1].encode("utf-16-le")) // 2}


def labels(source, defines=()):
    before, _, after = source.partition("|")
    doc = Document(before + after, defines)
    return {item["label"] for item in complete(doc, position(before), [doc])}


class ConditionalTests(unittest.TestCase):
    def test_nested_and_first_match(self):
        text = """`ifdef OUTER
        `ifndef OFF
            int sel_first;
        `elsif INNER
            int sel_second;
        `else
            int sel_last;
        `endif
        `elsif FALLBACK
            int sel_fallback;
        `else
            int sel_default;
        `endif
        sel_"""
        for defines, name in [
            ([], "default"), (["FALLBACK", "INNER"], "fallback"),
            (["OUTER", "INNER", "FALLBACK"], "first"),
            (["OUTER", "OFF", "INNER"], "second"), (["OUTER", "OFF"], "last"),
        ]:
            with self.subTest(defines=defines):
                self.assertEqual(labels(text, defines), {"sel_" + name})

    def test_define_undef_and_inactive_directives(self):
        text = """`define ZERO 0
        `ifdef MISSING
            `define WRONG
            `undef ZERO
            `include "missing.svh"
        `endif
        `ifdef ZERO logic out_a; `endif
        `undef ZERO
        `ifdef ZERO logic out_b; `endif
        `ifdef WRONG logic out_c; `endif
        `define LOCAL
        `undefineall
        `ifdef LOCAL logic out_d; `endif
        `ifdef PROJECT logic out_e; `endif
        out_"""
        self.assertEqual(labels(text, ["PROJECT"]), {"out_a", "out_e"})

    def test_define_continuations_and_comments(self):
        text = """// `define BAD
        /* `ifdef BAD
        `define BAD */
        initial $display("`define BAD");
        `define FUN(x) x \\
            `define BAD
        `ifdef BAD logic item_bad; `else logic item_ok; `endif
        item_"""
        for sep in ("\n", "\r\n"):
            self.assertEqual(labels(text.replace("\n", sep)), {"item_ok"})

    def test_incomplete_and_disabled_regions(self):
        self.assertFalse(labels("`ifdef OFF\nalw|\n`endif"))
        self.assertFalse(labels("`ifdef OFF\nalw"))
        self.assertIn("`endif", labels("`ifdef OFF\n`end"))
        self.assertIn("always_comb", labels("`ifndef OFF\nalw"))
        self.assertIn("always_comb", labels("`endif\nalw"))
        self.assertEqual(labels("`ifdef OFF\nmodule broken ( {\n`endif\nint live; liv"), {"live"})

    def test_macro_completion_is_position_sensitive(self):
        src = "`define FAST 0\n"
        self.assertIn("`FAST", labels(src + "`FA|\n`undef FAST"))
        self.assertNotIn("`FAST", labels(src + "`undef FAST\n`FA"))
        self.assertNotIn("`FAST", labels("`FA|\n" + src))
        self.assertEqual(labels(src + "`ifdef FA"), {"FAST"})
        self.assertEqual(labels("`ifdef OFF\n`elsif DE", ["DEBUG"]), {"DEBUG"})

    def test_active_ports_and_struct_fields(self):
        src = """module child(input logic clk,
        `ifdef TRACE output logic trace_out `else output logic data_out `endif
        ); endmodule
        typedef struct packed {
          `ifdef TRACE logic trace_id; `else logic [7:0] data; `endif
        } msg_t;
        module top; msg_t msg; """
        self.assertEqual(labels(src + "child u (."), {"clk", "data_out"})
        self.assertEqual(labels(src + "child u (.", ["TRACE"]), {"clk", "trace_out"})
        self.assertEqual(labels(src + "msg."), {"data"})
        self.assertEqual(labels(src + "msg.", ["TRACE"]), {"trace_id"})


class ProjectTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.top = self.root / "tb/top.sv"
        self.header = self.root / "include/flags.svh"
        self.rtl = self.root / "rtl/device.sv"
        for path in (self.top, self.header, self.rtl):
            path.parent.mkdir()
        self.ws = Workspace()

    def config(self, *defines, **settings):
        (self.root / ".svls.json").write_text(json.dumps({
            "defines": list(defines), "includeDirs": ["include"], **settings
        }), encoding="utf8")

    def query(self, text=None):
        if text is not None:
            self.ws.update(self.top, [{"text": text}])
        items = self.ws.completion(self.top, position(self.ws.open[self.top]), True)
        return {item["label"]: item for item in items}

    def test_config_reload_and_no_global_define_leak(self):
        self.header.write_text("`define TRACE 1\n", encoding="utf8")
        self.rtl.write_text("module device(`ifdef TRACE input debug_in `else input data_in `endif); endmodule")
        self.ws.scan(self.root)
        self.assertEqual(set(self.query("device dut (.")), {"data_in"})
        self.config("TRACE=0")
        self.assertEqual(set(self.query()), {"debug_in"})
        self.assertIn(".debug_in(", self.query("dev")["device instance …"]["insertText"])
        self.config()
        self.assertEqual(set(self.query("device dut (.")), {"data_in"})

    def test_global_and_exact_file_switches_reload(self):
        ports = "(input clk, `ifdef SIM output sim_out `elsif TRACE output trace_out `else output hw_out `endif); endmodule"
        self.rtl.write_text("module device" + ports)
        self.top.with_name("device.sv").write_text("module other" + ports)
        self.ws.scan(self.root)
        self.assertEqual(set(self.query("device dut (.")), {"clk", "hw_out"})
        all_ports = {"clk", "sim_out", "trace_out", "hw_out"}
        self.config("SIM", conditionalCompilation=False)
        self.assertEqual(set(self.query()), all_ports)
        snippet = self.query("dev")["device instance …"]["insertText"]
        for port in all_ports:
            self.assertIn("." + port + "(", snippet)
        self.config("SIM", conditionalCompilation=False, conditionalCompilationFiles={"rtl/device.sv": True})
        self.assertEqual(set(self.query("device dut (.")), {"clk", "sim_out"})
        self.assertEqual(set(self.query("other dut (.")), all_ports)
        self.config("SIM", conditionalCompilationFiles={"rtl\\device.sv": False})
        self.assertEqual(set(self.query("device dut (.")), all_ports)
        self.assertEqual(set(self.query("other dut (.")), {"clk", "sim_out"})
        (self.root / ".svls.json").unlink()
        self.assertEqual(set(self.query()), {"clk", "hw_out"})

    def test_header_switch_applies_at_include_site(self):
        self.header.write_text("`ifdef SIM int opt_sim; `else int opt_hw; `endif")
        self.config(conditionalCompilationFiles={"include/flags.svh": False})
        self.ws.scan(self.root)
        src = '`include "flags.svh"\n`ifdef SIM int opt_test; `endif\nopt_'
        self.assertEqual(set(self.query(src)), {"opt_hw", "opt_sim"})
        self.ws.conditional(self.header, "file", "on")
        self.assertEqual(set(self.query()), {"opt_hw"})
        self.ws.conditional(self.top, "file", "off")
        self.assertEqual(set(self.query()), {"opt_hw", "opt_test"})
        self.ws.conditional(self.header, "file", "reset")
        self.assertEqual(set(self.query()), {"opt_hw", "opt_sim", "opt_test"})

    def test_session_settings_and_inactive_cursor(self):
        self.config()
        self.ws.scan(self.root)
        src = "`ifdef MISSING\n`ifndef SUB\nalw"
        self.assertFalse(self.query(src))
        self.ws.conditional(self.top, "project", "off")
        self.assertIn("always_ff", self.query())
        state = self.ws.conditional(self.top, "file", "toggle")
        self.assertEqual(state, {"project": False, "file": True, "overridden": True})
        self.assertFalse(self.query())
        self.ws.conditional(self.top, "file", "reset")
        self.assertIn("always_ff", self.query())
        state = self.ws.conditional(self.top, "project", "reset")
        self.assertEqual(state, {"project": True, "file": True, "overridden": False})
        self.assertFalse(self.query())
        self.assertNotIn("conditionalCompilation", (self.root / ".svls.json").read_text())

    def test_invalid_switch_preserves_previous_configuration(self):
        self.config(conditionalCompilation=False)
        self.ws.scan(self.root)
        self.assertIn("always_ff", self.query("`ifdef OFF\nalw"))
        for bad in [{"conditionalCompilation": "false"}, {"conditionalCompilationFiles": {"../other.sv": 1}}]:
            self.config(**bad)
            with redirect_stderr(StringIO()):
                self.assertIn("always_ff", self.query())

    def test_unfiltered_fields_nested_branches_and_comments(self):
        self.config(conditionalCompilation=False)
        self.ws.scan(self.root)
        text = """typedef struct packed {
          `ifdef DEBUG
            logic dbg;
            `ifdef DETAIL logic [7:0] count; `endif
          `else
            logic fast;
          `endif
        } status_t;
        status_t state;
        /* 中文 😀 */ state."""
        items = self.query(text)
        self.assertEqual(set(items), {"dbg", "count", "fast"})
        self.assertEqual(items["count"]["textEdit"]["range"]["start"], position(text))
        self.assertFalse(self.query(text + "fast; // alw"))

    def test_nested_unsaved_include_and_close(self):
        self.config()
        self.rtl.write_text('`include "flags.svh"\nmodule device(`ifdef SIM input sim_in `else input hw_in `endif); endmodule')
        self.header.write_text('`include "inner.vh"\n')
        inner = self.header.with_name("inner.vh")
        inner.write_text("`define SIM\n")
        self.ws.scan(self.root)
        self.assertEqual(set(self.query("device dut (.")), {"sim_in"})
        self.ws.update(inner, [{"text": "`undef SIM\n"}])
        self.assertEqual(set(self.query()), {"hw_in"})
        self.ws.open.pop(inner)
        self.ws.read(inner)
        self.assertEqual(set(self.query()), {"sim_in"})

    def test_inactive_include_does_not_leak_standalone_header(self):
        self.config()
        self.header.write_text("typedef struct {int field_a;} gated_t;\n`define GATED_MACRO\n")
        self.ws.scan(self.root)
        src = '`ifdef USE_FLAGS\n`include "flags.svh"\n`endif\n'
        self.assertNotIn("gated_t", self.query(src + "gated_"))
        self.assertNotIn("`GATED_MACRO", self.query(src + "`GATED"))
        self.config("USE_FLAGS")
        self.assertIn("`GATED_MACRO", self.query())
        self.assertIn("gated_t", self.query(src + "gated_"))

    def test_header_scope_guards_cycles_and_offsets(self):
        self.config()
        self.header.write_text("""`ifndef FLAGS_SVH
`define FLAGS_SVH
`include "flags.svh"
typedef struct packed {
`ifdef SPECIAL logic selected; `else logic fallback; `endif
} item_t;
`endif
""")
        self.ws.scan(self.root)
        src = 'module top;\r\n`define SPECIAL\r\n`include "flags.svh"\r\n`include "flags.svh"\r\nitem_t v; /* 😀 */ v.'
        result = self.query(src)
        self.assertEqual(set(result), {"selected"})
        self.assertEqual(result["selected"]["textEdit"]["range"]["start"], position(src))
        self.assertFalse(self.query(src + " // alw"))
        self.assertIn("`FLAGS_SVH", self.query(src + "selected;\n`FL"))

    def test_missing_then_created_and_external_include(self):
        self.config()
        self.ws.scan(self.root)
        text = '`include "flags.svh"\n`ifdef SIM int chosen_sim; `else int chosen_hw; `endif\nchosen_'
        self.assertEqual(set(self.query(text)), {"chosen_hw"})
        self.header.write_text("`define SIM\n")
        self.ws.read(self.header)
        self.assertEqual(set(self.query()), {"chosen_sim"})
        with tempfile.TemporaryDirectory(dir=self.root.parent) as other:
            outside = Path(other) / "outside.svh"
            outside.write_text("`define SIM\n")
            self.assertEqual(set(self.query(text.replace("flags.svh", "../../" + outside.parent.name + "/outside.svh"))),
                             {"chosen_hw"})


if __name__ == "__main__":
    unittest.main()
