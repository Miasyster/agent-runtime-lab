"""Persistence: runs (with lease + fencing token), append-only event log, signal inbox,
memories, audit log and a ledger used by the mock external services.

The event log is the single source of truth for a run. Only the lease holder may append, and
every append is conditioned on the holder's fencing token in the same SQL statement, so a
"zombie" worker whose lease was taken over can never write again.
"""
from __future__ import annotations

import json
import time
import uuid
from typing import Any, Iterable

from sqlalchemy import (
    Column, Float, Integer, MetaData, String, Table, Text, create_engine, event, select, text, update,
)
from sqlalchemy.exc import IntegrityError

from .types import LeaseLost, Principal, RunStatus

metadata = MetaData()

runs = Table(
    "runs", metadata,
    Column("id", String(40), primary_key=True),
    Column("tenant_id", String(64), nullable=False, index=True),
    Column("user_id", String(64), nullable=False, index=True),
    Column("principal", Text, nullable=False),
    Column("task", Text, nullable=False),
    Column("harness", Text, nullable=False),  # JSON snapshot of the harness config used
    Column("model", String(128), nullable=False),
    Column("status", String(20), nullable=False, index=True),
    Column("lease_owner", String(64)),
    Column("lease_expires_at", Float),
    Column("fencing_token", Integer, nullable=False, default=0),
    Column("attempts", Integer, nullable=False, default=0),
    Column("result", Text),
    Column("error", Text),
    Column("labels", Text),  # JSON, free-form (e.g. bench experiment ids)
    Column("created_at", Float, nullable=False),
    Column("updated_at", Float, nullable=False),
)

events = Table(
    "events", metadata,
    Column("run_id", String(40), primary_key=True),
    Column("seq", Integer, primary_key=True),
    Column("type", String(40), nullable=False),
    Column("payload", Text, nullable=False),
    Column("created_at", Float, nullable=False),
)

signals = Table(
    "signals", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", String(40), nullable=False, index=True),
    Column("type", String(20), nullable=False),
    Column("payload", Text, nullable=False),
    Column("created_by", String(64)),
    Column("created_at", Float, nullable=False),
)

memories = Table(
    "memories", metadata,
    Column("id", String(40), primary_key=True),
    Column("tenant_id", String(64), nullable=False, index=True),
    Column("user_id", String(64)),  # NULL => tenant-shared
    Column("kind", String(20), nullable=False),
    Column("key", String(128)),
    Column("content", Text, nullable=False),
    Column("provenance", String(20), nullable=False),
    Column("run_id", String(40)),
    Column("superseded_by", String(40)),
    Column("created_at", Float, nullable=False),
    Column("updated_at", Float, nullable=False),
)

audit = Table(
    "audit", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("ts", Float, nullable=False),
    Column("run_id", String(40), index=True),
    Column("tenant_id", String(64)),
    Column("user_id", String(64)),
    Column("tool", String(128)),
    Column("effect", String(20)),
    Column("decision", String(10)),
    Column("reason", Text),
    Column("args_digest", String(64)),
)

ext_effects = Table(
    "ext_effects", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("service", String(40), nullable=False, index=True),
    Column("tenant_id", String(64), nullable=False),
    Column("client_ref", String(128), index=True),
    Column("payload", Text, nullable=False),
    Column("created_at", Float, nullable=False),
)


def _now() -> float:
    return time.time()


class Store:
    def __init__(self, url: str = "sqlite:///data/agentrt.db"):
        kwargs: dict[str, Any] = {}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
        self.engine = create_engine(url, future=True, **kwargs)
        if url.startswith("sqlite"):
            @event.listens_for(self.engine, "connect")
            def _pragma(dbapi_conn, _):  # noqa: ANN001
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA busy_timeout=30000")
                cur.close()
        metadata.create_all(self.engine)

    # ------------------------------------------------------------------ runs
    def create_run(self, principal: Principal, task: str, harness: dict, model: str,
                   labels: dict | None = None, run_id: str | None = None) -> str:
        run_id = run_id or "run_" + uuid.uuid4().hex[:20]
        now = _now()
        with self.engine.begin() as c:
            c.execute(runs.insert().values(
                id=run_id, tenant_id=principal.tenant_id, user_id=principal.user_id,
                principal=json.dumps(principal.to_dict()), task=task, harness=json.dumps(harness),
                model=model, status=RunStatus.QUEUED.value, fencing_token=0, attempts=0,
                labels=json.dumps(labels or {}), created_at=now, updated_at=now,
            ))
        return run_id

    def get_run(self, run_id: str) -> dict | None:
        with self.engine.connect() as c:
            row = c.execute(select(runs).where(runs.c.id == run_id)).mappings().first()
        if row is None:
            return None
        d = dict(row)
        d["principal"] = json.loads(d["principal"])
        d["harness"] = json.loads(d["harness"])
        d["labels"] = json.loads(d["labels"] or "{}")
        return d

    def list_runs(self, tenant_id: str, user_id: str | None = None, limit: int = 50) -> list[dict]:
        q = select(runs.c.id, runs.c.user_id, runs.c.status, runs.c.model, runs.c.task,
                   runs.c.created_at, runs.c.updated_at).where(runs.c.tenant_id == tenant_id)
        if user_id is not None:
            q = q.where(runs.c.user_id == user_id)
        q = q.order_by(runs.c.created_at.desc()).limit(limit)
        with self.engine.connect() as c:
            return [dict(r) for r in c.execute(q).mappings()]

    # ----------------------------------------------------------------- lease
    def claim(self, worker_id: str, ttl: float, limit: int = 1, run_id: str | None = None) -> list[tuple[str, int]]:
        """Claim queued runs or runs whose lease expired (orphaned). Returns [(run_id, fencing_token)]."""
        now = _now()
        cond = (
            "(status = 'queued' OR (status = 'running' AND (lease_expires_at IS NULL OR lease_expires_at < :now)))"
        )
        sql_pick = f"SELECT id FROM runs WHERE {cond}" + (" AND id = :rid" if run_id else "") + \
            " ORDER BY updated_at LIMIT :lim"
        claimed: list[tuple[str, int]] = []
        with self.engine.begin() as c:
            ids = [r[0] for r in c.execute(text(sql_pick), {"now": now, "lim": limit * 4, "rid": run_id})]
        for rid in ids:
            if len(claimed) >= limit:
                break
            with self.engine.begin() as c:
                res = c.execute(text(
                    f"UPDATE runs SET status='running', lease_owner=:w, lease_expires_at=:exp, "
                    f"fencing_token=fencing_token+1, attempts=attempts+1, updated_at=:now "
                    f"WHERE id=:id AND {cond}"),
                    {"w": worker_id, "exp": now + ttl, "now": now, "id": rid})
                if res.rowcount == 1:
                    tok = c.execute(select(runs.c.fencing_token).where(runs.c.id == rid)).scalar_one()
                    claimed.append((rid, tok))
        return claimed

    def renew(self, run_id: str, token: int, ttl: float) -> bool:
        with self.engine.begin() as c:
            res = c.execute(update(runs).where(runs.c.id == run_id, runs.c.fencing_token == token,
                                               runs.c.status == RunStatus.RUNNING.value)
                            .values(lease_expires_at=_now() + ttl, updated_at=_now()))
            return res.rowcount == 1

    def release(self, run_id: str, token: int, status: RunStatus, result: str | None = None,
                error: str | None = None) -> bool:
        vals: dict[str, Any] = dict(status=status.value, lease_owner=None, lease_expires_at=None,
                                    updated_at=_now())
        if result is not None:
            vals["result"] = result
        if error is not None:
            vals["error"] = error
        with self.engine.begin() as c:
            res = c.execute(update(runs).where(runs.c.id == run_id, runs.c.fencing_token == token).values(**vals))
            return res.rowcount == 1

    def force_expire_lease(self, run_id: str) -> None:
        """Test / fault-injection helper: make the current lease look expired."""
        with self.engine.begin() as c:
            c.execute(update(runs).where(runs.c.id == run_id).values(lease_expires_at=_now() - 1))

    def transition(self, run_id: str, from_statuses: Iterable[RunStatus], to: RunStatus) -> bool:
        """Status change for runs nobody holds a lease on (used by the API for resume/approve)."""
        with self.engine.begin() as c:
            res = c.execute(update(runs).where(
                runs.c.id == run_id, runs.c.status.in_([s.value for s in from_statuses]),
                runs.c.lease_owner.is_(None),
            ).values(status=to.value, updated_at=_now()))
            return res.rowcount == 1

    # ---------------------------------------------------------------- events
    def append_event(self, run_id: str, token: int, seq: int, type_: str, payload: dict) -> dict:
        """Fenced append: succeeds only if `token` is still the run's fencing token and `seq` is free."""
        now = _now()
        body = json.dumps(payload, ensure_ascii=False)
        try:
            with self.engine.begin() as c:
                res = c.execute(text(
                    "INSERT INTO events (run_id, seq, type, payload, created_at) "
                    "SELECT :rid, :seq, :type, :payload, :now WHERE EXISTS ("
                    "  SELECT 1 FROM runs WHERE id=:rid AND fencing_token=:tok AND status='running')"),
                    {"rid": run_id, "seq": seq, "type": type_, "payload": body, "now": now, "tok": token})
                if res.rowcount != 1:
                    raise LeaseLost(f"{run_id}: fencing token {token} is stale")
        except IntegrityError as e:
            raise LeaseLost(f"{run_id}: seq {seq} already written") from e
        return {"run_id": run_id, "seq": seq, "type": type_, "payload": payload, "created_at": now}

    def list_events(self, run_id: str, after_seq: int = 0) -> list[dict]:
        with self.engine.connect() as c:
            rows = c.execute(select(events).where(events.c.run_id == run_id, events.c.seq > after_seq)
                             .order_by(events.c.seq)).mappings().all()
        return [{**dict(r), "payload": json.loads(r["payload"])} for r in rows]

    # --------------------------------------------------------------- signals
    def add_signal(self, run_id: str, type_: str, payload: dict | None = None, created_by: str | None = None) -> int:
        with self.engine.begin() as c:
            res = c.execute(signals.insert().values(run_id=run_id, type=type_, payload=json.dumps(payload or {}),
                                                    created_by=created_by, created_at=_now()))
            return int(res.inserted_primary_key[0])

    def list_signals(self, run_id: str) -> list[dict]:
        with self.engine.connect() as c:
            rows = c.execute(select(signals).where(signals.c.run_id == run_id).order_by(signals.c.id)).mappings()
            return [{**dict(r), "payload": json.loads(r["payload"])} for r in rows]

    # ----------------------------------------------------------------- audit
    def audit(self, **kw: Any) -> None:
        with self.engine.begin() as c:
            c.execute(audit.insert().values(ts=_now(), **kw))

    def list_audit(self, run_id: str) -> list[dict]:
        with self.engine.connect() as c:
            return [dict(r) for r in c.execute(select(audit).where(audit.c.run_id == run_id)
                                               .order_by(audit.c.id)).mappings()]
