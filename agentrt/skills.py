"""Skills with progressive disclosure.

A skill is a directory with SKILL.md (YAML front matter: name, description) plus optional
scripts/resources. Only name + description go into the system prompt; `skill_load` copies the
skill into the run's workspace (.skills/<name>/) and returns its instructions. Scripts then run
inside the sandbox under the same tool policy as everything else.

Visibility scopes: global / tenant:<tenant_id> / user:<tenant_id>/<user_id>.
"""
from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

import yaml

from .tools.base import Tool, ToolContext, ToolError, obj
from .types import Effect, Principal


@dataclass
class Skill:
    name: str
    description: str
    path: Path
    scope: str
    body: str


def parse_skill(path: Path, scope: str) -> Skill:
    text = (path / "SKILL.md").read_text()
    if not text.startswith("---"):
        raise ValueError(f"{path}/SKILL.md lacks front matter")
    _, fm, body = text.split("---", 2)
    meta = yaml.safe_load(fm) or {}
    return Skill(meta["name"], meta["description"], path, scope, body.strip())


class SkillRegistry:
    def __init__(self, roots: list[tuple[str, Path]]):
        self.skills: list[Skill] = []
        for scope, root in roots:
            root = Path(root)
            if not root.is_dir():
                continue
            for d in sorted(root.iterdir()):
                if (d / "SKILL.md").is_file():
                    self.skills.append(parse_skill(d, scope))

    def visible(self, p: Principal) -> dict[str, Skill]:
        ok = {"global", f"tenant:{p.tenant_id}", f"user:{p.tenant_id}/{p.user_id}"}
        out: dict[str, Skill] = {}
        for s in self.skills:  # later (narrower) scopes override broader ones with the same name
            if s.scope in ok:
                out[s.name] = s
        return out

    def catalog(self, p: Principal) -> str:
        return "\n".join(f"- {s.name}: {s.description}" for s in self.visible(p).values())


def _skill_load(ctx: ToolContext, a: dict) -> str:
    skill = ctx.services["skills"].visible(ctx.principal).get(a["name"])
    if skill is None:
        raise ToolError(f"unknown skill {a['name']}")
    dst = ctx.workspace.resolve(f".skills/{skill.name}")
    shutil.copytree(skill.path, dst, dirs_exist_ok=True)
    files = sorted(str(p.relative_to(ctx.workspace.root)) for p in dst.rglob("*") if p.is_file())
    return f"# Skill: {skill.name}\nFiles (in workspace): {', '.join(files)}\n\n{skill.body}"


def skill_tools() -> list[Tool]:
    return [Tool("skill_load", "Load a skill's full instructions and files into the workspace.",
                 obj({"name": {"type": "string"}}), Effect.IDEMPOTENT, _skill_load, replay_on_restore=True)]
