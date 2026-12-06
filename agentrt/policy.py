"""Policy engine: the single policy enforcement point for tool calls.

Effective capability = user's role grants  ∩  harness (agent) tool allowlist  ∩  task scope.
Tools outside it are not even shown to the model. For visible tools, ordered rules decide
allow / ask (human approval) / deny. Taint escalation: once untrusted content entered the
context, any *high-risk* tool that would be allowed is escalated to `ask`.
"""
from __future__ import annotations

from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import Any

from .tools.base import Tool
from .types import Principal


@dataclass
class Decision:
    action: str  # allow | ask | deny
    reason: str = ""


def _any(name: str, globs: list[str] | None) -> bool:
    return globs is None or any(fnmatchcase(name, g) for g in globs)


class PolicyEngine:
    def __init__(self, role_tools: dict[str, list[str]], rules: list[dict], default: str = "ask"):
        self.role_tools = role_tools
        self.rules = rules
        self.default = default

    @classmethod
    def from_dict(cls, d: dict) -> "PolicyEngine":
        return cls(d.get("roles", {}), d.get("rules", []), d.get("default", "ask"))

    def visible(self, principal: Principal, tool_name: str, agent_tools: list[str],
                task_scope: list[str] | None = None) -> bool:
        granted = any(_any(tool_name, self.role_tools.get(r, [])) for r in principal.roles)
        return granted and _any(tool_name, agent_tools) and _any(tool_name, task_scope)

    def decide(self, principal: Principal, tool: Tool, args: dict[str, Any], tainted: bool) -> Decision:
        decision = Decision(self.default, "default policy")
        for r in self.rules:
            if not _any(tool.name, r.get("tools")):
                continue
            if "effects" in r and tool.effect.value not in r["effects"]:
                continue
            if "risk" in r and tool.risk != r["risk"]:
                continue
            if "tainted" in r and bool(r["tainted"]) != tainted:
                continue
            if "roles" in r and not set(r["roles"]) & set(principal.roles):
                continue
            decision = Decision(r["action"], r.get("reason", f"rule {r}"))
            break
        if tainted and tool.risk == "high" and decision.action == "allow":
            decision = Decision("ask", "high-risk tool after untrusted content entered the context")
        return decision
