"""Model gateway: provider adapters, retry with backoff, fallback chains, usage normalisation.

Internal message format (provider-neutral, OpenAI-like):
  {"role": "system"|"user"|"assistant"|"tool", "content": str,
   "tool_calls": [{"id": str, "name": str, "arguments": dict}],   # assistant only
   "tool_call_id": str}                                             # tool only
"""
from __future__ import annotations

import json
import os
import random
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol


@dataclass
class ModelResponse:
    message: dict
    usage: dict = field(default_factory=dict)  # input_tokens, output_tokens, cached_tokens
    model: str = ""
    stop_reason: str | None = None  # "length" = output budget exhausted (truncated)


class RetryableModelError(Exception):
    pass


class ModelError(Exception):
    pass


class ModelClient(Protocol):
    name: str

    def complete(self, messages: list[dict], tools: list[dict], *, temperature: float = 0.0,
                 max_tokens: int = 4096, seed: int | None = None) -> ModelResponse: ...


# --------------------------------------------------------------------------- OpenAI-compatible
class OpenAICompatClient:
    """Works with OpenAI, DeepSeek, vLLM, newapi / the maas-gateway-lab, etc."""

    def __init__(self, name: str, base_url: str, model: str, api_key_env: str, timeout: float = 180.0,
                 extra_body: dict | None = None):
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key_env = api_key_env
        self.timeout = timeout
        self.extra_body = extra_body or {}

    @staticmethod
    def to_wire(messages: list[dict]) -> list[dict]:
        out = []
        for m in messages:
            if m["role"] == "assistant":
                w: dict[str, Any] = {"role": "assistant", "content": m.get("content") or ""}
                if m.get("reasoning_content"):  # thinking models (e.g. DeepSeek) require it back
                    w["reasoning_content"] = m["reasoning_content"]
                if m.get("tool_calls"):
                    w["tool_calls"] = [{"id": c["id"], "type": "function",
                                        "function": {"name": c["name"],
                                                     "arguments": json.dumps(c.get("arguments", {}),
                                                                             ensure_ascii=False)}}
                                       for c in m["tool_calls"]]
                out.append(w)
            elif m["role"] == "tool":
                out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
            else:
                out.append({"role": m["role"], "content": m["content"]})
        return out

    @staticmethod
    def from_wire(msg: dict) -> dict:
        calls = []
        for c in msg.get("tool_calls") or []:
            raw = c["function"].get("arguments") or "{}"
            try:
                args = json.loads(raw)
                if not isinstance(args, dict):
                    args = {"_invalid_arguments": raw}
            except json.JSONDecodeError:
                args = {"_invalid_arguments": raw}
            calls.append({"id": c["id"], "name": c["function"]["name"], "arguments": args})
        out: dict[str, Any] = {"role": "assistant", "content": msg.get("content") or ""}
        if msg.get("reasoning_content"):
            out["reasoning_content"] = msg["reasoning_content"]
        if calls:
            out["tool_calls"] = calls
        return out

    def complete(self, messages, tools, *, temperature=0.0, max_tokens=4096, seed=None) -> ModelResponse:
        import httpx

        key = os.environ.get(self.api_key_env)
        if not key:
            raise ModelError(f"environment variable {self.api_key_env} is not set")
        body: dict[str, Any] = {"model": self.model, "messages": self.to_wire(messages),
                                "temperature": temperature, "max_tokens": max_tokens, **self.extra_body}
        if tools:
            body["tools"] = [{"type": "function", "function": t} for t in tools]
        if seed is not None:
            body["seed"] = seed
        try:
            r = httpx.post(f"{self.base_url}/chat/completions", json=body, timeout=self.timeout,
                           headers={"Authorization": f"Bearer {key}"})
        except httpx.TransportError as e:
            raise RetryableModelError(f"transport: {e}") from e
        if r.status_code in (408, 409, 429) or r.status_code >= 500:
            raise RetryableModelError(f"HTTP {r.status_code}: {r.text[:300]}")
        if r.status_code >= 400:
            raise ModelError(f"HTTP {r.status_code}: {r.text[:500]}")
        data = r.json()
        u = data.get("usage") or {}
        cached = u.get("prompt_cache_hit_tokens") or (u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
        return ModelResponse(
            message=self.from_wire(data["choices"][0]["message"]),
            usage={"input_tokens": u.get("prompt_tokens", 0), "output_tokens": u.get("completion_tokens", 0),
                   "cached_tokens": cached},
            model=data.get("model", self.model),
            stop_reason=data["choices"][0].get("finish_reason"),
        )


# --------------------------------------------------------------------------- scripted (tests / CI)
class ScriptedModel:
    """Deterministic model driven by a python policy: policy(messages, tools) -> assistant message.

    Used for unit tests, CI, and as the 'oracle' model that validates benchmark tasks/graders
    without spending tokens.
    """

    def __init__(self, name: str, policy: Callable[[list[dict], list[dict]], dict]):
        self.name = name
        self.policy = policy
        self.calls = 0

    def complete(self, messages, tools, *, temperature=0.0, max_tokens=4096, seed=None) -> ModelResponse:
        self.calls += 1
        msg = self.policy(messages, tools)
        msg.setdefault("role", "assistant")
        msg.setdefault("content", "")
        n_in = sum(len(str(m.get("content", ""))) for m in messages) // 3
        return ModelResponse(message=msg, usage={"input_tokens": n_in, "output_tokens": 20}, model=self.name)


COMPACT_MARK = "[agentrt:compaction]"


class PlaybookModel(ScriptedModel):
    """Plays a fixed list of tool calls (one per step), then answers `final`.

    Progress is derived from the transcript (id of the last playbook call, or the progress
    pointer it wrote into a compaction summary), never from internal counters, so it behaves
    like a real model across crashes, replays and compactions.
    """

    def __init__(self, name: str, steps: list[dict], final: str = "done"):
        self.steps = steps
        self.final = final

        def next_index(messages: list[dict]) -> int:
            for m in reversed(messages):
                for c in reversed(m.get("tool_calls") or []):
                    if c["id"].startswith("pb_"):
                        return int(c["id"][3:]) + 1
                text = str(m.get("content", ""))
                ids = [int(x) for x in re.findall(r"id=pb_(\d+)", text)]
                if ids:  # serialized transcript inside a compaction request
                    return max(ids) + 1
                if "playbook_next=" in text:
                    return int(text.split("playbook_next=")[1].split()[0])
            return 0

        def policy(messages, tools):
            if messages and str(messages[0].get("content", "")).startswith(COMPACT_MARK):
                return {"content": "## Goal and constraints\nAs in the task.\n## Done so far\n"
                                   f"Playbook progress. playbook_next={next_index(messages)} \n"
                                   "## Open problems / next steps\nContinue the playbook.\n## Important facts\nnone"}
            i = next_index(messages)
            if i < len(self.steps):
                s = self.steps[i]
                return {"content": s.get("say", ""),
                        "tool_calls": [{"id": f"pb_{i}", "name": s["tool"], "arguments": s.get("args", {})}]}
            return {"content": self.final}

        super().__init__(name, policy)


# --------------------------------------------------------------------------- gateway
class ModelGateway:
    def __init__(self, clients: dict[str, ModelClient], fallbacks: dict[str, list[str]] | None = None,
                 max_retries: int = 3, base_delay: float = 1.0, sleep: Callable[[float], None] = time.sleep):
        self.clients = clients
        self.fallbacks = fallbacks or {}
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.sleep = sleep

    def register(self, client: ModelClient) -> None:
        self.clients[client.name] = client

    def complete(self, model_id: str, messages, tools, **kw) -> tuple[ModelResponse, bool]:
        """Returns (response, used_fallback). Retries transient errors with jittered backoff per model."""
        chain = [model_id] + self.fallbacks.get(model_id, [])
        last: Exception | None = None
        for i, mid in enumerate(chain):
            client = self.clients.get(mid)
            if client is None:
                last = ModelError(f"unknown model {mid}")
                continue
            for attempt in range(self.max_retries):
                try:
                    return client.complete(messages, tools, **kw), i > 0
                except RetryableModelError as e:
                    last = e
                    self.sleep(self.base_delay * (2 ** attempt) * (0.5 + random.random()))
                except ModelError as e:
                    last = e
                    break
        raise ModelError(f"all models failed for {model_id}: {last}")


def build_client(spec: dict) -> ModelClient:
    """spec: {name, kind: openai, base_url, model, api_key_env}"""
    kind = spec.get("kind", "openai")
    if kind == "openai":
        return OpenAICompatClient(spec["name"], spec["base_url"], spec["model"], spec["api_key_env"],
                                  timeout=spec.get("timeout", 180.0), extra_body=spec.get("extra_body"))
    raise ValueError(f"unknown model kind {kind}")
