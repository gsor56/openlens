"""Small read-only MCP JSON-RPC surface for authenticated workspace context.

The browser workspace remains local-first. This module exposes only text files
inside the configured authenticated workspace root, with path validation shared
by research.py. It intentionally has no write or command execution tool.
"""
from __future__ import annotations

import json
import re
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

from . import research

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "OpenLens workspace context", "version": "0.1.0"}


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _result(request_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def discovery() -> dict[str, Any]:
    return {"name": SERVER_INFO["name"], "version": SERVER_INFO["version"], "protocol_version": PROTOCOL_VERSION,
            "transport": "json-rpc-http", "endpoint": "/mcp", "read_only": True}


def _root() -> Path | None:
    return research.workspace_root(True)


def _safe_relative(value: str) -> str:
    # research.workspace_parts rejects unsupported extensions, dot paths and
    # traversal. Keep this wrapper so all MCP reads share those rules.
    research.workspace_parts(value)
    return value


def _files(root: Path, folder: str, pattern: str = "**/*") -> list[str]:
    base = root / folder
    if not base.is_dir() or not base.is_relative_to(root):
        return []
    result: list[str] = []
    for item in base.rglob("*"):
        if len(result) >= 100:
            break
        if not item.is_file() or item.is_symlink():
            continue
        relative = item.relative_to(root).as_posix()
        if any(part.startswith(".") for part in Path(relative).parts):
            continue
        try:
            _safe_relative(relative)
        except ValueError:
            continue
        if fnmatchcase(relative, pattern) or fnmatchcase(relative, pattern.removeprefix("**/")):
            result.append(relative)
    return sorted(result)


def _text(value: Any, limit: int = 2000) -> str:
    return str(value if value is not None else "")[:limit]


def _tool_definitions() -> list[dict[str, Any]]:
    return [
        {"name": "workspace.search", "description": "Find visible text files inside the authenticated workspace.",
         "inputSchema": {"type": "object", "properties": {"pattern": {"type": "string"}}, "required": ["pattern"]}},
        {"name": "workspace.read", "description": "Read a bounded line excerpt from a visible workspace text file.",
         "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "start": {"type": "integer", "minimum": 1}, "end": {"type": "integer", "minimum": 1}}, "required": ["path"]}},
        {"name": "notes.list", "description": "List server-backed Notes markdown and text files.",
         "inputSchema": {"type": "object", "properties": {"pattern": {"type": "string"}}}},
        {"name": "databases.list", "description": "List server-backed database JSON files.",
         "inputSchema": {"type": "object", "properties": {"pattern": {"type": "string"}}}},
        {"name": "skills.list", "description": "List server-backed SKILL.md files.",
         "inputSchema": {"type": "object", "properties": {"pattern": {"type": "string"}}}},
    ]


def _resource_rows(root: Path | None) -> list[dict[str, Any]]:
    if not root:
        return []
    rows: list[dict[str, Any]] = []
    for kind, folder, pattern, title in (
        ("notes", "notes", "**/*", "Notes"),
        ("databases", "databases", "**/*.json", "Databases"),
        ("skills", "skills", "**/*.SKILL.md", "Skills"),
    ):
        for path in _files(root, folder, pattern):
            rows.append({"uri": f"openlens://{kind}/{path.split('/', 1)[1] if '/' in path else path}",
                         "name": path.rsplit("/", 1)[-1], "title": title, "mimeType": "text/markdown" if path.endswith((".md", ".SKILL.md")) else "application/json"})
    return rows


def _read(root: Path, path: str, start: int = 1, end: int | None = None) -> str:
    text, first, last = research.read_workspace_file(root, _safe_relative(path), start, end)
    return json.dumps({"path": path, "start": first, "end": last, "text": text}, ensure_ascii=False)


def _call_tool(root: Path | None, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if not root:
        raise ValueError("No authenticated workspace root is configured.")
    if name == "workspace.search":
        pattern = str(arguments.get("pattern", "")).strip()
        if not pattern:
            raise ValueError("pattern is required.")
        paths = research.find_workspace_files(root, pattern)
        return {"content": [{"type": "text", "text": json.dumps({"files": paths})}], "isError": False}
    if name == "workspace.read":
        path = str(arguments.get("path", ""))
        return {"content": [{"type": "text", "text": _read(root, path, int(arguments.get("start", 1)), arguments.get("end"))}], "isError": False}
    if name in {"notes.list", "databases.list", "skills.list"}:
        folder = name.split(".", 1)[0]
        pattern = str(arguments.get("pattern", "**/*"))
        if name == "databases.list" and pattern == "**/*":
            pattern = "**/*.json"
        if name == "skills.list" and pattern == "**/*":
            pattern = "**/*.SKILL.md"
        return {"content": [{"type": "text", "text": json.dumps({"files": _files(root, folder, pattern)})}], "isError": False}
    raise ValueError("Unknown tool.")


def _resource_read(root: Path | None, uri: str) -> dict[str, Any]:
    if not root:
        raise ValueError("No authenticated workspace root is configured.")
    match = re.fullmatch(r"openlens://(notes|databases|skills)/(.+)", uri)
    if not match:
        raise ValueError("Resource URI is not supported.")
    kind, relative = match.groups()
    path = f"{kind}/{relative}"
    text, start, end = research.read_workspace_file(root, _safe_relative(path), 1, None)
    mime = "text/markdown" if relative.endswith((".md", ".SKILL.md")) else "application/json"
    return {"contents": [{"uri": uri, "mimeType": mime, "text": text, "_meta": {"start": start, "end": end}}]}


def handle(message: dict[str, Any], *, root: Path | None = None) -> tuple[dict[str, Any] | None, int]:
    request_id = message.get("id")
    method = message.get("method")
    if message.get("jsonrpc") != "2.0" or not isinstance(method, str):
        return _error(request_id, -32600, "Invalid JSON-RPC request."), 400
    if method == "notifications/initialized":
        return None, 204
    if method == "ping":
        return _result(request_id, {}), 200
    if method == "initialize":
        return _result(request_id, {"protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {}, "resources": {"subscribe": False, "listChanged": False}}, "serverInfo": SERVER_INFO}), 200
    if method == "tools/list":
        return _result(request_id, {"tools": _tool_definitions()}), 200
    if method == "resources/list":
        return _result(request_id, {"resources": _resource_rows(root)}), 200
    try:
        if method == "resources/read":
            params = message.get("params") or {}
            return _result(request_id, _resource_read(root, str(params.get("uri", "")))), 200
        if method == "tools/call":
            params = message.get("params") or {}
            return _result(request_id, _call_tool(root, str(params.get("name", "")), params.get("arguments") or {})), 200
    except (ValueError, TypeError, OSError, UnicodeError) as error:
        return _error(request_id, -32000, _text(error, 240)), 200
    return _error(request_id, -32601, "Method not found."), 200
