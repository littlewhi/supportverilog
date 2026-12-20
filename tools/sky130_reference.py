"""Run in WSL with python3 tools/sky130_reference.py. No plugin changes needed."""

import hashlib
from pathlib import Path
import re
import subprocess
import tempfile


LIB = Path.home() / ".local/share/svls/sky130hd/sky130_fd_sc_hd__tt_025C_1v80.lib"
URL = "https://raw.githubusercontent.com/The-OpenROAD-Project/OpenROAD-flow-scripts/40ffad779b405bd9484821dd57b9134705bb8647/flow/platforms/sky130hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib"
SHA256 = "ec0e1067a35c8bf20b11e58d1e8ac53326067e4dac84a125cc1b917a3518d0d9"


def circuits():
    yield "二输入与门", "a, b", "", "a & b"
    yield "二选一选择器", "a, b, sel", "", "sel ? a : b"
    for bits in (8, 16, 32):
        width = f"[{bits-1}:0]"
        yield f"{bits} 位加法（舍弃进位）", f"{width} a, b", width, "a + b"
        yield f"{bits} 位动态右移", f"{width} a, input [{bits.bit_length()-2}:0] sh", width, "a >> sh"
        yield f"{bits} × {bits} 位乘法（全宽）", f"{width} a, b", f"[{2*bits-1}:0]", "a * b"
    yield "8 位加、乘、加、动态右移", "[7:0] a, b, c, d, input [2:0] sh", "[7:0]", "((a + b) * c + d) >> sh"


def estimate(work, inputs, output, expr):
    rtl = f"module demo(input {inputs}, output {output} y); assign y = {expr}; endmodule\n"
    (work / "demo.sv").write_text(rtl)
    cmd = ("read_verilog -sv demo.sv; synth -top demo -flatten -noabc; "
           "abc -liberty cells.lib -constr load.constr")
    run = subprocess.run(["yosys", "-Q", "-T", "-p", cmd], cwd=work, text=True,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
    delays = re.findall(r"^ABC: .*?Delay\s*=\s*([\d.]+)\s+ps\b", run.stdout, re.M)
    ends = re.search(r"^ABC: Start-point = \S+ \((.+?)\)\.\s+End-point = \S+ \((.+?)\)", run.stdout, re.M)
    if run.returncode or len(delays) != 1 or not ends:
        raise RuntimeError(f"Cannot determine the path for {rtl}\n{run.stdout[-2000:]}")
    start, end = (name.replace("\\", "").replace(" [", "[") for name in ends.groups())
    return float(delays[0]) / 1000, start, end


def main():
    if not LIB.is_file():
        raise SystemExit(f"Download {URL} to {LIB}")
    if hashlib.sha256(LIB.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"Reference library differs from the pinned SKY130 HD file: {LIB}")
    version = subprocess.check_output(["yosys", "-V"], text=True).strip()
    rows = []
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        (work / "cells.lib").symlink_to(LIB)
        (work / "load.constr").write_text("set_driving_cell sky130_fd_sc_hd__buf_1\nset_load 10.0\n")
        for label, inputs, output, expr in circuits():
            ns, start, end = estimate(work, inputs, output, expr)
            rows.append(f"| {label} | `{start}` → `{end}` | {ns:.3f} |")
    print("# SKY130 HD 组合路径延迟参考\n")
    print(f"{version}，使用 ABC 映射到 [SKY130 HD 典型库]({URL})。"
          "工艺角 TT，1.8 V，25°C。输入驱动为 `buf_1`，每个输出负载为 10 fF。\n")
    print("| 无符号组合逻辑 | 最慢路径 | 延迟估计（ns） |")
    print("| --- | --- | ---: |")
    print("\n".join(rows))
    print("\n最后一行计算 `((a + b) * c + d) >> sh`，算术结果按 8 位截断后移位，移位量为 0 到 7。")
    print("\n每个电路独立综合，表中列出 ABC 报告的一条最慢路径。"
          "未计入布线寄生、寄存器延迟和时钟约束。"
          "实际设计会受到逻辑优化、驱动和负载影响，不能直接累加表中数值或据此推算 FPGA 频率。")
    print("\n在工程根目录执行 `wsl.exe -d Ubuntu-24.04 -- python3 tools/sky130_reference.py` 可重新生成此表。")


if __name__ == "__main__":
    main()
