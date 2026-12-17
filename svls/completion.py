"""Context-sensitive completion and LSP text edits."""

from bisect import bisect_left
from string import ascii_letters, digits

from .catalog import CONDITIONAL_SNIPPETS, DIRECTIVES, KEYWORDS, SNIPPETS, SYSTEM
from .index import Symbol, identifier
from .preprocess import MACRO_ARGUMENT

NAME_CHARS = frozenset(ascii_letters + digits + "_$")
BUILTINS = [Symbol(w, "keyword", 14) for w in sorted(KEYWORDS)]
TASKS = [Symbol(w, "system task/function", 3) for w in SYSTEM]
DIRECTIVE_ITEMS = [Symbol("`" + w, "compiler directive", 14) for w in DIRECTIVES]


def offset(text, position):
    """Convert an LSP UTF-16 position to a Python character offset."""
    start = 0
    for _ in range(position["line"]):
        nl = text.find("\n", start)
        if nl < 0:
            return len(text)
        start = nl + 1
    end = text.find("\n", start)
    line = text[start:end if end >= 0 else len(text)].rstrip("\r")
    size = position["character"]
    if line.isascii():
        return start + min(size, len(line))
    return start + len(line.encode("utf-16-le")[:size * 2].decode("utf-16-le", "ignore"))


def visible(doc, cursor, documents):
    symbols = {}
    for other in documents:
        symbols.update(other.globals)
    symbols.update(doc.globals)
    for scope in doc.scopes:
        if scope.start <= cursor <= scope.end:
            for package, name in scope.imports:
                if package in symbols:
                    items = symbols[package].members
                    if name == "*":
                        symbols.update(items)
                    elif name in items:
                        symbols[name] = items[name]
            symbols.update(scope.owner.members)
    return symbols


def named_connection(doc, dot, symbols):
    """Find the unmatched '(' of an instantiation and its earlier bindings."""
    t = doc.tokens
    i, used = dot - 1, set()
    while i >= 0 and t[i] not in ("(", ";"):
        if t[i] in (")", "]", "}") and i in doc.pairs:
            i = doc.pairs[i]
        elif t[i] == ".":
            used.add(t[i + 1])
        i -= 1
    if i < 2 or t[i] != "(":
        return []
    category = "parameter" if t[i - 1] == "#" else "port"
    j = i - 2
    if category == "port" and t[j] == ")" and j in doc.pairs:
        j = doc.pairs[j] - 2
    target = symbols.get(t[j]) if j >= 0 else None
    if not target:
        return []
    return [s for s in target.members.values() if s.category == category and s.name not in used]


def resolve_type(sym, symbols):
    """Follow typedef aliases in the declaring package, guarding against cycles."""
    seen = set()
    while sym and sym.type_name:
        if id(sym) in seen:
            return None
        seen.add(id(sym))
        qualifier, _, name = sym.type_name.rpartition("::")
        package = symbols.get(qualifier or sym.package)
        local = package.members.get(name) if package else None
        sym = local if qualifier else local or symbols.get(name)
    return sym


def expression_type(doc, idx, symbols):
    """Resolve the chain ending at idx, e.g. rows[i].header.words[j+1]."""
    t = doc.tokens
    path = []
    while idx >= 0:
        while idx >= 0 and t[idx] == "]" and idx in doc.pairs:
            idx = doc.pairs[idx] - 1
        if idx < 0 or not identifier(t[idx]):
            return None
        path.append(t[idx])
        if idx == 0 or t[idx - 1] not in ("::", "."):
            break
        idx -= 2
    current = resolve_type(symbols.get(path.pop()), symbols) if path else None
    while path and current:
        current = resolve_type(current.members.get(path.pop()), symbols)
    return current


def members(doc, idx, symbols):
    if idx and doc.tokens[idx] == "." and doc.tokens[idx - 1] in ("(", ","):
        return named_connection(doc, idx, symbols)
    current = expression_type(doc, idx - 1, symbols)
    return current.members.values() if current else []


def pattern_fields(doc, idx, symbols):
    """Offer unused keys in a named assignment pattern such as p = '{a: 1, ...}."""
    t = doc.tokens
    used = set()
    while idx >= 0 and t[idx] not in ("{", ";", "("):
        if t[idx] in (")", "]", "}") and idx in doc.pairs:
            idx = doc.pairs[idx]
        elif t[idx] == ":" and idx > 0:
            used.add(t[idx - 1])
        idx -= 1
    if idx < 2 or t[idx - 1:idx + 1] != ["'", "{"]:
        return None
    lhs = idx - 2
    if t[lhs] == "=":
        lhs -= 1
        if lhs >= 0 and t[lhs] == "<":
            lhs -= 1
    target = expression_type(doc, lhs, symbols)
    if not target:
        return None
    fields = [s for s in target.members.values() if s.category == "field"]
    return [s for s in fields if s.name not in used] if fields else None


def instance_snippet(module):
    """Preserve parameter defaults and offer a tab stop per named port."""
    name = module.name.replace("$", r"\$")
    ports = [s.name.replace("$", r"\$") for s in module.members.values() if s.category == "port"]
    bindings = [f"\t.{port}(${{{i}:{port}}})" for i, port in enumerate(ports, 2)]
    body = "\n" + ",\n".join(bindings) + "\n" if bindings else ""
    return f"{name} ${{1:u_{name}}} ({body});$0"


def complete(doc, position, documents, snippets=False, trigger=None):
    cursor = offset(doc.text, position)
    source_cursor = doc.pre.source_offset(cursor)
    for start, end, closed in doc.ignored:
        if start < source_cursor < end or (source_cursor == end and not closed):
            return []
    start = cursor
    while start and doc.text[start - 1] in NAME_CHARS:
        start -= 1
    if start and doc.text[start - 1] == "`":
        start -= 1
    prefix = doc.text[start:cursor]
    macro_arg = MACRO_ARGUMENT.search(doc.text, doc.text.rfind("\n", 0, start) + 1, start)
    if not macro_arg and not prefix.startswith("`") and any(a <= cursor <= b for a, b in doc.pre.inactive):
        return []
    idx = bisect_left(doc.starts, doc.pre.source_offset(start)) - 1
    operator = doc.tokens[idx] if idx >= 0 else ""
    if not prefix and operator == ":" and doc.starts[idx] == source_cursor - 1:
        return []
    templates = {}
    pattern = None
    if macro_arg:
        choices = [Symbol(name, "macro", 21) for name in doc.pre.names_at(cursor)]
    elif prefix.startswith("$"):
        choices = TASKS
    elif prefix.startswith("`"):
        if snippets:
            templates = CONDITIONAL_SNIPPETS
        names = doc.pre.names_at(cursor)
        # Keep workspace macro discovery, but never resurrect a local undef
        # or suggest a macro that is only defined later in this source file.
        local = doc.pre.initial | {name for _, _, name in doc.pre.events}
        external = {name for d in documents if d is not doc for name in d.macros}
        choices = DIRECTIVE_ITEMS + [Symbol("`" + name, "macro", 21)
                                     for name in names | (external - local)]
    else:
        symbols = visible(doc, source_cursor, documents)
        if operator in {".", "::"}:
            choices = members(doc, idx, symbols)
        elif operator in {"{", ","} and (pattern := pattern_fields(doc, idx, symbols)) is not None:
            choices = pattern
        elif trigger in {"{", ","}:
            return []
        else:
            choices = list(symbols.values()) + BUILTINS
            if snippets:
                templates = SNIPPETS

    begin = dict(position, character=position["character"] - len(prefix))
    edit_range = {"start": begin, "end": position}
    items = {}

    def add(label, kind, detail, value, snippet=False):
        if not label.startswith(prefix) or label in items:
            return
        priority = 2 if snippet else 1 if kind == 14 else 0
        items[label] = {
            "label": label, "kind": kind, "detail": detail,
            "sortText": str(priority) + label, "insertText": value,
            "insertTextFormat": 2 if snippet else 1,
            "textEdit": {"range": edit_range, "newText": value},
        }

    for sym in choices:
        value = sym.name
        if pattern is not None and not doc.text[cursor:].lstrip().startswith(":"):
            value += ": "
        add(sym.name, sym.kind, sym.detail, value)
        if templates and prefix and sym.detail == "module" and sym.name.startswith(prefix):
            add(sym.name + " instance …", 15, "Instantiate module", instance_snippet(sym), True)
    for name, body in templates.items():
        add(name + " …", 15, "SystemVerilog snippet", body, True)
    return sorted(items.values(), key=lambda item: item["sortText"])
