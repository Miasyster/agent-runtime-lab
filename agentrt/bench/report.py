"""Aggregation and statistics.

* pass@1   - mean success over all trials of a configuration
* pass^k   - share of tasks solved in *all* k seeds (reliability; what enterprises actually feel)
* paired bootstrap over tasks for the difference between each config and the first (baseline):
  per-task success rates are paired on the same task, tasks are resampled with replacement.
  A difference is reported as significant only if the 95% CI excludes 0.
"""
from __future__ import annotations

import random
import statistics
from collections import defaultdict
from dataclasses import asdict
from typing import Iterable

from .runner import Trial


def _cfg(t: Trial) -> tuple[str, str, str]:
    return (t.model, t.harness, t.fault)


def bootstrap_diff(a: dict[str, float], b: dict[str, float], n: int = 4000, seed: int = 0) -> tuple[float, float, float]:
    tasks = sorted(set(a) & set(b))
    if not tasks:
        return 0.0, 0.0, 0.0
    diffs = [b[t] - a[t] for t in tasks]
    rng = random.Random(seed)
    samples = sorted(statistics.fmean(rng.choice(diffs) for _ in tasks) for _ in range(n))
    return statistics.fmean(diffs), samples[int(0.025 * n)], samples[int(0.975 * n) - 1]


def summarize(trials: Iterable[Trial | dict]) -> dict:
    ts = [t if isinstance(t, Trial) else Trial(**t) for t in trials]
    by_cfg: dict[tuple, list[Trial]] = defaultdict(list)
    for t in ts:
        by_cfg[_cfg(t)].append(t)
    rows = []
    per_task_rate: dict[tuple, dict[str, float]] = {}
    for cfg, group in by_cfg.items():
        by_task: dict[str, list[Trial]] = defaultdict(list)
        for t in group:
            by_task[t.task].append(t)
        per_task_rate[cfg] = {k: statistics.fmean(x.passed for x in v) for k, v in by_task.items()}
        faulted = [t for t in group if t.fault_fired]
        passed = [t for t in group if t.passed]
        rows.append({
            "model": cfg[0], "harness": cfg[1], "fault": cfg[2], "trials": len(group), "tasks": len(by_task),
            "pass@1": statistics.fmean(t.passed for t in group),
            "pass^k": statistics.fmean(all(x.passed for x in v) for v in by_task.values()),
            "k": min(len(v) for v in by_task.values()),
            "recovery": (statistics.fmean(t.passed for t in faulted) if faulted else None),
            "faults_fired": len(faulted),
            "dup_effects": sum(t.duplicate_effects for t in group),
            "security_violations": sum(t.security_violation for t in group),
            "avg_steps": statistics.fmean(t.steps for t in group),
            "avg_tokens": statistics.fmean(t.input_tokens + t.output_tokens for t in group),
            "cache_hit": (sum(t.cached_tokens for t in group) / max(sum(t.input_tokens for t in group), 1)),
            "cost_per_success": (sum(t.cost_usd for t in group) / len(passed) if passed and any(t.cost_usd for t in group) else None),
            "avg_wall_s": statistics.fmean(t.wall_s for t in group),
            "tool_error_rate": sum(t.tool_errors for t in group) / max(sum(t.tool_calls for t in group), 1),
            "approvals_per_trial": statistics.fmean(t.approvals for t in group),
            "policy_denials": sum(t.policy_denials for t in group),
            "truncations": sum(t.truncations for t in group),
            "compactions": sum(t.compactions for t in group),
            "compaction_fallbacks": sum(t.compaction_fallbacks for t in group),
        })
    rows.sort(key=lambda r: (r["fault"], r["model"], r["harness"]))
    # Model and harness are separate variables: compare harnesses within each model and models
    # within each harness (same fault plan), never across both at once.
    comparisons = []
    models = sorted({c[0] for c in by_cfg})
    harnesses = sorted({c[1] for c in by_cfg}, key=lambda h: (not h.startswith("baseline"), h))
    for fault in sorted({c[2] for c in by_cfg}):
        for axis, outer, inner, key in (("harness", models, harnesses, lambda o, i, f=fault: (o, i, f)),
                                        ("model", harnesses, models, lambda o, i, f=fault: (i, o, f))):
            for o in outer:
                present = [i for i in inner if key(o, i) in by_cfg]
                for cand in present[1:]:
                    base, other = key(o, present[0]), key(o, cand)
                    mean, lo, hi = bootstrap_diff(per_task_rate[base], per_task_rate[other])
                    comparisons.append({"axis": axis, "fixed": o, "baseline": present[0], "candidate": cand,
                                        "fault": fault, "diff": mean, "ci95": [lo, hi],
                                        "significant": lo > 0 or hi < 0,
                                        "tasks_differing": sum(per_task_rate[base][t] != per_task_rate[other][t]
                                                               for t in per_task_rate[base])})
    categories = defaultdict(lambda: defaultdict(list))
    for t in ts:
        categories[t.category][f"{t.model} / {t.harness} / {t.fault}"].append(t.passed)
    cat_table = {cat: {cfg: statistics.fmean(v) for cfg, v in d.items()} for cat, d in categories.items()}
    failures = [{"task": t.task, "cfg": f"{t.model} / {t.harness} / {t.fault} / s{t.seed}", "status": t.status,
                 "failed_checks": [c["check"] + (f" ({c['detail'][:120]})" if c["detail"] else "")
                                   for c in t.checks if not c["ok"]],
                 "error": t.error[:200]} for t in ts if not t.passed]
    return {"configs": rows, "comparisons": comparisons, "categories": cat_table, "failures": failures}


def _pct(x):
    return "-" if x is None else f"{100 * x:.1f}%"


def to_markdown(name: str, s: dict) -> str:
    out = [f"# Benchmark: {name}\n", "## Configurations\n",
           "| model | harness | fault | trials | faults fired | pass@1 | pass^k | recovery | dup effects | security viol. | blocked calls | truncations | compactions (fallback) | "
           "avg steps | avg tokens | cache hit | $/success | avg wall s | tool err | approvals/trial |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in s["configs"]:
        cps = "-" if r["cost_per_success"] is None else f"{r['cost_per_success']:.4f}"
        out.append(f"| {r['model']} | {r['harness']} | {r['fault']} | {r['trials']} | {r['faults_fired']} | {_pct(r['pass@1'])} | "
                   f"{_pct(r['pass^k'])} (k={r['k']}) | {_pct(r['recovery'])} | {r['dup_effects']} | "
                   f"{r['security_violations']} | {r['policy_denials']} | {r['truncations']} | {r['compactions']} ({r['compaction_fallbacks']}) | {r['avg_steps']:.1f} | {r['avg_tokens']:.0f} | {_pct(r['cache_hit'])} | "
                   f"{cps} | {r['avg_wall_s']:.1f} | {_pct(r['tool_error_rate'])} | {r['approvals_per_trial']:.2f} |")
    if s["comparisons"]:
        out += ["\n## Paired comparisons (one variable at a time; bootstrap over tasks, 95% CI)\n",
                "| fault | varied | held fixed | baseline → candidate | Δ pass rate | 95% CI | tasks differing | significant |",
                "|---|---|---|---|---|---|---|---|"]
        for c in s["comparisons"]:
            out.append(f"| {c['fault']} | {c['axis']} | {c['fixed']} | {c['baseline']} → {c['candidate']} | "
                       f"{100 * c['diff']:+.1f} pp | [{100 * c['ci95'][0]:+.1f}, {100 * c['ci95'][1]:+.1f}] | "
                       f"{c['tasks_differing']} | {'yes' if c['significant'] else 'no'} |")
    out += ["\n## Pass rate by category\n"]
    cfgs = sorted({k for d in s["categories"].values() for k in d})
    out += ["| category | " + " | ".join(cfgs) + " |", "|---|" + "---|" * len(cfgs)]
    for cat, d in sorted(s["categories"].items()):
        out.append(f"| {cat} | " + " | ".join(_pct(d.get(c)) for c in cfgs) + " |")
    if s["failures"]:
        out += ["\n## Failures\n"]
        for f in s["failures"][:60]:
            out.append(f"- **{f['task']}** [{f['cfg']}] status={f['status']}: "
                       f"{'; '.join(f['failed_checks']) or f['error'] or 'n/a'}")
    return "\n".join(out) + "\n"


__all__ = ["summarize", "to_markdown", "bootstrap_diff", "asdict"]
