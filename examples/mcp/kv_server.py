"""Example MCP server (official SDK) with per-tenant storage and an idempotency-aware write.

Tools:
  get(key)                       readOnlyHint
  put(key, value)                idempotentHint
  append_log(line, idempotency_key)   non-idempotent; `find_by_key` lets the runtime reconcile it
  whoami()                       shows which tenant/user this process serves (isolation check)
"""
import json
import os
from pathlib import Path

from mcp.server.mcpserver import MCPServer  # mcp>=2 (FastMCP was renamed)
from mcp.types import ToolAnnotations

TENANT = os.environ.get("MCP_TENANT", "?")
USER = os.environ.get("MCP_USER", "")
STATE = Path(os.environ.get("KV_STATE_DIR", "/tmp")) / f"kv_{TENANT}.json"

mcp = MCPServer("kv")


def _load() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {"kv": {}, "log": []}


def _save(d: dict) -> None:
    STATE.write_text(json.dumps(d))


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
def get(key: str) -> str:
    """Read a value."""
    return _load()["kv"].get(key, "not_found")


@mcp.tool(annotations=ToolAnnotations(idempotentHint=True, readOnlyHint=False))
def put(key: str, value: str) -> str:
    """Set a value."""
    d = _load()
    d["kv"][key] = value
    _save(d)
    return "ok"


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, idempotentHint=False, destructiveHint=False))
def append_log(line: str, idempotency_key: str = "") -> str:
    """Append a line to the audit log (not idempotent)."""
    d = _load()
    d["log"].append({"line": line, "key": idempotency_key})
    _save(d)
    return f"appended #{len(d['log'])}"


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
def find_by_key(idempotency_key: str) -> str:
    """Find a log entry by idempotency key."""
    for i, e in enumerate(_load()["log"], 1):
        if e["key"] == idempotency_key:
            return f"appended #{i}"
    return "not_found"


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
def whoami() -> str:
    """Identity this server process was started for."""
    return f"tenant={TENANT} user={USER} token_present={bool(os.environ.get('MCP_TOKEN'))}"


if __name__ == "__main__":
    mcp.run()
