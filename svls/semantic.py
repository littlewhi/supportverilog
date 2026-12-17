"""Full LSP semantic tokens, mapped back to the unexpanded editor buffer."""

from heapq import merge
import re

from .catalog import KEYWORDS
from .completion import expression_type, named_connection, visible
from .index import PARAMS, TYPES, identifier

LEGEND = {
    "tokenTypes": ["namespace", "type", "class", "enum", "interface", "struct",
                   "parameter", "variable", "property", "enumMember", "function",
                   "macro", "keyword", "comment", "string", "number"],
    "tokenModifiers": ["inactive", "readonly"],
}
KINDS = {name: i for i, name in enumerate(LEGEND["tokenTypes"])}
INACTIVE, READONLY = 1, 2
SYMBOL_KINDS = {3: "function", 7: "class", 8: "interface", 9: "namespace",
                13: "enum", 20: "enumMember", 22: "struct", 25: "type"}


def classify(doc, i, symbols):
    word = doc.tokens[i]
    if word.startswith("`"):
        return "macro"
    if word.startswith("$"):
        return "function"
    if word[0].isdigit() or word.startswith("'") and len(word) > 1:
        return "number"
    if word in TYPES:
        return "type"
    if word in KEYWORDS:
        return "keyword"
    if not identifier(word):
        return None
    if i in doc.fields:
        return "property"
    sym = symbols.get(word)
    if i and doc.tokens[i - 1] in {".", "::"}:
        if i >= 2 and doc.tokens[i - 2] in {"(", ","} and doc.tokens[i - 1] == ".":
            sym = next((s for s in named_connection(doc, i - 1, symbols) if s.name == word), None)
        else:
            owner = expression_type(doc, i - 2, symbols)
            sym = owner.members.get(word) if owner else None
        if not sym:
            return "property"
    if sym:
        if sym.category in PARAMS:
            return "constant"
        if sym.category == "port":
            return "parameter"
        if sym.category == "field":
            return "property"
        return SYMBOL_KINDS.get(sym.kind, "variable")
    return None


def code_spans(doc, documents):
    # Tokens and comments use expanded offsets. Skip inserted bodies and undo
    # their cumulative length before combining spans with physical directives.
    insertions = iter(doc.pre.insertions)
    insertion = next(insertions, None)
    shift = resume = 0
    scopes = iter(sorted({s.start for s in doc.scopes} | {s.end + 1 for s in doc.scopes}))
    boundary = next(scopes)
    symbols = {}
    tokens = ((start, start + len(doc.tokens[i]), i) for i, start in enumerate(doc.starts))
    comments = ((start, end, None) for start, end, _ in doc.ignored)
    for start, end, i in merge(tokens, comments):
        while insertion and start >= insertion[0] + shift:
            shift += insertion[1]
            resume = insertion[0] + shift
            insertion = next(insertions, None)
        if start < resume or (insertion and end > insertion[0] + shift):
            continue
        if i is None:
            kind = "string" if doc.source[start] == '"' else "comment"
        else:
            if start >= boundary:
                symbols = visible(doc, start, documents)
                while start >= boundary:
                    boundary = next(scopes, len(doc.source) + 1)
            kind = classify(doc, i, symbols)
        if kind:
            yield start - shift, end - shift, kind


def semantic_tokens(doc, documents):
    """Emit sorted, non-overlapping single-line spans in UTF-16 code units."""
    inactive = ((a, b, "inactive") for a, b in doc.pre.inactive)
    spans = merge(code_spans(doc, documents), inactive, doc.pre.directives)
    text = doc.text
    data = []
    line = column = cursor = prev_line = prev_column = 0
    for start, end, kind in spans:
        if kind == "inactive":
            kind, mods = "comment", INACTIVE
        elif kind == "constant":
            kind, mods = "parameter", READONLY
        else:
            mods = 0
        for match in re.finditer(r"[^\r\n]+", text[start:end]):
            pos = start + match.start()
            gap = text[cursor:pos]
            if "\n" in gap:
                line += gap.count("\n")
                gap = gap.rpartition("\n")[2]
                column = 0
            column += units(gap)
            length = units(match[0])
            data.extend((line - prev_line, column - prev_column if line == prev_line else column,
                         length, KINDS[kind], mods))
            prev_line, prev_column = line, column
            cursor, column = start + match.end(), column + length
    return {"data": data}


def units(text):
    return len(text) if text.isascii() else len(text.encode("utf-16-le")) // 2
