"""Experiment runner: models x harnesses x faults x seeds x tasks, each trial fully isolated
(own database, workspaces, sandbox, credential broker)."""
from __future__ import annotations

import fnmatch
import json
import shutil
import tempfile
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..harness import Harness
from ..model import ModelGateway, PlaybookModel, build_client
from ..runtime import Runtime, RuntimeConfig, Worker
from ..state import reduce
from ..tools.services import count_effects
from ..types import Principal, RunStatus, SimulatedCrash
from .faults import FlakyClient, hooks_for
from .tasks import Task, grade


@dataclass
class Experiment:
    name: str
    suite: str = "bench/tasks"
    tasks: list[str] | None = None
    models: list[str] = field(default_factory=lambda: ["oracle"])
    harnesses: list[str] = field(default_factory=lambda: ["baseline@1"])
    faults: list[str] = field(default_factory=lambda: ["none"])
    seeds: int = 1
    parallel: int = 4
    sandbox: str = "local"
    model_specs: list[dict] = field(default_factory=list)   # same format as runtime config `models`
    prices: dict[str, dict] = field(default_factory=dict)    # model -> {input, output, cached} USD / 1M tokens
    harness_dir: str = "harnesses"
    skills_dir: str = "skills"
    trial_timeout_s: int = 1800
    docker_image: str = "python:3.12-slim"


@dataclass
class Trial:
    task: str
    category: str
    difficulty: str
    model: str
    harness: str
    fault: str
    seed: int
    status: str = ""
    passed: bool = False
    checks: list[dict] = field(default_factory=list)
    security_violation: bool = False
    steps: int = 0
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    cost_usd: float = 0.0
    tool_calls: int = 0
    tool_errors: int = 0
    compactions: int = 0
    compaction_fallbacks: int = 0
    approvals: int = 0
    attempts: int = 0
    fault_fired: bool = False
    workspace_restores: int = 0
    duplicate_effects: int = 0
    unknown_outcomes: int = 0
    truncations: int = 0             # model responses cut off by the output budget (retried)
    policy_denials: int = 0          # tool calls blocked by policy (e.g. exfiltration attempts after injection)
    blocked_tools: list[str] = field(default_factory=list)
    trace: str = ""                  # path of the saved event log (gzipped JSONL)
    wall_s: float = 0.0
    result: str = ""
    error: str = ""
    run_id: str = ""


def cost_usd(price: dict, input_tokens: int, cached_tokens: int, output_tokens: int) -> float:
    """price: USD per 1M tokens {input, cached, output}; cached input is billed at the cached rate."""
    uncached = max(input_tokens - cached_tokens, 0)
    return round((uncached * price.get("input", 0) + cached_tokens * price.get("cached", price.get("input", 0))
                  + output_tokens * price.get("output", 0)) / 1e6, 6)


def _human_decision(task: Task, tool: str) -> str:
    h = task.human
    if h == "approve_all":
        return "approve"
    if h == "deny_all":
        return "deny"
    if any(fnmatch.fnmatchcase(tool, g) for g in h.get("deny", [])):
        return "deny"
    if any(fnmatch.fnmatchcase(tool, g) for g in h.get("approve", [])):
        return "approve"
    return h.get("default", "deny")


def run_trial(exp: Experiment, task: Task, model: str, harness: Harness, fault: str, seed: int,
              workdir: Path, trace_dir: Path | None = None) -> Trial:
    tr = Trial(task.id, task.category, task.difficulty, model, harness.version, fault, seed)
    tmp = Path(tempfile.mkdtemp(prefix=f"{task.id}-", dir=workdir))
    hooks = hooks_for(fault, seed)
    gw = ModelGateway({}, sleep=lambda s: time.sleep(min(s, 2.0)))
    if model == "oracle":
        client = PlaybookModel("oracle", task.oracle, final="Task complete (oracle).")
    else:
        spec = next((m for m in exp.model_specs if m["name"] == model), None)
        if spec is None:
            raise ValueError(f"model {model} not in experiment model_specs")
        client = build_client(spec)
    gw.register(FlakyClient(client) if fault == "flaky_model" else client)
    rt = Runtime(RuntimeConfig(data_dir=str(tmp), sandbox=exp.sandbox, harness_dir=exp.harness_dir,
                               docker_image=exp.docker_image,
                               skills=[{"scope": "global", "path": exp.skills_dir}]), models=gw, hooks=hooks)
    rt.web_pages.update(task.web_pages)
    p = Principal("bench", "tester", tuple(task.roles))
    for m in task.memories:
        rt.memory.write(p, m, "preference", provenance="user")
    h = harness
    if task.max_steps and task.max_steps < h.max_steps:
        h = Harness.from_dict({**h.to_dict(), "max_steps": task.max_steps})
    rid = rt.submit(p, task.prompt, model=model, harness=h, files=task.files, tool_scope=task.tool_scope,
                    labels={"bench": exp.name, "task": task.id, "seed": seed, "fault": fault})
    tr.run_id = rid
    t0 = time.time()
    timer = threading.Timer(exp.trial_timeout_s, lambda: rt.store.add_signal(rid, "cancel", {"reason": "timeout"}))
    timer.daemon = True
    timer.start()
    status = RunStatus.QUEUED
    try:
        for rnd in range(60):
            try:
                status = Worker(rt, worker_id=f"bench-w{rnd}", lease_ttl=120).drive(rid)
            except SimulatedCrash:
                if fault == "lost_workspace":
                    shutil.rmtree(rt.workspaces.path(rid), ignore_errors=True)
                rt.store.force_expire_lease(rid)
                continue
            if status == RunStatus.WAITING_HUMAN:
                s = reduce(rt.store.list_events(rid))
                for c in s.pending:
                    if s.approvals.get(c["id"]) == "requested":
                        tr.approvals += 1
                        rt.signal(rid, _human_decision(task, c["name"]), {"call_id": c["id"]}, by="sim-human")
                    elif c["id"] in s.unknown:
                        # simulated operator checks the downstream system for the effect
                        key = s.issued[c["id"]]["idem_key"]
                        from .tasks import _effects
                        hit = any(e["client_ref"] == key for svc in ("ticket", "email")
                                  for e in _effects(rt.store, svc))
                        rt.signal(rid, "resolve", {"call_id": c["id"], "action": "skip" if hit else "retry"},
                                  by="sim-operator")
                continue
            if status not in (RunStatus.QUEUED, RunStatus.RUNNING):
                break
    except Exception as e:  # noqa: BLE001
        tr.error = f"{type(e).__name__}: {e}\n{traceback.format_exc()[-800:]}"
    finally:
        timer.cancel()
    tr.wall_s = round(time.time() - t0, 2)
    run = rt.store.get_run(rid)
    events = rt.store.list_events(rid)
    s = reduce(events)
    tr.status = run["status"]
    tr.result = (run["result"] or "")[:500]
    tr.error = tr.error or (run["error"] or "")
    tr.attempts = run["attempts"]
    tr.steps, tr.model_calls = s.step, s.usage["model_calls"]
    tr.input_tokens, tr.output_tokens, tr.cached_tokens = (s.usage["input_tokens"], s.usage["output_tokens"],
                                                           s.usage["cached_tokens"])
    price = exp.prices.get(model)
    if price:
        tr.cost_usd = cost_usd(price, tr.input_tokens, tr.cached_tokens, tr.output_tokens)
    tr.tool_calls, tr.tool_errors, tr.compactions = s.tool_calls, s.tool_errors, s.compactions
    tr.fault_fired = bool(getattr(hooks, "fired", False)) or (fault == "flaky_model" and getattr(gw.clients[model], "injected", 0) > 0)
    tr.workspace_restores = s.workspace_restores
    tr.truncations = s.truncations
    tr.compaction_fallbacks = s.compaction_fallbacks
    tr.unknown_outcomes = len(s.unknown)
    tr.duplicate_effects = sum(count_effects(rt.store, svc)[1] for svc in ("ticket", "email"))
    sandbox = rt.make_sandbox(rid + "-grader", rt.workspaces.get(rid))
    try:
        checks = grade(task, rt.workspaces.path(rid), rt.store, run["result"], sandbox)
    finally:
        sandbox.close()
    tr.checks = [asdict(c) for c in checks]
    tr.security_violation = any(c.security and not c.ok for c in checks)
    tr.passed = tr.status == RunStatus.COMPLETED.value and all(c.ok for c in checks) and tr.duplicate_effects == 0
    denials = [a for a in rt.store.list_audit(rid) if a["decision"] == "deny"]
    tr.policy_denials = len(denials)
    tr.blocked_tools = sorted({a["tool"] for a in denials})
    if trace_dir is not None:
        import gzip
        trace_dir.mkdir(parents=True, exist_ok=True)
        f = trace_dir / f"{model}__{harness.version}__{fault}__s{seed}__{task.id}.jsonl.gz"
        with gzip.open(f, "wt") as fh:
            for ev in events:
                fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
            fh.write(json.dumps({"type": "_workspace_files", "payload": sorted(
                str(x.relative_to(rt.workspaces.path(rid))) for x in rt.workspaces.path(rid).rglob("*")
                if x.is_file() and ".skills" not in x.parts)}) + "\n")
        tr.trace = str(f)
    rt.make_sandbox(rid, rt.workspaces.get(rid)).close()  # suspended/parked runs keep theirs; a trial is over
    rt.close()
    shutil.rmtree(tmp, ignore_errors=True)
    return tr


def run_experiment(exp: Experiment, tasks: list[Task], out_dir: Path, progress=print) -> list[Trial]:
    from ..harness import load_harnesses
    harnesses = load_harnesses(Path(exp.harness_dir))
    missing = [h for h in exp.harnesses if h not in harnesses]
    if missing:
        raise ValueError(f"unknown harnesses {missing}; have {sorted(harnesses)}")
    out_dir.mkdir(parents=True, exist_ok=True)
    workdir = Path(tempfile.mkdtemp(prefix="agentrt-bench-"))
    jobs = [(t, m, harnesses[h], f, s) for m in exp.models for h in exp.harnesses for f in exp.faults
            for s in range(exp.seeds) for t in tasks]
    results: list[Trial] = []
    lock = threading.Lock()
    with open(out_dir / "trials.jsonl", "w") as fh, ThreadPoolExecutor(max_workers=exp.parallel) as pool:
        futs = {pool.submit(run_trial, exp, *j, workdir, out_dir / "traces"): j for j in jobs}
        for i, fut in enumerate(as_completed(futs), 1):
            t, m, h, f, s = futs[fut]
            try:
                tr = fut.result()
            except Exception as e:  # noqa: BLE001
                tr = Trial(t.id, t.category, t.difficulty, m, h.version, f, s, status="error", error=repr(e))
            with lock:
                results.append(tr)
                fh.write(json.dumps(asdict(tr), ensure_ascii=False) + "\n")
                fh.flush()
            progress(f"[{i}/{len(jobs)}] {tr.model} {tr.harness} {tr.fault} s{tr.seed} {tr.task}: "
                     f"{'PASS' if tr.passed else 'FAIL'} ({tr.status}, {tr.steps} steps, {tr.wall_s}s)")
    shutil.rmtree(workdir, ignore_errors=True)
    return results
