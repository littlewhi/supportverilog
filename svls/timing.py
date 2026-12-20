"""Module-local RTL risk checks. Edge weights count operators, never time."""

from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass

from .index import identifier


@dataclass(frozen=True)
class TimingSettings:
    enabled: bool = True
    depth: int = 4
    fanout: int = 32

    @classmethod
    def parse(cls, values):
        if not isinstance(values, dict):
            raise ValueError("timing must be an object")
        settings = cls(values.get("enabled", cls.enabled), values.get("depth", cls.depth),
                       values.get("fanout", cls.fanout))
        if not isinstance(settings.enabled, bool) or any(
                type(n) is not int or n < 1 for n in (settings.depth, settings.fanout)):
            raise ValueError("timing requires a boolean enabled and positive integer depth and fanout")
        return settings


PRECEDENCE = {op: rank for rank, group in enumerate((
    "||", "&&", "|", "^ ^~ ~^", "&", "== != === !== ==? !=?", "< <= > >=",
    "<< >> <<< >>>", "+ -", "* / %", "**",
), 1) for op in group.split()}
UNARY = {"+", "-", "!", "~", "&", "~&", "|", "~|", "^", "~^", "^~"}
MULTI = {op for op in PRECEDENCE.keys() | UNARY if len(op) > 1}


class Unsupported(Exception):
    """An incomplete or unsupported construct does not constitute a path."""


class Expression:
    """Precedence climbing, retaining a separate depth for each operand."""

    def __init__(self, doc, start, end):
        self.tokens = doc.tokens
        self.words = []
        # The shared lexer splits operators into individual punctuation tokens.
        i = start
        while i < end:
            word = doc.tokens[i]
            if word in "<>=!&|~^*":
                for size in (3, 2):
                    if i + size <= end and doc.starts[i+size-1] == doc.starts[i] + size - 1:
                        op = "".join(doc.tokens[i:i+size])
                        if op in MULTI:
                            word = op
                            i += size - 1
                            break
            self.words.append((word, i))
            i += 1
        self.words.append(("", end))
        self.i = 0

    def take(self, expected):
        if self.words[self.i][0] != expected:
            raise Unsupported
        self.i += 1

    def parse(self, minimum=0, level=0):
        if level > 96:
            raise Unsupported
        word, idx = self.words[self.i]
        self.i += 1
        if word in UNARY:
            tree = (1, [self.parse(12, level + 1)])
        elif word == "(":
            tree = self.parse(0, level + 1)
            self.take(")")
        elif word == "{":
            parts = [self.parse(0, level + 1)]
            while self.words[self.i][0] == ",":
                self.i += 1
                parts.append(self.parse(0, level + 1))
            self.take("}")
            tree = (0, parts)
        elif identifier(word) or word.startswith("$"):
            tree = idx
            if self.words[self.i][0] == "(":
                self.i += 1
                args = [self.parse(0, level + 1)]
                while self.words[self.i][0] == ",":
                    self.i += 1
                    args.append(self.parse(0, level + 1))
                self.take(")")
                tree = (0, args)
            while self.words[self.i][0] in {"[", "."}:
                if self.words[self.i][0] == ".":
                    self.i += 1
                    if not identifier(self.words[self.i][0]):
                        raise Unsupported
                    self.i += 1
                    continue
                self.i += 1
                index = self.parse(0, level + 1)
                if self.words[self.i][0] == ":":
                    self.i += 1
                    self.parse(0, level + 1)
                else:
                    tree = (0, [tree, index])
                self.take("]")
        elif word and (word[0].isdigit() or word.startswith("'")):
            tree = None
        else:
            raise Unsupported
        while True:
            op = self.words[self.i][0]
            rank = PRECEDENCE.get(op, -1)
            if rank < minimum:
                break
            self.i += 1
            tree = (1, [tree, self.parse(rank + 1, level + 1)])
        if minimum == 0 and self.words[self.i][0] == "?":
            self.i += 1
            yes = self.parse(0, level + 1)
            self.take(":")
            tree = (1, [tree, yes, self.parse(0, level + 1)])
        return tree

    def paths(self, signals):
        tree = self.parse()
        self.take("")
        result = {}
        stack = [(tree, 0)]
        while stack:
            node, depth = stack.pop()
            if isinstance(node, tuple):
                cost, children = node
                stack.extend((child, depth + cost) for child in children)
            elif node is not None:
                name = self.tokens[node]
                if name in signals:
                    result[name] = max(result.get(name, 0), depth)
        return result


def trail(names):
    if len(names) > 9:
        names = names[:4] + ["..."] + names[-4:]
    return " -> ".join(names)


class Graph:
    def __init__(self, doc, scope):
        self.doc = doc
        self.tokens = doc.tokens
        self.end = bisect_left(doc.starts, scope.end)
        self.start = bisect_left(doc.starts, scope.start)
        self.names = {s.name for s in scope.owner.members.values() if s.kind in {5, 6}}
        self.locations = {self.tokens[i]: i for i in range(self.start, self.end)
                          if i in doc.declarations and doc.declarations[i][0] is scope.owner}
        self.inputs = defaultdict(dict)
        self.loads = defaultdict(set)
        self.targets = {}

    def assignment(self, lhs, rhs, end, clocked, guards, written):
        name = self.tokens[lhs]
        if name not in self.names:
            return
        try:
            paths = Expression(self.doc, rhs, end).paths(self.names)
        except Unsupported:
            return
        # Register D and Q must never be the same vertex, even for q <= q + 1.
        target = "@" + name if clocked else name
        self.targets.setdefault(target, lhs)
        edges = self.inputs[target]
        costs = {src: cost + len(guards) for src, cost in paths.items()}
        for level, guard in enumerate(guards, 1):
            for source, cost in guard.items():
                costs[source] = max(costs.get(source, 0), cost + level)
        if name in costs and name in written and not clocked:
            # A blocking update after a default assignment reads the local value.
            extra = costs.pop(name)
            for source, (cost, _) in edges.items():
                costs[source] = max(costs.get(source, 0), cost + extra)
        for source, cost in costs.items():
            if source not in edges or cost > edges[source][0]:
                edges[source] = (cost, lhs)
            self.loads[source].add(name)
        written.add(name)

    def statement(self, i, clocked, guards, written, level=0):
        t = self.tokens
        if i >= self.end or level > 96:
            raise Unsupported
        word = t[i]
        if word == "begin":
            i += 1
            if i < self.end and t[i] == ":":
                i += 2
            while i < self.end and t[i] != "end":
                i = self.statement(i, clocked, guards, written, level + 1)
            return i + 3 if t[i+1:i+2] == [":"] else i + 1
        if word in {"unique", "unique0", "priority"}:
            return self.statement(i + 1, clocked, guards, written, level + 1)
        if word in {"if", "case", "casez", "casex"}:
            right = self.doc.pairs.get(i + 1)
            if not right or right >= self.end or t[i+1] != "(":
                raise Unsupported
            guard = Expression(self.doc, i + 2, right).paths(self.names)
            nested = guards + [guard]
            i = right + 1
            if word == "if":
                i = self.statement(i, clocked, nested, written.copy(), level + 1)
                if i < self.end and t[i] == "else":
                    i = self.statement(i + 1, clocked, nested, written.copy(), level + 1)
                return i
            while i < self.end and t[i] != "endcase":
                if t[i] == "default" and t[i+1:i+2] != [":"]:
                    i += 1
                else:
                    i = self.doc._until(i, {":", ";", "endcase"})
                    if i >= self.end or t[i] != ":":
                        raise Unsupported
                    i += 1
                i = self.statement(i, clocked, nested, written.copy(), level + 1)
            return i + 1
        end = self.doc._until(i, {";", "end", "endmodule", "endcase"})
        if end >= self.end or t[end] != ";":
            raise Unsupported
        if t[i+1:i+2] == ["="]:
            self.assignment(i, i + 2, end, clocked, guards, written)
        elif t[i+1:i+3] == ["<", "="]:
            self.assignment(i, i + 3, end, clocked, guards, written)
        return end + 1

    def collect(self):
        t = self.tokens
        i = self.start
        while i < self.end:
            word = t[i]
            i += 1
            if word in {"function", "task", "class"}:
                while i < self.end and t[i] != "end" + word:
                    i += 1
            elif word in {"assign", "wire"}:
                while i < self.end:
                    end = self.doc._until(i, {",", ";", "endmodule"})
                    if end >= self.end or t[end] == "endmodule":
                        break
                    eq = self.doc._until(i, {"=", ",", ";"})
                    if i < eq < end and (eq == i + 1 or word == "wire" and eq-1 in self.doc.declarations):
                        self.assignment(eq - 1, eq + 1, end, False, [], set())
                    i = end + 1
                    if t[end] == ";":
                        break
            elif word in {"always_comb", "always_ff", "always"}:
                clocked = word == "always_ff"
                if i < self.end and t[i] == "@":
                    i += 1
                    if i < self.end and t[i] == "*":
                        i += 1
                    elif i in self.doc.pairs and t[i] == "(":
                        right = self.doc.pairs[i]
                        clocked |= any(w in {"posedge", "negedge", "edge"} for w in t[i+1:right])
                        i = right + 1
                    else:
                        continue
                elif word == "always":
                    continue
                try:
                    i = self.statement(i, clocked, [], set())
                except Unsupported:
                    pass

    def report(self, report, settings):
        # Iterative postorder avoids the Python recursion limit on long net chains.
        depths, parent, cyclic = {}, {}, set()
        for root in self.inputs:
            if root in depths:
                continue
            stack = [(root, iter(self.inputs[root]))]
            active = {root: 0}
            while stack:
                name, sources = stack[-1]
                source = next(sources, None)
                if source is None:
                    stack.pop()
                    del active[name]
                    best = -1
                    for src, (weight, lhs) in self.inputs[name].items():
                        if src in cyclic:
                            continue
                        score = depths.get(src, 0) + weight
                        if score > best:
                            best, parent[name] = score, src
                            self.targets[name] = lhs
                    depths[name] = max(best, 0)
                elif source in active:
                    loop = [node for node, _ in stack[active[source]:]]
                    if source not in cyclic:
                        report.token(self.inputs[name][source][1], "comb-loop",
                                     "Possible combinational loop: " + trail([source] + loop[::-1]), 2)
                    cyclic.update(loop)
                elif source in self.inputs and source not in depths:
                    active[source] = len(stack)
                    stack.append((source, iter(self.inputs[source])))

        for name, loads in self.loads.items():
            if len(loads) >= settings.fanout and name in self.locations:
                report.token(self.locations[name], "high-fanout",
                             f"High RTL fanout: '{name}' drives {len(loads)} distinct targets", 2)
        # Only report the end of a chain, not each intermediate wire.
        intermediate = set(parent.values())
        for name, depth in depths.items():
            if depth < settings.depth or name in intermediate or name in cyclic:
                continue
            path = [name.lstrip("@")]
            node = name
            while node in parent:
                node = parent[node]
                path.append(node)
            report.token(self.targets[name], "logic-depth",
                         f"RTL logic depth {depth}: {trail(path[::-1])}. Consider pipelining.", 2)


def check_timing(doc, report, settings):
    if settings.enabled:
        for scope in doc.scopes:
            if scope.owner.detail == "module":
                graph = Graph(doc, scope)
                graph.collect()
                graph.report(report, settings)
