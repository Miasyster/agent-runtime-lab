"""agentrt bench run  --experiment bench/experiments/smoke.yaml [--out bench/results]
   agentrt bench report bench/results/<dir>/trials.jsonl
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import yaml

from .report import summarize, to_markdown
from .runner import Experiment, run_experiment
from .tasks import load_suite


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser("agentrt bench")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--experiment", required=True)
    r.add_argument("--out", default="bench/results")
    r.add_argument("--tasks", help="comma-separated task ids or categories")
    rp = sub.add_parser("report")
    rp.add_argument("trials")
    rp.add_argument("--prices", help="experiment yaml whose `prices` are used to (re)compute cost")
    a = ap.parse_args(argv)

    if a.cmd == "run":
        exp = Experiment(**yaml.safe_load(Path(a.experiment).read_text()))
        tasks = load_suite(exp.suite, a.tasks.split(",") if a.tasks else exp.tasks)
        out = Path(a.out) / f"{exp.name}-{time.strftime('%Y%m%d-%H%M%S')}"
        trials = run_experiment(exp, tasks, out)
        s = summarize(trials)
        (out / "summary.json").write_text(json.dumps(s, indent=2, ensure_ascii=False))
        (out / "report.md").write_text(to_markdown(exp.name, s))
        print(to_markdown(exp.name, s))
        print(f"results: {out}")
        return 0
    trials = [json.loads(line) for line in Path(a.trials).read_text().splitlines() if line.strip()]
    if a.prices:
        from .runner import cost_usd
        prices = (yaml.safe_load(Path(a.prices).read_text()) or {}).get("prices") or {}
        for t in trials:
            if t["model"] in prices:
                t["cost_usd"] = cost_usd(prices[t["model"]], t["input_tokens"], t["cached_tokens"], t["output_tokens"])
    print(to_markdown(Path(a.trials).parent.name, summarize(trials)))
    return 0
