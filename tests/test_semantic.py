"""Check physical token ranges and branch selection independently of the parser."""

from itertools import product
import json
from pathlib import Path
import tempfile
import unittest

from svls.index import Document
from svls.semantic import LEGEND, semantic_tokens
from svls.server import Workspace


def decode(text, result):
    """Validate every LSP position, including surrogate pairs, before inspecting it."""
    lines = [s.removesuffix("\r").encode("utf-16-le") for s in text.split("\n")]
    data = result["data"]
    prev_end = line = col = 0
    tokens = []
    for i in range(0, len(data), 5):
        dl, dc, length, kind, modifiers = data[i:i + 5]
        line += dl
        col = col + dc if not dl else dc
        if dl < 0 or dc < 0 or length <= 0 or (not dl and col < prev_end):
            raise AssertionError(f"Invalid token at {line}, {col}")
        prev_end = col + length
        if 2 * prev_end > len(lines[line]):
            raise AssertionError(f"Token overflows line {line}")
        word = lines[line][2 * col:2 * prev_end].decode("utf-16-le")
        mods = {m for bit, m in enumerate(LEGEND["tokenModifiers"]) if modifiers & (1 << bit)}
        tokens.append((word, LEGEND["tokenTypes"][kind], mods))
    return tokens


def highlight(text, defines=()):
    doc = Document(text, defines)
    return decode(text, semantic_tokens(doc, [doc]))


def inactive(tokens):
    return "\n".join(w for w, _, mods in tokens if "inactive" in mods)


class SemanticTests(unittest.TestCase):
    def test_symbols_and_unicode(self):
        text = """package pkg;
        typedef struct packed { logic [3:0] tag; } packet_t;
        typedef enum {READY, BUSY} state_t;
        endpackage
        module dut #(parameter WIDTH = 4) (input logic clk);
        import pkg::*;
        packet_t msg;
        function automatic int read_tag(); return msg.tag; endfunction
        task show(); /* 中文😀 */ $display("`ifdef NO", read_tag()); endtask
        assign msg.tag = 4'hA;
        endmodule""".replace("\n", "\r\n")
        tokens = highlight(text)
        self.assertFalse(inactive(tokens))
        for kind, names in {
            "namespace": ["pkg", "dut"], "struct": ["packet_t"], "property": ["tag"],
            "enum": ["state_t"], "enumMember": ["BUSY"], "type": ["logic"],
            "function": ["read_tag", "show", "$display"], "variable": ["msg"],
            "parameter": ["clk"], "keyword": ["module"], "string": ['"`ifdef NO"'],
            "comment": ["/* 中文😀 */"], "number": ["4'hA"]
        }.items():
            for name in names:
                self.assertIn((name, kind, set()), tokens)
        self.assertEqual(tokens.count(("tag", "property", set())), 3)
        self.assertIn(("WIDTH", "parameter", {"readonly"}), tokens)

    def test_inline_switches_and_inactive_directives(self):
        text = """`define ZERO 0
/* 😀 */ `ifndef ZERO `define HIDDEN
`include "not-read.svh"
`ifdef NESTED int hidden; `endif
`else int first; `endif
`undef ZERO
`ifdef ZERO int second; `elsif HIDDEN int third; `else int last; `endif"""
        tokens = highlight(text)
        dark = inactive(tokens)
        for name in ["`define HIDDEN", "`include", "`ifdef NESTED", "hidden", "second", "third"]:
            self.assertIn(name, dark)
        for name in ["first", "last"]:
            self.assertIn((name, "variable", set()), tokens)
        self.assertIn(("ZERO", "macro", set()), tokens)
        self.assertNotIn("`else", dark)

    def test_deep_nesting_and_partial_edits(self):
        prefix = "`ifdef OUTER\n" + "`ifndef OFF\n" * 128
        text = prefix + "int nested;\n" + "`endif\n" * 128 + "`else int fallback; `endif"
        for defs, expected in [([], "fallback"), (["OUTER"], "nested")]:
            tokens = highlight(text, defs)
            self.assertIn((expected, "variable", set()), tokens)
            self.assertNotIn(expected, inactive(tokens))
        for suffix in ["", "`", "`els", "`else", "`endif\n", "/* comment", "logic ["]:
            decode_text = prefix + "bad { syntax; " + suffix
            self.assertIn("bad { syntax", inactive(highlight(decode_text)))

    def test_macro_continuations_strings_and_comments(self):
        text = ('`define LOG(x) x \\\r\n  `ifdef FALSE\r\n'
                '/* `ifdef ALSO_FALSE\r\n   `else */\r\n'
                'initial $display("`ifdef IGNORED"); // `endif\r\n'
                'logic live; assign live = `LOG(1);')
        tokens = highlight(text)
        self.assertFalse(inactive(tokens))
        self.assertEqual([w for w, k, _ in tokens if k == "macro"], ["`define", "LOG", "`LOG"])
        self.assertIn(("live", "variable", set()), tokens)

    def test_cross_file_types_and_header_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            header = root / "types.svh"
            flags = root / "flags.svh"
            top = root / "top.sv"
            flags.write_text("`define DEBUG\n")
            header.write_text('`ifndef TYPES_SVH\n`define TYPES_SVH\n`include "flags.svh"\n'
                              'typedef struct {logic payload;} msg_t;\n`endif\n')
            (root / "dev.sv").write_text("module device(input logic data_in); endmodule")
            ws = Workspace()
            ws.scan(root)
            text = ('module top;\r\n`include "types.svh"\r\n`include "types.svh"\r\n'
                    'msg_t msg; /* 😀 */ device u_dev(.data_in(msg.payload));\r\n'
                    '`ifdef DEBUG logic dbg; `else logic normal; `endif\r\nendmodule')
            ws.update(top, [{"text": text}])

            def tokens():
                return decode(text, ws.tokens(top))

            before = tokens()
            self.assertIn(("device", "namespace", set()), before)
            self.assertIn(("data_in", "parameter", set()), before)
            self.assertIn(("msg_t", "struct", set()), before)
            self.assertIn(("payload", "property", set()), before)
            self.assertNotIn("TYPES_SVH", str(before))
            self.assertIn("normal", inactive(before))
            ws.update(flags, [{"text": "`undef DEBUG\n"}])
            self.assertIn("dbg", inactive(tokens()))
            ws.conditional(top, "project", "off")
            self.assertFalse(inactive(tokens()))
            ws.conditional(top, "file", "on")
            self.assertIn("dbg", inactive(tokens()))
            ws.open.pop(flags)
            ws.read(flags)
            self.assertIn("normal", inactive(tokens()))

    def test_64_build_configurations(self):
        # Expected outputs come from the feature combinations, not the preprocessor.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "inc").mkdir()
            (root / "inc" / "board.svh").write_text(
                '`ifndef BOARD_H\n`define BOARD_H\n`include "family.svh"\n'
                '`ifdef FORCE_HW\n`undef SIM\n`endif\n`endif\n')
            (root / "inc" / "family.svh").write_text(
                '`include "board.svh"\n`ifdef FPGA\n`ifndef SMALL\n`define FAST\n`endif\n`endif\n')
            top = root / "top.sv"
            text = """`include "board.svh"
`include "board.svh"
module board(input logic clk,
`ifdef SIM
  `ifdef TRACE output logic opt_wave `else output logic opt_sim `endif
`elsif FAST
  `ifndef TRACE output logic opt_fast `else output logic opt_probe `endif
`elsif FPGA
  output logic opt_small
`elsif ASIC
  output logic opt_chip
`else
  output logic opt_generic
`endif
);
endmodule
module top; board u(); u.opt_"""
            names = ["SIM", "FORCE_HW", "FPGA", "SMALL", "TRACE", "ASIC"]
            for bits in product([False, True], repeat=len(names)):
                sim, force, fpga, small, trace, asic = bits
                if sim and not force:
                    selected = "wave" if trace else "sim"
                elif fpga and not small:
                    selected = "probe" if trace else "fast"
                elif fpga:
                    selected = "small"
                else:
                    selected = "chip" if asic else "generic"
                defines = [name + "=0" for name, enabled in zip(names, bits) if enabled]
                with self.subTest(defines=defines):
                    (root / ".svls.json").write_text(json.dumps({"defines": defines, "includeDirs": ["inc"]}))
                    ws = Workspace()
                    ws.scan(root)
                    ws.update(top, [{"text": text}])
                    tokens = decode(text, ws.tokens(top))
                    active = [w for w, kind, _ in tokens if kind == "parameter" and w.startswith("opt_")]
                    pos = {"line": text.count("\n"), "character": len(text.split("\n")[-1])}
                    items = ws.completion(top, pos, False)
                    self.assertEqual(active, ["opt_" + selected])
                    self.assertEqual(active, [item["label"] for item in items])
                    for name in ["wave", "sim", "fast", "probe", "small", "chip", "generic"]:
                        self.assertEqual("opt_" + name in inactive(tokens), name != selected)

    def test_demo_config_reload_without_source_edits(self):
        examples = Path(__file__).resolve().parents[1] / "examples"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            header = "conditional_modes.svh"
            (root / header).write_bytes((examples / header).read_bytes())
            path = root / "conditional_modes.sv"
            text = (examples / path.name).read_text(encoding="utf8")
            ws = Workspace()
            ws.scan(root)
            ws.update(path, [{"text": text}])
            for defines, output, field in [
                ([], "generic_valid", "channel"),
                (["FPGA"], "fast_valid", "channel"),
                (["FPGA", "SMALL"], "small_valid", "channel"),
                (["FPGA", "TRACE", "SIM"], "wave_valid", "trace_id"),
                (["SIM"], "sim_valid", "channel"),
            ]:
                (root / ".svls.json").write_text(json.dumps({"defines": defines}))
                tokens = decode(text, ws.tokens(path))
                self.assertEqual([w for w, k, _ in tokens if k == "parameter"], ["clk", output])
                self.assertEqual([w for w, k, _ in tokens if k == "property"], ["valid", field])
