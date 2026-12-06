"""Per-run workspace, checkpoints, and command sandboxes.

* Workspace: a directory per run; all file tools are confined to it (no `..`/symlink escape).
* Checkpoints: tar.gz snapshots referenced from the event log (CheckpointTaken). Cold resume
  restores the latest snapshot and re-applies `replay_on_restore` tool calls recorded after it.
* Sandboxes:
    DockerSandbox - one long-lived container per run (network none, cpu/mem/pids limits,
                    workspace bind-mounted). A restarted worker re-attaches by name (hot resume).
    LocalSandbox  - runs on the host. Development only; NOT an isolation boundary.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tarfile
from dataclasses import dataclass
from pathlib import Path


class WorkspaceError(Exception):
    pass


class Workspace:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def resolve(self, rel: str) -> Path:
        p = (self.root / rel.lstrip("/")).resolve()
        if p != self.root and not p.is_relative_to(self.root):
            raise WorkspaceError(f"path escapes workspace: {rel}")
        return p


class WorkspaceManager:
    def __init__(self, base: Path):
        self.base = Path(base)
        (self.base / "ws").mkdir(parents=True, exist_ok=True)
        (self.base / "snapshots").mkdir(parents=True, exist_ok=True)

    def path(self, run_id: str) -> Path:
        return self.base / "ws" / run_id

    def exists(self, run_id: str) -> bool:
        return self.path(run_id).is_dir()

    def get(self, run_id: str) -> Workspace:
        p = self.path(run_id)
        p.mkdir(parents=True, exist_ok=True)
        return Workspace(p)

    def seed(self, run_id: str, files: dict[str, str]) -> None:
        ws = self.get(run_id)
        for rel, content in files.items():
            f = ws.resolve(rel)
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(content)

    def snapshot(self, run_id: str, name: str) -> str:
        src = self.path(run_id)
        dst = self.base / "snapshots" / run_id / f"{name}.tar.gz"
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(".tmp")
        with tarfile.open(tmp, "w:gz") as tar:
            tar.add(src, arcname=".")
        os.replace(tmp, dst)  # atomic: a crash never leaves a half-written snapshot behind a ref
        return str(dst.relative_to(self.base))

    def restore(self, run_id: str, ref: str | None) -> None:
        """Replace workspace contents in place (keeps bind mounts of the directory valid)."""
        p = self.get(run_id).root
        for child in p.iterdir():
            shutil.rmtree(child) if child.is_dir() and not child.is_symlink() else child.unlink()
        if ref:
            with tarfile.open(self.base / ref, "r:gz") as tar:
                tar.extractall(p, filter="data")

    def drop(self, run_id: str) -> None:
        shutil.rmtree(self.path(run_id), ignore_errors=True)


@dataclass
class ExecResult:
    exit_code: int
    output: str
    timed_out: bool = False


class Sandbox:
    def run(self, command: str, timeout: float = 120.0) -> ExecResult:  # pragma: no cover - interface
        raise NotImplementedError

    def close(self) -> None:
        pass


def _tail(b: bytes, limit: int = 20000) -> str:
    s = b.decode("utf-8", "replace")
    return s if len(s) <= limit else f"...[{len(s) - limit} chars truncated]...\n" + s[-limit:]


class LocalSandbox(Sandbox):
    """Host execution confined only by cwd. Dev/testing only."""

    def __init__(self, ws: Workspace):
        self.ws = ws

    def run(self, command: str, timeout: float = 120.0) -> ExecResult:
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(self.ws.root), "LANG": "C.UTF-8"}
        try:
            r = subprocess.run(["/bin/sh", "-c", command], cwd=self.ws.root, env=env, timeout=timeout,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            return ExecResult(r.returncode, _tail(r.stdout))
        except subprocess.TimeoutExpired as e:
            return ExecResult(124, _tail(e.stdout or b""), timed_out=True)


class DockerSandbox(Sandbox):
    def __init__(self, run_id: str, ws: Workspace, image: str = "python:3.12-slim", memory: str = "1g",
                 cpus: str = "1", pids: int = 256, network: str = "none"):
        self.name = f"agentrt-{run_id}"
        self.ws, self.image, self.memory, self.cpus, self.pids, self.network = ws, image, memory, cpus, pids, network

    def _ensure(self) -> None:
        r = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", self.name],
                           capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip() == "true":
            return  # hot re-attach after a worker restart
        if r.returncode == 0:
            subprocess.run(["docker", "start", self.name], check=True, capture_output=True)
            return
        subprocess.run(["docker", "run", "-d", "--name", self.name, "--network", self.network,
                        "--memory", self.memory, "--cpus", self.cpus, "--pids-limit", str(self.pids),
                        "--security-opt", "no-new-privileges", "--cap-drop", "ALL",
                        "-v", f"{self.ws.root}:/workspace", "-w", "/workspace",
                        self.image, "sleep", "infinity"], check=True, capture_output=True)

    def run(self, command: str, timeout: float = 120.0) -> ExecResult:
        self._ensure()
        try:
            r = subprocess.run(["docker", "exec", "-w", "/workspace", self.name, "sh", "-c", command],
                               timeout=timeout, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            return ExecResult(r.returncode, _tail(r.stdout))
        except subprocess.TimeoutExpired as e:
            # kill whatever is still running inside, keep the container
            subprocess.run(["docker", "restart", "-t", "0", self.name], capture_output=True)
            return ExecResult(124, _tail(e.stdout or b""), timed_out=True)

    def close(self) -> None:
        subprocess.run(["docker", "rm", "-f", self.name], capture_output=True)
