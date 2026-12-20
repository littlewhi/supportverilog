"""Isolated stdlib worker. Runs inside WSL on Windows, natively elsewhere."""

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
    cmd = (f"read_verilog -sv -defer {units}; hierarchy -check -top {top}; "
           "proc; flatten; opt; check -assert; write_json rtl.json")
    has_lib = LIB.is_file()
    if has_lib:
        (work / "cells.lib").symlink_to(LIB)
        (work / "load.constr").write_text("set_driving_cell sky130_fd_sc_hd__buf_1\nset_load 10.0\n")
        cmd += f"; synth -top {top} -noabc; abc -liberty cells.lib -constr load.constr"
    run = subprocess.run(["yosys", "-Q", "-T", "-p", cmd], cwd=work, text=True,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, errors="replace", timeout=120)
    if run.returncode:
        raise ValueError(run.stdout.strip()[-1000:])
    data = json.loads((work / "rtl.json").read_bytes())
    module = data["modules"][top]
    return {"top": top, "tool": data["creator"], "hasLib": has_lib,
            "abc": abc_result(run.stdout) if has_lib else None,
            "paths": structural_paths(module, top)}


if __name__ == "__main__":
    try:
        with tempfile.TemporaryDirectory(prefix="svls-") as workdir:
            result = synthesize(json.load(sys.stdin), Path(workdir))
    except FileNotFoundError as exc:
        result = {"error": f"请检查 Yosys 是否已安装并位于 PATH 中。{exc}"}
    except subprocess.TimeoutExpired:
        result = {"error": "Yosys 综合超过 120 秒，已停止。"}
    except (OSError, ValueError, KeyError) as exc:
        result = {"error": str(exc)}
    print(json.dumps(result))
