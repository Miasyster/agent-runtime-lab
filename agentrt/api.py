"""HTTP API. Every request is authenticated to a Principal; runs and memories are only visible
within the caller's tenant (and to their owner, unless the caller is a tenant admin).
Foreign resources answer 404, not 403, so their existence does not leak."""
from __future__ import annotations

import hashlib

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from .runtime import Runtime
from .state import reduce
from .types import Principal

SIGNALS = {"approve", "deny", "resolve", "message", "pause", "resume", "cancel"}


class CreateRun(BaseModel):
    task: str = Field(min_length=1, max_length=100_000)
    model: str
    harness: str = "baseline@1"
    files: dict[str, str] | None = None
    tool_scope: list[str] | None = None


class SignalIn(BaseModel):
    type: str
    payload: dict = Field(default_factory=dict)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_app(rt: Runtime) -> FastAPI:
    app = FastAPI(title="agent-runtime-lab")

    def principal(authorization: str = Header(default="")) -> Principal:
        if not authorization.startswith("Bearer "):
            raise HTTPException(401, "missing bearer token")
        p = rt.cfg.principals.get(token_digest(authorization[7:]))
        if p is None:
            raise HTTPException(401, "invalid token")
        return Principal(p["tenant_id"], p["user_id"], tuple(p.get("roles", ["member"])))

    def own_run(run_id: str, p: Principal) -> dict:
        run = rt.store.get_run(run_id)
        if run is None or run["tenant_id"] != p.tenant_id or (
                run["user_id"] != p.user_id and "admin" not in p.roles):
            raise HTTPException(404, "run not found")
        return run

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    @app.post("/v1/runs", status_code=201)
    def create_run(body: CreateRun, p: Principal = Depends(principal)):
        if body.harness not in rt.harnesses:
            raise HTTPException(400, f"unknown harness {body.harness}; have {sorted(rt.harnesses)}")
        if body.model not in rt.models.clients:
            raise HTTPException(400, f"unknown model {body.model}")
        rid = rt.submit(p, body.task, model=body.model, harness=body.harness, files=body.files,
                        tool_scope=body.tool_scope)
        return {"id": rid, "status": "queued"}

    @app.get("/v1/runs")
    def list_runs(p: Principal = Depends(principal)):
        return rt.store.list_runs(p.tenant_id, None if "admin" in p.roles else p.user_id)

    @app.get("/v1/runs/{run_id}")
    def get_run(run_id: str, p: Principal = Depends(principal)):
        run = own_run(run_id, p)
        s = reduce(rt.store.list_events(run_id))
        pending = [{"call_id": c["id"], "tool": c["name"], "arguments": c.get("arguments"),
                    "state": s.approvals.get(c["id"]) or ("unknown" if c["id"] in s.unknown else "pending")}
                   for c in s.pending]
        return {"id": run_id, "status": run["status"], "model": run["model"], "harness": run["harness"]["version"],
                "task": run["task"], "result": run["result"], "error": run["error"], "attempts": run["attempts"],
                "steps": s.step, "usage": s.usage, "tool_calls": s.tool_calls, "tool_errors": s.tool_errors,
                "compactions": s.compactions, "tainted": s.tainted, "awaiting": s.awaiting_human(),
                "pending_calls": pending}

    @app.get("/v1/runs/{run_id}/events")
    def events(run_id: str, after: int = 0, p: Principal = Depends(principal)):
        own_run(run_id, p)
        return rt.store.list_events(run_id, after_seq=after)

    @app.get("/v1/runs/{run_id}/audit")
    def audit(run_id: str, p: Principal = Depends(principal)):
        own_run(run_id, p)
        return rt.store.list_audit(run_id)

    @app.post("/v1/runs/{run_id}/signals")
    def signal(run_id: str, body: SignalIn, p: Principal = Depends(principal)):
        own_run(run_id, p)
        if body.type not in SIGNALS:
            raise HTTPException(400, f"signal type must be one of {sorted(SIGNALS)}")
        if body.type == "resolve" and "admin" not in p.roles:
            raise HTTPException(403, "resolving unknown outcomes requires an admin")
        return {"status": rt.signal(run_id, body.type, body.payload, by=p.user_id)}

    @app.get("/v1/memories")
    def memories(p: Principal = Depends(principal)):
        return rt.memory.active(p)

    @app.delete("/v1/memories/{mem_id}")
    def forget(mem_id: str, p: Principal = Depends(principal)):
        if not rt.memory.delete(p, mem_id):
            raise HTTPException(404, "memory not found")
        return {"deleted": mem_id}

    return app
