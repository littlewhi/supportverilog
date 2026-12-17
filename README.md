# svls · SystemVerilog 补全

用 Python 标准库实现的 stdio 语言服务器，支持 VS Code、Neovim 和 Vim。运行时需要 Python 3.10+，无需 pip 或单独安装 Node.js。当前功能集中在 `textDocument/completion`。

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

例如，在示例工程输入 `coun` 并选中 `counter instance …`，即可按模块声明生成具名端口连接。默认沿用模块参数值，实例名和各端口连接可逐项修改。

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

## 结构体补全

打开 `examples/packets.sv` 试用。包内定义了 `packet_t`，它包含 `header_t hdr` 和 `logic [31:0] data` 两个字段。

| 输入 | 建议 |
| --- | --- |
| `pkts[i].` | `hdr`、`data` |
| `pkts[i].hdr.` | `tag`、`valid`，菜单中显示字段类型和位宽 |
| `pkts[0] = '{hdr: '0, ` | `data: `，跳过已经填写的 `hdr` |
| `struct packed {logic full;} flags; flags.` | `full` |

三个编辑器里输入 `typ` 可选 `typedef struct …` 生成具名类型，输入 `str` 可选 `struct packed …` 生成内联结构体。数组下标会被跳过以查找元素类型，服务不检查索引或位选是否合法。

## Neovim 和 Vim 持久启用

把仓库根目录加入编辑器的 `runtimepath`。将下面的示例路径换成实际路径，重启后打开 `.sv`、`.svh`、`.v`、`.vh` 文件即可。插件也会响应 `systemverilog` 和 `verilog` 文件类型。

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

- VS Code 使用打开的工作区文件夹，单独打开文件时扫描所在目录。Neovim 和 Vim 向上寻找最近的 `.git` 或空文件 `.svls-root`，找不到则使用当前文件所在目录。多目录工程可在共同根目录创建 `.svls-root`。
- 初始化时递归扫描最多 1500 个 HDL 文件，每个最多 2 MB。跳过隐藏目录、`build`、`obj_dir`、`vendor`、`node_modules` 和 `__pycache__`。大型工程首次请求可能等待扫描完成。
- 打开的缓冲区优先使用未保存内容。VS Code 会监听工作区内 HDL 文件变化。Neovim 和 Vim 用户可打开或重新加载外部改动的依赖以刷新索引。
- 轻量解析器识别常见的模块、端口、参数、信号、函数、任务、包导入、类、接口、枚举、结构体和宏定义。按大小写匹配前缀，在注释和字符串内抑制补全。
- 未实现完整预处理、宏展开、编译顺序、继承和复杂类型推导。条件编译、同名定义、复杂作用域可能造成漏报或多报。当前不提供语法诊断、跳转或重构。

## 从源码构建 VS Code 扩展

构建使用 Node.js 24 和 pnpm 11。在仓库根目录运行以下命令。安装现成 VSIX 时无需执行。

```sh
pnpm install --frozen-lockfile --ignore-scripts
pnpm run package
```

## 验证

VS Code 集成测试需要先构建客户端。在仓库根目录使用 PowerShell 运行以下命令，扩展测试窗口将在结束后自动关闭。

```powershell
code --user-data-dir "$env:TEMP/svls-code-test-data" --extensions-dir "$env:TEMP/svls-code-test-extensions" --disable-extensions --extensionDevelopmentPath="$PWD" --extensionTestsPath="$PWD/tests/vscode.js" "$PWD/examples" --wait
```

在仓库根目录运行。最后两条命令会模拟输入并检查自动候选菜单，Vim 的自动测试需要交互终端。

```sh
python -m unittest discover -s tests -v
nvim --headless -u NONE -i NONE -n -l tests/nvim.lua
vim -Nu NONE -i NONE -n -es -V1 -S tests/vim.vim
vim -Nu NONE -i NONE -n -es -V1 -S tests/snippets.vim
nvim --headless -u NONE -i NONE -n -c "luafile tests/auto.lua"
vim -Nu NONE -i NONE -n -N -S tests/auto.vim
```

协议和客户端接口可参考 [LSP 规范](https://microsoft.github.io/language-server-protocol/specifications/lsp/3.17/specification/)、[Neovim LSP 帮助](https://neovim.io/doc/user/lsp/) 和 [Vim LSP channel 帮助](https://vimhelp.org/channel.txt.html#language-server-protocol)。
