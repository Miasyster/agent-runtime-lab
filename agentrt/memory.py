"""Long-term memory with an admission gate.

Rules:
  * Scope is enforced in the query (tenant + user, or tenant-shared), never left to the caller.
  * Only durable facts are admitted: things still true in a year. Progress markers, dated
    status, point-in-time numbers are rejected -- that state must be queried live.
  * Provenance is recorded. Content proposed by the agent while its context is tainted by
    untrusted input is rejected (memory poisoning defence) unless it came from the user.
  * Same (scope, key) => the new entry supersedes the old one (no contradicting duplicates).
"""
from __future__ import annotations

import re
import time
import uuid

from sqlalchemy import and_, or_, select, update

from .store import Store, memories
from .tools.base import Tool, ToolContext, ToolError, obj
from .types import Effect, Principal

KINDS = ("fact", "preference", "procedure")

_STATE_PATTERNS = [
    r"\b\d{4}-\d{1,2}-\d{1,2}\b", r"\d{4}年\d{1,2}月", r"\b(today|yesterday|tomorrow|currently|right now|this week)\b",
    r"\b(in progress|wip|todo|to-do|pending|done|finished|completed)\b",
    r"(今天|昨天|明天|目前|当前进度|正在|进行中|已完成|待办|待修复|需要修改|本周|刚刚)",
]
_STATE_RE = re.compile("|".join(_STATE_PATTERNS), re.I)


def admit(content: str) -> tuple[bool, str]:
    c = content.strip()
    if len(c) < 8:
        return False, "too short to be useful"
    if len(c) > 1000:
        return False, "too long; store a pointer instead"
    m = _STATE_RE.search(c)
    if m:
        return False, f"looks like transient state ('{m.group(0)}'); query it live instead of remembering it"
    return True, "ok"


def _terms(text: str) -> set[str]:
    t = text.lower()
    words = set(re.findall(r"[a-z0-9_]{2,}", t))
    cjk = re.findall(r"[一-鿿]", t)
    words |= {a + b for a, b in zip(cjk, cjk[1:], strict=False)}
    return words


class MemoryService:
    def __init__(self, store: Store):
        self.store = store

    def _scope(self, p: Principal):
        return and_(memories.c.tenant_id == p.tenant_id,
                    or_(memories.c.user_id == p.user_id, memories.c.user_id.is_(None)),
                    memories.c.superseded_by.is_(None))

    def active(self, p: Principal) -> list[dict]:
        with self.store.engine.connect() as c:
            return [dict(r) for r in c.execute(select(memories).where(self._scope(p))
                                               .order_by(memories.c.updated_at.desc())).mappings()]

    def write(self, p: Principal, content: str, kind: str = "fact", key: str | None = None,
              provenance: str = "agent", tainted: bool = False, shared: bool = False,
              run_id: str | None = None) -> tuple[bool, str]:
        if kind not in KINDS:
            return False, f"kind must be one of {KINDS}"
        if tainted and provenance != "user":
            return False, "context contains untrusted content; memory writes need a user-provided source"
        ok, why = admit(content)
        if not ok:
            return False, why
        norm = " ".join(content.split()).lower()
        existing = self.active(p)
        for m in existing:
            if " ".join(m["content"].split()).lower() == norm:
                return True, f"already remembered ({m['id']})"
        mid = "mem_" + uuid.uuid4().hex[:16]
        now = time.time()
        with self.store.engine.begin() as c:
            c.execute(memories.insert().values(
                id=mid, tenant_id=p.tenant_id, user_id=None if shared else p.user_id, kind=kind, key=key,
                content=content.strip(), provenance=provenance, run_id=run_id, created_at=now, updated_at=now))
            if key:
                # Supersede only within the scope being written: a user's personal entry must never retire
                # the tenant-shared one (or another user's), and a shared write never touches personal ones.
                own = memories.c.user_id.is_(None) if shared else memories.c.user_id == p.user_id
                c.execute(update(memories).where(memories.c.tenant_id == p.tenant_id, own,
                                                 memories.c.superseded_by.is_(None),
                                                 memories.c.key == key, memories.c.id != mid)
                          .values(superseded_by=mid, updated_at=now))
        return True, mid

    def search(self, p: Principal, query: str, k: int = 5) -> list[dict]:
        q = _terms(query)
        scored = []
        for m in self.active(p):
            s = len(q & _terms(m["content"] + " " + (m["key"] or "")))
            if s:
                scored.append((s, m))
        scored.sort(key=lambda x: (-x[0], -x[1]["updated_at"]))
        return [m for _, m in scored[:k]]

    def index(self, p: Principal, limit: int = 30) -> str:
        rows = self.active(p)[:limit]
        return "\n".join(f"- [{m['kind']}] {m['content'][:120]}" for m in rows)

    def delete(self, p: Principal, mem_id: str) -> bool:
        with self.store.engine.begin() as c:
            r = c.execute(memories.delete().where(memories.c.id == mem_id, memories.c.tenant_id == p.tenant_id,
                                                  memories.c.user_id == p.user_id))
            return r.rowcount == 1


def _mem_search(ctx: ToolContext, a: dict) -> str:
    hits = ctx.services["memory"].search(ctx.principal, a["query"], int(a.get("k", 5)))
    return "\n".join(f"[{m['kind']}] {m['content']}" for m in hits) or "no matching memories"


def _mem_write(ctx: ToolContext, a: dict) -> str:
    ok, msg = ctx.services["memory"].write(
        ctx.principal, a["content"], a.get("kind", "fact"), a.get("key"), provenance="agent",
        tainted=bool(ctx.state and ctx.state.tainted), run_id=ctx.run_id)
    if not ok:
        raise ToolError(f"memory rejected: {msg}")
    return f"remembered: {msg}"


def memory_tools() -> list[Tool]:
    return [
        Tool("memory_search", "Search the user's long-term memory (facts, preferences, procedures).",
             obj({"query": {"type": "string"}, "k": {"type": "integer"}}, ["query"]), Effect.READ, _mem_search),
        Tool("memory_write", "Remember a durable fact/preference/procedure for future tasks. Only things that will "
             "still be true in a year -- never progress, dates or point-in-time numbers. Use `key` to update.",
             obj({"content": {"type": "string"}, "kind": {"type": "string", "enum": list(KINDS)},
                  "key": {"type": "string"}}, ["content"]), Effect.IDEMPOTENT, _mem_write),
    ]
