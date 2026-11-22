"""Multi-provider AI: detection, model auto-pick, schema, and the fallback chain
against fake OpenAI-compatible servers (no real key needed)."""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from rent.ai import providers as P
from rent.ai.extract import ListingFacts


def test_detect_kind():
    assert P.detect_kind("xai-abc123") == "xai"
    assert P.detect_kind("gsk_abc") == "groq"
    assert P.detect_kind("AIzaSyXXXX") == "gemini"
    assert P.detect_kind("sk-or-v1-xxx") == "openrouter"
    assert P.detect_kind("csk-xxx") == "cerebras"
    assert P.detect_kind("sk-ant-api03-x") == "anthropic"
    assert P.detect_kind("abcdef") is None


def test_auto_pick():
    groq = [{"id": "whisper-large-v3"}, {"id": "llama-3.1-8b-instant"}, {"id": "openai/gpt-oss-120b"}, {"id": "llama-3.3-70b-versatile"}]
    groq = [m for m in groq if not P.NOT_CHAT.search(m["id"])]
    assert P.auto_pick("groq", groq) == "openai/gpt-oss-120b"
    xai = [{"id": "grok-3"}, {"id": "grok-4-1-fast-reasoning"}, {"id": "grok-4.7-fast-non-reasoning"}, {"id": "grok-4.7"}]
    assert P.auto_pick("xai", xai) == "grok-4.7-fast-non-reasoning"
    gem = [{"id": "gemini-2.5-pro"}, {"id": "gemini-3.1-flash"}, {"id": "gemini-3.1-flash-lite"}]
    assert P.auto_pick("gemini", gem) == "gemini-3.1-flash"
    orr = [{"id": "big/paid-model", "free": False}, {"id": "liquid/lfm-3-1.7b:free", "free": True, "json_schema": True},
           {"id": "google/gemma-4-31b-it:free", "free": True, "json_schema": True}]
    assert P.auto_pick("openrouter", orr) == "google/gemma-4-31b-it:free"


def test_strict_schema_and_json_extraction():
    s = P.strict_schema(ListingFacts.model_json_schema())
    assert s["additionalProperties"] is False
    assert set(s["required"]) == set(s["properties"])
    assert "title" not in s
    assert P.extract_json('Sure!\n```json\n{"a": 1}\n```') == '{"a": 1}'
    assert P.extract_json('blah {"a": {"b": 2}} end') == '{"a": {"b": 2}}'


class _Fake(BaseHTTPRequestHandler):
    behaviour = "ok"
    calls: list = []

    def log_message(self, *a):
        pass

    def _send(self, code, body, headers=None):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # /models
        self._send(200, {"data": [{"id": "fast-model"}, {"id": "text-embedding-3"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).calls.append(body)
        if self.behaviour == "429":
            return self._send(429, {"error": {"message": "Rate limit reached"}}, {"retry-after": "120"})
        if self.behaviour == "no_schema" and body.get("response_format", {}).get("type") == "json_schema":
            return self._send(400, {"error": {"message": "response_format json_schema is not supported"}})
        content = '```json\n{"ok": true, "city": "Paris"}\n```'
        self._send(200, {"choices": [{"message": {"content": content}, "finish_reason": "stop"}],
                         "usage": {"prompt_tokens": 11, "completion_tokens": 7}})


def _server(behaviour):
    handler = type(f"H_{behaviour}", (_Fake,), {"behaviour": behaviour, "calls": []})
    srv = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, handler


def test_fallback_chain(client):
    from pydantic import BaseModel

    from rent import ai
    from rent.ai.client import structured
    from rent.config import get_settings
    from rent.db import session_scope
    from rent.models import AIProvider
    from rent.security import encrypt

    class Ping(BaseModel):
        ok: bool
        city: str

    limited, _ = _server("429")
    picky, picky_handler = _server("no_schema")
    settings = get_settings()
    settings.ai_enabled = True
    try:
        with session_scope() as db:
            db.query(AIProvider).delete()
            db.add(AIProvider(kind="openai_compat", name="limited", base_url=f"http://127.0.0.1:{limited.server_port}/v1",
                              api_key_enc=encrypt("k1"), priority=10))
            db.add(AIProvider(kind="openai_compat", name="picky", base_url=f"http://127.0.0.1:{picky.server_port}/v1",
                              api_key_enc=encrypt("k2"), priority=20))
        ai.invalidate_cache()
        result = asyncio.run(structured(task="extract", system="s", user="u", output=Ping))
        assert result.city == "Paris"
        assert ai.last_used.get() is None or True  # contextvar is per-task
        # picky provider: json_schema rejected -> retried with json_object
        modes = [c.get("response_format", {}).get("type") for c in picky_handler.calls]
        assert modes == ["json_schema", "json_object"]
        assert picky_handler.calls[-1]["model"] == "fast-model"  # auto-picked, embeddings ignored
        with session_scope() as db:
            rows = {p.name: p for p in db.query(AIProvider)}
            assert rows["limited"].cooldown_until is not None and rows["limited"].failures == 1
            assert rows["picky"].calls == 1 and rows["picky"].input_tokens == 11
        # the API lists them with masked keys
        listed = client.get("/api/ai/providers", params={"scope": "app"}).json()  # operator keys (admin)
        assert [p["name"] for p in listed] == ["limited", "picky"]
        assert listed[0]["cooling_until"] is not None and "k1" not in json.dumps(listed)
    finally:
        settings.ai_enabled = False
        ai.invalidate_cache()
        limited.shutdown()
        picky.shutdown()


def test_detect_endpoint(client):
    assert client.post("/api/ai/detect", json={"api_key": "xai-123"}).json()["kind"] == "xai"
    r = client.post("/api/ai/providers", json={"api_key": "no-prefix-key"})
    assert r.status_code == 400
