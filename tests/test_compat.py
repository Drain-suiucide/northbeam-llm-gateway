import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import access, journal, ollama
from app.gateway import CACHE
from app.main import app

client = TestClient(app, base_url="http://127.0.0.1")
url = "/v1/chat/completions"
small, large = ollama.MODELS


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(journal, "DB", tmp_path / "test.sqlite3")
    monkeypatch.setattr(ollama, "available", lambda: [small, large])
    CACHE.clear()
    assert client.post("/access/pair", json={"code":access.pair_code()}).status_code == 200


def test_completion_context_and_options(monkeypatch):
    calls = []

    def chat(model, task, prompt):
        calls.append(ollama.request_body(model, task, prompt, False))
        return "reply", None

    monkeypatch.setattr(ollama, "chat", chat)
    assert [m["id"] for m in client.get("/v1/models").json()["data"]] == ["auto", small, large]
    request = dict(
        model="auto",
        temperature=0,
        max_tokens=60,
        messages=[
            dict(role="system", content="Keep it short"),
            dict(role="user", content="Email test@example.com"),
            dict(role="assistant", content="OK"),
            dict(role="user", content="Why?"),
        ],
    )
    result = client.post(url, json=request).json()
    assert result["object"] == "chat.completion"
    assert result["choices"][0]["message"] == {"role": "assistant", "content": "reply"}
    assert calls[0]["messages"][1]["content"] == "Email <EMAIL>"
    assert calls[0]["options"]["temperature"] == 0
    assert calls[0]["options"]["num_predict"] == 60
    assert client.post(url, json=request).status_code == 200 and len(calls) == 1
    request["messages"][0]["content"] = "Long answer"
    client.post(url, json=request)
    client.post(url, json=request | {"temperature": 1})
    assert len(calls) == 3
    assert client.post(url, json=request | {"tools": []}).status_code == 422


def test_sse_and_cached_replay(monkeypatch):
    async def stream(model, task, prompt):
        if model == small:
            raise ollama.LocalError("Unavailable")
        yield "Hello"
        yield " world"

    monkeypatch.setattr(ollama, "stream_chat", stream)
    for model in ["auto", large, large]:
        response = client.post(
            url, json=dict(model=model, messages=[dict(role="user", content="Hi")], stream=True)
        )
        assert response.headers["content-type"].startswith("text/event-stream")
        frames = [line[6:] for line in response.iter_lines() if line]
        assert frames.pop() == "[DONE]"
        chunks = [json.loads(frame) for frame in frames]
        assert {c["model"] for c in chunks} == {large}
        assert len({c["id"] for c in chunks}) == 1
        choices = [c["choices"][0] for c in chunks]
        assert "".join(c["delta"].get("content", "") for c in choices) == "Hello world"
        assert choices[-1]["finish_reason"] == "stop"
    assert journal.recent()[0]["hit"]


def test_rules_and_manual_override(monkeypatch):
    monkeypatch.setattr(ollama, "chat", lambda model, task, prompt: (model, None))
    rules = client.get("/v1/routing").json()
    data = dict(model="auto", messages=[dict(role="user", content="Compare two options")])
    assert client.post(url, json=data).json()["model"] == large
    modified = rules | {"detect_complexity": False, "fallback": False}
    assert client.put("/v1/routing", json=modified).json() == modified
    assert client.get("/v1/routing").json() == modified
    assert client.post(url, json=data).json()["model"] == small
    client.put("/v1/routing", json=modified | {"brief_limit": 5})
    assert client.post(url, json=data).json()["model"] == large
    client.put("/v1/routing", json=modified | {"answer": large})
    assert client.post(url, json=data).json()["model"] == large
    assert client.post(url, json=data | {"model": small}).json()["model"] == small
    assert client.put("/v1/routing", json={"long_limit": 0}).status_code == 422
    assert client.put("/v1/routing", json={"answer": "unknown"}).status_code == 422
    monkeypatch.setattr(ollama, "available", lambda: [small])
    assert client.post(url, json=data).status_code == 503
    client.put("/v1/routing", json=rules)
    assert client.post(url, json=data).json()["model"] == small
