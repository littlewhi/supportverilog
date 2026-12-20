import json
from pathlib import Path
import tempfile
import unittest

from svls.diagnostics import diagnose
from svls.index import Document
from svls.server import Workspace
from svls.timing import TimingSettings


def risks(text, **options):
    doc = Document(text)
    return [d for d in diagnose(doc, [doc], TimingSettings(**options))
            if d["code"] in {"comb-loop", "logic-depth", "high-fanout"}]


class TimingTests(unittest.TestCase):
    def test_feedback_and_clock_boundaries(self):
        for comb in ("always_comb", "always @*", "always @(*)", "always @(a or b)"):
            with self.subTest(comb=comb):
                result = risks(f"module m; logic a,b; {comb} a = ~b; assign b = a; endmodule")
                self.assertEqual([d["code"] for d in result], ["comb-loop"])
                self.assertIn("a -> b -> a", result[0]["message"])
        for ff in ("always_ff @(posedge clk)", "always @(negedge clk or posedge rst)"):
            self.assertFalse(risks(f"""module m(input clk, rst);
                logic a, b, q;
                assign b = ~a;
                {ff} begin a <= b; q <= q + 1; end
            endmodule"""))

    def test_self_feedback_and_control(self):
        for body in ("assign a = !a;", "always_comb if (a) a = 0; else a = 1;",
                     "always_comb case(a) 0: a = 1; default: a = 0; endcase"):
            result = risks(f"module m; logic a; {body} endmodule")
            self.assertEqual([d["code"] for d in result], ["comb-loop"])
        result = risks("""module m(input a, b, output logic y);
            always_comb begin y = a + b; y = y * b; end endmodule""", depth=2)
        self.assertEqual([d["code"] for d in result], ["logic-depth"])

    def test_example_and_utf16(self):
        prefix = "  /* 中文😀 */ always_ff @(posedge clk) "
        text = ("module m(input clk,a,b,c,d,shift, output logic result);\n"
                + prefix + "result <= ((a + b) * c + d) >> shift;\nendmodule")
        item, = risks(text)
        self.assertEqual(item["code"], "logic-depth")
        self.assertEqual(item["severity"], 2)
        self.assertIn("depth 4", item["message"])
        self.assertEqual(item["range"]["start"], {"line": 1, "character": len(prefix) + 1})
        self.assertEqual(item["range"]["end"]["character"], len(prefix) + 7)
        self.assertFalse(risks(text, depth=5))

    def test_longest_path_and_pipeline(self):
        text = """module m(input wire a,b,c,clk, output logic q);
            wire x = a + b, y = x * c;
            logic z;
            always_comb z = (y << 1) ^ (b & c);
            always_ff @(posedge clk) q <= z + 1;
        endmodule"""
        item, = risks(text)
        self.assertIn("depth 5", item["message"])
        self.assertIn("x -> y -> z -> q", item["message"])
        piped = text.replace("always_comb z =", "always @(posedge clk) z <=")
        first_stage, = risks(piped)
        self.assertIn("depth 4", first_stage["message"])
        self.assertIn("x -> y -> z.", first_stage["message"])
        self.assertFalse(risks(piped, depth=5))

    def test_parallel_branches_and_aliases(self):
        text = """module m(input a,b,c,d,sel,output y);
            wire x = a + b, z = c + d;
            assign y = sel ? x : z;
        endmodule"""
        item, = risks(text, depth=2)
        self.assertIn("depth 2", item["message"])
        self.assertFalse(risks(text, depth=3))
        self.assertFalse(risks(text.replace("sel ? x : z", "x"), depth=2))

    def test_fanout_counts_loads_not_occurrences_or_clocks(self):
        text = """module m(input clk, en, a, output logic x, y, z);
            always_ff @(posedge clk) begin
                if(en) begin x <= a ^ a; y <= a; end
                else x <= a;
                if(en) z <= 1;
            end endmodule"""
        item, = risks(text, fanout=3)
        self.assertEqual(item["code"], "high-fanout")
        self.assertIn("'en' drives 3", item["message"])
        self.assertEqual(item["range"]["start"]["character"], text.index("en"))
        self.assertFalse(risks(text, fanout=4))

    def test_active_module_only(self):
        text = """module m(input a, output b);
            // assign a = b;
            `ifdef OFF
              assign a = b;
            `endif
            assign b = a;
            initial $display("assign a = b;");
        endmodule
        module n(input b, output a); assign a = b; endmodule"""
        self.assertFalse(risks(text))
        self.assertEqual(risks("`define OFF\n" + text)[0]["code"], "comb-loop")

    def test_default_fanout_boundary(self):
        for count in (31, 32):
            nets = "".join(f"wire out{i} = src;\n" for i in range(count))
            items = risks("module m(input src);\n" + nets + "endmodule")
            self.assertEqual([d["code"] for d in items], ["high-fanout"] if count == 32 else [])

    def test_header_and_physical_source_positions(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "decl.svh").write_text("logic a;\nlogic b;\n")
            ws = Workspace()
            ws.scan(root)
            path = root / "m.sv"
            ws.update(path, [{"text": 'module m;\n`include "decl.svh"\nassign a = b;\nassign b = a;\nendmodule'}])
            item, = ws.problems(path)
            self.assertEqual(item["code"], "comb-loop")
            self.assertEqual(item["range"]["start"], {"line": 3, "character": 7})

    def test_editing_and_long_chain(self):
        text = "module m(input a,b,output logic y); always_comb begin if (a) y = (b + a) * a; end endmodule"
        for i in range(len(text)):
            risks(text[:i])
        wires = "".join(f"wire x{i+1} = x{i} + 1;\n" for i in range(1200))
        item, = risks("module m(input x0);\n" + wires + "endmodule")
        self.assertIn("depth 1200", item["message"])
        self.assertLess(len(item["message"]), 180)

    def test_project_and_file_switches(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            config = root / ".svls.json"
            config.write_text(json.dumps({"timing": {"depth": 1, "fanout": 2}}))
            path = root / "m.sv"
            ws = Workspace()
            ws.scan(root)
            ws.update(path, [{"text": "module m(input a,output b,c); assign b = ~a, c = a; endmodule"}])
            self.assertEqual({d["code"] for d in ws.problems(path)}, {"logic-depth", "high-fanout"})
            ws.checks(path).change(path, "file", "off")
            self.assertFalse(ws.problems(path))
            ws.checks(path).change(path, "file", "reset")
            config.write_text('{"timing": {"enabled": false}}')
            self.assertFalse(ws.problems(path))
            ws.update(path, [{"text": "module m; logic a; assign a = a;"}])
            self.assertEqual([d["code"] for d in ws.problems(path)], ["block"])
            config.unlink()
            self.assertIn("comb-loop", [d["code"] for d in ws.problems(path)])
            ws.update(path, [{"text": "module m; logic a; assign a = 0; endmodule"}])
            self.assertFalse(ws.problems(path))

    def test_invalid_settings(self):
        for values in ([], {"enabled": 1}, {"depth": True}, {"depth": 0}, {"fanout": -1}):
            with self.assertRaises(ValueError):
                TimingSettings.parse(values)
