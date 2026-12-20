"""On-demand synthesis. Snapshot the editor's project before starting a worker."""

from collections import defaultdict
from itertools import groupby
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from .completion import offset
from .preprocess import DIRECTIVE, IDENT
from .yosys_runner import OPS
from . import resources


def module_files(ws, path):
    if path not in ws.open or not isinstance(path, Path) or not ws.project(path):
        raise ValueError("请先打开工程中的 Verilog 或 SystemVerilog 文件。")
    docs = ws.documents(path)
    included = {id(doc) for doc in docs}
    modules = defaultdict(list)
    for file, doc in ws.index.items():
        if id(doc) not in included or ws.project(file) is not ws.project(path) or not isinstance(file, Path):
            continue
        if file.suffix.lower() not in {".sv", ".v"}:
            continue
        for name, symbol in doc.globals.items():
            if symbol.detail in {"module", "package"}:
                modules[name].append(file)
    return modules


def top_names(ws, path):
    modules = module_files(ws, path)
    return sorted(name for name, files in modules.items()
                  if ws.index[files[0]].globals[name].detail == "module")


def snapshot(ws, path, params):
    modules = module_files(ws, path)
    project = ws.project(path)
    top = params.get("top")
    if not top:
        doc = ws.index[path]
        pos = doc.pre.source_offset(offset(doc.text, params["position"]))
        choices = [s for s in doc.scopes if s.owner.detail == "module"]
        current = next((s for s in choices if s.start <= pos <= s.end), None)
        if not current and len(choices) == 1:
            current = choices[0]
        if not current:
            raise ValueError("请将光标放在要综合的模块中。")
        top = current.owner.name
    if not isinstance(top, str) or not re.fullmatch(IDENT, top) or top not in modules:
        raise ValueError("找不到指定的顶层模块，请检查工作区和条件编译配置。")

    aliases, sources, units = {}, {}, []
    dirs = [project.root / d for d in project.dirs if not Path(d).anchor] + [project.root]

    def source(file, level=0):
        if file in aliases:
            return aliases[file]
        if level > 32 or len(aliases) >= 1500:
            raise ValueError("源文件或头文件嵌套过多。")
        name = f"src{len(aliases)}.sv"
        aliases[file] = name
        text = ws.open.get(file)
        if text is None:
            if file.stat().st_size > 2_000_000:
                raise ValueError(f"源文件超过索引大小上限：{file.name}")
            text = file.read_text(encoding="utf-8-sig")

        def include(match):
            value = match["include"]
            if not value:
                return match[0]
            for folder in [file.parent, *dirs]:
                target = (folder / value).resolve()
                if target.is_relative_to(project.resolved_root) and (target in ws.open or target.is_file()):
                    return '`include "' + source(target, level + 1) + '"'
            # Leave a missing include to the actual preprocessor (it may be inactive).
            return '`include "svls_missing_header.svh"'

        sources[name] = DIRECTIVE.sub(include, text)
        return name

    # Include only reachable modules and packages. Unrelated testbenches may
    # contain simulation constructs unsupported by the synthesis frontend.
    pending, seen = [top], set()
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        files = modules[name]
        if len(files) != 1:
            raise ValueError(f"模块或包 {name} 有多个定义，请缩小工作区范围。")
        file = files[0]
        unit = source(file)
        symbol = ws.index[file].globals[name]
        if unit not in units:
            units.append(unit)
            pending.extend(pkg for pkg in re.findall(r"(\w+)\s*::", sources[unit]) if pkg in modules)
        pending.extend(member.type_name for member in symbol.members.values() if member.type_name in modules)
    units.reverse()
    if project.macro_args:
        if any("\n" in arg or "\r" in arg for arg in project.macro_args):
            raise ValueError("宏配置不能包含换行。")
        defs = f"src{len(aliases)}.sv"
        sources[defs] = "".join("`define " + arg.replace("=", " ", 1) + "\n"
                                for arg in project.macro_args)
        units.insert(0, defs)
    return {"top": top, "files": sources, "units": units}, {v: k for k, v in aliases.items()}, project.root


def run_worker(job):
    if os.name == "nt":
        distro = os.environ.get("SVLS_WSL_DISTRO")
        cmd = ["wsl.exe"] + (["-d", distro] if distro else []) + ["--exec", "python3"]
    else:
        cmd = [sys.executable]
    cmd += ["-I", "-B", "yosys_runner.py"]
    try:
        run = subprocess.run(cmd, cwd=Path(__file__).parent, input=json.dumps(job).encode(),
                             capture_output=True, timeout=255 if job.get("resources") else 135,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise ValueError("综合超时，请检查 WSL 环境或缩小模块范围。") from None
    try:
        return json.loads(run.stdout)
    except ValueError:
        error = (run.stderr or run.stdout).decode("utf8", "replace").replace("\0", "").strip()
        raise ValueError("无法运行综合工具，请检查 Python 3、Yosys 和 WSL。 " + error[-400:]) from None


def report(job, files, root, limits=None, history=None):
    data = run_worker(job)

    def original(match):
        path = files.get(match[0])
        return str(path.relative_to(root)) if path else match[0]

    if "error" in data:
        raise ValueError(re.sub(r"src\d+\.sv", original, data["error"]))
    rows = []

    def add(text="", loc=None):
        row = {"text": text}
        if loc and loc.get("file") in files:
            file = files[loc["file"]]
            row.update(path=str(file), line=loc["line"])
            row["text"] += f"    {file.relative_to(root)}:{loc['line']}"
        rows.append(row)

    if job.get("resources"):
        key = (data["top"], (data.get("fpga") or data["asic"])["tool"])
        previous = history.get(key, {}) if history is not None else {}
        summary = resources.render(data, add, limits or {}, previous)
        for error in ("fpgaError", "asicError"):
            if error in data:
                for line in data[error].splitlines()[-4:]:
                    add(re.sub(r"src\d+\.sv", original, line))
        if history is not None:
            history[key] = previous | summary["metrics"]
        return {"top": data["top"], "rows": rows, **summary}

    add(f"SVLS  ·  {data['top']}  |  组合路径分析")
    add(f"{data['tool']}  ·  {len(files)} 个源文件及头文件  ·  编辑器快照")
    add()
    abc = data["abc"]
    if abc:
        add(f"最慢组合路径    {abc['ns']:.3f} ns    SKY130 HD  ·  TT  ·  1.8 V  ·  25 °C")
        if abc.get("ends"):
            for label, signal in zip(("起点", "终点"), abc["ends"]):
                match = re.search(r"(\$\w+)\$(src\d+\.sv):(\d+)", signal)
                loc = None
                if match:
                    loc = {"file": match[2], "line": int(match[3])}
                    bit = re.search(r"\[\d+\]$", signal)
                    signal = OPS.get(match[1], "内部逻辑") + "输出" + (bit[0] if bit else "")
                add(f"  {label}    {signal}", loc)
        if abc["gates"]:
            add(f"  映射后经过 {len(abc['gates'])} 个标准单元")
            groups = []
            for gate, occurrences in groupby(abc["gates"]):
                count = len(list(occurrences))
                groups.append(gate if count == 1 else f"{gate} × {count}")
            for i in range(0, len(groups), 6):
                add("    " + " → ".join(groups[i:i+6]))
        add("  输入驱动 buf_1，输出负载 10 fF。未计入布线、寄存器和时钟开销。")
    elif not data["hasLib"]:
        add("未找到 SKY130 HD 参考库，仅显示逻辑路径。请检查 ~/.local/share/svls/sky130hd/。")
    else:
        add("ABC 未报告可计时的组合路径，无法估算 ns。")
    add()
    add("RTL 运算路径  ·  每个终点保留最长链，最多 10 条")
    add("  按映射前的运算层数排序。综合优化后，最慢路径可能不同。")
    if not data["paths"]:
        add("  无可展开的组合运算，请检查直连、常量或被优化掉的逻辑。")
    for i, path in enumerate(data["paths"], 1):
        add()
        add(f"#{i}    {path['start']} → {path['end']}    {path['depth']} 层", path)
        for step in path["steps"]:
            add("    " + step["text"], step)
    return {"top": data["top"], "rows": rows, "delayNs": abc["ns"] if abc else None}
