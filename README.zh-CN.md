# svls · SystemVerilog 补全与高亮

[English](README.md) · **简体中文**

svls 为 **VS Code、Neovim 和 Vim** 提供 SystemVerilog 补全。输入 `pkts[0].hdr.` 可以查看嵌套结构体字段，输入模块名可以生成带具名端口连接的例化代码。

服务通过标准输入输出通信，使用 Python 3.10+ 标准库。补全、语义高亮和 [RTL 时序风险检查](#rtl-时序风险检查) 均无需第三方 Python 包或单独安装 Node.js。

[VS Code](#vs-code) · [Neovim 和 Vim](#neovim-和-vim-快速试用) · [语义高亮](#语义高亮) · [条件编译](#条件编译) · [结构体补全](#结构体补全) · [验证](#验证)

## 获取项目

```sh
git clone https://github.com/littlewhi/supportverilog.git
cd supportverilog
```

只使用 VS Code 时，可以直接[下载 VSIX 安装包](https://github.com/littlewhi/supportverilog/raw/refs/heads/main/svls-systemverilog.vsix)。

## VS Code

1. 在 VS Code 1.82+ 中按 **Ctrl+Shift+P**，执行 **Extensions: Install from VSIX...**（从 VSIX 安装），选择 `svls-systemverilog.vsix`。也可以在仓库根目录运行 `code --install-extension ./svls-systemverilog.vsix`。
2. 在受信任的工程中打开 `.sv`、`.svh`、`.v` 或 `.vh` 文件。右下角的语言模式应显示 SystemVerilog 或 Verilog。扩展内含服务器、基础语法高亮和括号配对。
3. 输入 `alw` 或 `mod`，从建议菜单中选择带 `…` 的模板。按 **Ctrl+Space** 手动触发，按 **Tab** 跳到下一个占位符。如果系统占用了快捷键，可在命令面板执行 **Trigger Suggest**。

打开 [examples](examples) 文件夹，在 [top.sv](examples/top.sv) 的 `module top` 内另起一行，输入 `coun` 并选中 `counter instance …`。svls 会根据 [counter.sv](examples/counter.sv) 中的模块声明生成具名端口连接。模板沿用模块参数的默认值。示例中已有 `u_counter`，保留新实例时请把实例名改成 `u_counter2`，再逐项调整端口连接。

```systemverilog
counter u_counter (
    .clk(clk),
    .rst_n(rst_n),
    .count(count)
);
```

如果服务无法启动，在用户设置里将 `svls.pythonPath` 指向 Python 可执行文件，例如 `C:/Python313/python.exe`，再执行 **Developer: Reload Window**。可在输出面板的 **SystemVerilog (SVLS)** 通道查看日志。

## Neovim 和 Vim 快速试用

推荐 Neovim 0.11+，或带 `+job`、`+channel`、`+timers` 和 `utf16idx()` 的 Vim 9.1+。已在 Python 3.13、Neovim 0.12 和 Git for Windows 自带的 Vim 9.2 上测试。

在仓库根目录执行任一命令即可试用，不会改动现有配置。

```sh
nvim -u NONE --cmd "set runtimepath^=." --cmd "runtime plugin/svls.vim" examples/top.sv
vim -Nu NONE --cmd "set runtimepath^=." --cmd "runtime plugin/svls.vim" examples/top.sv
```

在 `module top` 内新起一行，输入 `alw`，稍停后即可看到 `always_comb`、`always_ff` 等候选。也可以依次按 **Ctrl-X、Ctrl-O** 手动补全。用 **Ctrl-N / Ctrl-P** 选择，**Ctrl-Y** 接受，**Ctrl-E** 取消。

| 输入 | 预期候选 |
| --- | --- |
| `u_counter.` | 实例成员，如 `count`、`rst_n`、`WIDTH` |
| `counter_pkg::` | 包内的 `state_t`、`IDLE`、`RUN` |
| `counter #(.` | 可覆盖的参数 `WIDTH` |
| `counter dut (.clk(clk), .` | 尚未连接的端口 `rst_n` 和 `count` |
| `$dis` | `$display` |
| `` `if `` | 预处理指令，如 `` `ifdef ``、`` `ifndef `` |

## 语义高亮

SVLS 使用补全索引区分模块名、实例、端口、参数、包内类型、结构体字段、枚举值、函数、任务和宏。具体颜色跟随编辑器主题。VS Code 默认对两种语言开启语义高亮，Neovim 使用内置 LSP 客户端。Vim 使用文本属性（`+textprop`），缺少该功能的版本仍可使用补全。

打开 [conditional_modes.sv](examples/conditional_modes.sv)，可以观察[头文件](examples/conditional_modes.svh)、嵌套条件和结构体字段之间的关系。未生效的分支会暗显（`comment.inactive`）。关闭当前文件的过滤后，全部分支恢复正常高亮。修改下文工程配置中的 `defines`，可对照下表验证。

| 已定义的宏 | 生效的输出端口 | 输入 `sample.` 后的字段 |
| --- | --- | --- |
| 无 | `generic_valid` | `valid`、`channel` |
| `FPGA` | `fast_valid` | `valid`、`channel` |
| `FPGA`、`SMALL` | `small_valid` | `valid`、`channel` |
| `SIM`、`TRACE`、`FPGA` | `wave_valid` | `valid`、`trace_id` |

单独打开头文件时，从工程预定义宏开始判断。通过其他文件引入头文件时，还会考虑该文件在引入前定义的宏，因此两处生效的分支可能不同。

## 条件编译

服务支持 `` `ifdef ``、`` `ifndef ``、`` `elsif ``、`` `else ``、`` `endif `` 及其嵌套写法。默认只显示生效分支中的端口、例化模板、结构体字段等声明。在未启用的分支中仍能补全编译指令。

### 临时切换条件编译过滤

**开启**时只补全生效的分支。**关闭**时可以补全所有分支里的声明，也可以在原本未生效的代码中触发补全。开关会同时影响高亮、补全和内置诊断，不修改 HDL 文件或编译器设置。

| 范围 | VS Code 命令面板 | Vim 和 Neovim |
| --- | --- | --- |
| 工程总开关 | `SVLS: Toggle Conditional Compilation (Project)` | `:SVLSConditional` |
| 当前文件 | `SVLS: Toggle Conditional Compilation (Current File)` | `:SVLSConditionalFile` |

打开 Verilog 或 SystemVerilog 文件后执行命令。临时设置在重置或重启服务后失效。VS Code 中选择对应的 **SVLS: Reset Conditional Compilation** 命令即可重置。Vim 和 Neovim 的两个命令均支持 `on`、`off`、`toggle`、`status`、`reset` 参数。例如，`:SVLSConditionalFile off` 显示当前文件的全部分支，`:SVLSConditionalFile reset` 撤销该文件的临时设置。

### 保存工程和文件开关

在工程根目录的 `.svls.json` 中，`conditionalCompilation` 设置工程默认值，`conditionalCompilationFiles` 设置单文件例外。**单文件设置优先于工程默认值**。可以全局开启、个别关闭，也可以全局关闭、个别开启。同一范围内，临时命令优先于保存的配置。

```json
{
  "conditionalCompilation": true,
  "conditionalCompilationFiles": {
    "rtl/device.sv": false,
    "include/flags.svh": true
  }
}
```

文件名使用相对于工程根目录的精确路径。每个源文件按自己的设置处理，包含 `` `include `` 引入的头文件。在测试平台里想看到某个模块的所有端口，请关闭**声明该模块的文件**的过滤。删除单文件配置项即可继承工程默认值。关闭过滤时按源码顺序读取各分支，同名声明可能互相覆盖，例化模板也可能同时列出互斥端口。

### 配置宏和头文件目录

以下可选项可以合并到同一个 `.svls.json`。三个编辑器共用该配置，保存后下次请求高亮或补全时自动读取变更。

```json
{
  "defines": ["SIM", "WIDTH=8"],
  "includeDirs": ["include", "rtl/include"]
}
```

打开 [conditional.sv](examples/conditional.sv)，在 `conditional_demo` 中输入 `dut.`。除了 `clk`，使用上面的配置会看到 `sim_valid`。如果定义了 `TRACE`，则优先显示 `trace_valid`。两个宏都未定义时显示 `hw_valid`。条件只判断宏是否存在，`SIM=0` 也算已定义。要关闭它，请从列表中移除 `SIM`。

- 每个源文件从工程预定义宏开始，按源码顺序处理生效分支中的 `` `define `` 和 `` `undef ``。`` `undefineall `` 恢复工程预定义宏。其他文件中未引入的宏不会改变当前分支。
- 处理 `` `include "flags.svh" `` 时，依次查找引用文件所在目录、配置中的头文件目录和工程根目录。路径必须位于工程内。支持嵌套引用并阻止循环引用。每个源文件最多引入 128 个文件、累计 400 万个字符，含源文件在内最多嵌套 32 层。
- 输入 `` `if `` 可选择条件分支和头文件保护模板。在 `` `ifdef ``、`` `ifndef ``、`` `elsif `` 或 `` `undef `` 后触发补全，可以查看光标处已定义的宏名。

## RTL 时序风险检查

编辑时默认检查每个模块内已声明信号之间的依赖。VS Code 用 **Ctrl+Shift+M** 查看问题，Neovim 用 `:lua vim.diagnostic.open_float()` 查看光标所在行，Vim 用 `:SVLSProblems` 打开当前文件的问题列表。

| 告警代码 | 默认触发条件 | 提示位置 |
| --- | --- | --- |
| `comb-loop` | 组合路径回到自身，提示中给出一条环路 | 环路上的赋值 |
| `logic-depth` | 同一路径累计至少 4 层运算或条件选择 | 路径末端的赋值 |
| `high-fanout` | 一个信号直接影响至少 32 个不同的赋值目标，重复读取只计一次 | 信号声明 |

例如，下面的路径经过加、乘、加、移位，默认在 `result` 处提示 4 层运算。直接连线不增加层数，并行分支取最深的一条。寄存器的输入和输出分开计算，因此 `q <= q + 1` 在时钟沿触发的块里不会被判为组合环路。

```systemverilog
always_ff @(posedge clk)
    result <= ((a + b) * c + d) >> shift;
```

在工程根目录的 `.svls.json` 中可调整阈值（正整数）。将 `timing.enabled` 设为 `false` 可单独关闭这三项检查。以下是默认值。

```json
{
  "timing": { "enabled": true, "depth": 4, "fanout": 32 }
}
```

检查覆盖常见的 `assign`、`wire` 初始化、`always_comb`、`always @*` 和时钟沿触发的赋值。只跟踪整个信号名，不展开模块例化、函数体、循环和生成结构。复杂控制流、分段赋值及多次覆盖可能漏报或误报。层数和扇出是源码估计值，无法据此判断实际延迟、最高频率或建立与保持时间是否达标。

## Yosys 综合与延迟报告

在可信工程中打开 [timing_leaf.sv](examples/timing_leaf.sv)，运行下表中的命令。综合仅在手动请求时启动，分析开始时的编辑器内容会复制到临时目录，包括已打开但未保存的依赖。分析完成后临时目录会自动清理。

| 操作 | VS Code 命令面板 | Vim 和 Neovim |
| --- | --- | --- |
| 以光标所在模块为顶层 | `SVLS: Analyze Current Module` | `:SVLSTiming` |
| 指定工程顶层并展开子模块 | `SVLS: Analyze Top Module`，选择 `timing_top` | `:SVLSTiming timing_top` |
| 跳到源码 | 按住 Ctrl（macOS 用 Cmd）点击文件和行号 | 移到对应行按 Enter，按 q 关闭报告 |

在 [timing_top.sv](examples/timing_top.sv) 示例中，第一条结构路径从输入经过 `timing_top.u_add` 中的加法、顶层乘法和右移，到达 `result.D`。展开模块边界时保留可恢复的实例名及源码行号，寄存器将路径分段。报告分为两部分。

- **最慢组合路径**来自 ABC 映射后的标准单元，显示一条最慢路径的参考延迟及可用的位级端点。采用 SKY130 HD 典型角、1.8 V、25°C、`buf_1` 输入驱动与每个输出 10 fF 负载。未计入布线、寄存器延迟和时钟约束，不能推导实际 FPGA 频率或判断建立与保持时间。另见[基础电路对照表](tools/sky130_reference.md)。
- **RTL 运算路径**来自 Yosys 展开并优化后的字级网表。每个输出或寄存器输入保留一条最长运算链，按层数显示前 10 条。位选择、总线合并和综合优化都会影响路径对应关系，不能把上面的 ns 数值直接分配给这些路径。缺少时序库时仍可查看结构路径。

Windows 调用默认 WSL 发行版里的 Python 3 和 Yosys。可在启动编辑器前设置环境变量 `SVLS_WSL_DISTRO=Ubuntu-24.04`。Linux 直接使用本机工具。在 Ubuntu 中首次安装可执行以下命令，已有工具和库时无需重复安装。时序库单独存放，不随 VSIX 分发。

```bash
sudo apt install yosys python3 curl
libdir="$HOME/.local/share/svls/sky130hd"
mkdir -p "$libdir"
curl -fL 'https://raw.githubusercontent.com/The-OpenROAD-Project/OpenROAD-flow-scripts/40ffad779b405bd9484821dd57b9134705bb8647/flow/platforms/sky130hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib' -o "$libdir/sky130_fd_sc_hd__tt_025C_1v80.lib"
```

已用 Ubuntu 24.04、Yosys 0.33 和自带的 ABC 验证。工程需能被 Yosys 的 `read_verilog -sv` 解析。SVLS 从工程索引中查找引用的模块、包和头文件，沿用 `.svls.json` 中的 `defines`、`includeDirs`。仅支持工程内的静态头文件路径。动态例化、复杂包依赖、部分 SystemVerilog 语法、黑盒及外部存储器初始化文件可能导致综合失败或路径缺失。修改源码后请重新运行命令。

设置环境变量 `SVLS_TEST_YOSYS=1` 后，文末的测试还会执行真实综合和编辑器报告跳转检查。

## FPGA 资源与 ASIC 面积

使用上面的 Yosys 环境，打开 [timing_leaf.sv](examples/timing_leaf.sv) 试用。两条命令都分析当前编辑器快照，包含尚未保存的改动。

| 分析范围 | VS Code 命令面板 | Vim 和 Neovim |
| --- | --- | --- |
| 光标所在模块 | `SVLS: Analyze Resources (Current Module)` | `:SVLSResources` |
| 指定顶层和子实例 | `SVLS: Analyze Resources (Top Module)`，选择 `timing_top` | `:SVLSResources timing_top` |

**FPGA** 采用 Xilinx 7 系列映射，保留层级，省略 I/O 和时钟缓冲。以 Yosys 0.33 的 [timing_top.sv](examples/timing_top.sv) 为例，顶层自身使用 64 个 LUT，子实例 `u_add` 使用 8 个，总计 72 个。实例表按本层 LUT 数量降序排列，百分比表示该实例占设计总 LUT 的比例。选择文件行号可跳到例化位置或模块定义。重复例化按每个实例累加，最多展示按层级遍历的前 200 个实例，总量包含全部实例。

LUT 统计逻辑查找表原语，FF 统计触发器，DSP48 统计乘加单元。一个 RAMB36 折算为两个 BRAM18。LUTRAM 和 SRL 按原语分别计数。具体器件的最终占用请以厂商工具的实现报告为准。

**ASIC** 使用 SKY130 HD 库展平综合，显示标准单元数、其中的触发器数、单元面积之和及组合延迟。面积不含布线、留白和电源网络。自 0.8.0 起，时序报告和资源报告均在 ABC 映射前执行 `dfflibmap`。有寄存器的设计可能与旧版延迟不同。缺少库时仍可使用 FPGA 报告。遇到黑盒或未映射单元时，相应的不完整统计不参与预算判断。

### 预算与前后对比

在项目根目录 `.svls.json` 中按需添加以下配置。示例限额仅用于演示，默认不设预算。

```json
{
  "resourceLimits": { "lut": 64, "ff": 16, "dsp": 0, "bram18": 2, "areaUm2": 1500, "delayNs": 5 }
}
```

还可设置 `carry4`、`muxf7`、`muxf8`、`lutram`、`srl`、`cells` 和 `flops`。计数为非负整数，面积和延迟可用小数。超过限额才告警，设为 0 表示不允许使用。修改代码后再次运行，报告会标出同一服务会话、工程、顶层模块和 Yosys 版本下相对上次成功统计的变化。历史仅保存在内存中。

## 结构体补全

打开 [examples/packets.sv](examples/packets.sv)，在 `packet_demo` 的 `initial` 块里试用。包内定义了 `packet_t`，它包含 `header_t hdr` 和 `logic [31:0] data` 两个字段。

| 输入 | 建议 |
| --- | --- |
| `pkts[0].` | `hdr`、`data` |
| `pkts[0].hdr.` | `tag`、`valid`，菜单中显示字段类型和位宽 |
| `pkts[0] = '{hdr: '0, ` | `data: `，跳过已经填写的 `hdr` |
| `struct packed {logic full;} flags; flags.` | `full` |

三个编辑器里输入 `typ` 可选 `typedef struct …` 生成具名类型，输入 `str` 可选 `struct packed …` 生成内联结构体。数组下标会被跳过以查找元素类型，服务不检查索引或位选是否合法。

## Neovim 和 Vim 持久启用

把仓库根目录加入编辑器的 `runtimepath`。下面的示例假设仓库位于 `~/supportverilog`。请根据实际位置调整路径，重启后打开 `.sv`、`.svh`、`.v`、`.vh` 文件即可。插件也会响应 `systemverilog` 和 `verilog` 文件类型。

**Neovim** 的 `init.lua`

```lua
vim.opt.runtimepath:prepend(vim.fn.expand('~/supportverilog'))
-- 可选，指定解释器或关闭自动弹窗
-- vim.g.svls_python = 'C:/Python313/python.exe'
-- vim.g.svls_auto = 0
```

**Vim** 的 `vimrc` 或 Neovim 的 `init.vim`

```vim
set nocompatible
execute 'set runtimepath^=' . fnameescape(expand('~/supportverilog'))
" let g:svls_python = 'python'
" let g:svls_auto = 0
```

Windows 默认运行 `python`，其他平台优先运行 `python3`。解释器选项只接受可执行文件路径，不带额外参数。客户端会为相关缓冲区设置 `omnifunc`。默认输入至少两个标识符字符后稍停，或输入点号、双冒号、美元符号、反引号时触发补全。关闭自动弹窗后仍可手动触发。

### Vim 和 Neovim 模板

带 `…` 的候选会展开模板，普通候选只插入名称。输入 `typ`，用 **Ctrl-N / Ctrl-P** 选中 `typedef struct …`，按 **Ctrl-Y** 展开。直接输入 `logic ready;` 替换选中的字段，按 **Tab** 修改类型名为 `packet_t`，再按 **Tab** 到达模板末尾。

```systemverilog
typedef struct packed {
    logic ready;
} packet_t;
```

Vim 客户端自带本项目模板所需的编号占位符支持，无需安装额外的 snippet 插件。**Tab** 前进，**Shift-Tab** 后退，**Esc** 退出。离开占位符时会同步重复引用，例如 `for` 模板中的循环变量。模板结束后恢复原来的按键映射。Neovim 使用内置的模板引擎。

其他 LSP 客户端可直接以 `python /path/to/svls.py` 为启动命令，使用标准输入输出，支持 snippet 的客户端会收到模板。已有 LSP 管理插件时选择一种接入方式，避免重复启动。

## 索引和限制

- VS Code 使用打开的工作区文件夹，单独打开文件时扫描所在目录。Neovim 和 Vim 向上寻找最近的 `.svls.json`、`.git` 或 `.svls-root`，找不到则使用当前文件所在目录。多目录工程可在启动编辑器前，在共同根目录创建配置文件或空文件 `.svls-root`。
- 初始化时递归扫描最多 1500 个 HDL 文件，每个最多 2 MB。跳过隐藏目录、`build`、`obj_dir`、`vendor`、`node_modules` 和 `__pycache__`。大型工程首次请求可能等待扫描完成。
- 打开的缓冲区优先使用未保存内容。VS Code 会监听工作区内 HDL 文件变化。Neovim 和 Vim 用户可打开或重新加载外部改动的依赖以刷新索引。
- 轻量解析器识别常见的模块、端口、参数、信号、函数、任务、包导入、类、接口、枚举、结构体和宏定义。按大小写匹配前缀，在注释和字符串内抑制补全。
- 条件判断支持单个宏名，暂不展开宏体、不计算复合条件、不解析动态头文件路径或编译文件列表。同名定义、继承、复杂作用域和类型推导可能造成漏报或多报。当前不提供跳转或重构。

## 从源码构建 VS Code 扩展

构建使用 Node.js 24 和 pnpm 11。在仓库根目录运行以下命令。安装现成 VSIX 时无需执行。

```sh
pnpm install --frozen-lockfile --ignore-scripts
pnpm run package
```

## 验证

Python 测试遍历 6 个宏的 64 种组合，核对端口高亮和补全结果。另有用例覆盖 128 层条件嵌套、循环包含、未保存的头文件、编辑中的残缺代码和 UTF-16 位置。预期分支由测试用例给出，无需外部仿真器。

VS Code 集成测试需要先构建客户端。在仓库根目录使用 PowerShell 运行以下命令，扩展测试窗口将在结束后自动关闭。

```powershell
code --user-data-dir "$env:TEMP/svls-code-test-data" --extensions-dir "$env:TEMP/svls-code-test-extensions" --disable-extensions --extensionDevelopmentPath="$PWD" --extensionTestsPath="$PWD/tests/vscode.js" "$PWD/examples" --wait
```

在仓库根目录运行以下测试。如果系统使用 `python3`，请将命令中的 `python` 换成 `python3`。最后两条命令会模拟输入并检查自动候选菜单，Vim 的自动测试需要交互终端。

```sh
python -m unittest discover -s tests -v
nvim --headless -u NONE -i NONE -n -l tests/nvim.lua
vim -Nu NONE -i NONE -n -es -V1 -S tests/vim.vim
vim -Nu NONE -i NONE -n -es -V1 -S tests/snippets.vim
nvim --headless -u NONE -i NONE -n -c "luafile tests/auto.lua"
vim -Nu NONE -i NONE -n -N -S tests/auto.vim
```

协议和客户端接口可参考 [LSP 规范](https://microsoft.github.io/language-server-protocol/specifications/lsp/3.17/specification/)、[Neovim LSP 帮助](https://neovim.io/doc/user/lsp/) 和 [Vim LSP channel 帮助](https://vimhelp.org/channel.txt.html#language-server-protocol)。
