import json

import httpx

from agentrt.model import ModelGateway, OpenAICompatClient, RetryableModelError
from agentrt.types import RunStatus
from conftest import ALICE, run_until_rest


class FakeProvider:
    """Stands in for an OpenAI-compatible /chat/completions endpoint."""

    def __init__(self, fail_first: int = 0):
        self.requests, self.fail_first = [], fail_first

    def __call__(self, url, json=None, timeout=None, headers=None):
        self.requests.append(json)
        if len(self.requests) <= self.fail_first:
            return httpx.Response(429, text="rate limited")
        has_result = any(m["role"] == "tool" for m in json["messages"])
        msg = ({"role": "assistant", "content": "wrote it"} if has_result else
               {"role": "assistant", "content": None, "reasoning_content": "need to write the file", "tool_calls": [{"id": "c1", "type": "function", "function": {
                   "name": "fs_write", "arguments": '{"path": "out.txt", "content": "hi"}'}}]})
        return httpx.Response(200, json={"model": "fake-1", "choices": [{"message": msg}],
                                         "usage": {"prompt_tokens": 100, "completion_tokens": 10,
                                                   "prompt_cache_hit_tokens": 64}})


def test_openai_adapter_end_to_end(make_rt, monkeypatch):
    fake = FakeProvider(fail_first=1)
    monkeypatch.setattr(httpx, "post", fake)
    monkeypatch.setenv("FAKE_KEY", "k")
    rt = make_rt({"fake": OpenAICompatClient("fake", "http://x/v1", "fake-1", "FAKE_KEY")})
    rid = rt.submit(ALICE, "write out.txt", model="fake")
    assert run_until_rest(rt, rid) == RunStatus.COMPLETED
    assert (rt.workspaces.path(rid) / "out.txt").read_text() == "hi"
    second = fake.requests[-1]
    assert second["messages"][2]["tool_calls"][0]["function"]["arguments"] == json.dumps(
        {"path": "out.txt", "content": "hi"})
    assert second["messages"][2]["reasoning_content"] == "need to write the file"   # thinking mode round-trip
    assert second["messages"][3] == {"role": "tool", "tool_call_id": "c1", "content": "wrote 2 chars to out.txt"}
    assert any(t["function"]["name"] == "fs_write" for t in second["tools"])
    usage = [e["payload"]["usage"] for e in rt.store.list_events(rid) if e["type"] == "ModelResponded"]
    assert usage[0] == {"input_tokens": 100, "output_tokens": 10, "cached_tokens": 64}


def test_invalid_tool_json_is_reported_to_model():
    msg = OpenAICompatClient.from_wire({"content": "", "tool_calls": [
        {"id": "x", "function": {"name": "fs_read", "arguments": "{not json"}}]})
    assert msg["tool_calls"][0]["arguments"] == {"_invalid_arguments": "{not json"}


def test_gateway_falls_back_after_retries():
    class Down:
        name = "primary"

        def complete(self, *a, **k):
            raise RetryableModelError("503")

    class Up:
        name = "backup"

        def complete(self, *a, **k):
            from agentrt.model import ModelResponse
            return ModelResponse({"role": "assistant", "content": "ok"})

    gw = ModelGateway({"primary": Down(), "backup": Up()}, {"primary": ["backup"]}, sleep=lambda s: None)
    resp, used_fallback = gw.complete("primary", [], [])
    assert resp.message["content"] == "ok" and used_fallback


def test_truncated_or_empty_response_is_retried_not_completed(make_rt):
    from agentrt.model import ModelResponse, ScriptedModel

    budgets = []

    class Thinker:
        """Burns the whole budget on reasoning twice, then answers."""
        name = "thinker"

        def complete(self, messages, tools, *, max_tokens=4096, **kw):
            budgets.append(max_tokens)
            if len(budgets) <= 2:
                return ModelResponse({"role": "assistant", "content": "", "reasoning_content": "hmm" * 1000},
                                     {"output_tokens": max_tokens}, stop_reason="length")
            return ModelResponse({"role": "assistant", "content": "real answer"}, {}, stop_reason="stop")

    rt = make_rt({"thinker": Thinker()})
    rid = rt.submit(ALICE, "t", model="thinker")
    assert run_until_rest(rt, rid) == RunStatus.COMPLETED
    assert rt.store.get_run(rid)["result"] == "real answer"
    assert budgets == [4096, 8192, 16384]                       # budget escalates on truncation
    from agentrt.state import reduce
    s = reduce(rt.store.list_events(rid))
    assert s.truncations == 2 and all(m.get("content") != "" for m in s.messages if m["role"] == "assistant")

    always_empty = ScriptedModel("empty", lambda m, t: {"content": ""})
    rt2 = make_rt({"empty": always_empty})
    rid2 = rt2.submit(ALICE, "t", model="empty")
    assert run_until_rest(rt2, rid2) == RunStatus.FAILED       # bounded: never silently "completes"
    assert "truncated/empty" in rt2.store.get_run(rid2)["error"]
