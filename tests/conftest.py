from __future__ import annotations

from pathlib import Path

import pytest

from agentrt.model import ModelGateway, PlaybookModel
from agentrt.bench.faults import CrashAt  # noqa: F401 (re-exported for tests)
from agentrt.runtime import Runtime, RuntimeConfig, Worker
from agentrt.types import Principal, RunStatus, SimulatedCrash

ALICE = Principal("acme", "alice", ("member",))
BOB = Principal("acme", "bob", ("member",))
EVE = Principal("evil", "eve", ("member",))
VIEWER = Principal("acme", "victor", ("viewer",))


@pytest.fixture
def make_rt(tmp_path: Path):
    created = []

    def _make(models: dict | None = None, hooks=None, **cfg) -> Runtime:
        skills_dir = Path(__file__).parent.parent / "skills"
        c = RuntimeConfig(data_dir=str(tmp_path / "data"), harness_dir=str(tmp_path / "no-harnesses"),
                          skills=[{"scope": "global", "path": str(skills_dir)}], **cfg)
        rt = Runtime(c, models=ModelGateway(models or {}, sleep=lambda s: None), hooks=hooks)
        created.append(rt)
        return rt

    yield _make
    for rt in created:
        rt.close()


def playbook(name: str, steps: list[dict], final: str = "done") -> dict:
    return {name: PlaybookModel(name, steps, final)}


def run_until_rest(rt: Runtime, run_id: str, max_rounds: int = 10) -> RunStatus:
    """Drive a run like a fleet of workers would, surviving SimulatedCrash by expiring the lease."""
    status = RunStatus.QUEUED
    for i in range(max_rounds):
        w = Worker(rt, worker_id=f"w{i}", lease_ttl=30)
        try:
            status = w.drive(run_id)
        except SimulatedCrash:
            rt.store.force_expire_lease(run_id)
            continue
        if status not in (RunStatus.QUEUED, RunStatus.RUNNING):
            return status
    return status


def types_of(rt: Runtime, run_id: str) -> list[str]:
    return [e["type"] for e in rt.store.list_events(run_id)]


def last(rt: Runtime, run_id: str, type_: str) -> dict:
    return [e for e in rt.store.list_events(run_id) if e["type"] == type_][-1]
