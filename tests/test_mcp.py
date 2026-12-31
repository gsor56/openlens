from pathlib import Path

from backend import mcp


def test_mcp_initialize_and_tool_list():
    result, status = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert status == 200
    assert result["result"]["serverInfo"]["name"] == "OpenLens workspace context"
    result, status = mcp.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert status == 200
    assert {tool["name"] for tool in result["result"]["tools"]} >= {"workspace.search", "workspace.read", "skills.list"}


def test_mcp_reads_only_workspace_text(tmp_path: Path):
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "plan.md").write_text("one\ntwo\n", encoding="utf-8")
    result, status = mcp.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                 "params": {"name": "workspace.read", "arguments": {"path": "notes/plan.md", "start": 1}}}, root=tmp_path)
    assert status == 200
    assert '"text": "one\\ntwo"' in result["result"]["content"][0]["text"]
    result, status = mcp.handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                                 "params": {"name": "workspace.read", "arguments": {"path": "../secret.txt"}}}, root=tmp_path)
    assert result["error"]["code"] == -32000
