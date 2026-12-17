"""Small stdio JSON-RPC server. All protocol output is byte framed."""

import json
import os
from pathlib import Path
import re
import sys
import traceback
from typing import NamedTuple
from urllib.parse import urlsplit
from urllib.request import url2pathname

from .completion import complete, offset
from .index import Document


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


class Workspace:
    def __init__(self):
        self.open = {}
        self.index = {}

    def read(self, path):
        if path in self.open:
            return
        self.index.pop(path, None)
        try:
            if path.is_file() and path.stat().st_size <= 2_000_000:
                doc = Document(path.read_text(encoding="utf-8-sig", errors="replace"))
                self.index[path] = Exports(doc.globals, doc.macros)
        except OSError:
            pass

    def scan(self, root):
        if not root or not root.is_absolute() or root == Path(root.anchor):
            return
        ignored = {"node_modules", "build", "obj_dir", "vendor", "__pycache__"}
        for folder, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in ignored)
            for filename in sorted(files):
                if len(self.index) >= 1500:
                    return
                path = Path(folder, filename)
                if path.suffix.lower() in {".sv", ".svh", ".v", ".vh"} and not path.is_symlink():
                    self.read(path)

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

    def completion(self, path, position, snippets, trigger=None):
        if path not in self.open:
            return []
        for name, text in self.open.items():
            if name not in self.index:
                self.index[name] = Document(text)
        return complete(self.index[path], position, self.index.values(), snippets, trigger)


class Server:
    def __init__(self):
        self.workspace = Workspace()
        self.roots = []
        self.single_file_dirs = set()
        self.snippets = False
        self.shutdown = False

    def handle(self, method, params):
        if method == "initialize":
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
                    "textDocumentSync": {"openClose": True, "change": 1},
                    "completionProvider": {"triggerCharacters": [".", ":", "$", "`", "{", ","]},
                },
            }
        if method == "initialized":
            for root in self.roots:
                self.workspace.scan(root)
            return
        if method == "shutdown":
            self.shutdown = True
            return
        if method == "workspace/didChangeWatchedFiles":
            for change in params["changes"]:
                path = local_path(change["uri"])
                if path:
                    self.workspace.read(path)
            return
        if method.startswith("textDocument/"):
            doc = params["textDocument"]
            path = key(doc["uri"])
            if method == "textDocument/didOpen":
                self.workspace.update(path, [doc])
                if not self.roots and isinstance(path, Path) and path.parent not in self.single_file_dirs:
                    self.single_file_dirs.add(path.parent)
                    self.workspace.scan(path.parent)
                return
            if method == "textDocument/didChange":
                self.workspace.update(path, params["contentChanges"])
                return
            if method == "textDocument/didClose":
                self.workspace.open.pop(path, None)
                self.workspace.index.pop(path, None)
                if isinstance(path, Path):
                    self.workspace.read(path)
                return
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


def send(stream, message):
    body = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode()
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
