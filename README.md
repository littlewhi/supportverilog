# svls · SystemVerilog completion and highlighting

**English** · [简体中文](README.zh-CN.md)

svls brings SystemVerilog completion to **VS Code, Neovim, and Vim**. Type `pkts[0].hdr.` to see the fields of a nested struct, or type a module name to generate an instance with named port connections.

The server communicates over stdio and uses the Python 3.10+ standard library. You don't need third-party Python packages or a separate Node.js installation to use it. It provides `textDocument/completion` and `textDocument/semanticTokens/full`.

[VS Code](#vs-code) · [Neovim and Vim](#try-neovim-or-vim) · [Highlighting](#semantic-highlighting) · [Conditional compilation](#conditional-compilation) · [Struct completion](#struct-completion) · [Tests](#tests)

## Get the project

```sh
git clone https://github.com/littlewhi/supportverilog.git
cd supportverilog
```

If you only use VS Code, you can [download the VSIX directly](https://github.com/littlewhi/supportverilog/raw/refs/heads/main/svls-systemverilog.vsix).

## VS Code

1. In VS Code 1.82 or later, open the Command Palette and run **Extensions: Install from VSIX...**. Select `svls-systemverilog.vsix`. Alternatively, run `code --install-extension ./svls-systemverilog.vsix` from the repository root.
2. Open a `.sv`, `.svh`, `.v`, or `.vh` file in a trusted workspace. Check that the language mode in the status bar reads **SystemVerilog** or **Verilog**. The extension includes the server, basic syntax highlighting, and bracket pairing.
3. Type `alw` or `mod` and choose a snippet marked with `…`. Use **Ctrl+Space** to request suggestions and **Tab** to move between placeholders. If another application uses that shortcut, run **Trigger Suggest** from the Command Palette.

To try module instantiation, open the [examples](examples) folder. On a new line inside `module top` in [top.sv](examples/top.sv), type `coun` and select `counter instance …`. svls reads the declaration in [counter.sv](examples/counter.sv) and generates the following connections.

```systemverilog
counter u_counter (
    .clk(clk),
    .rst_n(rst_n),
    .count(count)
);
```

The snippet keeps the module's default parameter values. The example already has a `u_counter` instance. If you keep the new instance, rename it to `u_counter2` and adjust its port connections.

If the server fails to start, set `svls.pythonPath` in your user settings to the Python executable, such as `C:/Python313/python.exe`. Run **Developer: Reload Window** and check **SystemVerilog (SVLS)** in the Output panel.

## Try Neovim or Vim

Use Neovim 0.11+ or Vim 9.1+ with `+job`, `+channel`, `+timers`, and `utf16idx()`. The clients have been tested with Python 3.13, Neovim 0.12, and Vim 9.2 from Git for Windows.

Run either command from the repository root to try the plugin without changing your configuration.

```sh
nvim -u NONE --cmd "set runtimepath^=." --cmd "runtime plugin/svls.vim" examples/top.sv
vim -Nu NONE --cmd "set runtimepath^=." --cmd "runtime plugin/svls.vim" examples/top.sv
```

Start a new line inside `module top` and type `alw`. After a short pause, the menu should show `always_comb`, `always_ff`, and other matches. To trigger completion manually, press **Ctrl-X** followed by **Ctrl-O**. Use **Ctrl-N / Ctrl-P** to select an item, **Ctrl-Y** to accept, and **Ctrl-E** to cancel.

| Type | Expected suggestions |
| --- | --- |
| `u_counter.` | Instance members such as `count`, `rst_n`, and `WIDTH` |
| `counter_pkg::` | Package members `state_t`, `IDLE`, and `RUN` |
| `counter #(.` | The overridable parameter `WIDTH` |
| `counter dut (.clk(clk), .` | The two remaining ports, `rst_n` and `count` |
| `$dis` | `$display` |
| `` `if `` | Compiler directives such as `` `ifdef `` and `` `ifndef `` |

## Semantic highlighting

SVLS uses the completion index to distinguish module names, instances, ports, parameters, package types, struct fields, enum values, functions, tasks and macros. Colors follow the editor theme. VS Code enables semantic highlighting by default for both languages. Neovim uses its built-in LSP client. Vim uses text properties (`+textprop`) and keeps completion available on builds without them.

Open [conditional_modes.sv](examples/conditional_modes.sv) to see how the [header](examples/conditional_modes.svh), nested conditions and struct fields interact. Inactive code is dimmed (`comment.inactive`). Turn off filtering for the file to restore normal highlighting across all branches. To test the following configurations, change `defines` in the project settings below.

| Defined macros | Active output | Fields after `sample.` |
| --- | --- | --- |
| None | `generic_valid` | `valid`, `channel` |
| `FPGA` | `fast_valid` | `valid`, `channel` |
| `FPGA`, `SMALL` | `small_valid` | `valid`, `channel` |
| `SIM`, `TRACE`, `FPGA` | `wave_valid` | `valid`, `trace_id` |

An open header uses its own starting definitions. An include site also sees macros defined earlier in the including file, so its active branches may differ.

## Conditional compilation

By default, the server indexes only the active branches of `` `ifdef ``, `` `ifndef ``, `` `elsif ``, `` `else ``, and `` `endif ``, including nested conditions. This affects ports, instance snippets, struct fields, and other declarations. Inside an inactive branch you can still complete compiler directives.

### Switch filtering on or off

**On** shows only active declarations. **Off** makes all branches available for completion, including code inside an inactive branch. The switch affects highlighting and suggestions only. It does not change the compiler or the HDL files.

| Scope | VS Code Command Palette | Vim and Neovim |
| --- | --- | --- |
| Project default | `SVLS: Toggle Conditional Compilation (Project)` | `:SVLSConditional` |
| Current file | `SVLS: Toggle Conditional Compilation (Current File)` | `:SVLSConditionalFile` |

Run the command in a Verilog or SystemVerilog buffer. These overrides last until you reset them or restart the server. In VS Code, use the matching **SVLS: Reset Conditional Compilation** command. In Vim and Neovim, both commands accept `on`, `off`, `toggle`, `status`, or `reset`. For example, `:SVLSConditionalFile off` shows all branches in the current file and `:SVLSConditionalFile reset` removes that temporary override.

### Save project defaults

Set `conditionalCompilation` in `.svls.json` to change the project default. Use `conditionalCompilationFiles` for exceptions. A file setting takes precedence over the project default in either direction. At each scope, a temporary command overrides the saved setting.

```json
{
  "conditionalCompilation": true,
  "conditionalCompilationFiles": {
    "rtl/device.sv": false,
    "include/flags.svh": true
  }
}
```

Keys are exact paths relative to the project root. Each file uses its own setting, including headers read through `` `include ``. To see all branches of a module from a testbench, turn filtering off for the file that **declares** the module. Remove the file entry to inherit the project default. With filtering off, the parser reads branches in source order. Duplicate names can mask each other, and an instance snippet can list mutually exclusive ports.

### Define macros and include directories

Add these optional keys to the same `.svls.json` at the project root. The server checks for changes on the next highlighting or completion request.

```json
{
  "defines": ["SIM", "WIDTH=8"],
  "includeDirs": ["include", "rtl/include"]
}
```

Try `dut.` inside `conditional_demo` in [conditional.sv](examples/conditional.sv). Alongside `clk`, the menu shows `sim_valid` with the above configuration, `trace_valid` if `TRACE` is defined, or `hw_valid` if neither macro is defined. The first matching branch wins. Even `SIM=0` counts as defined. Remove `SIM` to disable it.

- Each source file starts with the project defines. Active `` `define `` and `` `undef `` directives take effect in source order. `` `undefineall `` restores the project defines. A macro in an unrelated file does not select a branch.
- For `` `include "flags.svh" ``, the server searches the including file's directory, the configured directories in order, then the project root. Paths must stay inside the project. The server follows nested includes and guards against cycles. Each source has a budget of 128 included files, 32 levels including the source, and 4 million included characters.
- Type `` `if `` for conditional and header guard snippets. After `` `ifdef ``, `` `ifndef ``, `` `elsif ``, or `` `undef ``, request completion to see the macros defined at the cursor.

## Struct completion

Open [examples/packets.sv](examples/packets.sv) and try these expressions inside the `initial` block of `packet_demo`. The package defines `packet_t` with two fields, `header_t hdr` and `logic [31:0] data`.

| Type | Expected suggestions |
| --- | --- |
| `pkts[0].` | `hdr` and `data` |
| `pkts[0].hdr.` | `tag` and `valid`, with field types and bit widths |
| `pkts[0] = '{hdr: '0, ` | `data: ` only, since `hdr` already has a value |
| `struct packed {logic full;} flags; flags.` | `full` |

In all three editors, type `typ` and choose `typedef struct …` for a named type, or type `str` and choose `struct packed …` for an inline struct. The server skips indices when resolving the element type. It does not validate array indices or bit selects.

## Configure Neovim and Vim

Add the repository root to your editor's `runtimepath`. These examples assume you cloned it into `~/supportverilog`. Adjust the path if needed, restart the editor, and open a `.sv`, `.svh`, `.v`, or `.vh` file. The plugin also activates for the `systemverilog` and `verilog` file types.

**Neovim** with `init.lua`

```lua
vim.opt.runtimepath:prepend(vim.fn.expand('~/supportverilog'))
-- Optional overrides for the interpreter and automatic suggestions
-- vim.g.svls_python = 'C:/Python313/python.exe'
-- vim.g.svls_auto = 0
```

**Vim** with `vimrc` or **Neovim** with `init.vim`

```vim
set nocompatible
execute 'set runtimepath^=' . fnameescape(expand('~/supportverilog'))
" let g:svls_python = 'python'
" let g:svls_auto = 0
```

The default interpreter is `python` on Windows and preferably `python3` elsewhere. The override accepts an executable path without arguments. The plugin sets `omnifunc` for matching buffers. Suggestions appear after a short pause when you type at least two identifier characters, or after a dot, double colon, dollar sign, or backtick. Manual completion still works with automatic suggestions disabled.

### Snippets in Vim and Neovim

Items marked with `…` expand into snippets. Plain items insert only the name. Type `typ`, use **Ctrl-N / Ctrl-P** to select `typedef struct …`, and press **Ctrl-Y**. Replace the selected field with `logic ready;`, press **Tab**, enter `packet_t`, and press **Tab** again to finish.

```systemverilog
typedef struct packed {
    logic ready;
} packet_t;
```

Vim handles numbered placeholders without an extra snippet plugin. Press **Tab** to advance, **Shift-Tab** to go back, and **Esc** to exit. Leaving a placeholder updates repeated references, such as the loop variable in a `for` snippet. Vim restores your previous mappings when the snippet ends. Neovim uses its built-in snippet engine.

For another LSP client, launch `python /path/to/svls.py` over stdio. Clients that advertise snippet support receive templates. If you use an LSP manager, configure only one integration to avoid starting duplicate servers.

## Indexing and limitations

- VS Code uses the open workspace folders or the file's directory for a standalone file. Neovim and Vim look upward for the nearest `.svls.json`, `.git`, or `.svls-root`, falling back to the file's directory. For a project spread across several directories, create a config or an empty `.svls-root` at their common root before opening the editor.
- The initial scan indexes up to 1,500 HDL files of up to 2 MB each. It skips hidden directories, `build`, `obj_dir`, `vendor`, `node_modules`, and `__pycache__`. The first request may take longer in a large project.
- Unsaved buffers take precedence over files on disk. VS Code watches HDL files in the workspace. In Neovim or Vim, open or reload dependencies changed by external tools to refresh the index.
- The lightweight parser recognizes common modules, ports, parameters, signals, functions, tasks, package imports, classes, interfaces, enums, structs, and macro definitions. Prefix matching is case-sensitive. The server suppresses suggestions inside comments and strings.
- Conditions test a single macro name. Macro body expansion, compound conditions, computed include paths, and compiler file lists are unsupported. Duplicate names, inheritance, and complex scopes or types may produce missing or extra suggestions. The server does not provide diagnostics, go-to-definition, or refactoring.

## Build the VS Code extension

The build uses Node.js 24 and pnpm 11. Run these commands from the repository root. Skip this step if you use the prebuilt VSIX.

```sh
pnpm install --frozen-lockfile --ignore-scripts
pnpm run package
```

## Tests

The Python suite compares port highlighting with completion under 64 combinations of six macros. It also covers 128 nested conditions, cyclic includes, unsaved headers, partial edits, and UTF-16 positions. Expected branches come from the test cases. No external simulator is required.

Build the VS Code client first, then run the integration test from the repository root in PowerShell. The test window closes automatically when the suite finishes.

```powershell
code --user-data-dir "$env:TEMP/svls-code-test-data" --extensions-dir "$env:TEMP/svls-code-test-extensions" --disable-extensions --extensionDevelopmentPath="$PWD" --extensionTestsPath="$PWD/tests/vscode.js" "$PWD/examples" --wait
```

Run the following tests from the repository root. Substitute `python3` for `python` if needed. The last two commands simulate typing and inspect the completion menu. The Vim menu test requires an interactive terminal.

```sh
python -m unittest discover -s tests -v
nvim --headless -u NONE -i NONE -n -l tests/nvim.lua
vim -Nu NONE -i NONE -n -es -V1 -S tests/vim.vim
vim -Nu NONE -i NONE -n -es -V1 -S tests/snippets.vim
nvim --headless -u NONE -i NONE -n -c "luafile tests/auto.lua"
vim -Nu NONE -i NONE -n -N -S tests/auto.vim
```

For protocol and editor details, see the [LSP specification](https://microsoft.github.io/language-server-protocol/specifications/lsp/3.17/specification/), [Neovim LSP documentation](https://neovim.io/doc/user/lsp/), and [Vim LSP channel documentation](https://vimhelp.org/channel.txt.html#language-server-protocol).
