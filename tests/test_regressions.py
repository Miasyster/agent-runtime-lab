"""Regression tests for defects found in an external code review (each fails on the code before its fix)."""
import sys
import time
from pathlib import Path

import pytest

from agentrt.credentials import CredentialBroker
from agentrt.mcp_client import MCPManager, MCPServerConfig
from agentrt.memory import MemoryService
from agentrt.tools.base import ToolContext, ToolError
from agentrt.tools.builtin import builtin_tools
from agentrt.types import Effect, LeaseLost, Principal
from agentrt.workspace import WorkspaceManager

ROOT = Path(__file__).resolve().parents[1]
ALICE, BOB = Principal("acme", "alice", ("admin",)), Principal("acme", "bob", ("member",))


def test_personal_memory_does_not_supersede_tenant_shared_memory(make_rt):
    mem: MemoryService = make_rt({}).memory
    mem.write(ALICE, "reports use tables", "preference", key="report_style", provenance="user", shared=True)
    mem.write(BOB, "I prefer bullet lists", "preference", key="report_style", provenance="user")
    assert [m["content"] for m in mem.active(ALICE)] == ["reports use tables"]
    assert sorted(m["content"] for m in mem.active(BOB)) == ["I prefer bullet lists", "reports use tables"]
    # ...while overwriting within one's own scope still supersedes
    mem.write(BOB, "numbered lists", "preference", key="report_style", provenance="user")
    assert sorted(m["content"] for m in mem.active(BOB)) == ["numbered lists", "reports use tables"]


def _edit_ctx(tmp_path, recovering: bool) -> ToolContext:
    mgr = WorkspaceManager(tmp_path)
    mgr.seed("r1", {"a.py": "x = 1\ny = 2\n"})
    ws = mgr.get("r1")
    return ToolContext(run_id="r1", principal=ALICE, workspace=ws, idem_key="r1:c1", broker=CredentialBroker(),
                       recovering=recovering)


def test_fs_edit_missing_anchor_is_an_error_unless_recovering(tmp_path):
    fs_edit = next(t for t in builtin_tools() if t.name == "fs_edit")
    args = {"path": "a.py", "old_string": "z = 3", "new_string": "y = 2"}     # new_string merely exists already
    with pytest.raises(ToolError, match="occurs 0 times"):
        fs_edit.handler(_edit_ctx(tmp_path / "a", recovering=False), args)
    assert "already applied" in fs_edit.handler(_edit_ctx(tmp_path / "b", recovering=True), args)


def test_shell_is_not_classified_idempotent():
    shell = next(t for t in builtin_tools() if t.name == "shell_run")
    assert shell.effect is Effect.SANDBOX and shell.replay_on_restore


def test_worker_that_lost_its_lease_stops_before_acting(make_rt):
    from agentrt.runner import AgentRunner, _Execution

    calls = []
    rt = make_rt({})
    rid = rt.submit(ALICE, "t", model="none")
    _, token = rt.store.claim("w1", 30, 1, rid)[0]
    ex = _Execution(AgentRunner(rt, "w1"), rid, token)
    ex.heartbeat = type("HB", (), {"lost": True})()
    tool = next(t for t in builtin_tools() if t.name == "fs_list")
    tool.handler = lambda ctx, a: calls.append(a) or "listed"
    with pytest.raises(LeaseLost):
        ex.invoke(tool, {}, f"{rid}:c1")
    with pytest.raises(LeaseLost):
        ex.model_step()
    assert calls == []


def test_mcp_process_gets_a_fresh_token_before_expiry(tmp_path, monkeypatch):
    monkeypatch.setenv("KV_STATE_DIR", str(tmp_path))
    cfg = MCPServerConfig(name="kv", command=[sys.executable, str(ROOT / "examples/mcp/kv_server.py")],
                          per_user=True, credential_resource="kv")
    mgr = MCPManager([cfg], CredentialBroker(ttl=2))
    try:
        assert mgr.client("kv", ALICE).call_tool("get", {"key": "k"})[1] is False
        time.sleep(2.5)                     # the first token is now expired; the server refuses it
        text, err = mgr.client("kv", ALICE).call_tool("get", {"key": "k"})
        assert err is False, text
    finally:
        for c in mgr._clients.values():
            c.close()
