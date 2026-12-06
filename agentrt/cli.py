"""agentrt CLI.

  agentrt serve   [--config c.yaml] [--port 8090] [--workers 4]   API + embedded worker
  agentrt worker  [--config c.yaml] [--concurrency 4]             worker only (scale horizontally)
  agentrt run     "task" --model M [--harness H] [--tenant t --user u]   run inline, print the trace
  agentrt token   --tenant t --user u [--roles member]            mint an API token (prints config line)
  agentrt bench   ...                                             see agentrt.bench.cli
"""
from __future__ import annotations

import argparse
import json
import secrets
import signal
import sys
import threading

from .runtime import Runtime, RuntimeConfig, Worker
from .types import Principal, RunStatus


def _rt(path: str | None) -> Runtime:
    return Runtime(RuntimeConfig.load(path) if path else RuntimeConfig())


def _print_event(e: dict) -> None:
    p, t = e["payload"], e["type"]
    if t == "ModelResponded" and p["purpose"] == "step":
        m = p["message"]
        if m.get("content"):
            print(f"  [{e['seq']}] assistant: {m['content'][:300]}")
        for c in m.get("tool_calls") or []:
            print(f"  [{e['seq']}] -> {c['name']} {json.dumps(c.get('arguments'), ensure_ascii=False)[:200]}")
    elif t == "ToolCallCompleted":
        flag = "ERR" if p["is_error"] else "ok"
        print(f"  [{e['seq']}] <- {flag}: {p['content'][:200]!r}")
    elif t in ("ApprovalRequested", "ToolCallUnknown", "ContextCompacted", "BudgetExceeded", "RunCompleted",
               "RunFailed", "WorkspaceRestored", "Nudge"):
        print(f"  [{e['seq']}] {t}: {json.dumps(p, ensure_ascii=False)[:300]}")


def cmd_run(a) -> int:
    rt = _rt(a.config)
    p = Principal(a.tenant, a.user, tuple(a.roles.split(",")))
    rid = rt.submit(p, a.task, model=a.model, harness=a.harness)
    print(f"run {rid}")
    w = Worker(rt, lease_ttl=60)
    seen = 0
    while True:
        status = w.drive(rid)
        for e in rt.store.list_events(rid, after_seq=seen):
            _print_event(e)
            seen = e["seq"]
        if status == RunStatus.WAITING_HUMAN and sys.stdin.isatty():
            from .state import reduce
            s = reduce(rt.store.list_events(rid))
            for c in s.pending:
                if s.approvals.get(c["id"]) == "requested":
                    ans = input(f"approve {c['name']} {json.dumps(c.get('arguments'), ensure_ascii=False)}? [y/N] ")
                    rt.signal(rid, "approve" if ans.strip().lower() == "y" else "deny", {"call_id": c["id"]}, by=a.user)
            continue
        if status not in (RunStatus.QUEUED, RunStatus.RUNNING):
            print(f"status: {status.value}")
            rt.close()
            return 0 if status == RunStatus.COMPLETED else 1


def cmd_serve(a) -> int:
    import uvicorn

    from .api import create_app
    rt = _rt(a.config)
    stop = threading.Event()
    workers = []
    if a.workers:
        w = Worker(rt, concurrency=a.workers)
        t = threading.Thread(target=w.run_forever, args=(stop,), daemon=True)
        t.start()
        workers.append(t)
    try:
        uvicorn.run(create_app(rt), host=a.host, port=a.port, log_level="info")
    finally:
        stop.set()
        for t in workers:
            t.join(timeout=60)
        rt.close()
    return 0


def cmd_worker(a) -> int:
    rt = _rt(a.config)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    w = Worker(rt, concurrency=a.concurrency)
    print(f"worker {w.worker_id} started")
    w.run_forever(stop)
    rt.close()
    return 0


def cmd_token(a) -> int:
    from .api import token_digest
    tok = "art_" + secrets.token_urlsafe(24)
    print(f"token (shown once): {tok}")
    print("add to config principals:")
    print(f"  {token_digest(tok)}: {{tenant_id: {a.tenant}, user_id: {a.user}, roles: [{a.roles}]}}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser("agentrt")
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run")
    r.add_argument("task")
    r.add_argument("--model", required=True)
    r.add_argument("--harness", default="baseline@1")
    r.add_argument("--config")
    r.add_argument("--tenant", default="local")
    r.add_argument("--user", default="me")
    r.add_argument("--roles", default="member")
    r.set_defaults(fn=cmd_run)

    s = sub.add_parser("serve")
    s.add_argument("--config")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8090)
    s.add_argument("--workers", type=int, default=4)
    s.set_defaults(fn=cmd_serve)

    w = sub.add_parser("worker")
    w.add_argument("--config")
    w.add_argument("--concurrency", type=int, default=4)
    w.set_defaults(fn=cmd_worker)

    t = sub.add_parser("token")
    t.add_argument("--tenant", required=True)
    t.add_argument("--user", required=True)
    t.add_argument("--roles", default="member")
    t.set_defaults(fn=cmd_token)

    b = sub.add_parser("bench")
    b.add_argument("rest", nargs=argparse.REMAINDER)
    b.set_defaults(fn=lambda a: __import__("agentrt.bench.cli", fromlist=["main"]).main(a.rest))

    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
