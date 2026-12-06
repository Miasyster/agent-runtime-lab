"""Minimal MCP client (stdio transport, JSON-RPC 2.0) and the MCP side of the tool gateway.

* Effect classification comes from MCP tool annotations:
    readOnlyHint -> read, idempotentHint -> idempotent, otherwise non_idempotent.
  Operators can override per tool (and attach a reconcile tool for non-idempotent ones).
* `per_user` servers get one process per (tenant, user), started with that user's OBO token in
  its environment -- the token never reaches the model. Shared servers get one process per tenant.
* Tool names are exposed as mcp__<server>__<tool>; calls have timeouts and size-capped outputs.
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from .tools.base import Tool, ToolContext, ToolError, ToolOutput
from .types import Effect, Principal

PROTOCOL_VERSION = "2025-06-18"
MAX_OUTPUT = 50_000


class MCPError(Exception):
    pass


class MCPStdioClient:
    def __init__(self, command: list[str], env: dict[str, str] | None = None, timeout: float = 60.0):
        self.command, self.timeout = command, timeout
        self.proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, bufsize=1,
                                     env={**os.environ, **(env or {})})
        self._q: "queue.Queue[dict | None]" = queue.Queue()
        self._id = 0
        self._lock = threading.Lock()
        threading.Thread(target=self._reader, daemon=True).start()
        self.server_info = self.request("initialize", {
            "protocolVersion": PROTOCOL_VERSION, "capabilities": {},
            "clientInfo": {"name": "agentrt", "version": "0.1"}})
        self.notify("notifications/initialized")

    def _reader(self) -> None:
        assert self.proc.stdout
        for line in self.proc.stdout:
            line = line.strip()
            if line:
                try:
                    self._q.put(json.loads(line))
                except json.JSONDecodeError:
                    continue
        self._q.put(None)

    def notify(self, method: str, params: dict | None = None) -> None:
        self._send({"jsonrpc": "2.0", "method": method, **({"params": params} if params else {})})

    def _send(self, msg: dict) -> None:
        assert self.proc.stdin
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()

    def request(self, method: str, params: dict | None = None, timeout: float | None = None) -> Any:
        with self._lock:
            self._id += 1
            rid = self._id
            self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
            while True:
                try:
                    msg = self._q.get(timeout=timeout or self.timeout)
                except queue.Empty as e:
                    raise MCPError(f"{method} timed out") from e
                if msg is None:
                    raise MCPError("server exited")
                if msg.get("id") != rid:
                    continue  # notifications / stale responses
                if "error" in msg:
                    raise MCPError(msg["error"].get("message", str(msg["error"])))
                return msg.get("result")

    def list_tools(self) -> list[dict]:
        tools, cursor = [], None
        while True:
            res = self.request("tools/list", {"cursor": cursor} if cursor else {})
            tools += res.get("tools", [])
            cursor = res.get("nextCursor")
            if not cursor:
                return tools

    def call_tool(self, name: str, arguments: dict) -> tuple[str, bool]:
        res = self.request("tools/call", {"name": name, "arguments": arguments})
        parts = []
        for c in res.get("content", []):
            parts.append(c.get("text", "") if c.get("type") == "text" else f"[{c.get('type')} content]")
        text = "\n".join(parts)
        if len(text) > MAX_OUTPUT:
            text = text[:MAX_OUTPUT] + f"\n...[truncated {len(text) - MAX_OUTPUT} chars]"
        return text, bool(res.get("isError"))

    def close(self) -> None:
        try:
            self.proc.terminate()
            self.proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            self.proc.kill()


@dataclass
class MCPServerConfig:
    name: str
    command: list[str]
    per_user: bool = False
    credential_resource: str | None = None  # if set, an OBO token is passed as env MCP_TOKEN
    overrides: dict[str, dict] = field(default_factory=dict)  # tool -> {effect, risk, untrusted_output, reconcile}
    timeout: float = 60.0


def classify(annotations: dict | None) -> Effect:
    a = annotations or {}
    if a.get("readOnlyHint"):
        return Effect.READ
    if a.get("idempotentHint"):
        return Effect.IDEMPOTENT
    return Effect.NON_IDEMPOTENT


class MCPManager:
    def __init__(self, servers: list[MCPServerConfig], broker):
        self.servers = {s.name: s for s in servers}
        self.broker = broker
        self._clients: dict[tuple, MCPStdioClient] = {}
        self._token_exp: dict[tuple, float] = {}
        self._lock = threading.Lock()

    def client(self, server: str, p: Principal) -> MCPStdioClient:
        cfg = self.servers[server]
        key = (server, p.tenant_id, p.user_id if cfg.per_user else None)
        with self._lock:
            c = self._clients.get(key)
            # The token is handed over at process start (stdio has no per-call auth), so a long-lived process
            # would keep using an expired token: restart it with a fresh one once half its lifetime is used.
            stale = key in self._token_exp and time.time() > self._token_exp[key]
            if c is not None and stale:
                c.close()
            if c is None or stale or c.proc.poll() is not None:
                env = {"MCP_TENANT": p.tenant_id}
                if cfg.per_user:
                    env["MCP_USER"] = p.user_id
                if cfg.credential_resource:
                    env["MCP_TOKEN"] = self.broker.issue(p, cfg.credential_resource)
                    self._token_exp[key] = time.time() + self.broker.ttl / 2
                c = MCPStdioClient(cfg.command, env=env, timeout=cfg.timeout)
                self._clients[key] = c
            return c

    def tools_for(self, p: Principal) -> list[Tool]:
        out: list[Tool] = []
        for name, cfg in self.servers.items():
            client = self.client(name, p)
            for t in client.list_tools():
                out.append(self._wrap(cfg, t))
        return out

    def _wrap(self, cfg: MCPServerConfig, t: dict) -> Tool:
        ov = cfg.overrides.get(t["name"], {})
        effect = Effect(ov["effect"]) if "effect" in ov else classify(t.get("annotations"))
        server, remote = cfg.name, t["name"]

        def handler(ctx: ToolContext, args: dict) -> ToolOutput:
            client = self.client(server, ctx.principal)
            if effect is Effect.NON_IDEMPOTENT and "idempotency_key" in t.get("inputSchema", {}).get("properties", {}):
                args = {**args, "idempotency_key": ctx.idem_key}
            try:
                text, err = client.call_tool(remote, args)
            except MCPError as e:
                raise ToolError(f"mcp {server}.{remote}: {e}") from e
            return ToolOutput(text, err)

        reconcile = None
        if ov.get("reconcile"):
            rtool = ov["reconcile"]

            def reconcile(ctx: ToolContext, args: dict) -> ToolOutput | None:
                text, err = self.client(server, ctx.principal).call_tool(rtool, {"idempotency_key": ctx.idem_key})
                if err:
                    raise ToolError(text)
                return None if text.strip() in ("", "not_found") else ToolOutput(text + " (reconciled)")

        schema = dict(t.get("inputSchema") or {"type": "object", "properties": {}})
        if "idempotency_key" in schema.get("properties", {}):  # runtime-owned, hide from the model
            schema = {**schema, "properties": {k: v for k, v in schema["properties"].items() if k != "idempotency_key"},
                      "required": [r for r in schema.get("required", []) if r != "idempotency_key"]}
        return Tool(name=f"mcp__{server}__{remote}", description=t.get("description", ""), parameters=schema,
                    effect=effect, handler=handler, risk=ov.get("risk", "low" if effect is Effect.READ else "high"),
                    untrusted_output=ov.get("untrusted_output", False), reconcile=reconcile,
                    source=f"mcp:{server}", timeout=cfg.timeout)

    def close(self) -> None:
        for c in self._clients.values():
            c.close()
        self._clients.clear()
