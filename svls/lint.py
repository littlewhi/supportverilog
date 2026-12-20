"""Optional save-time diagnostics from a user-selected HDL tool."""

from pathlib import Path
import re
import subprocess

from .semantic import units

SLANG = re.compile(r"(.+?):(\d+):(\d+): (error|warning|fatal error): (.*)")
VERILATOR = re.compile(r"%(Error|Warning)(?:-[\w-]+)?: (.+?):(\d+)(?::(\d+))?: (.*)")


def parse_output(output, tool, root, path, text):
    lines = text.split("\n")
    result = []
    for row in output.splitlines():
        if tool == "slang":
            match = SLANG.fullmatch(row)
            if not match:
                continue
            filename, line, col, level, message = match.groups()
        else:
            match = VERILATOR.fullmatch(row)
            if not match:
                continue
            level, filename, line, col, message = match.groups()
        if root / filename != path or not 1 <= int(line) <= len(lines):
            continue
        index = int(line) - 1
        source = lines[index].rstrip("\r")
        start = len(source.encode("utf8")[:int(col or 1)-1].decode("utf8", "ignore"))
        span = {"start": {"line": index, "character": units(source[:start])},
                "end": {"line": index, "character": units(source[:start+1])}}
        result.append({"source": tool, "message": message, "range": span,
                       "severity": 2 if level.lower() == "warning" else 1})
        if len(result) >= 100:
            break
    return result


def lint(exe, root, path, text, sources, dirs, defines):
    tool = exe.stem.lower()
    if not exe.is_absolute() or tool not in ("slang", "verilator") or exe.suffix.lower() not in ("", ".exe"):
        raise ValueError("SVLS_LINTER must be an absolute path to slang or verilator")
    args = [str(exe), "--lint-only"]
    if tool == "slang":
        args.append("--quiet")
    args.extend("-I" + str(d) for d in dirs)
    args.extend("-D" + d for d in defines)
    args.extend(str(source) for source in sources)
    run = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         cwd=root, timeout=10, encoding="utf8", errors="replace",
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    diagnostics = parse_output(run.stdout, tool, root, path, text)
    if run.returncode and not diagnostics:
        raise RuntimeError(run.stdout[:300] or f"{tool} exited with code {run.returncode}")
    return diagnostics
