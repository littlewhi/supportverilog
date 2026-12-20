"""Resource report and per-session comparisons for Yosys results."""

import math

FPGA = {
    "lut": "LUT", "ff": "FF", "carry4": "CARRY4", "dsp": "DSP48", "bram18": "BRAM18",
    "muxf7": "MUXF7", "muxf8": "MUXF8", "lutram": "LUTRAM", "srl": "SRL",
}
ASIC = {"cells": "标准单元", "flops": "触发器", "areaUm2": "面积", "delayNs": "组合延迟"}
UNITS = {"areaUm2": " μm²", "delayNs": " ns"}
LABELS = FPGA | ASIC


def parse_limits(values):
    if not isinstance(values, dict):
        raise ValueError("resourceLimits must be an object")
    for key, value in values.items():
        if (key not in LABELS or type(value) not in (int, float)
                or value < 0 or isinstance(value, float) and not math.isfinite(value)
                or key not in UNITS and type(value) is not int):
            raise ValueError(f"invalid resourceLimits entry: {key}")
    return values


def number(key, value, signed=False):
    spec = {"areaUm2": ".2f", "delayNs": ".3f"}.get(key, "d")
    return format(value, ("+" if signed else "") + spec) + UNITS.get(key, "")


def render(data, add, limits, previous):
    fpga, asic = data.get("fpga"), data.get("asic")
    metrics, exceeded = {}, []
    tool = (fpga or asic)["tool"]
    if fpga and not fpga["unknown"]:
        metrics.update({k: fpga["total"].get(k, 0) for k in FPGA})
    if asic and not asic["unmapped"]:
        metrics.update({k: asic[k] for k in ASIC if asic[k] is not None})

    def show(key, value):
        line = f"  {LABELS[key]:<8}  {number(key, value):>10}"
        if key in previous and key in metrics:
            diff = value - previous[key]
            if diff:
                line += "    较上次 " + number(key, diff, True)
        if key in limits and key in metrics:
            limit = limits[key]
            line += "    预算 " + number(key, limit)
            if limit:
                line += f"（{value / limit:.1%}）"
            if value > limit:
                line += "  ⚠ 超出 " + number(key, value - limit)
                exceeded.append(key)
        add(line)

    add(f"SVLS  ·  {data['top']}  |  资源分析")
    add(f"{tool}  ·  当前编辑器快照")
    if metrics.keys() & previous.keys():
        add("变化基准为本次会话中该顶层上次成功分析的结果，仅标出变化项。")
    add()
    add("FPGA  ·  Xilinx 7 系列  |  保留层级，省略 I/O 和时钟缓冲")
    if not fpga:
        add("  FPGA 综合失败，未生成用量统计。")
    else:
        if fpga["unknown"]:
            add("  ⚠ 含未展开的黑盒，仅列已知用量，不检查预算：" + "、".join(fpga["unknown"]))
        for key in FPGA:
            if (key in ("lut", "ff", "carry4", "dsp", "bram18")
                    or key in fpga["total"] or key in limits or previous.get(key)):
                show(key, fpga["total"].get(key, 0))
        add("  BRAM18 按 18 Kb 折算。LUTRAM 和 SRL 单列，不计入逻辑 LUT。")
    add()
    add("ASIC  ·  SKY130 HD  |  展平综合，TT · 1.8 V · 25 °C")
    if asic:
        if asic["unmapped"]:
            add("  ⚠ 存在未映射单元，面积和延迟不可用：" + "、".join(asic["unmapped"][:6]))
        for key in ASIC:
            if asic[key] is not None:
                show(key, asic[key])
            elif key in UNITS:
                add(f"  {ASIC[key]}    暂无估计")
        add("  触发器已包含在单元总数中。面积仅含标准单元，组合延迟不含布线和时钟开销。")
    elif data["hasLib"]:
        add("  ASIC 综合失败，未生成面积统计。")
    else:
        add("  未找到 SKY130 HD 时序库。请检查 ~/.local/share/svls/sky130hd/。")
    for key in sorted(limits.keys() - metrics.keys()):
        add(f"  {LABELS[key]} 缺少完整数据，未检查预算。")

    if fpga:
        add()
        add("实例分布  ·  各行只计本层，按逻辑 LUT 从多到少排列")
        add("  LUT     FF   CARRY4   DSP   BRAM18    LUT 占比    实例 / 模块定义")
        rows = sorted(fpga["rows"], key=lambda r: -r["local"].get("lut", 0))
        for row in rows:
            local = row["local"]
            share = local.get("lut", 0) / (fpga["total"].get("lut") or 1)
            counts = [local.get(k, 0) for k in ("lut", "ff", "carry4", "dsp", "bram18")]
            add("{:5}  {:5}  {:7}  {:4}  {:7}    {:7.1%}    {}".format(*counts, share, row["path"]), row)
            if row["definition"] and row["path"] != data["top"]:
                add("    ↳ 模块定义", row["definition"])
        if fpga["truncated"]:
            add("  只展示按层级遍历的前 200 个实例，总量仍包含全部实例。")
    return {"metrics": metrics, "overBudget": exceeded, "tool": tool}
