# svls · SystemVerilog completion

**English** · [简体中文](README.zh-CN.md)

svls brings SystemVerilog completion to **VS Code, Neovim, and Vim**. Type `pkts[0].hdr.` to see the fields of a nested struct, or type a module name to generate an instance with named port connections.

The server communicates over stdio and uses the Python 3.10+ standard library. You don't need third-party Python packages or a separate Node.js installation to use it. The supported LSP feature is `textDocument/completion`.

[VS Code](#vs-code) · [Neovim and Vim](#try-neovim-or-vim) · [Struct completion](#struct-completion) · [Tests](#tests)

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

- VS Code uses the open workspace folders or the file's directory for a standalone file. Neovim and Vim look upward for the nearest `.git` or `.svls-root`, falling back to the file's directory. For a project spread across several directories, create an empty `.svls-root` at their common root.
- The initial scan indexes up to 1,500 HDL files of up to 2 MB each. It skips hidden directories, `build`, `obj_dir`, `vendor`, `node_modules`, and `__pycache__`. The first request may take longer in a large project.
- Unsaved buffers take precedence over files on disk. VS Code watches HDL files in the workspace. In Neovim or Vim, open or reload dependencies changed by external tools to refresh the index.
- The lightweight parser recognizes common modules, ports, parameters, signals, functions, tasks, package imports, classes, interfaces, enums, structs, and macro definitions. Prefix matching is case-sensitive. The server suppresses suggestions inside comments and strings.
- The parser does not fully handle preprocessing, macro expansion, compilation order, inheritance, or complex type inference. Conditional compilation, duplicate names, and nested scopes can lead to missing or extra suggestions. Diagnostics, go-to-definition, and refactoring are outside the current feature set.

## Build the VS Code extension

The build uses Node.js 24 and pnpm 11. Run these commands from the repository root. Skip this step if you use the prebuilt VSIX.

```sh
pnpm install --frozen-lockfile --ignore-scripts
pnpm run package
```

## Tests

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
