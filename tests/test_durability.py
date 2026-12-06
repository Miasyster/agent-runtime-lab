import json
import shutil

import pytest

from agentrt.tools.services import count_effects
from agentrt.types import LeaseLost, RunStatus
from conftest import ALICE, CrashAt, last, playbook, run_until_rest, types_of

WRITE_READ = [
    {"tool": "fs_write", "args": {"path": "a.txt", "content": "hello"}},
    {"tool": "fs_read", "args": {"path": "a.txt"}},
    {"tool": "fs_write", "args": {"path": "b.txt", "content": "world"}},
]


def test_happy_path(make_rt):
    rt = make_rt(playbook("pb", WRITE_READ, final="all done"))
    rid = rt.submit(ALICE, "write two files", model="pb")
    assert run_until_rest(rt, rid) == RunStatus.COMPLETED
    run = rt.store.get_run(rid)
    assert run["result"] == "all done"
    t = types_of(rt, rid)
    assert t[0] == "RunStarted" and t[-1] == "RunCompleted"
    assert t.count("ToolCallCompleted") == 3
    assert (rt.workspaces.path(rid) / "b.txt").read_text() == "world"


def test_fencing_blocks_zombie_worker(make_rt):
    rt = make_rt()
    rid = rt.submit(ALICE, "x", model="none")
    [(_, tok_a)] = rt.store.claim("A", ttl=30, run_id=rid)
    rt.store.append_event(rid, tok_a, 1, "RunStarted", {"system": "s", "task": "x", "tools": []})
    rt.store.force_expire_lease(rid)
    [(_, tok_b)] = rt.store.claim("B", ttl=30, run_id=rid)
    assert tok_b == tok_a + 1
    with pytest.raises(LeaseLost):  # A wakes up and tries to continue
        rt.store.append_event(rid, tok_a, 2, "Nudge", {"text": "zombie"})
    rt.store.append_event(rid, tok_b, 2, "Nudge", {"text": "owner"})
    with pytest.raises(LeaseLost):  # duplicate seq is rejected too
        rt.store.append_event(rid, tok_b, 2, "Nudge", {"text": "dup"})


def test_live_lease_cannot_be_stolen(make_rt):
    rt = make_rt()
    rid = rt.submit(ALICE, "x", model="none")
    assert rt.store.claim("A", ttl=30, run_id=rid)
    assert rt.store.claim("B", ttl=30, run_id=rid) == []


def test_crash_mid_tool_resumes_without_repeating_model_calls(make_rt):
    hooks = CrashAt(event_type="ToolCallIssued", nth=2)
    models = playbook("pb", WRITE_READ)
    rt = make_rt(models, hooks=hooks)
    rid = rt.submit(ALICE, "task", model="pb")
    assert run_until_rest(rt, rid) == RunStatus.COMPLETED
    assert hooks.fired
    t = types_of(rt, rid)
    assert t.count("ModelResponded") == len(WRITE_READ) + 1          # no model call was repeated
    assert models["pb"].calls == len(WRITE_READ) + 1
    assert t.count("ToolCallIssued") == 3 and t.count("ToolCallCompleted") == 3
    assert rt.store.get_run(rid)["attempts"] == 2


def test_non_idempotent_call_is_reconciled_not_repeated(make_rt):
    hooks = CrashAt(effect="ticket_create")
    rt = make_rt(playbook("pb", [{"tool": "ticket_create", "args": {"title": "disk full on db-1"}}]), hooks=hooks)
    rid = rt.submit(ALICE, "open a ticket", model="pb")
    assert run_until_rest(rt, rid) == RunStatus.WAITING_HUMAN          # external effect needs approval
    call_id = last(rt, rid, "ApprovalRequested")["payload"]["call_id"]
    rt.signal(rid, "approve", {"call_id": call_id}, by="alice")
    assert run_until_rest(rt, rid) == RunStatus.COMPLETED
    assert hooks.fired
    assert count_effects(rt.store, "ticket") == (1, 0)                 # exactly once
    done = [e for e in rt.store.list_events(rid) if e["type"] == "ToolCallCompleted"]
    assert done[-1]["payload"]["reconciled"] is True


def test_unreconcilable_call_goes_to_human(make_rt):
    hooks = CrashAt(effect="email_send")
    rt = make_rt(playbook("pb", [{"tool": "email_send", "args": {"to": "cfo@acme.com", "subject": "q3", "body": "."}}]),
                 hooks=hooks)
    rid = rt.submit(ALICE, "send mail", model="pb")
    assert run_until_rest(rt, rid) == RunStatus.WAITING_HUMAN
    call_id = last(rt, rid, "ApprovalRequested")["payload"]["call_id"]
    rt.signal(rid, "approve", {"call_id": call_id})
    assert run_until_rest(rt, rid) == RunStatus.WAITING_HUMAN          # crashed after sending
    assert "ToolCallUnknown" in types_of(rt, rid)
    rt.signal(rid, "resolve", {"call_id": call_id, "action": "skip", "content": "operator: mail was delivered"})
    assert run_until_rest(rt, rid) == RunStatus.COMPLETED
    assert count_effects(rt.store, "email") == (1, 0)


def test_cold_restore_rebuilds_workspace(make_rt):
    steps = [{"tool": "fs_write", "args": {"path": f"f{i}.txt", "content": str(i)}} for i in range(7)]
    hooks = CrashAt(event_type="ToolCallCompleted", nth=7)
    rt = make_rt(playbook("pb", steps), hooks=hooks)
    rid = rt.submit(ALICE, "t", model="pb", files={"seed.txt": "seed"})
    from conftest import Worker
    from agentrt.types import SimulatedCrash
    with pytest.raises(SimulatedCrash):
        Worker(rt, "w0").drive(rid)
    shutil.rmtree(rt.workspaces.path(rid))                             # the node with the workspace is gone
    rt.store.force_expire_lease(rid)
    assert run_until_rest(rt, rid) == RunStatus.COMPLETED
    ws = rt.workspaces.path(rid)
    assert (ws / "seed.txt").read_text() == "seed"
    assert sorted(p.name for p in ws.glob("f*.txt")) == [f"f{i}.txt" for i in range(7)]
    restored = [e for e in rt.store.list_events(rid) if e["type"] == "WorkspaceRestored"]
    assert restored and restored[0]["payload"]["replayed"] >= 1


def test_pause_resume_cancel(make_rt):
    rt = make_rt(playbook("pb", WRITE_READ))
    rid = rt.submit(ALICE, "t", model="pb")
    rt.store.add_signal(rid, "pause", {})
    assert run_until_rest(rt, rid) == RunStatus.PAUSED
    assert rt.signal(rid, "resume") == "queued"
    assert run_until_rest(rt, rid) == RunStatus.COMPLETED

    rid2 = rt.submit(ALICE, "t", model="pb")
    rt.store.add_signal(rid2, "cancel", {})
    assert run_until_rest(rt, rid2) == RunStatus.CANCELLED


def test_budget_suspends_and_topup_resumes(make_rt):
    from agentrt.harness import Harness
    rt = make_rt(playbook("pb", WRITE_READ))
    rid = rt.submit(ALICE, "t", model="pb", harness=Harness(max_steps=2))
    assert run_until_rest(rt, rid) == RunStatus.SUSPENDED
    rt.signal(rid, "resume", {"extra_steps": 5})
    assert run_until_rest(rt, rid) == RunStatus.COMPLETED


def test_follow_up_message_reopens_completed_run(make_rt):
    rt = make_rt(playbook("pb", [], final="hi"))
    rid = rt.submit(ALICE, "t", model="pb")
    assert run_until_rest(rt, rid) == RunStatus.COMPLETED
    rt.signal(rid, "message", {"text": "and one more thing"})
    assert run_until_rest(rt, rid) == RunStatus.COMPLETED
    assert types_of(rt, rid).count("RunCompleted") == 2


def test_graceful_drain_requeues(make_rt):
    rt = make_rt(playbook("pb", WRITE_READ))
    rid = rt.submit(ALICE, "t", model="pb")
    rt.draining.set()
    from conftest import Worker
    assert Worker(rt, "w0").drive(rid) == RunStatus.QUEUED
    rt.draining.clear()
    assert run_until_rest(rt, rid) == RunStatus.COMPLETED


def test_event_log_is_json_and_ordered(make_rt):
    rt = make_rt(playbook("pb", WRITE_READ))
    rid = rt.submit(ALICE, "t", model="pb")
    run_until_rest(rt, rid)
    evs = rt.store.list_events(rid)
    assert [e["seq"] for e in evs] == list(range(1, len(evs) + 1))
    json.dumps(evs)
