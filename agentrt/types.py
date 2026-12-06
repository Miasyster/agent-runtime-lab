"""Core value types shared across the runtime."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class RunStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_HUMAN = "waiting_human"
    PAUSED = "paused"
    SUSPENDED = "suspended"  # budget exhausted; needs the user to raise it
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL = {RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED}


class Effect(str, Enum):
    """Side-effect class of a tool. Drives crash-recovery semantics.

    read           - no side effects; safe to re-run.
    idempotent     - side effects keyed by idem_key (or sandbox-local, at-least-once); safe to re-run.
    non_idempotent - external side effect; never blindly re-run after a crash. Reconcile or ask a human.
    """

    READ = "read"
    IDEMPOTENT = "idempotent"
    NON_IDEMPOTENT = "non_idempotent"


@dataclass(frozen=True)
class Principal:
    """The human (or service) an agent run acts on behalf of."""

    tenant_id: str
    user_id: str
    roles: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict:
        return {"tenant_id": self.tenant_id, "user_id": self.user_id, "roles": list(self.roles)}

    @classmethod
    def from_dict(cls, d: dict) -> "Principal":
        return cls(d["tenant_id"], d["user_id"], tuple(d.get("roles", ())))


class LeaseLost(Exception):
    """Raised when a worker tries to write after its lease was taken over (fencing)."""


class SimulatedCrash(BaseException):
    """Used by fault injection. BaseException so ordinary `except Exception` blocks don't swallow it."""
