"""A tolerant declaration index for partially written SystemVerilog files."""

from dataclasses import dataclass, field
import re

from .catalog import KEYWORDS
from .preprocess import IDENT, Preprocessor

WORD = re.compile(IDENT)
TOKEN = re.compile(
    r'//[^\n]*|/\*.*?(?:\*/|\Z)|"(?:\\.|[^"\\\n])*(?:"|(?=\n)|\Z)|`\w+|'
    r"\$[\w$]+|(?:\d[\d_]*)?'[sS]?[bBoOdDhH][\w?]+|'[01xXzZ]|"
    + IDENT + r"|\d[\w']*|::|[^\s]", re.S
)
DESIGNS = {"module": 9, "interface": 8, "class": 7, "package": 9, "program": 9}
ROUTINES = {"function": 3, "task": 3}
TYPES = set("""
bit byte chandle event genvar int integer logic longint real realtime reg
shortint shortreal string time wire tri uwire wand wor var type
""".split())
QUALIFIERS = {"signed", "unsigned", "automatic", "static", "const", "var", "virtual"}
PORTS = {"input", "output", "inout", "ref"}
PARAMS = {"parameter", "localparam"}
DECLARATION = TYPES | PORTS | PARAMS | QUALIFIERS
OPEN = {"(": ")", "[": "]", "{": "}"}


@dataclass
class Symbol:
    name: str
    detail: str
    kind: int = 6
    type_name: str = ""
    category: str = ""
    members: dict = field(default_factory=dict)
    package: str = ""


@dataclass
class Scope:
    start: int
    end: int
    owner: Symbol
    imports: list = field(default_factory=list)


def identifier(word):
    return word not in KEYWORDS and WORD.fullmatch(word)


class Document:
    def __init__(self, text, defines=(), loader=None, path=None, filter_for=None):
        self.text = text
        self.pre = Preprocessor(defines, loader, filter_for)
        self.source = self.pre.run(text, path)
        self.macros = {name: Symbol("`" + name, "macro", 21) for name in self.pre.defined}
        self.ignored = []
        self.tokens = []
        self.starts = []
        self.fields = set()
        self.declarations = {}
        self.pairs = {}
        stack = []
        for match in TOKEN.finditer(self.source):
            word = match[0]
            if word.startswith(("//", "/*", '"')):
                closed = (word.startswith("/*") and word.endswith("*/")) or (
                    word.startswith('"') and len(word) > 1 and word.endswith('"')
                )
                self.ignored.append((match.start(), match.end(), closed))
                continue
            i = len(self.tokens)
            if word in OPEN:
                stack.append(i)
            elif stack and word == OPEN[self.tokens[stack[-1]]]:
                left = stack.pop()
                self.pairs[left] = i
                self.pairs[i] = left
            self.tokens.append(word)
            self.starts.append(match.start())
        self.scopes = [Scope(0, len(self.source), Symbol("", "file"))]
        self._parse()

    @property
    def globals(self):
        return self.scopes[0].owner.members

    def _next(self, i):
        """Skip a balanced expression, even if it contains commas."""
        return self.pairs.get(i, i) + 1 if self.tokens[i] in OPEN else i + 1

    def _fields(self, start, end):
        """Split a port list or declaration at top-level commas."""
        segment = []
        aggregate = None
        last = None
        i = start
        while i < end and self.tokens[i] not in (";", ")"):
            word = self.tokens[i]
            if word == ",":
                yield segment, aggregate, last
                segment = []
                aggregate = None
            elif word == "{" and ("struct" in segment or "union" in segment):
                aggregate = i
            elif word == "=":
                while i < end and self.tokens[i] not in {",", ";", ")"}:
                    i = self._next(i)
                continue
            elif word not in OPEN:
                segment.append(word)
                last = i
            i = self._next(i)
        yield segment, aggregate, last

    def _aggregate(self, sym, left):
        """Index the immediate fields, descending only into inline aggregates."""
        right = self.pairs.get(left)
        if right is None:
            return
        j = left + 1
        while j < right:
            k = self._until(j, {";", "}"})
            self._declare(sym, j, k, "field")
            j = k + 1

    def _declare(self, owner, start, end, default=""):
        category, dtype = default, ""
        inline = None
        field_type = ""
        package = owner.name if owner.detail == "package" else owner.package
        for words, aggregate, last in self._fields(start, end):
            if not words or "." in words:
                continue
            head = words[0]
            if head in PORTS | PARAMS:
                category = "port" if head in PORTS else head
                dtype = ""
                inline = None
            names = [w for w in words if identifier(w)]
            if not names or names[-1] != words[-1]:
                continue
            name = names[-1]
            if aggregate is not None:
                inline = Symbol("", "struct" if "struct" in words else "union", 22, package=package)
                self._aggregate(inline, aggregate)
                dtype = ""
            elif "::" in words and len(names) >= 3:
                dtype = "::".join(names[-3:-1])
            elif len(names) > 1:
                dtype = names[-2]
            elif any(w in TYPES for w in words):
                dtype = next(w for w in reversed(words) if w in TYPES)
            # A non-ANSI port may be redeclared as a net in the module body.
            existing = owner.members.get(name)
            role = category or (existing.category if existing else "")
            if role == "field":
                self.fields.add(last)
            kind = 21 if role in PARAMS else 5 if role in {"port", "field"} else 6
            detail = " ".join(filter(None, (role, inline.detail if inline else dtype))) or "variable"
            if role == "field" and not inline:
                if not field_type:
                    name_idx = self._until(start, {name, ";"})
                    if name_idx < end:
                        field_type = " ".join(self.source[self.starts[start]:self.starts[name_idx]].split())
                detail = field_type or detail
            sym = Symbol(name, detail, kind, dtype, role, package=package)
            if inline:
                sym.members = inline.members
            self.declarations[last] = (owner, sym)
            owner.members[name] = sym

    def _until(self, i, stop):
        while i < len(self.tokens) and self.tokens[i] not in stop:
            i = self._next(i)
        return i

    def _typedef(self, owner, i):
        t = self.tokens
        end = self._until(i + 1, {";"})
        last = end - 1
        while last in self.pairs and t[last] == "]":
            last = self.pairs[last] - 1
        if last <= i + 1 or not identifier(t[last]):
            return end
        name, form = t[last], t[i + 1]
        package = owner.name if owner.detail == "package" else owner.package
        kind = {"enum": 13, "struct": 22, "union": 22}.get(form, 25)
        sym = Symbol(name, "typedef " + form, kind, package=package)
        owner.members[name] = sym
        if form not in {"struct", "union", "enum"}:
            if identifier(form):
                sym.type_name = form + "::" + t[i + 3] if t[i + 2] == "::" else form
            return end
        left = self._until(i + 2, {"{", ";"})
        if left not in self.pairs:
            return end
        right = self.pairs[left]
        if form == "enum":
            for values, _, _ in self._fields(left + 1, right):
                if values and identifier(values[0]):
                    item = Symbol(values[0], name, 20)
                    sym.members[item.name] = owner.members[item.name] = item
        else:
            self._aggregate(sym, left)
        return end

    def _parse(self):
        t = self.tokens
        stack = self.scopes.copy()
        i, n = 0, len(t)
        while i < n:
            word = t[i]
            owner = stack[-1].owner
            j = i + 1
            if word.startswith("end") and word[3:] in DESIGNS | ROUTINES:
                for level in range(len(stack) - 1, 0, -1):
                    if stack[level].owner.detail == word[3:]:
                        for scope in stack[level:]:
                            scope.end = self.starts[i]
                        del stack[level:]
                        break
            elif word in DESIGNS or word in ROUTINES:
                if i and t[i - 1] in {"extern", "virtual"} and word == "interface":
                    i += 1
                    continue
                while j < n and t[j] in QUALIFIERS:
                    j += 1
                if word in ROUTINES:
                    j = self._until(j, {"(", ";"}) - 1
                if j >= n or j <= i or not identifier(t[j]):
                    i += 1
                    continue
                sym = Symbol(t[j], word, DESIGNS.get(word, 3))
                owner.members[sym.name] = sym
                prototype = i and t[i - 1] in {"extern", "pure"}
                if not prototype:
                    scope = Scope(self.starts[i], len(self.source), sym)
                    stack.append(scope)
                    self.scopes.append(scope)
                j += 1
                if t[j:j + 2] == ["#", "("]:
                    end = self.pairs.get(j + 1, n)
                    self._declare(sym, j + 2, end, "parameter")
                    j = end + 1
                if j < n and t[j] == "(":
                    end = self.pairs.get(j, n)
                    self._declare(sym, j + 1, end, "port")
                    j = end + 1
            elif word == "typedef":
                j = self._typedef(owner, i) + 1
            elif word in {"struct", "union"}:
                end = self._until(i, {";"})
                self._declare(owner, i, end)
                j = end + 1
            elif word == "import" and i + 3 < n and t[i + 2] == "::":
                stack[-1].imports.append((t[i + 1], t[i + 3]))
                j = i + 4
            elif word in DECLARATION or identifier(word):
                # A type or module name can have a package qualifier, parameter
                # overrides, and packed dimensions before the declared name.
                k = i
                while k < n and t[k] in DECLARATION:
                    k += 1
                if k == i or (k < n and identifier(t[k]) and k + 1 < n
                              and (identifier(t[k + 1]) or t[k + 1] == "::")):
                    k += 1
                    if k < n and t[k] == "::":
                        k += 2
                    if t[k:k + 2] == ["#", "("]:
                        k = self.pairs.get(k + 1, n) + 1
                while k < n and t[k] == "[":
                    k = self._next(k)
                if k < n and identifier(t[k]):
                    end = self._until(k, {";", ")"})
                    self._declare(owner, i, end)
                    j = end
            i = j
