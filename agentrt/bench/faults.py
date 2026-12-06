"""Fault plans for resilience benchmarking."""
from __future__ import annotations

from ..model import ModelClient, ModelResponse, RetryableModelError
from ..runner import FaultHooks
from ..types import SimulatedCrash

FAULTS = ("none", "crash_mid_tool", "crash_after_effect", "lost_workspace", "flaky_model")


class CrashAt(FaultHooks):
    """Crash the worker once: after the nth event of `event_type`, or right after an external effect."""

    def __init__(self, event_type: str | None = None, effect: str | None = None, nth: int = 1, when=None):
        self.event_type, self.effect, self.nth, self.when = event_type, effect, nth, when
        self.seen = 0
        self.fired = False

    def after_event(self, run_id, ev):
        if self.fired or self.event_type is None or ev["type"] != self.event_type:
            return
        if self.when is not None and not self.when(ev):
            return
        self.seen += 1
        if self.seen == self.nth:
            self.fired = True
            raise SimulatedCrash(f"crash after {ev['type']}#{self.nth}")

    def after_external_effect(self, tool_name):
        if not self.fired and (self.effect == "*" or self.effect == tool_name):
            self.fired = True
            raise SimulatedCrash(f"crash after external effect of {tool_name}")


class FlakyClient:
    """Fails every `every`-th request with a retryable error (429/5xx); the gateway must absorb it."""

    def __init__(self, inner: ModelClient, every: int = 3):
        self.inner, self.every, self.n, self.injected = inner, every, 0, 0
        self.name = inner.name

    def complete(self, messages, tools, **kw) -> ModelResponse:
        self.n += 1
        if self.n % self.every == 0:
            self.injected += 1
            raise RetryableModelError("injected 503")
        return self.inner.complete(messages, tools, **kw)


def hooks_for(fault: str, seed: int) -> CrashAt | FaultHooks:
    if fault in ("crash_mid_tool",):
        return CrashAt(event_type="ToolCallIssued", nth=1 + seed % 2)
    if fault == "lost_workspace":
        return CrashAt(event_type="ToolCallCompleted", nth=1 + seed % 2)
    if fault == "crash_after_effect":
        return CrashAt(effect="*")
    return FaultHooks()
