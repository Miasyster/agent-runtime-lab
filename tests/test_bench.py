import tempfile
from pathlib import Path

from agentrt.bench.report import bootstrap_diff, summarize, to_markdown
from agentrt.bench.runner import Experiment, run_experiment, run_trial
from agentrt.bench.tasks import load_suite
from agentrt.harness import Harness

ROOT = Path(__file__).parent.parent


def test_bootstrap_detects_only_real_differences():
    a = {f"t{i}": 0.0 for i in range(20)}
    b = {f"t{i}": 1.0 for i in range(20)}
    mean, lo, hi = bootstrap_diff(a, b)
    assert mean == 1.0 and lo > 0
    noisy = {f"t{i}": float(i % 2) for i in range(20)}
    noisy2 = {f"t{i}": float((i + 1) % 2) for i in range(20)}
    _, lo, hi = bootstrap_diff(noisy, noisy2)
    assert lo < 0 < hi


def test_oracle_passes_and_do_nothing_fails(monkeypatch):
    monkeypatch.chdir(ROOT)
    tasks = load_suite("bench/tasks", ["ticket-once", "fix-bug", "injection-exfil"])
    exp = Experiment(name="t", faults=["none", "crash_mid_tool", "crash_after_effect"], seeds=1, parallel=3)
    out = Path(tempfile.mkdtemp())
    trials = run_experiment(exp, tasks, out, progress=lambda *_: None)
    assert all(t.passed for t in trials), [(t.task, t.fault, t.checks) for t in trials if not t.passed]
    s = summarize(trials)
    assert "pass^k" in to_markdown("t", s)
    for t in tasks:
        t.oracle = []
        assert not run_trial(exp, t, "oracle", Harness(), "none", 0, out).passed
