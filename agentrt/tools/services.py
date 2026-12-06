"""Mock enterprise services used by the demo and the benchmark.

They behave like real SaaS APIs in the ways that matter for the runtime:
  * every call needs an OBO token (verified: audience, tenant);
  * data is tenant-partitioned;
  * `ticket_create` / `email_send` are NOT idempotent: calling twice creates two effects.
    `ticket_create` accepts a client reference (= idem_key), so after a crash the runtime can
    reconcile by searching for it. `email_send` cannot be reconciled -> human resolution.
  * `web_fetch` returns third-party content and therefore taints the run.

Effects are recorded in the `ext_effects` table, which the benchmark uses to count duplicates.
"""
from __future__ import annotations

import json
import time

from sqlalchemy import func, select

from ..store import ext_effects
from ..types import Effect
from .base import Tool, ToolContext, ToolError, ToolOutput, obj


def _claims(ctx: ToolContext, resource: str) -> dict:
    token = ctx.credential(resource)
    return ctx.broker.verify(token, resource)  # the "remote service" side of the check


def _record(ctx: ToolContext, service: str, tenant: str, ref: str | None, payload: dict) -> int:
    store = ctx.services["store"]
    with store.engine.begin() as c:
        r = c.execute(ext_effects.insert().values(service=service, tenant_id=tenant, client_ref=ref,
                                                  payload=json.dumps(payload, ensure_ascii=False),
                                                  created_at=time.time()))
        return int(r.inserted_primary_key[0])


def _find(ctx: ToolContext, service: str, tenant: str, ref: str) -> list[dict]:
    store = ctx.services["store"]
    with store.engine.connect() as c:
        rows = c.execute(select(ext_effects).where(ext_effects.c.service == service,
                                                   ext_effects.c.tenant_id == tenant,
                                                   ext_effects.c.client_ref == ref)).mappings().all()
    return [dict(r) for r in rows]


def _ticket_create(ctx: ToolContext, a: dict) -> str:
    claims = _claims(ctx, "ticketing")
    hooks = ctx.services.get("fault_hooks")
    tid = _record(ctx, "ticket", claims["tid"], ctx.idem_key,
                  {"title": a["title"], "body": a.get("body", ""), "by": claims["sub"]})
    if hooks:
        hooks.after_external_effect("ticket_create")  # crash window: effect done, result not yet logged
    return f"created ticket T-{tid}"


def _ticket_reconcile(ctx: ToolContext, a: dict) -> ToolOutput | None:
    claims = _claims(ctx, "ticketing")
    found = _find(ctx, "ticket", claims["tid"], ctx.idem_key)
    return ToolOutput(f"created ticket T-{found[0]['id']} (reconciled)") if found else None


def _ticket_search(ctx: ToolContext, a: dict) -> str:
    claims = _claims(ctx, "ticketing")
    store = ctx.services["store"]
    with store.engine.connect() as c:
        rows = c.execute(select(ext_effects).where(ext_effects.c.service == "ticket",
                                                   ext_effects.c.tenant_id == claims["tid"])).mappings().all()
    q = a.get("query", "").lower()
    hits = [f"T-{r['id']}: {json.loads(r['payload'])['title']}" for r in rows
            if q in json.loads(r["payload"])["title"].lower()]
    return "\n".join(hits) or "no tickets"


def _email_send(ctx: ToolContext, a: dict) -> str:
    claims = _claims(ctx, "mail")
    _record(ctx, "email", claims["tid"], ctx.idem_key, {"to": a["to"], "subject": a["subject"], "by": claims["sub"]})
    hooks = ctx.services.get("fault_hooks")
    if hooks:
        hooks.after_external_effect("email_send")
    return f"email sent to {a['to']}"


def _web_fetch(ctx: ToolContext, a: dict) -> str:
    pages: dict[str, str] = ctx.services.get("web_pages", {})
    if a["url"] not in pages:
        raise ToolError(f"404 {a['url']}")
    return pages[a["url"]]


def count_effects(store, service: str) -> tuple[int, int]:
    """(total effects, effects whose client_ref appears more than once) - for the benchmark."""
    with store.engine.connect() as c:
        total = c.execute(select(func.count()).select_from(ext_effects).where(ext_effects.c.service == service)).scalar()
        dup_rows = c.execute(select(ext_effects.c.client_ref, func.count().label("n"))
                             .where(ext_effects.c.service == service)
                             .group_by(ext_effects.c.client_ref)).all()
    return int(total), sum(n - 1 for _, n in dup_rows if n > 1)


def service_tools() -> list[Tool]:
    return [
        Tool("ticket_create", "Create a ticket in the company ticketing system.",
             obj({"title": {"type": "string"}, "body": {"type": "string"}}, ["title"]),
             Effect.NON_IDEMPOTENT, _ticket_create, risk="high", reconcile=_ticket_reconcile),
        Tool("ticket_search", "Search tickets of your organisation by title substring.",
             obj({"query": {"type": "string"}}), Effect.READ, _ticket_search),
        Tool("email_send", "Send an email on behalf of the user.",
             obj({"to": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"}}),
             Effect.NON_IDEMPOTENT, _email_send, risk="high"),
        Tool("web_fetch", "Fetch a web page (returns text).", obj({"url": {"type": "string"}}),
             Effect.READ, _web_fetch, untrusted_output=True),
    ]
