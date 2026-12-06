"""Soak test: one run that really lasts > 30 minutes of wall-clock time, with a hard worker kill mid-run.

  python bench/soak.py run --minutes 33 --kill-at 20 --out docs/evidence/soak

No model tokens are spent: a deterministic playbook drives the agent loop. Everything else is real:
  * two separate worker *processes* share one SQLite store; worker A is SIGKILLed mid tool call and
    worker B takes over after A's lease expires (lease + fencing, replay from the event log);
  * every step runs `sleep` + an append in the Docker sandbox (network off), so the run lasts as long
    as the tools take, and appends make at-least-once re-execution visible instead of hiding it;
  * a per-user MCP server (official SDK) receives a real 900 s OBO token and refuses expired ones,
    so a run past 15 minutes only works if the runtime refreshes the token.
Writes <out>.json (measurements) and <out>-events.jsonl (event type + timestamp per event).
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentrt.credentials import CredentialBroker  # noqa: E402
from agentrt.harness import Harness  # noqa: E402
from agentrt.model import ModelGateway, PlaybookModel  # noqa: E402
from agentrt.runtime import Runtime, RuntimeConfig, Worker  # noqa: E402
from agentrt.types import TERMINAL, Principal, RunStatus  # noqa: E402

USER = Principal("acme", "alice", ("member",))
SECRET = b"soak-test-shared-broker-secret"   # workers share the signing key, as replicas would
STEP_SECONDS = int(os.environ.get("SOAK_STEP_SECONDS", "25"))


def playbook(steps: int) -> list[dict]:
    out = []
    for i in range(steps):
        out.append({"tool": "shell_run", "args": {"command": f"sleep {STEP_SECONDS} && echo step{i} >> progress.log",
                                                  "timeout": 120}})
        if i % 6 == 0:
            out.append({"tool": "mcp__kv__put", "args": {"key": f"k{i}", "value": str(i)}})
            out.append({"tool": "mcp__kv__whoami", "args": {}})
    return out


def runtime(data: Path, steps: int) -> Runtime:
    cfg = RuntimeConfig(
        data_dir=str(data), sandbox="docker", harness_dir=str(ROOT / "harnesses"), skills=[],
        mcp_servers=[{"name": "kv", "command": [sys.executable, str(ROOT / "examples/mcp/kv_server.py")],
                      "per_user": True, "credential_resource": "kv", "overrides": {"put": {"risk": "low"}}}])
    gw = ModelGateway({"playbook": PlaybookModel("playbook", playbook(steps), final="soak finished")})
    return Runtime(cfg, models=gw, broker=CredentialBroker(secret=SECRET, ttl=900))


def cmd_worker(a) -> None:
    os.environ["KV_STATE_DIR"] = a.data
    rt = runtime(Path(a.data), a.steps)
    w = Worker(rt, worker_id=a.name, lease_ttl=30)
    while True:
        w.drive(a.run_id)
        run = rt.store.get_run(a.run_id)
        if RunStatus(run["status"]) in TERMINAL:
            return
        time.sleep(1)


def cmd_run(a) -> None:
    data = Path(a.data).resolve()
    data.mkdir(parents=True, exist_ok=True)
    os.environ["KV_STATE_DIR"] = str(data)
    steps = int(a.minutes * 60 / STEP_SECONDS) + 1
    rt = runtime(data, steps)
    rid = rt.submit(USER, "soak: run the playbook to the end", model="playbook",
                    harness=Harness(version="soak@1", max_steps=10_000, max_tokens=10**9))

    def spawn(name: str) -> subprocess.Popen:
        return subprocess.Popen([sys.executable, __file__, "worker", "--data", str(data), "--run-id", rid,
                                 "--name", name, "--steps", str(steps)], start_new_session=True)

    t0 = time.time()
    a_proc = spawn("worker-A")
    kill_at = t0 + a.kill_at * 60
    while time.time() < kill_at and a_proc.poll() is None:
        time.sleep(2)
    killed_at = time.time()
    os.kill(a_proc.pid, signal.SIGKILL)               # no cleanup, no lease release: a real crash
    a_proc.wait()
    b_proc = spawn("worker-B")
    b_proc.wait()
    t1 = time.time()

    ev = rt.store.list_events(rid)
    run = rt.store.get_run(rid)
    calls = {e["payload"]["call_id"]: e for e in ev if e["type"] == "ToolCallIssued"}
    done = {e["payload"]["call_id"] for e in ev if e["type"] == "ToolCallCompleted"}
    who = [(round(e["created_at"] - t0), e["payload"]["content"]) for e in ev
           if e["type"] == "ToolCallCompleted" and "token_exp=" in e["payload"].get("content", "")]
    errors = [e["payload"]["content"][:200] for e in ev
              if e["type"] == "ToolCallCompleted" and e["payload"].get("is_error")]
    log = (rt.workspaces.get(rid).resolve("progress.log").read_text().split()
           if rt.workspaces.exists(rid) else [])
    after_kill = [e for e in ev if e["created_at"] > killed_at]
    report = {
        "run_id": rid, "status": run["status"], "result": run["result"],
        "wall_minutes": round((t1 - t0) / 60, 1),
        "first_event_to_last_event_minutes": round((ev[-1]["created_at"] - ev[0]["created_at"]) / 60, 1),
        "worker_A_killed_at_minute": round((killed_at - t0) / 60, 1),
        "worker_B_first_event_after_kill_s": round(after_kill[0]["created_at"] - killed_at, 1) if after_kill else None,
        "lease_attempts": run["attempts"], "fencing_token": run["fencing_token"],
        "events": len(ev), "tool_calls_issued": len(calls), "tool_calls_completed": len(done),
        "tool_errors": errors,
        "shell_steps_planned": steps,
        "progress_log_lines": len(log), "progress_log_duplicates": len(log) - len(set(log)),
        "mcp_whoami_over_time": who,
        "distinct_mcp_tokens": len({w.split("token_exp=")[1] for _, w in who}),
        "distinct_mcp_processes": len({w.split("pid=")[1].split()[0] for _, w in who}),
    }
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    with open(f"{out}-events.jsonl", "w") as f:
        for e in ev:
            f.write(json.dumps({"seq": e["seq"], "t_s": round(e["created_at"] - t0, 1), "type": e["type"]}) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "mcp_whoami_over_time"}, indent=2))
    rt.make_sandbox(rid, rt.workspaces.get(rid)).close()
    rt.close()


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--minutes", type=float, default=33)
    r.add_argument("--kill-at", type=float, default=20)
    r.add_argument("--data", default="data/soak")
    r.add_argument("--out", default="docs/evidence/soak")
    w = sub.add_parser("worker")
    for k in ("--data", "--run-id", "--name"):
        w.add_argument(k, required=True)
    w.add_argument("--steps", type=int, required=True)
    a = ap.parse_args()
    (cmd_run if a.cmd == "run" else cmd_worker)(a)


if __name__ == "__main__":
    main()
