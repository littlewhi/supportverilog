"""Isolated stdlib worker. Runs inside WSL on Windows, natively elsewhere."""

from collections import Counter
from graphlib import CycleError, TopologicalSorter
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

LIB = Path.home() / ".local/share/svls/sky130hd/sky130_fd_sc_hd__tt_025C_1v80.lib"
OPS = {
    "$add": "加法", "$sub": "减法", "$mul": "乘法", "$div": "除法", "$mod": "取余",
    "$shl": "左移", "$sshl": "左移", "$shr": "右移", "$sshr": "算术右移",
    "$mux": "选择", "$pmux": "优先选择", "$bmux": "多路选择", "$eq": "相等比较",
    "$ne": "不等比较", "$lt": "小于比较", "$gt": "大于比较", "$le": "小于等于",
    "$ge": "大于等于", "$and": "按位与", "$or": "按位或", "$xor": "异或",
    "$not": "取反", "$logic_and": "逻辑与", "$logic_or": "逻辑或", "$logic_not": "逻辑非",
}


def location(cell):
    src = cell.get("attributes", {}).get("src", "")
    matches = re.findall(r"(src\d+\.sv):(\d+)\.", src)
    if not matches:
        return {}
    file, line = matches[-1]
    return {"file": file, "line": int(line)}


def structural_paths(module, top):
    """Rank operator chains per endpoint before gate mapping. Never cross storage."""
    names = {}
    for name, net in module["netnames"].items():
        if not net["hide_name"]:
            for bit in net["bits"]:
                if isinstance(bit, int):
                    names.setdefault(bit, name)

    def signal(bits, default):
        return next((names[b] for b in bits if b in names), default)

    starts, sinks, inputs, producers, steps = {}, [], {}, {}, {}
    for name, port in module["ports"].items():
        if port["direction"] == "input":
            starts.update((b, name) for b in port["bits"])
        elif port["direction"] == "output":
            sinks.append((name, port["bits"], location(module["netnames"].get(name, {}))))
    for key, cell in module["cells"].items():
        kind = cell["type"]
        pins = cell["connections"]
        if "dff" in kind or "latch" in kind or kind in {"$ff", "$sr"}:
            q = pins.get("Q", [])
            name = signal(q, "寄存器")
            starts.update((b, name + ".Q") for b in q)
            for pin in ("D", "EN", "SRST"):
                if pin in pins:
                    sinks.append((name + "." + pin, pins[pin], location(cell)))
            continue
        if kind.startswith("$mem") or kind in {"$scopeinfo", "$print", "$check", "$assert"}:
            continue
        if not kind.startswith("$"):
            raise ValueError(f"未展开的实例 {key} ({kind})，请检查黑盒或 keep_hierarchy。")
        directions = cell.get("port_directions", {})
        outputs = [b for pin, bits in pins.items() if directions.get(pin) == "output"
                   for b in bits if isinstance(b, int)]
        if not outputs:
            continue
        inputs[key] = [b for pin, bits in pins.items() if directions.get(pin) == "input"
                       for b in bits if isinstance(b, int)]
        producers.update((b, key) for b in outputs)
        scope = cell.get("attributes", {}).get("scopename", "").replace(" ", ".")
        if not scope and key.startswith("$flatten"):
            scope = key[8:].split(".$")[0].replace("\\", "")
        hierarchy = top + ("." + scope if scope else "")
        op = OPS.get(kind, kind.lstrip("$"))
        steps[key] = {"text": f"{hierarchy}  ·  {len(outputs)} 位{op}", **location(cell)}

    graph = {key: {producers[b] for b in bits if b in producers} for key, bits in inputs.items()}
    depth, previous, origin = {}, {}, {}
    try:
        for key in TopologicalSorter(graph).static_order():
            parent = max(sorted(graph[key]), key=depth.get, default=None)
            previous[key] = parent
            depth[key] = 1 + depth.get(parent, 0)
            origin[key] = origin[parent] if parent else next(
                (starts[b] for b in inputs[key] if b in starts), signal(inputs[key], "内部信号"))
    except CycleError:
        raise ValueError("检测到组合环路，或按总线合并后存在循环依赖，无法可靠地排名。") from None

    ranked = []
    for name, bits, loc in sinks:
        last = max((producers[b] for b in bits if b in producers), key=depth.get, default=None)
        if last:
            ranked.append((depth[last], last, name, loc))
    paths = []
    for count, key, name, loc in sorted(ranked, key=lambda r: -r[0])[:10]:
        path = {"start": origin[key], "end": name, "depth": count, "steps": [], **loc}
        while key:
            path["steps"].append(steps[key])
            key = previous[key]
        path["steps"].reverse()
        paths.append(path)
    return paths


def abc_result(log):
    delays = re.findall(r"^ABC: .*?Delay\s*=\s*([\d.]+)\s+ps\b", log, re.M)
    if not delays:
        return None
    if len(delays) != 1:
        raise ValueError("ABC 返回了多个时序结果，无法确定最慢路径。")
    result = {"ns": float(delays[0]) / 1000}
    ends = re.search(r"^ABC: Start-point = \S+ \((.+?)\)\.\s+End-point = \S+ \((.+?)\)", log, re.M)
    if ends:
        result["ends"] = [s.replace("\\", "").replace(" [", "[") for s in ends.groups()]
    result["gates"] = re.findall(r"^ABC: Path\s+\d+ .*?sky130_fd_sc_hd__(\w+)\s+A\s*=", log, re.M)
    return result


def run_yosys(work, cmd):
    try:
        run = subprocess.run(["yosys", "-Q", "-T", "-p", cmd], cwd=work, text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, errors="replace", timeout=120)
    except subprocess.TimeoutExpired:
        raise ValueError("Yosys 综合超过 120 秒，已停止。") from None
    if run.returncode:
        raise ValueError(run.stdout.strip()[-1000:])
    return run.stdout


def fpga_counts(cells):
    counts = Counter()
    for kind, count in cells.items():
        if re.fullmatch(r"LUT[1-6](_2)?", kind):
            counts["lut"] += count
        elif kind.startswith("FD"):
            counts["ff"] += count
        elif kind.startswith("DSP48"):
            counts["dsp"] += count
        elif kind.startswith(("RAMB18", "RAMB36")):
            counts["bram18"] += count * (2 if kind.startswith("RAMB36") else 1)
        elif kind in {"CARRY4", "MUXF7", "MUXF8"}:
            counts[kind.lower()] += count
        elif kind.startswith("SRL"):
            counts["srl"] += count
        elif kind.startswith("RAM"):
            counts["lutram"] += count
    return counts


def fpga_usage(netlist, top):
    """Compute each definition once but charge its full cost for each instantiation."""
    modules = netlist["modules"]
    children, local, total = {}, {}, {}
    pending = [top]
    unknown = set()
    while pending:
        name = pending.pop()
        if name in local:
            continue
        children[name] = []
        cells = Counter()
        for instance, cell in modules[name]["cells"].items():
            kind = cell["type"]
            definition = modules.get(kind)
            attrs = definition.get("attributes", {}) if definition else {}
            if definition and not attrs.get("blackbox") and not attrs.get("whitebox"):
                pending.append(kind)
                children[name].append((instance, kind, location(cell)))
            else:
                if location(definition or {}) or (not definition and not kind.startswith("$")):
                    unknown.add(kind)
                cells[kind] += 1
        local[name] = fpga_counts(cells)
    graph = {name: {child for _, child, _ in instances} for name, instances in children.items()}
    for name in TopologicalSorter(graph).static_order():
        total[name] = local[name].copy()
        for _, kind, _ in children[name]:
            total[name].update(total[kind])

    # Limit the displayed tree only. Repeated instances still count in full.
    rows = []
    pending = [(top, top, location(modules[top]))]
    while pending and len(rows) < 200:
        path, name, loc = pending.pop()
        rows.append({"path": path, "local": local[name], "total": total[name],
                     "definition": location(modules[name]), **loc})
        for instance, kind, source in reversed(children[name]):
            pending.append((path + "." + instance, kind, source))
    return {"tool": netlist["creator"], "rows": rows, "truncated": bool(pending),
            "unknown": sorted(unknown), "total": total[top]}


def asic_usage(stats, top, log):
    module = stats["modules"]["\\" + top]
    types = module["num_cells_by_type"]
    unmapped = [kind for kind in types if not kind.startswith("sky130_fd_sc_hd__")
                and kind != "$scopeinfo"]
    cells = sum(n for kind, n in types.items() if kind.startswith("sky130_fd_sc_hd__"))
    flops = sum(n for kind, n in types.items() if re.match(r"sky130_fd_sc_hd__s?e?df", kind))
    abc = abc_result(log)
    return {"tool": stats["creator"], "cells": cells, "flops": flops, "unmapped": unmapped,
            "areaUm2": None if unmapped else module.get("area", 0 if not cells else None),
            "delayNs": abc["ns"] if abc and not unmapped else None}


def resources(work, read, mapped, top, has_lib):
    # Independent designs: XC7 keeps instance boundaries, SKY130 optimizes across them.
    result = {"top": top, "hasLib": has_lib}
    try:
        run_yosys(work, read + f"synth_xilinx -family xc7 -top {top} -noiopad -noclkbuf; "
                  "write_json fpga.json")
        result["fpga"] = fpga_usage(json.loads((work / "fpga.json").read_bytes()), top)
    except (ValueError, KeyError) as exc:
        result["fpgaError"] = str(exc)
    if has_lib:
        try:
            log = run_yosys(work, mapped + "; tee -o area.json stat -liberty cells.lib -json")
            result["asic"] = asic_usage(json.loads((work / "area.json").read_bytes()), top, log)
        except (ValueError, KeyError) as exc:
            result["asicError"] = str(exc)
    if "fpga" not in result and "asic" not in result:
        raise ValueError(result["fpgaError"])
    return result


def synthesize(job, work):
    top = job["top"]
    if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9$]*", top):
        raise ValueError("模块名无效。")
    for name, content in job["files"].items():
        if not re.fullmatch(r"src\d+\.sv", name):
            raise ValueError("源文件编号无效。")
        (work / name).write_text(content, encoding="utf8")
    if not all(name in job["files"] for name in job["units"]):
        raise ValueError("缺少源文件。")
    units = " ".join(job["units"])
    read = f"read_verilog -sv -defer {units}; "
    has_lib = LIB.is_file()
    if has_lib:
        (work / "cells.lib").symlink_to(LIB)
        (work / "load.constr").write_text("set_driving_cell sky130_fd_sc_hd__buf_1\nset_load 10.0\n")
    rtl = read + f"hierarchy -check -top {top}; proc; flatten; opt; check -assert; "
    mapping = (f"synth -top {top} -noabc; dfflibmap -liberty cells.lib; "
               "abc -liberty cells.lib -constr load.constr")
    if job.get("resources"):
        return resources(work, read, rtl + mapping, top, has_lib)
    log = run_yosys(work, rtl + "write_json rtl.json; " + (mapping if has_lib else ""))
    data = json.loads((work / "rtl.json").read_bytes())
    module = data["modules"][top]
    return {"top": top, "tool": data["creator"], "hasLib": has_lib,
            "abc": abc_result(log) if has_lib else None,
            "paths": structural_paths(module, top)}


if __name__ == "__main__":
    try:
        with tempfile.TemporaryDirectory(prefix="svls-") as workdir:
            result = synthesize(json.load(sys.stdin), Path(workdir))
    except FileNotFoundError as exc:
        result = {"error": f"请检查 Yosys 是否已安装并位于 PATH 中。{exc}"}
    except (OSError, ValueError, KeyError) as exc:
        result = {"error": str(exc)}
    print(json.dumps(result))
