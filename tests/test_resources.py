import os
from pathlib import Path
import unittest
from unittest.mock import patch

from svls import resources, synthesis
from svls.server import Workspace
from svls.yosys_runner import asic_usage, fpga_counts, fpga_usage


def module(**cells):
    return {"cells": {name: {"type": kind, "attributes": {"src": "src0.sv:8.1-8.12"}}
                      for name, kind in cells.items()}}


def mapped():
    return {"creator": "Yosys", "modules": {
        "top": module(left="child", right="child", logic="LUT2"),
        "child": module(sub="leaf", mem="RAMB36E1"),
        "leaf": module(a="LUT2", flop="FDRE", b="LUT6", c="CARRY4"),
        "LUT2": {**module(internal="LUT6"), "attributes": {"blackbox": "1"}},
        **{kind: {"attributes": {"blackbox": "1"}, "cells": {}}
           for kind in ("LUT6", "CARRY4", "FDRE", "RAMB36E1")},
    }}


class ResourceTests(unittest.TestCase):
    def test_count_each_instance_once(self):
        result = fpga_usage(mapped(), "top")
        self.assertEqual(result["total"], {"lut": 5, "ff": 2, "carry4": 2, "bram18": 4})
        self.assertEqual(len(result["rows"]), 5)
        self.assertEqual(result["rows"][1]["total"]["lut"], 2)
        self.assertEqual(result["rows"][2]["path"], "top.left.sub")
        self.assertEqual(result["rows"][2]["line"], 8)
        self.assertEqual(sum(row["local"]["lut"] for row in result["rows"]), 5)
        self.assertFalse(result["unknown"])

    def test_tree_limit_does_not_clip_totals(self):
        design = mapped()
        design["modules"]["top"] = module(**{f"u{i}": "leaf" for i in range(210)})
        result = fpga_usage(design, "top")
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["rows"]), 200)
        self.assertEqual(result["total"]["lut"], 420)

    def test_distinguish_primitive_families(self):
        self.assertEqual(fpga_counts({"LUT6_2": 1, "FDCE": 2, "DSP48E1": 3, "RAMB18E1": 1,
                                      "RAMB36E1": 2, "RAM32M": 4, "SRL16E": 5, "MUXF7": 8}),
                         {"lut": 1, "ff": 2, "dsp": 3, "bram18": 5, "lutram": 4, "srl": 5, "muxf7": 8})

    def test_asic_and_partial_mapping(self):
        kinds = {"sky130_fd_sc_hd__dfxtp_1": 2, "sky130_fd_sc_hd__and2_1": 3}
        stats = {"creator": "Yosys", "modules": {"\\top": {"num_cells_by_type": kinds, "area": 50.2}}}
        log = "ABC: WireLoad = none  Delay = 1500.0 ps\n"
        result = asic_usage(stats, "top", log)
        self.assertEqual((result["cells"], result["flops"], result["areaUm2"], result["delayNs"]),
                         (5, 2, 50.2, 1.5))
        kinds["$_DFF_X_"] = 1
        partial = asic_usage(stats, "top", log)
        self.assertIsNone(partial["areaUm2"])
        self.assertIsNone(partial["delayNs"])

    def test_limits_history_and_missing_library(self):
        data = {"top": "top", "hasLib": False, "fpga": fpga_usage(mapped(), "top")}
        history = {}
        args = ({"resources": True}, {"src0.sv": Path("m.sv")}, Path("."))
        limits = resources.parse_limits({"lut": 4, "ff": 2, "bram18": 0, "areaUm2": 0.5})
        with patch("svls.synthesis.run_worker", return_value=data):
            first = synthesis.report(*args, limits, history)
            self.assertEqual(set(first["overBudget"]), {"lut", "bram18"})
            self.assertIn("未找到 SKY130", str(first["rows"]))
            self.assertNotIn("areaUm2", first["metrics"])
            data["fpga"]["total"]["lut"] = 3
            second = synthesis.report(*args, limits, history)
            self.assertIn("较上次 -2", str(second["rows"]))
            self.assertNotIn("lut", second["overBudget"])
            data["top"] = "other"
            self.assertNotIn("较上次", str(synthesis.report(*args, limits, history)["rows"]))

    def test_no_budget_claim_for_black_box(self):
        netlist = mapped()
        netlist["modules"]["leaf"]["cells"]["custom"] = {"type": "external"}
        data = {"top": "top", "hasLib": False, "fpga": fpga_usage(netlist, "top")}
        with patch("svls.synthesis.run_worker", return_value=data):
            result = synthesis.report({"resources": True}, {}, Path("."), {"lut": 0})
        self.assertFalse(result["overBudget"])
        self.assertIn("external", str(result["rows"]))

    def test_limits_reject_invalid_input(self):
        for value in (None, {"lut": True}, {"dsp": -1}, {"ff": 2.5}, {"areaUm2": float("nan")}, {"foo": 1}):
            with self.assertRaises(ValueError):
                resources.parse_limits(value)

    @unittest.skipUnless(os.getenv("SVLS_TEST_YOSYS"), "requires Yosys and SKY130 HD")
    def test_real_resource_report(self):
        root = Path(__file__).resolve().parents[1] / "examples"
        path = root / "timing_top.sv"
        ws = Workspace()
        ws.scan(root)
        ws.update(path, [{"text": path.read_text()}])
        job, files, root = synthesis.snapshot(ws, path, {"top": "timing_top"})
        timing = synthesis.report(job, files, root)
        history = {}
        result = synthesis.report(dict(job, resources=True), files, root, {"lut": 1}, history)
        summary = result["metrics"]
        self.assertEqual(summary["ff"], 8)
        self.assertEqual(summary["flops"], 8)
        self.assertGreater(summary["areaUm2"], 0)
        self.assertEqual(summary["delayNs"], timing["delayNs"])
        self.assertEqual(result["overBudget"], ["lut"])
        self.assertTrue(any("timing_top.u_add" in row["text"] and row["line"] == 8 for row in result["rows"]))
        ws.update(path, [{"text": path.read_text().replace("sum * c", "sum ^ c")}])
        job, files, root = synthesis.snapshot(ws, path, {"top": "timing_top"})
        changed = synthesis.report(dict(job, resources=True), files, root, history=history)
        self.assertLess(changed["metrics"]["areaUm2"], summary["areaUm2"])
        self.assertIn("较上次 -", str(changed["rows"]))
