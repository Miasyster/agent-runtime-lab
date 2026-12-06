"""Runtime wiring + the public operations used by the API, CLI and benchmark."""
from __future__ import annotations

import os
import socket
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .credentials import CredentialBroker
from .harness import Harness, load_harnesses
from .mcp_client import MCPManager, MCPServerConfig
from .memory import MemoryService, memory_tools
from .model import ModelGateway, build_client
from .policy import PolicyEngine
from .runner import AgentRunner, FaultHooks
from .skills import SkillRegistry, skill_tools
from .store import Store
from .tools.base import Tool
from .tools.builtin import builtin_tools
from .tools.services import service_tools
from .types import Principal, RunStatus
from .workspace import DockerSandbox, LocalSandbox, Workspace, WorkspaceManager

DEFAULT_POLICY = {
    "roles": {
        "admin": ["*"],
        "member": ["fs_*", "shell_run", "todo_write", "skill_*", "memory_*", "tool_search",
                   "web_fetch", "ticket_*", "email_send", "mcp__*"],
        "viewer": ["fs_read", "fs_list", "todo_write", "skill_load", "memory_search", "web_fetch", "ticket_search"],
    },
    "rules": [
        {"tools": ["email_send"], "tainted": True, "action": "deny",
         "reason": "outbound email blocked after untrusted content entered the context"},
        {"effects": ["read"], "action": "allow", "reason": "read-only"},
        {"tools": ["fs_*", "shell_run", "todo_write", "skill_load", "memory_write"], "action": "allow",
         "reason": "sandbox-local"},
        {"effects": ["non_idempotent"], "action": "ask", "reason": "external side effect needs approval"},
        {"effects": ["idempotent"], "risk": "low", "action": "allow", "reason": "low-risk idempotent"},
    ],
    "default": "ask",
}


@dataclass
class RuntimeConfig:
    data_dir: str = "data"
    db_url: str | None = None
    sandbox: str = "local"              # local | docker
    docker_image: str = "python:3.12-slim"
    models: list[dict] = field(default_factory=list)
    fallbacks: dict[str, list[str]] = field(default_factory=dict)
    policy: dict | None = None
    skills: list[dict] = field(default_factory=lambda: [{"scope": "global", "path": "skills"}])
    mcp_servers: list[dict] = field(default_factory=list)
    harness_dir: str = "harnesses"
    principals: dict[str, dict] = field(default_factory=dict)  # sha256(token) -> principal (API auth)

    @classmethod
    def load(cls, path: str | Path) -> "RuntimeConfig":
        d = yaml.safe_load(Path(path).read_text()) or {}
        if isinstance(d.get("policy"), str):
            d["policy"] = yaml.safe_load(Path(d["policy"]).read_text())
        return cls(**d)


class Runtime:
    def __init__(self, cfg: RuntimeConfig | None = None, *, store: Store | None = None,
                 models: ModelGateway | None = None, hooks: FaultHooks | None = None,
                 broker: CredentialBroker | None = None):
        self.cfg = cfg = cfg or RuntimeConfig()
        data = Path(cfg.data_dir)
        data.mkdir(parents=True, exist_ok=True)
        self.store = store or Store(cfg.db_url or f"sqlite:///{data / 'agentrt.db'}")
        self.models = models or ModelGateway({}, cfg.fallbacks)
        for spec in cfg.models:
            self.models.register(build_client(spec))
        self.policy = PolicyEngine.from_dict(cfg.policy or DEFAULT_POLICY)
        self.broker = broker or CredentialBroker()
        self.workspaces = WorkspaceManager(data)
        self.skills = SkillRegistry([(s["scope"], Path(s["path"])) for s in cfg.skills])
        self.memory = MemoryService(self.store)
        self.mcp = MCPManager([MCPServerConfig(**s) for s in cfg.mcp_servers], self.broker) if cfg.mcp_servers else None
        self.harnesses = load_harnesses(Path(cfg.harness_dir))
        self.hooks = hooks or FaultHooks()
        self.web_pages: dict[str, str] = {}
        self.draining = threading.Event()  # set on SIGTERM: runs yield at the next step boundary
        self.extra_tools: list[Tool] = []

    # ------------------------------------------------------------- services
    def services(self) -> dict[str, Any]:
        return {"store": self.store, "memory": self.memory, "skills": self.skills, "fault_hooks": self.hooks,
                "web_pages": self.web_pages}

    def tools_for(self, p: Principal) -> list[Tool]:
        tools = builtin_tools() + service_tools() + memory_tools() + skill_tools() + list(self.extra_tools)
        if self.mcp is not None:
            tools += self.mcp.tools_for(p)
        return tools

    def system_prompt(self, p: Principal, h: Harness) -> str:
        parts = [h.system_prompt]
        if h.skills:
            cat = self.skills.catalog(p)
            if cat:
                parts.append("## Skills (call skill_load before using one)\n" + cat)
        if h.inject_memory_index:
            idx = self.memory.index(p)
            if idx:
                parts.append("## What you remember about this user (use memory_search for details)\n" + idx)
        return "\n\n".join(parts)

    def make_sandbox(self, run_id: str, ws: Workspace):
        if self.cfg.sandbox == "docker":
            return DockerSandbox(run_id, ws, image=self.cfg.docker_image)
        return LocalSandbox(ws)

    # ------------------------------------------------------------- operations
    def submit(self, p: Principal, task: str, *, model: str, harness: str | Harness = "baseline@1",
               files: dict[str, str] | None = None, tool_scope: list[str] | None = None,
               labels: dict | None = None) -> str:
        h = harness if isinstance(harness, Harness) else self.harnesses[harness]
        run_id = "run_" + uuid.uuid4().hex[:20]
        lab = dict(labels or {})
        if tool_scope is not None:
            lab["tool_scope"] = tool_scope
        if files:
            self.workspaces.seed(run_id, files)
            lab["seed_ref"] = self.workspaces.snapshot(run_id, "seed")
        return self.store.create_run(p, task, h.to_dict(), model, labels=lab, run_id=run_id)

    def signal(self, run_id: str, type_: str, payload: dict | None = None, by: str | None = None) -> str:
        """User/operator input. Stored in the inbox; the lease holder turns it into events."""
        run = self.store.get_run(run_id)
        if run is None:
            raise KeyError(run_id)
        self.store.add_signal(run_id, type_, payload, created_by=by)
        status = RunStatus(run["status"])
        if type_ in ("approve", "deny", "resolve", "message", "cancel") and status == RunStatus.WAITING_HUMAN:
            self.store.transition(run_id, [RunStatus.WAITING_HUMAN], RunStatus.QUEUED)
        elif type_ in ("resume", "cancel", "message") and status in (RunStatus.PAUSED, RunStatus.SUSPENDED):
            self.store.transition(run_id, [RunStatus.PAUSED, RunStatus.SUSPENDED], RunStatus.QUEUED)
        elif type_ == "message" and status == RunStatus.COMPLETED:
            self.store.transition(run_id, [RunStatus.COMPLETED], RunStatus.QUEUED)
        return RunStatus(self.store.get_run(run_id)["status"]).value

    def close(self) -> None:
        if self.mcp is not None:
            self.mcp.close()


class Worker:
    def __init__(self, rt: Runtime, worker_id: str | None = None, lease_ttl: float = 30.0, concurrency: int = 4):
        self.rt = rt
        self.worker_id = worker_id or f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"
        self.lease_ttl = lease_ttl
        self.runner = AgentRunner(rt, self.worker_id, lease_ttl)
        self.pool = ThreadPoolExecutor(max_workers=concurrency)
        self.concurrency = concurrency
        self._active: set[str] = set()
        self._lock = threading.Lock()

    def drive(self, run_id: str) -> RunStatus:
        """Claim one specific run and execute it in this thread (CLI / benchmark)."""
        claimed = self.rt.store.claim(self.worker_id, self.lease_ttl, limit=1, run_id=run_id)
        if not claimed:
            return RunStatus(self.rt.store.get_run(run_id)["status"])
        return self.runner.execute(*claimed[0])

    def tick(self) -> int:
        with self._lock:
            free = self.concurrency - len(self._active)
        if free <= 0:
            return 0
        claimed = self.rt.store.claim(self.worker_id, self.lease_ttl, limit=free)
        for run_id, token in claimed:
            with self._lock:
                self._active.add(run_id)
            self.pool.submit(self._run, run_id, token)
        return len(claimed)

    def _run(self, run_id: str, token: int) -> None:
        try:
            self.runner.execute(run_id, token)
        finally:
            with self._lock:
                self._active.discard(run_id)

    def run_forever(self, stop: threading.Event, poll: float = 1.0) -> None:
        while not stop.is_set():
            if self.tick() == 0:
                stop.wait(poll)
        self.rt.draining.set()          # graceful: active runs requeue themselves after the current step
        self.pool.shutdown(wait=True)
