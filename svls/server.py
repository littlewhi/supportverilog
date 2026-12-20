"""Small stdio JSON-RPC server. All protocol output is byte framed."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import sys
from threading import RLock
import traceback
from typing import NamedTuple
from urllib.parse import urlsplit
from urllib.request import url2pathname

from .completion import complete, offset
from .diagnostics import diagnose
from .index import Document
from .lint import lint
from .preprocess import IDENT
from .semantic import LEGEND, semantic_tokens
from .timing import TimingSettings
from . import resources, synthesis


def local_path(uri):
    parts = urlsplit(uri)
    if parts.scheme != "file" or parts.netloc not in ("", "localhost"):
        return None
    # VS Code encodes the drive colon. On Python 3.10–3.13 Windows
    # url2pathname recognizes drive letters before decoding the URI.
    path = re.sub(r"^/([a-zA-Z])%3[aA]/", r"/\1:/", parts.path)
    return Path(url2pathname(path))


def key(uri):
    return local_path(uri) or uri


class Exports(NamedTuple):
    globals: dict
    macros: dict
    dependencies: set
    referenced: set


def disk_text(path):
    try:
        if path.is_file() and path.stat().st_size <= 2_000_000:
            return path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        pass
    return None


class SwitchSettings:
    """File settings take precedence over project defaults at either layer."""

    def __init__(self):
        self.default = True
        self.files = {}
        self.session = {}

    def configure(self, root, settings, key):
        default = settings.get(key, True)
        files = settings.get(key + "Files", {})
        if not isinstance(default, bool) or not isinstance(files, dict):
            raise ValueError(f"expected a {key} boolean and a {key}Files object")
        overrides = {}
        for name, enabled in files.items():
            relative = Path(name.replace("\\", "/"))
            if (not relative.parts or relative.anchor or ".." in relative.parts
                    or "\0" in name or not isinstance(enabled, bool)):
                raise ValueError("file overrides require project-relative paths and boolean values")
            overrides[root / relative] = enabled
        self.default, self.files = default, overrides

    def enabled(self, path):
        default = self.session.get(None, self.default)
        return self.session.get(path, self.files.get(path, default))

    def change(self, path, scope, action):
        if scope not in ("project", "file"):
            raise ValueError("expected project or file scope")
        target = path if scope == "file" else None
        if action == "reset":
            self.session.pop(target, None)
        elif action == "toggle":
            self.session[target] = not self.enabled(target)
        elif action in ("on", "off"):
            self.session[target] = action == "on"
        elif action != "status":
            raise ValueError("expected on, off, toggle, reset or status")
        return {"project": self.enabled(None), "file": self.enabled(path),
                "overridden": path in self.files or path in self.session}


class Project:
    def __init__(self, root):
        self.root = root
        self.resolved_root = root.resolve()
        self.defines = set()
        self.dirs = []
        self.conditional = SwitchSettings()
        self.diagnostics = SwitchSettings()
        self.timing = TimingSettings()
        self.resource_limits = {}
        self.resource_history = {}
        self.macro_args = []
        self.version = None
        self.refresh()

    def refresh(self):
        config = self.root / ".svls.json"
        try:
            stat = config.stat()
            version = (stat.st_mtime_ns, stat.st_size)
        except OSError:
            version = None
        if version == self.version:
            return False
        try:
            settings = json.loads(disk_text(config) or "{}")
            if not isinstance(settings, dict):
                raise ValueError("expected a JSON object")
            defines = settings.get("defines", [])
            dirs = settings.get("includeDirs", [])
            if not all(isinstance(items, list) and all(isinstance(v, str) for v in items)
                       for items in (defines, dirs)):
                raise ValueError("defines and includeDirs must be lists of strings")
            names = {item.partition("=")[0] for item in defines}
            if not all(re.fullmatch(IDENT, name) for name in names):
                raise ValueError("invalid macro name")
            conditional, diagnostics = SwitchSettings(), SwitchSettings()
            conditional.configure(self.root, settings, "conditionalCompilation")
            diagnostics.configure(self.root, settings, "diagnostics")
            timing = TimingSettings.parse(settings.get("timing", {}))
            limits = resources.parse_limits(settings.get("resourceLimits", {}))
            conditional.session = self.conditional.session
            diagnostics.session = self.diagnostics.session
            self.conditional, self.diagnostics = conditional, diagnostics
            self.timing = timing
            self.resource_limits = limits
            self.macro_args = defines
            self.defines = names
            self.dirs = dirs
        except ValueError as exc:
            print(f"svls: ignoring invalid {config}: {exc}", file=sys.stderr)
        self.version = version
        return True


class Workspace:
    def __init__(self):
        self.open = {}
        self.index = {}
        self.projects = {}
        self.dirty = set()
        self.standalone = SwitchSettings()
        self.diagnostics = SwitchSettings()

    def project(self, path):
        if isinstance(path, Path):
            for parent in path.parents:
                if parent in self.projects:
                    return self.projects[parent]
        elif len(self.projects) == 1:
            return next(iter(self.projects.values()))
        return None

    def parse(self, path, text):
        project = self.project(path)
        if not project:
            return Document(text, path=path, filter_for=self.standalone.enabled)

        def load(parent, name, dependencies, active):
            if Path(name).anchor or "\0" in name:
                return None
            dirs = [parent.parent] if isinstance(parent, Path) else []
            dirs.extend(project.root / d for d in project.dirs if not Path(d).anchor)
            dirs.append(project.root)
            for folder in dict.fromkeys(dirs):
                try:
                    target = (folder / name).resolve()
                    if not target.is_relative_to(project.resolved_root):
                        continue
                except (OSError, ValueError, RuntimeError):
                    continue
                dependencies.add(target)
                if not active:
                    if target in self.open or target.is_file():
                        return target, ""
                    continue
                source = self.open.get(target)
                if source is None:
                    source = disk_text(target)
                if source is not None:
                    return target, source
            return None

        return Document(text, project.defines, load, path, project.conditional.enabled)

    def refresh_projects(self):
        for project in self.projects.values():
            if project.refresh():
                self.dirty.update(name for name in self.index if self.project(name) is project)

    def conditional(self, path, scope, action):
        self.refresh_projects()
        project = self.project(path)
        settings = project.conditional if project else self.standalone
        before = settings.enabled(path if scope == "file" else None)
        result = settings.change(path, scope, action)
        if before != result[scope]:
            if scope == "project":
                self.dirty.update(name for name in self.index if self.project(name) is project)
            else:
                self.invalidate(path)
                if path in self.index:
                    self.dirty.add(path)
        return result

    def invalidate(self, path):
        # Includes are recorded transitively, including unresolved candidates.
        affected = False
        for name, doc in self.index.items():
            info = doc.pre if isinstance(doc, Document) else doc
            if path in info.dependencies:
                self.dirty.add(name)
                affected = True
        return affected

    def read(self, path):
        if path in self.open:
            return
        affected = self.invalidate(path)
        self._read_disk(path)
        return affected

    def _read_disk(self, path):
        self.index.pop(path, None)
        text = disk_text(path)
        if text is not None:
            doc = self.parse(path, text)
            self.index[path] = Exports(doc.globals, doc.macros, doc.pre.dependencies, doc.pre.referenced)

    def scan(self, root):
        if not root or not root.is_absolute() or root == Path(root.anchor):
            return
        self.projects[root] = Project(root)
        ignored = {"node_modules", "build", "obj_dir", "vendor", "__pycache__"}
        for folder, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in ignored)
            for filename in sorted(files):
                if len(self.index) >= 1500:
                    return
                path = Path(folder, filename)
                if path.suffix.lower() in {".sv", ".svh", ".v", ".vh"} and not path.is_symlink():
                    if path not in self.open:
                        self._read_disk(path)

    def update(self, path, changes):
        text = self.open.get(path, "")
        for change in changes:
            if "range" in change:
                span = change["range"]
                text = (text[:offset(text, span["start"])] + change["text"]
                        + text[offset(text, span["end"]):])
            else:
                text = change["text"]
        self.open[path] = text
        self.index.pop(path, None)
        return self.invalidate(path)

    def documents(self, path):
        self.refresh_projects()
        for name in self.dirty:
            if name in self.open:
                self.index.pop(name, None)
            else:
                self._read_disk(name)
        self.dirty.clear()
        for name, text in self.open.items():
            if name not in self.index:
                self.index[name] = self.parse(name, text)
        # A referenced header only contributes through its active include sites.
        # Its standalone parse could otherwise reintroduce an inactive branch.
        referenced = set()
        for doc in self.index.values():
            referenced.update((doc.pre if isinstance(doc, Document) else doc).referenced)
        return [doc for name, doc in self.index.items() if name == path or name not in referenced]

    def completion(self, path, position, snippets, trigger=None):
        if path not in self.open:
            return []
        documents = self.documents(path)
        return complete(self.index[path], position, documents, snippets, trigger)

    def tokens(self, path):
        if path not in self.open:
            return {"data": []}
        documents = self.documents(path)
        return semantic_tokens(self.index[path], documents)

    def checks(self, path):
        return (self.project(path) or self).diagnostics

    def problems(self, path):
        self.refresh_projects()
        if path not in self.open or not self.checks(path).enabled(path):
            return []
        documents = self.documents(path)
        project = self.project(path)
        return diagnose(self.index[path], documents, project.timing if project else TimingSettings())


class Server:
    def __init__(self):
        self.workspace = Workspace()
        self.roots = []
        self.single_file_dirs = set()
        self.snippets = False
        self.shutdown = False
        self.can_refresh = False
        self.refresh_id = 0
        self.buffers = {}
        self.published = {}
        self.linter = os.environ.get("SVLS_LINTER")
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.analysis = None
        self.generation = 0

    def publish(self, path, diagnostics):
        uri, version = self.buffers[path]
        if self.published.get(path) == (version, diagnostics):
            return
        self.published[path] = version, diagnostics
        payload = {"uri": uri, "diagnostics": diagnostics}
        if version is not None:
            payload["version"] = version
        send(sys.stdout.buffer, {"jsonrpc": "2.0", "method": "textDocument/publishDiagnostics", "params": payload})

    def check_open(self):
        self.generation += 1
        for path in self.buffers:
            self.publish(path, self.workspace.problems(path))

    def deep_check(self, path):
        ws = self.workspace
        project = ws.project(path)
        if (not self.linter or not project or not isinstance(path, Path) or path not in self.buffers
                or path.suffix.lower() not in {".v", ".sv"} or not ws.checks(path).enabled(path)):
            return
        sources = [p for p in ws.index if isinstance(p, Path) and p.suffix.lower() in {".sv", ".v"}
                   and ws.project(p) is project and p.is_file()]
        if path not in sources:
            return
        sources.sort(key=lambda p: not any(s.detail == "package" for s in ws.index[p].globals.values()))
        dirs = [(project.root / d).resolve() for d in project.dirs if not Path(d).anchor]
        dirs = [d for d in dirs if d.is_relative_to(project.resolved_root)] + [project.root]
        generation = self.generation
        args = (Path(self.linter), project.root, path, ws.open[path], sources, dirs, project.macro_args)
        base = self.published[path][1]

        def run():
            if generation != self.generation:
                return
            try:
                extra = lint(*args)
            except Exception as exc:
                print(f"svls: external lint: {exc}", file=sys.stderr)
                return
            with OUTPUT_LOCK:
                if generation == self.generation and not self.shutdown:
                    self.publish(path, base + extra)

        self.worker.submit(run)

    def refresh_tokens(self):
        if self.can_refresh:
            self.refresh_id += 1
            send(sys.stdout.buffer, {"jsonrpc": "2.0", "id": "svls-refresh-" + str(self.refresh_id),
                                     "method": "workspace/semanticTokens/refresh"})

    def analyze(self, request_id, params, resource_mode):
        if self.analysis and not self.analysis.done():
            raise ValueError("已有综合任务正在运行，请等待完成。")
        path = key(params["uri"])
        job, files, root = synthesis.snapshot(self.workspace, path, params)
        project = self.workspace.project(path)
        limits = project.resource_limits
        job["resources"] = resource_mode

        def run():
            response = {"jsonrpc": "2.0", "id": request_id}
            try:
                response["result"] = synthesis.report(job, files, root, limits=limits,
                                                      history=project.resource_history)
            except Exception as exc:
                response["error"] = {"code": -32001, "message": str(exc)}
            with OUTPUT_LOCK:
                if not self.shutdown:
                    send(sys.stdout.buffer, response)

        self.analysis = self.worker.submit(run)

    def handle(self, method, params):
        if method == "initialize":
            workspace = params.get("capabilities", {}).get("workspace", {})
            self.can_refresh = workspace.get("semanticTokens", {}).get("refreshSupport", False)
            caps = params.get("capabilities", {}).get("textDocument", {})
            self.snippets = caps.get("completion", {}).get("completionItem", {}).get("snippetSupport", False)
            uris = [f["uri"] for f in params.get("workspaceFolders") or []]
            if not uris and params.get("rootUri"):
                uris.append(params["rootUri"])
            self.roots = [local_path(uri) for uri in uris]
            return {
                "serverInfo": {"name": "svls"},
                "capabilities": {
                    "positionEncoding": "utf-16",
                    "textDocumentSync": {"openClose": True, "change": 1, "save": True},
                    "semanticTokensProvider": {"legend": LEGEND, "full": True},
                    "completionProvider": {"triggerCharacters": [".", ":", "$", "`", "{", ","]},
                },
            }
        if method == "initialized":
            for root in self.roots:
                self.workspace.scan(root)
            return
        if method == "shutdown":
            self.shutdown = True
            self.worker.shutdown(wait=False, cancel_futures=True)
            return
        if method == "svls/diagnostics":
            path = key(params["uri"])
            self.workspace.refresh_projects()
            result = self.workspace.checks(path).change(path, params["scope"], params["action"])
            if params["action"] != "status":
                self.check_open()
            return result
        if method == "svls/timingModules":
            return synthesis.top_names(self.workspace, key(params["uri"]))
        if method == "svls/conditionalCompilation":
            result = self.workspace.conditional(key(params["uri"]), params["scope"], params["action"])
            if params["action"] != "status":
                self.refresh_tokens()
                self.check_open()
            return result
        if method == "workspace/didChangeWatchedFiles":
            for change in params["changes"]:
                path = local_path(change["uri"])
                if path and path.name != ".svls.json":
                    self.workspace.read(path)
            self.refresh_tokens()
            self.check_open()
            return
        if method.startswith("textDocument/"):
            doc = params["textDocument"]
            path = key(doc["uri"])
            if method == "textDocument/didOpen":
                self.buffers[path] = doc["uri"], doc.get("version")
                affected = self.workspace.update(path, [doc])
                if not self.roots and isinstance(path, Path) and path.parent not in self.single_file_dirs:
                    self.single_file_dirs.add(path.parent)
                    self.workspace.scan(path.parent)
                if affected:
                    self.refresh_tokens()
                self.check_open()
                return
            if method == "textDocument/didChange":
                self.buffers[path] = doc["uri"], doc.get("version")
                if self.workspace.update(path, params["contentChanges"]):
                    self.refresh_tokens()
                self.check_open()
                return
            if method == "textDocument/didSave":
                self.check_open()
                self.deep_check(path)
                return
            if method == "textDocument/didClose":
                if path in self.buffers:
                    self.publish(path, [])
                    del self.buffers[path]
                    self.published.pop(path, None)
                self.workspace.open.pop(path, None)
                self.workspace.index.pop(path, None)
                self.workspace.dirty.discard(path)
                if isinstance(path, Path) and self.workspace.read(path):
                    self.refresh_tokens()
                self.check_open()
                return
            if method == "textDocument/semanticTokens/full":
                return self.workspace.tokens(path)
            if method == "textDocument/diagnostic":
                return {"kind": "full", "items": self.workspace.problems(path)}
            if method == "textDocument/completion":
                trigger = params.get("context", {}).get("triggerCharacter")
                return self.workspace.completion(path, params["position"], self.snippets, trigger)
        raise NotImplementedError(method)


def receive(stream):
    headers = {}
    while True:
        line = stream.readline()
        if not line:
            return None
        if not line.strip():
            break
        name, _, value = line.partition(b":")
        headers[name.lower()] = value.strip()
    size = int(headers[b"content-length"])
    if size < 0:
        raise ValueError("negative Content-Length")
    return json.loads(stream.read(size))


OUTPUT_LOCK = RLock()


def send(stream, message):
    body = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode()
    with OUTPUT_LOCK:
        stream.write(f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
        stream.flush()


def main():
    server = Server()
    while True:
        try:
            msg = receive(sys.stdin.buffer)
        except json.JSONDecodeError:
            send(sys.stdout.buffer, {"jsonrpc": "2.0", "id": None,
                                    "error": {"code": -32700, "message": "Parse error"}})
            continue
        if msg is None:
            return 0
        if not isinstance(msg, dict) or "method" not in msg:
            continue
        if msg["method"] == "exit":
            return 0 if server.shutdown else 1
        response = {"jsonrpc": "2.0", "id": msg.get("id")}
        try:
            if server.shutdown:
                raise ValueError("Already shut down")
            with OUTPUT_LOCK:
                if msg["method"] in {"svls/analyzeTiming", "svls/analyzeResources"} and "id" in msg:
                    server.analyze(msg["id"], msg["params"], msg["method"] == "svls/analyzeResources")
                    continue
                response["result"] = server.handle(msg["method"], msg.get("params") or {})
        except NotImplementedError:
            response["error"] = {"code": -32601, "message": "Method not found"}
        except (KeyError, TypeError, ValueError) as exc:
            response["error"] = {"code": -32602, "message": str(exc)}
        except Exception:
            traceback.print_exc(file=sys.stderr)
            response["error"] = {"code": -32603, "message": "Internal error"}
        if "id" in msg:
            send(sys.stdout.buffer, response)
