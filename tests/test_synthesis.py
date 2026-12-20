import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from svls.server import Workspace
from svls.synthesis import report, snapshot, top_names
from svls.yosys_runner import abc_result, structural_paths


class SynthesisTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ws = Workspace()
        self.path = self.root / "core.sv"
        self.leaf = self.root / "child with spaces.sv"
        self.leaf.write_text("module leaf(input a, b, output y); assign y = a & b; endmodule")
        (self.root / "tb.sv").write_text("module tb; initial $finish; endmodule")
        (self.root / "width.svh").write_text("map_missing")
        (self.root / ".svls.json").write_text(json.dumps({"defines": ["FEATURE=1"]}))
        self.ws.scan(self.root)
        self.ws.update(self.root / "width.svh", [{"text": "logic unused;"}])
        text = """module first; endmodule
module core(input a, b, output y);
    `include "width.svh"
    `ifdef FEATURE
    leaf u_child(.a(a),.b(b),.y(y));
    `endif
endmodule"""
        self.ws.update(self.path, [{"text": text}])

    def test_scope_snapshot_and_unsaved_header(self):
        self.assertEqual(top_names(self.ws, self.path), ["core", "first", "leaf", "tb"])
        job, files, _ = snapshot(self.ws, self.path, {"position": {"line": 5, "character": 0}})
        self.assertEqual(job["top"], "core")
        self.assertEqual(set(files.values()), {self.path, self.leaf, self.root / "width.svh"})
        self.assertIn("logic unused;", job["files"].values())
        self.assertIn("define FEATURE 1", job["files"][job["units"][0]])
        self.assertNotIn("width.svh", "".join(job["files"].values()))
        self.ws.update(self.leaf, [{"text": "module leaf; endmodule"}])
        job, _, _ = snapshot(self.ws, self.path, {"top": "leaf"})
        self.assertIn("module leaf; endmodule", job["files"].values())
        with self.assertRaises(ValueError):
            snapshot(self.ws, self.path, {"top": "core; shell xyz"})

    def test_abc_units_and_no_fabricated_delay(self):
        log = ("ABC: WireLoad = \"none\"   Delay = 2070.40 ps  ( 41 %)\n"
               "ABC: Start-point = pi10 (\\b [1]).  End-point = po6 (\\y [7]).\n")
        abc = abc_result(log)
        self.assertAlmostEqual(abc["ns"], 2.0704)
        self.assertEqual(abc["ends"], ["b[1]", "y[7]"])
        self.assertIsNone(abc_result(""))
        with self.assertRaises(ValueError):
            abc_result(log + log)

    def test_paths_stop_at_registers(self):
        def gate(kind, src, dst):
            return {"type": kind, "port_directions": {"A": "input", "Y": "output"},
                    "connections": {"A": [src], "Y": [dst]},
                    "attributes": {"src": "src0.sv:3.5-3.9|src1.sv:7.1-7.8"}}
        module = {"netnames": {"q": {"bits": [3], "hide_name": 0}},
                  "ports": {"a": {"direction": "input", "bits": [1]},
                            "y": {"direction": "output", "bits": [4]}},
                  "cells": {"$flatten\\u_a.$not": gate("$not", 1, 2),
                            "ff": {"type": "$dff", "connections": {"D": [2], "Q": [3]}},
                            "g": gate("$not", 3, 4)}}
        paths = structural_paths(module, "core")
        self.assertEqual({(p["start"], p["end"], p["depth"]) for p in paths},
                         {("a", "q.D", 1), ("q.Q", "y", 1)})
        step = next(p for p in paths if p["end"] == "q.D")["steps"][0]
        self.assertIn("core.u_a", step["text"])
        self.assertEqual((step["file"], step["line"]), ("src1.sv", 7))

    def test_missing_library_and_error_remapping(self):
        args = snapshot(self.ws, self.path, {"top": "core"})
        data = {"top": "core", "tool": "Yosys", "hasLib": False, "paths": [], "abc": None}
        with patch("svls.synthesis.run_worker", return_value=data):
            result = report(*args)
        self.assertIsNone(result["delayNs"])
        self.assertIn("SKY130", str(result["rows"]))
        with patch("svls.synthesis.run_worker", return_value={"error": "src0.sv:4: syntax error"}):
            with self.assertRaisesRegex(ValueError, "core.sv:4"):
                report(*args)

    @unittest.skipUnless(os.getenv("SVLS_TEST_YOSYS"), "requires Yosys and SKY130 HD")
    def test_real_synthesis(self):
        args = snapshot(self.ws, self.path, {"top": "core"})
        result = report(*args)
        self.assertGreater(result["delayNs"], 0)
        self.assertTrue(any("core.u_child" in r["text"] and r["path"] == str(self.leaf)
                            for r in result["rows"]))
