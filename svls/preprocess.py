"""Select active SystemVerilog branches without expanding ordinary macro calls."""

from dataclasses import dataclass
import re

IDENT = r"[a-zA-Z_][a-zA-Z_0-9$]*"
# Consume comments, strings and logical define lines as units. A directive can
# also be inline (common in ANSI port lists), so never discard its whole line.
DIRECTIVE = re.compile(
    r'//[^\n]*|/\*.*?(?:\*/|\Z)|"(?:\\.|[^"\\\n])*(?:"|(?=\n)|\Z)|'
    r'`(?:(?P<define>define)[ \t]+(?P<macro>' + IDENT + r')[^\n]*(?:(?<=\\)\n[^\n]*|(?<=\\\r)\n[^\n]*)*'
    r'|(?P<test>ifdef|ifndef|elsif|undef)[ \t]+(?P<name>' + IDENT + r')'
    r'|(?P<simple>else|endif|undefineall)(?![\w$])'
    r'|include[ \t]+"(?P<include>[^"\r\n]+)")', re.S
)
MACRO_ARGUMENT = re.compile(r"`(?:ifdef|ifndef|elsif|undef)[ \t]+$")


@dataclass
class Branch:
    parent: bool
    taken: bool
    start: int
    had_else: bool = False


class Preprocessor:
    def __init__(self, defines=(), loader=None, filter_for=None):
        self.initial = set(defines)
        self.defined = self.initial.copy()
        self.loader = loader
        self.filter_for = filter_for
        self.events = []
        self.inactive = []
        self.directives = []
        self.issues = []
        self.insertions = []
        self.dependencies = set()
        self.referenced = set()
        self.remaining = 4_000_000
        self.files_left = 128

    def names_at(self, cursor):
        names = self.initial.copy()
        for pos, action, name in self.events:
            if pos > cursor:
                break
            if action == "define":
                names.add(name)
            elif action == "undef":
                names.discard(name)
            else:
                names = self.initial.copy()
        return names

    def source_offset(self, cursor):
        return cursor + sum(size for pos, size in self.insertions if pos <= cursor)

    def _include(self, path, name, ancestors, pos, active):
        if not self.loader or len(ancestors) >= 32 or not self.files_left:
            return ""
        result = self.loader(path, name, self.dependencies, active)
        if not result:
            if active and len(ancestors) == 1:
                self.issues.append((pos - len(name) - 1, len(name), "include",
                                    f'Cannot resolve include "{name}"'))
            return ""
        target, text = result
        self.referenced.add(target)
        if not active or target in ancestors or len(text) > self.remaining:
            return ""
        self.remaining -= len(text)
        self.files_left -= 1
        return "\n" + self.run(text, target, ancestors + (target,), pos) + "\n"

    def run(self, text, path=None, ancestors=None, origin=None):
        if "`" not in text:
            return text
        if ancestors is None:
            ancestors = (path,)
        # Resolve each physical file independently, including nested headers.
        filtering = self.filter_for is None or self.filter_for(path)
        parts, stack = [], []
        active = True
        start = 0

        def emit(end):
            fragment = text[start:end]
            if not active and origin is None:
                self.inactive.append((start, end))
            parts.append(fragment if active else re.sub(r"[^\r\n]", " ", fragment))

        for match in DIRECTIVE.finditer(text):
            if match[0][0] != "`":
                continue
            emit(match.start())
            parts.append(re.sub(r"[^\r\n]", " ", match[0]))
            start = match.end()
            pos = start if origin is None else origin
            op = match["test"] or match["simple"] or match["define"]
            name = match["name"] or match["macro"]
            if origin is None:
                # Branch boundaries stay visible even as the selected arm changes.
                visible = stack[-1].parent if stack and op in {"elsif", "else", "endif"} else active
                if not visible:
                    self.directives.append((match.start(), start, "inactive"))
                else:
                    self.directives.append((match.start(), match.start() + 1 + len(op or "include"), "macro"))
                    if name:
                        self.directives.append((*match.span("name" if match["name"] else "macro"), "macro"))
                    elif match["include"]:
                        self.directives.append((match.start("include") - 1, start, "string"))
            if origin is None and op in {"elsif", "else", "endif"}:
                if not stack or (op != "endif" and stack[-1].had_else):
                    self.issues.append((match.start(), len(op) + 1, "directive", f"Unexpected `{op}"))
            if not filtering and op in {"ifdef", "ifndef", "elsif", "else", "endif"}:
                # Alternative final ports and enum values often have no comma
                # between them. Use one byte of the masked directive as a separator.
                if op in {"else", "elsif"}:
                    parts[-1] = "," + parts[-1][1:]
            if op in ("ifdef", "ifndef"):
                chosen = (name in self.defined) == (op == "ifdef")
                stack.append(Branch(active, chosen, match.start()))
                active = not filtering or (active and chosen)
            elif op in ("elsif", "else"):
                if stack:
                    frame = stack[-1]
                    chosen = not frame.taken and not frame.had_else and (
                        op == "else" or name in self.defined
                    )
                    frame.had_else |= op == "else"
                    frame.taken |= chosen
                    active = not filtering or (frame.parent and chosen)
            elif op == "endif":
                if stack:
                    active = stack.pop().parent
            elif match["include"]:
                body = self._include(path, match["include"], ancestors, pos, active)
                parts.append(body)
                if origin is None and body:
                    self.insertions.append((start, len(body)))
            elif active:
                self.events.append((pos, op, name))
                if op == "define":
                    self.defined.add(name)
                elif op == "undef":
                    self.defined.discard(name)
                else:
                    self.defined = self.initial.copy()
        emit(len(text))
        if origin is None:
            for frame in stack:
                self.issues.append((frame.start, 6, "directive", "Missing `endif"))
        return "".join(parts)
