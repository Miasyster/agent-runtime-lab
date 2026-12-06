import shutil
import subprocess

import pytest

from agentrt.types import RunStatus
from conftest import ALICE, CrashAt, playbook, run_until_rest

docker_ok = shutil.which("docker") and subprocess.run(["docker", "info"], capture_output=True).returncode == 0
pytestmark = pytest.mark.skipif(not docker_ok, reason="docker not available")


def _alive(name):
    r = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", name], capture_output=True, text=True)
    return r.returncode == 0 and r.stdout.strip() == "true"


def test_docker_sandbox_isolation_and_hot_reattach(make_rt):
    net = "python -c \"import socket; socket.create_connection(('1.1.1.1', 53), timeout=3)\""
    hooks = CrashAt(event_type="ToolCallCompleted", nth=2)
    rt = make_rt(playbook("pb", [
        {"tool": "shell_run", "args": {"command": "echo $((6*7)) > answer.txt && cat answer.txt"}},
        {"tool": "shell_run", "args": {"command": "touch /tmp/marker && whoami"}},
        {"tool": "shell_run", "args": {"command": "ls /tmp/marker && cat answer.txt"}},  # same container after crash
        {"tool": "shell_run", "args": {"command": net}},
    ]), hooks=hooks, sandbox="docker")
    rid = rt.submit(ALICE, "t", model="pb")
    assert run_until_rest(rt, rid) == RunStatus.COMPLETED
    assert hooks.fired
    res = [e["payload"] for e in rt.store.list_events(rid) if e["type"] == "ToolCallCompleted"]
    assert "42" in res[0]["content"]
    assert not res[2]["is_error"] and "/tmp/marker" in res[2]["content"]   # hot re-attach kept container state
    assert res[3]["is_error"]                                               # --network none
    assert (rt.workspaces.path(rid) / "answer.txt").read_text().strip() == "42"
    assert not _alive(f"agentrt-{rid}")                                     # cleaned up on completion


def test_container_removed_when_run_ends_in_a_later_execution(make_rt):
    rt = make_rt(playbook("pb", [
        {"tool": "shell_run", "args": {"command": "echo hi"}},
        {"tool": "ticket_create", "args": {"title": "x"}},      # parks the run: next execution never uses shell
    ]), sandbox="docker")
    rid = rt.submit(ALICE, "t", model="pb")
    assert run_until_rest(rt, rid) == RunStatus.WAITING_HUMAN
    assert _alive(f"agentrt-{rid}")
    call_id = [e for e in rt.store.list_events(rid) if e["type"] == "ApprovalRequested"][-1]["payload"]["call_id"]
    rt.signal(rid, "approve", {"call_id": call_id})
    assert run_until_rest(rt, rid) == RunStatus.COMPLETED
    assert not _alive(f"agentrt-{rid}")


def test_cold_restore_discards_stale_container(make_rt):
    import shutil as sh

    from agentrt.types import SimulatedCrash
    from conftest import Worker
    hooks = CrashAt(event_type="ToolCallCompleted", nth=1)
    rt = make_rt(playbook("pb", [{"tool": "shell_run", "args": {"command": "echo 42 > out.txt"}},
                                 {"tool": "fs_read", "args": {"path": "out.txt"}}]), hooks=hooks, sandbox="docker")
    rid = rt.submit(ALICE, "t", model="pb", files={"seed.txt": "s"})
    with pytest.raises(SimulatedCrash):
        Worker(rt, "w0").drive(rid)
    assert _alive(f"agentrt-{rid}")                     # container survived, workspace is about to vanish
    sh.rmtree(rt.workspaces.path(rid))
    rt.store.force_expire_lease(rid)
    assert run_until_rest(rt, rid) == RunStatus.COMPLETED
    res = [e["payload"] for e in rt.store.list_events(rid) if e["type"] == "ToolCallCompleted"]
    assert "42" in res[-1]["content"]                   # replayed into the NEW workspace


def test_bench_trial_removes_container_of_a_suspended_run(tmp_path):
    from agentrt.bench.runner import Experiment, run_trial
    from agentrt.bench.tasks import Task
    from agentrt.harness import Harness

    # Runs that stop in SUSPENDED (budget exhausted) keep their sandbox for a possible resume; a benchmark
    # trial is over at that point, so the trial must remove it.
    task = Task(id="suspend", prompt="p", max_steps=1,
                oracle=[{"tool": "shell_run", "args": {"command": "echo hi"}},
                        {"tool": "shell_run", "args": {"command": "echo again"}}])
    (tmp_path / "w").mkdir()
    tr = run_trial(Experiment(name="t", sandbox="docker"), task, "oracle", Harness(), "none", 0, tmp_path / "w")
    assert tr.status == "suspended"
    names = subprocess.run(["docker", "ps", "-a", "--format", "{{.Names}}"], capture_output=True, text=True).stdout
    assert f"agentrt-{tr.run_id}" not in names
