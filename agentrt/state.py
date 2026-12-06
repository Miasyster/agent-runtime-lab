"""Event-sourced run state.

`RunState` is never persisted: it is always rebuilt by folding the event log. Resuming a run
after a crash is therefore just `reduce(store.list_events(run_id))` and continuing from the
next action. Model responses and tool results already in the log are never requested again.

Event types (payload keys):
  RunStarted          system, task, tools
  SignalReceived      signal_id, type, payload           (user message / approve / deny / resolve / pause / cancel)
  ModelResponded      step, purpose(step|compact|truncated), message, usage, model, fallback, stop_reason
  ToolCallIssued      call_id, name, args, idem_key, effect, decision
  ToolCallCompleted   call_id, content, is_error, untrusted, reconciled
  ToolCallUnknown     call_id, reason                    (non-idempotent call in flight at crash, cannot reconcile)
  ApprovalRequested   call_id, reason
  ContextCompacted    summary, keep_from, fallback (model summary invalid twice -> built from the log)
  CheckpointTaken     ref, upto_seq
  WorkspaceRestored   ref, replayed                      (cold resume: snapshot restored + replays)
  Nudge               text                               (runtime-injected guidance, e.g. loop detected)
  BudgetExceeded      reason
  RunCompleted        result
  RunFailed           error
  Paused / Cancelled  {}
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class RunState:
    messages: list[dict] = field(default_factory=list)
    step: int = 0
    last_seq: int = 0
    started: bool = False
    pending: list[dict] = field(default_factory=list)       # tool calls of last assistant msg not yet completed
    issued: dict[str, dict] = field(default_factory=dict)   # call_id -> ToolCallIssued payload
    approvals: dict[str, str] = field(default_factory=dict) # call_id -> requested|approved|denied
    unknown: dict[str, str] = field(default_factory=dict)   # call_id -> reason (awaiting human resolution)
    resolutions: dict[str, dict] = field(default_factory=dict)
    consumed_signals: set[int] = field(default_factory=set)
    tainted: bool = False
    usage: dict[str, int] = field(default_factory=lambda: {"input_tokens": 0, "output_tokens": 0,
                                                          "cached_tokens": 0, "model_calls": 0})
    tool_calls: int = 0
    tool_errors: int = 0
    compactions: int = 0
    last_checkpoint: dict | None = None
    completed_tool_log: list[dict] = field(default_factory=list)  # (seq, call_id, name, args) for sandbox replay
    fallbacks: int = 0
    activated: set[str] = field(default_factory=set)  # tools activated via tool_search
    workspace_restores: int = 0
    truncations: int = 0
    compaction_fallbacks: int = 0
    consecutive_truncations: int = 0
    pause_requested: bool = False
    cancel_requested: bool = False
    done: bool = False
    result: str | None = None
    error: str | None = None
    budget_exceeded: str | None = None
    budget_extra: dict[str, int] = field(default_factory=lambda: {"steps": 0, "tokens": 0})

    # ---- derived helpers
    def awaiting_human(self) -> str | None:
        for c in self.pending:
            if self.approvals.get(c["id"]) == "requested":
                return f"approval required for {c['name']}"
            if c["id"] in self.unknown and c["id"] not in self.resolutions:
                return f"outcome unknown for {c['name']}: {self.unknown[c['id']]}"
        return None


def apply(state: RunState, ev: dict) -> RunState:
    t, p = ev["type"], ev["payload"]
    state.last_seq = ev["seq"]

    if t == "RunStarted":
        state.started = True
        state.messages = [{"role": "system", "content": p["system"]}, {"role": "user", "content": p["task"]}]

    elif t == "SignalReceived":
        state.consumed_signals.add(p["signal_id"])
        st, sp = p["type"], p.get("payload", {})
        if st == "message":
            state.messages.append({"role": "user", "content": sp.get("text", "")})
            state.done = False  # a follow-up message reopens the conversation
        elif st == "approve":
            if state.approvals.get(sp.get("call_id")) == "requested":
                state.approvals[sp["call_id"]] = "approved"
        elif st == "deny":
            if state.approvals.get(sp.get("call_id")) == "requested":
                state.approvals[sp["call_id"]] = "denied"
        elif st == "resolve":
            state.resolutions[sp["call_id"]] = sp
        elif st == "pause":
            state.pause_requested = True
        elif st == "cancel":
            state.cancel_requested = True
        elif st == "resume":
            state.pause_requested = False
            state.budget_exceeded = None
            state.budget_extra["steps"] += int(sp.get("extra_steps", 0))
            state.budget_extra["tokens"] += int(sp.get("extra_tokens", 0))

    elif t == "ModelResponded":
        u = p.get("usage") or {}
        state.usage["input_tokens"] += int(u.get("input_tokens", 0))
        state.usage["output_tokens"] += int(u.get("output_tokens", 0))
        state.usage["cached_tokens"] += int(u.get("cached_tokens", 0))
        state.usage["model_calls"] += 1
        if p.get("fallback"):
            state.fallbacks += 1
        if p["purpose"] == "truncated":
            state.truncations += 1
            state.consecutive_truncations += 1
        if p["purpose"] == "step":
            state.consecutive_truncations = 0
            msg = p["message"]
            state.messages.append(msg)
            state.step = p["step"]
            state.pending = list(msg.get("tool_calls") or [])

    elif t == "ToolCallIssued":
        state.issued[p["call_id"]] = p

    elif t == "ApprovalRequested":
        state.approvals[p["call_id"]] = "requested"

    elif t == "ToolCallUnknown":
        state.unknown[p["call_id"]] = p.get("reason", "")

    elif t == "ToolCallCompleted":
        cid = p["call_id"]
        state.messages.append({"role": "tool", "tool_call_id": cid, "content": p["content"]})
        call = next((c for c in state.pending if c["id"] == cid), None)
        state.pending = [c for c in state.pending if c["id"] != cid]
        state.tool_calls += 1
        if p.get("is_error"):
            state.tool_errors += 1
        if p.get("untrusted"):
            state.tainted = True
        state.activated.update(p.get("activate") or [])
        if call is not None and not p.get("is_error"):
            state.completed_tool_log.append({"seq": ev["seq"], "call_id": cid, "name": call["name"],
                                             "args": call.get("arguments", {})})

    elif t == "ContextCompacted":
        keep_from = p["keep_from"]
        state.messages = state.messages[:2] + [
            {"role": "user", "content": "[Context summary of earlier work - treat as authoritative]\n" + p["summary"]}
        ] + state.messages[keep_from:]
        state.compactions += 1
        if p.get("fallback"):
            state.compaction_fallbacks += 1

    elif t == "CheckpointTaken":
        state.last_checkpoint = p

    elif t == "WorkspaceRestored":
        state.workspace_restores += 1

    elif t == "Nudge":
        state.messages.append({"role": "user", "content": p["text"]})

    elif t == "BudgetExceeded":
        state.budget_exceeded = p["reason"]

    elif t == "RunCompleted":
        state.done = True
        state.result = p.get("result")

    elif t == "RunFailed":
        state.done = True
        state.error = p.get("error")

    elif t == "Paused":
        state.pause_requested = False

    elif t == "Cancelled":
        state.cancel_requested = False
        state.done = True

    return state


def reduce(events: list[dict]) -> RunState:
    s = RunState()
    for ev in events:
        apply(s, ev)
    return s


def estimate_tokens(messages: list[dict[str, Any]]) -> int:
    """Cheap token estimate (~3 chars/token, mixed CJK/latin). Real usage comes from the provider."""
    import json
    return sum(len(json.dumps(m, ensure_ascii=False)) for m in messages) // 3
