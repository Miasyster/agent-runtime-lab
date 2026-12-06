from fastapi.testclient import TestClient

from agentrt.api import create_app, token_digest
from agentrt.types import RunStatus
from conftest import ALICE, playbook, run_until_rest

TOKENS = {
    "t-alice": {"tenant_id": "acme", "user_id": "alice", "roles": ["member"]},
    "t-bob": {"tenant_id": "acme", "user_id": "bob", "roles": ["member"]},
    "t-admin": {"tenant_id": "acme", "user_id": "root", "roles": ["admin"]},
    "t-eve": {"tenant_id": "evil", "user_id": "eve", "roles": ["member"]},
}


def client(rt):
    rt.cfg.principals = {token_digest(k): v for k, v in TOKENS.items()}
    return TestClient(create_app(rt))


def h(tok):
    return {"Authorization": f"Bearer {tok}"}


def test_api_lifecycle_and_isolation(make_rt):
    rt = make_rt(playbook("pb", [{"tool": "ticket_create", "args": {"title": "x"}}], final="ok"))
    c = client(rt)
    assert c.post("/v1/runs", json={"task": "t", "model": "pb"}).status_code == 401
    r = c.post("/v1/runs", json={"task": "t", "model": "pb"}, headers=h("t-alice"))
    assert r.status_code == 201
    rid = r.json()["id"]
    assert run_until_rest(rt, rid) == RunStatus.WAITING_HUMAN

    for other in ("t-bob", "t-eve"):           # same tenant other user, other tenant: both 404
        assert c.get(f"/v1/runs/{rid}", headers=h(other)).status_code == 404
        assert c.post(f"/v1/runs/{rid}/signals", json={"type": "approve"}, headers=h(other)).status_code == 404
    assert c.get(f"/v1/runs/{rid}", headers=h("t-admin")).status_code == 200
    assert [x["id"] for x in c.get("/v1/runs", headers=h("t-eve")).json()] == []

    info = c.get(f"/v1/runs/{rid}", headers=h("t-alice")).json()
    assert info["status"] == "waiting_human" and info["pending_calls"][0]["state"] == "requested"
    call_id = info["pending_calls"][0]["call_id"]
    r = c.post(f"/v1/runs/{rid}/signals", json={"type": "approve", "payload": {"call_id": call_id}},
               headers=h("t-alice"))
    assert r.json()["status"] == "queued"
    assert run_until_rest(rt, rid) == RunStatus.COMPLETED
    info = c.get(f"/v1/runs/{rid}", headers=h("t-alice")).json()
    assert info["result"] == "ok" and info["tool_calls"] == 1
    assert [a["decision"] for a in c.get(f"/v1/runs/{rid}/audit", headers=h("t-alice")).json()] == ["ask", "approved"]
    assert c.post(f"/v1/runs/{rid}/signals", json={"type": "resolve"}, headers=h("t-alice")).status_code == 403


def test_memory_api_is_scoped(make_rt):
    rt = make_rt()
    c = client(rt)
    rt.memory.write(ALICE, "Alice's builds run on Bazel", "fact")
    mems = c.get("/v1/memories", headers=h("t-alice")).json()
    assert len(mems) == 1
    assert c.get("/v1/memories", headers=h("t-bob")).json() == []
    assert c.delete(f"/v1/memories/{mems[0]['id']}", headers=h("t-bob")).status_code == 404
    assert c.delete(f"/v1/memories/{mems[0]['id']}", headers=h("t-alice")).status_code == 200
