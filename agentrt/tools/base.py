"""Tool abstraction. Every side effect the agent can cause goes through a `Tool`, executed by
the runner's tool gateway (policy -> credential injection -> idempotency -> audit)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable

from ..types import Effect, Principal

if TYPE_CHECKING:
    from ..credentials import CredentialBroker
    from ..workspace import Sandbox, Workspace


@dataclass
class ToolOutput:
    content: str
    is_error: bool = False
    meta: dict = field(default_factory=dict)  # runtime-facing, e.g. {"activate": [tool names]}


class ToolError(Exception):
    """Raised by handlers for expected failures; becomes an is_error tool result the model can react to."""


@dataclass
class ToolContext:
    run_id: str
    principal: Principal
    workspace: "Workspace"
    idem_key: str
    broker: "CredentialBroker"
    sandbox_factory: Callable[[], "Sandbox"] | None = None
    services: dict[str, Any] = field(default_factory=dict)  # store, memory, skills, mcp ... (injected by runtime)
    state: Any = None  # read-only view of RunState (e.g. taint)
    recovering: bool = False  # True when re-executing a call issued before a crash or replaying after a restore

    def credential(self, resource: str, scopes: tuple[str, ...] = ("default",)) -> str:
        """Short-lived on-behalf-of token for `resource`. Never returned to the model."""
        return self.broker.issue(self.principal, resource, scopes)

    def sandbox(self) -> "Sandbox":
        if self.sandbox_factory is None:
            raise ToolError("no sandbox configured for this runtime")
        return self.sandbox_factory()


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    effect: Effect
    handler: Callable[[ToolContext, dict], ToolOutput | str]
    risk: str = "low"                      # low | high (high: escalated to approval once context is tainted)
    untrusted_output: bool = False         # output may contain attacker-controlled text -> taints the run
    reconcile: Callable[[ToolContext, dict], ToolOutput | None] | None = None
    replay_on_restore: bool = False        # re-applied after restoring a sandbox checkpoint
    source: str = "builtin"
    timeout: float = 120.0

    def schema(self) -> dict:
        return {"name": self.name, "description": self.description, "parameters": self.parameters}


def obj(props: dict[str, Any], required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or list(props), "additionalProperties": False}


class ToolRegistry:
    def __init__(self, tools: list[Tool] | None = None):
        self._tools: dict[str, Tool] = {}
        for t in tools or []:
            self.add(t)

    def add(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"duplicate tool {tool.name}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def all(self) -> list[Tool]:
        return list(self._tools.values())

    def __len__(self) -> int:
        return len(self._tools)
