"""Conservative live checks over the same active source used for completion."""

from bisect import bisect_right
import re

from .completion import expression_type, visible
from .index import OPEN, PORTS, TYPES, identifier
from .semantic import units
from .timing import TimingSettings, check_timing

BLOCKS = {w: "end" + w for w in (
    "module", "interface", "package", "class", "program", "function", "task",
    "generate", "case", "primitive", "specify", "checker",
)}
BLOCKS.update(begin="end", fork="join", casex="endcase", casez="endcase",
              randcase="endcase", macromodule="endmodule")
CLOSERS = set(BLOCKS.values()) | {"join_any", "join_none"}
STARTERS = TYPES | {"assign", "always", "always_comb", "always_ff", "initial", "typedef",
                    "localparam", "parameter", "module", "function", "task"}
LITERAL = re.compile(r"(\d[\d_]*)'[sS]?[bodhBODH]")
VECTOR = {"wire", "reg", "logic", "bit", "tri"}


class Reporter:
    def __init__(self, doc):
        self.doc = doc
        self.lines = [0] + [m.end() for m in re.finditer("\n", doc.text)]
        self.items = []
        self.insertions = []
        shift = 0
        for pos, size in doc.pre.insertions:
            shift += size
            self.insertions.append((pos + shift, shift, size))

    def physical(self, pos):
        for end, shift, size in reversed(self.insertions):
            if pos >= end:
                return pos - shift
            if pos >= end - size:
                return None
        return pos

    def add(self, pos, length, code, message, severity=1):
        if pos is None or len(self.items) >= 100:
            return
        line = bisect_right(self.lines, pos) - 1
        text = self.doc.text
        start = units(text[self.lines[line]:pos])
        end = start + units(text[pos:pos + length].split("\n")[0].rstrip("\r"))
        span = {"start": {"line": line, "character": start}, "end": {"line": line, "character": end}}
        self.items.append({"range": span, "message": message, "severity": severity,
                           "code": code, "source": "svls"})

    def token(self, idx, code, message, severity=1):
        self.add(self.physical(self.doc.starts[idx]), len(self.doc.tokens[idx]), code, message, severity)


def structure(doc, report):
    for issue in doc.pre.issues:
        report.add(*issue)
    for start, _, closed in doc.ignored:
        if not closed and not doc.source.startswith("//", start):
            report.add(report.physical(start), 1, "unterminated", "Unterminated string or block comment")
    t = doc.tokens
    stack = []
    brackets = []
    for i, word in enumerate(t):
        prev = t[i - 1] if i else ""
        if word in OPEN:
            brackets.append(i)
        elif word in OPEN.values():
            if not brackets or OPEN[t[brackets[-1]]] != word:
                report.token(i, "delimiter", f"Unexpected '{word}'")
            else:
                brackets.pop()
        if word in BLOCKS:
            # Prototypes, forward types, interface classes and disable fork
            # are not block openers.
            if (word == "fork" and prev in {"disable", "wait"}
                    or word == "interface" and (prev == "virtual" or t[i+1:i+2] == ["class"])
                    or word == "class" and prev == "typedef"
                    or word in {"function", "task", "module", "interface"} and
                    any(w in {"extern", "pure", "import", "export"} for w in t[max(0, i-3):i]
                        if ";" not in t[max(0, i-3):i])):
                continue
            stack.append((BLOCKS[word], i))
        elif word in CLOSERS:
            close = "join" if word.startswith("join") else word
            if not stack or stack[-1][0] != close:
                if not any(name == close for name, _ in stack):
                    report.token(i, "block", f"Unexpected '{word}'")
                    continue
                while stack[-1][0] != close:
                    expected, start = stack.pop()
                    report.token(start, "block", f"Missing '{expected}' before '{word}'")
            stack.pop()
        if word == "=" and t[i+1:i+2] == [";"]:
            report.token(i, "expression", "Expected an expression after '='")
        if not i or brackets or word not in STARTERS | CLOSERS:
            continue
        if not (identifier(prev) or prev[0].isdigit() or prev in {")", "]"}):
            continue
        if i > 1 and t[i-2] == ":" or prev == "]" and word in TYPES:
            continue
        if prev == ")" and i-1 in doc.pairs:
            left = doc.pairs[i-1]
            if left and t[left-1] in {"if", "for", "while", "repeat", "foreach", "@", "#", "case", "casex", "casez"}:
                continue
        if word in CLOSERS or "\n" in doc.source[doc.starts[i-1]:doc.starts[i]]:
            report.token(i-1, "semicolon", "Expected ';' after this statement")
    for i in brackets:
        report.token(i, "delimiter", f"Missing '{OPEN[t[i]]}'")
    for expected, i in stack:
        report.token(i, "block", f"Missing '{expected}'")


def width(t, i):
    """Only infer a scalar or a single packed dimension with literal bounds."""
    if i and t[i-1] in VECTOR:
        return 1
    if i >= 6 and t[i-6] in VECTOR and t[i-5:i:2] == ["[", ":", "]"]:
        a, b = t[i-4], t[i-2]
        if a.isdecimal() and b.isdecimal() and max(len(a), len(b)) < 10:
            return abs(int(a) - int(b)) + 1


def check_bindings(doc, report, i, symbols):
    # A known module followed by optional #(...) and an instance name.
    t = doc.tokens
    module = symbols.get(t[i])
    if not module or module.detail not in {"module", "interface"}:
        return
    j = i + 1
    if t[j:j+2] == ["#", "("]:
        j = doc.pairs.get(j + 1, len(t)) + 1
    if j + 1 >= len(t) or not identifier(t[j]) or t[j+1] != "(" or j + 1 not in doc.pairs:
        return
    end = doc.pairs[j+1]
    j += 2
    while j < end:
        if t[j] == "." and identifier(t[j+1]) and t[j-1] in {"(", ","}:
            port = module.members.get(t[j+1])
            if port is None or port.category != "port":
                report.token(j+1, "port", f"Unknown port '{t[j+1]}' on '{module.name}'")
        j = doc._next(j)


def check_symbols(doc, documents, report):
    t = doc.tokens
    seen, widths = {}, {}
    blocks = []
    scopes = iter(sorted({s.start for s in doc.scopes} | {s.end + 1 for s in doc.scopes}))
    boundary = next(scopes)
    symbols = {}
    for i, word in enumerate(t):
        if word in {"begin", "fork"}:
            blocks.append(i)
        if word in {"end", "join", "join_any", "join_none"} and blocks:
            blocks.pop()
        if i in doc.declarations:
            owner, sym = doc.declarations[i]
            key = (id(owner), tuple(blocks), word)
            if key in seen and sym.category != "port" and t[max(0, i-3):i].count("for") == 0:
                report.token(i, "duplicate", f"Duplicate declaration of '{word}'", 2)
            seen[key] = i
            widths[id(sym)] = width(t, i)
        if not identifier(word) or report.physical(doc.starts[i]) is None:
            continue
        if doc.starts[i] >= boundary:
            symbols = visible(doc, doc.starts[i], documents)
            while doc.starts[i] >= boundary:
                boundary = next(scopes, len(doc.source) + 1)
        if i and t[i-1] == ".":
            owner = expression_type(doc, i - 2, symbols)
            if owner and owner.kind == 22 and word not in owner.members:
                report.token(i, "member", f"Unknown field '{word}' on '{owner.name}'")
            continue
        if i + 1 < len(t) and (identifier(t[i+1]) or t[i+1] == "#"):
            check_bindings(doc, report, i, symbols)
        if t[i+1:i+2] == ["="]:
            rhs = i + 2
        elif t[i+1:i+3] == ["<", "="]:
            rhs = i + 3
        else:
            continue
        if rhs >= len(t) or i in doc.declarations or i and t[i-1] not in {"assign", "begin", ";", "else", "initial"}:
            continue
        if word not in symbols:
            report.token(i, "undeclared", f"Possibly undeclared signal '{word}'", 2)
        j = rhs
        while j < len(t) and t[j] not in {";", "end", "endmodule", "begin", "="}:
            if (identifier(t[j]) and t[j] not in symbols and t[j-1] not in {".", "::", "'"}
                    and t[j+1:j+2] not in (["("], ["::"], [":"])):
                report.token(j, "undeclared", f"Possibly undeclared signal '{t[j]}'", 2)
            j += 1
        if j != rhs + 1:
            continue
        lhs_width = widths.get(id(symbols.get(word)))
        literal = LITERAL.match(t[rhs])
        rhs_width = (int(literal[1]) if literal and len(literal[1]) < 10
                     else widths.get(id(symbols.get(t[rhs]))))
        if lhs_width and rhs_width and rhs_width > lhs_width:
            report.token(rhs, "width", f"Assignment truncates {rhs_width} bits to {lhs_width} bits", 2)


def diagnose(doc, documents, timing=TimingSettings()):
    report = Reporter(doc)
    structure(doc, report)
    check_symbols(doc, documents, report)
    check_timing(doc, report, timing)
    return report.items
