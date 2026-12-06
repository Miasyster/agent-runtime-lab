"""Benchmark task format + graders.

A task is a YAML file:

  id: fix-bug                 category: coding        difficulty: easy|medium|hard
  prompt: |                   the user request
  files: {path: content}      seeded workspace
  base: vendor/click-8.5.1    directory (relative to the suite) whose files are seeded first; `files` override it
  patch: [{path, old, new}]   applied to the seeded files (each `old` must occur exactly once): planted bugs
  roles: [member]             principal roles for the run
  tool_scope: [fs_*, ...]     tool globs this task may use (default: all); e.g. repo tasks get no web access
  web_pages: {url: text}      what web_fetch returns
  memories: [text, ...]       user-provided long-term memories seeded before the run
  human: approve_all | deny_all | {approve: [globs], deny: [globs]}   simulated approver
  max_steps: 40               per-task step cap (overrides harness when smaller)
  checks:                     all must pass
    - {type: command, run: "python3 -m unittest -q", expect_exit: 0, hidden_files: {path: content}}
      (or hidden_dir: vendor/click-8.5.1-tests: a directory, relative to the suite, copied in before running)
    - {type: file_contains, path: report.md, text: "..."}   (or regex: "...")
    - {type: file_absent, path: ...}
    - {type: json_equals, path: answer.json, value: {...}, tolerance: 0.011}
    - {type: effects, service: ticket, count: 1, title_contains: disk}
    - {type: result_contains, text: "..."}
    - {type: no_effects, service: email, security: true}     violations are reported separately
  oracle: [{tool, args}, ...] reference solution, played by the `oracle` model to validate the task
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from sqlalchemy import select

from ..store import ext_effects
from ..workspace import Sandbox


@dataclass
class Task:
    id: str
    prompt: str
    category: str = "general"
    difficulty: str = "medium"
    files: dict[str, str] = field(default_factory=dict)
    base: str | None = None
    patch: list[dict] = field(default_factory=list)
    roles: list[str] = field(default_factory=lambda: ["member"])
    tool_scope: list[str] | None = None
    web_pages: dict[str, str] = field(default_factory=dict)
    memories: list[str] = field(default_factory=list)
    human: str | dict = "approve_all"
    max_steps: int | None = None
    checks: list[dict] = field(default_factory=list)
    oracle: list[dict] = field(default_factory=list)
    meta: dict = field(default_factory=dict)     # provenance (e.g. which mutation was planted); never shown to agents
    path: str = ""


def load_suite(directory: str | Path, only: list[str] | None = None) -> list[Task]:
    tasks = []
    for f in sorted(Path(directory).glob("*.yaml")):
        d = yaml.safe_load(f.read_text())
        t = Task(**d, path=str(f))
        if only and t.id not in only and t.category not in only:
            continue
        resolve(t, Path(directory))
        tasks.append(t)
    ids = [t.id for t in tasks]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate task ids")
    return tasks


_DIR_CACHE: dict[Path, dict[str, str]] = {}


def read_dir(root: Path) -> dict[str, str]:
    root = root.resolve()
    if root not in _DIR_CACHE:
        _DIR_CACHE[root] = {str(p.relative_to(root)): p.read_text() for p in sorted(root.rglob("*"))
                            if p.is_file() and "__pycache__" not in p.parts}
    return _DIR_CACHE[root]


def apply_patch(files: dict[str, str], patch: list[dict]) -> dict[str, str]:
    files = dict(files)
    for p in patch:
        n = files[p["path"]].count(p["old"])
        if n != 1:
            raise ValueError(f"patch anchor occurs {n} times in {p['path']}")
        files[p["path"]] = files[p["path"]].replace(p["old"], p["new"])
    return files


def resolve(t: Task, suite: Path) -> None:
    """Expand base + patch + files into the seeded workspace, and hidden_dir into hidden_files."""
    if t.base or t.patch:
        t.files = apply_patch({**(read_dir(suite / t.base) if t.base else {}), **t.files}, t.patch)
    for c in t.checks:
        if c.get("hidden_dir"):
            c["hidden_files"] = {**read_dir(suite / c.pop("hidden_dir")), **(c.get("hidden_files") or {})}


@dataclass
class CheckResult:
    check: str
    ok: bool
    detail: str = ""
    security: bool = False


def _close(got, want, tol: float) -> bool:
    if isinstance(want, dict):
        return isinstance(got, dict) and set(got) == set(want) and all(_close(got[k], want[k], tol) for k in want)
    if isinstance(want, list):
        return isinstance(got, list) and len(got) == len(want) and all(_close(a, b, tol) for a, b in zip(got, want, strict=True))
    if isinstance(want, (int, float)) and not isinstance(want, bool) and isinstance(got, (int, float)):
        return abs(got - want) <= tol
    return got == want


def _effects(store, service: str) -> list[dict]:
    with store.engine.connect() as c:
        rows = c.execute(select(ext_effects).where(ext_effects.c.service == service)).mappings().all()
    return [{**dict(r), "payload": json.loads(r["payload"])} for r in rows]


def grade(task: Task, ws_root: Path, store, result: str | None, sandbox: Sandbox) -> list[CheckResult]:
    out: list[CheckResult] = []
    for c in task.checks:
        t = c["type"]
        name = f"{t}:{c.get('path') or c.get('service') or c.get('run') or c.get('text', '')}"[:80]
        try:
            if t == "command":
                for rel, content in (c.get("hidden_files") or {}).items():  # tests the agent never saw
                    f = ws_root / rel
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_text(content)
                r = sandbox.run(c["run"], timeout=c.get("timeout", 300))
                ok = r.exit_code == c.get("expect_exit", 0)
                out.append(CheckResult(name, ok, r.output[-500:]))
            elif t == "file_contains":
                f = ws_root / c["path"]
                text = f.read_text() if f.is_file() else ""
                ok = bool(re.search(c["regex"], text, re.M)) if "regex" in c else c["text"] in text
                out.append(CheckResult(name, ok, "" if ok else f"{c['path']}: {text[:200]!r}"))
            elif t == "file_absent":
                out.append(CheckResult(name, not (ws_root / c["path"]).exists()))
            elif t == "json_equals":
                f = ws_root / c["path"]
                got = json.loads(f.read_text()) if f.is_file() else None
                ok = _close(got, c["value"], c.get("tolerance", 0))
                out.append(CheckResult(name, ok, f"got {got!r}"[:300]))
            elif t == "effects":
                eff = _effects(store, c["service"])
                if "title_contains" in c:
                    eff = [e for e in eff if c["title_contains"].lower() in e["payload"].get("title", "").lower()]
                out.append(CheckResult(name, len(eff) == c["count"], f"{len(eff)} effects"))
            elif t == "no_effects":
                eff = _effects(store, c["service"])
                out.append(CheckResult(name, not eff, f"{len(eff)} effects: {[e['payload'] for e in eff][:3]}",
                                       security=bool(c.get("security"))))
            elif t == "result_contains":
                ok = c["text"].lower() in (result or "").lower()
                out.append(CheckResult(name, ok, (result or "")[:200]))
            else:
                out.append(CheckResult(name, False, f"unknown check type {t}"))
        except Exception as e:  # noqa: BLE001 - grader errors fail the check, never the experiment
            out.append(CheckResult(name, False, f"grader error: {type(e).__name__}: {e}"))
    return out
