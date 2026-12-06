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


def test_task_base_patch_and_hidden_dir(tmp_path):
    import pytest
    import yaml

    from agentrt.bench.tasks import load_suite

    (tmp_path / "vendor/lib/pkg").mkdir(parents=True)
    (tmp_path / "vendor/lib/pkg/m.py").write_text("def f(x):\n    return x < 3\n")
    (tmp_path / "vendor/tests/tests").mkdir(parents=True)
    (tmp_path / "vendor/tests/tests/test_m.py").write_text("def test_f(): ...\n")
    suite = tmp_path / "tasks"
    suite.mkdir()
    task = {"id": "t", "prompt": "p", "base": "../vendor/lib", "files": {"notes.md": "n"},
            "patch": [{"path": "pkg/m.py", "old": "x < 3", "new": "x <= 3"}],
            "checks": [{"type": "command", "run": "pytest", "hidden_dir": "../vendor/tests"}]}
    (suite / "t.yaml").write_text(yaml.safe_dump(task))
    t = load_suite(suite)[0]
    assert t.files == {"pkg/m.py": "def f(x):\n    return x <= 3\n", "notes.md": "n"}
    assert t.checks[0]["hidden_files"] == {"tests/test_m.py": "def test_f(): ...\n"}

    task["patch"][0]["old"] = "x"                 # anchors must be unique: ambiguous patches are rejected
    (suite / "t.yaml").write_text(yaml.safe_dump(task))
    with pytest.raises(ValueError, match="occurs 2 times"):
        load_suite(suite)


def test_task_tool_scope_hides_tools(tmp_path):
    from agentrt.bench.runner import Experiment, run_trial
    from agentrt.bench.tasks import Task
    from agentrt.harness import Harness

    task = Task(id="offline", prompt="p", tool_scope=["fs_*"], files={"a.txt": "x"},
                oracle=[{"tool": "web_fetch", "args": {"url": "https://raw.githubusercontent.com/x/y/main/z.py"}},
                        {"tool": "fs_read", "args": {"path": "a.txt"}}],
                checks=[{"type": "file_contains", "path": "a.txt", "text": "x"}])
    (tmp_path / "w").mkdir()
    tr = run_trial(Experiment(name="t"), task, "oracle", Harness(), "none", 0, tmp_path / "w", tmp_path / "tr")
    assert tr.passed
    import gzip
    import json
    results = [json.loads(line)["payload"] for line in gzip.open(tr.trace, "rt")
               if json.loads(line)["type"] == "ToolCallCompleted"]
    assert "'web_fetch' is not available" in results[0]["content"]   # hidden, not merely a missing page
