import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import access, journal, ollama
from app.gateway import CACHE
from app.main import app


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(journal, "DB", tmp_path / "test.sqlite3")
    monkeypatch.setattr(ollama, "available", lambda: list(ollama.MODELS))
    CACHE.clear()


def test_pair_issue_revoke() -> None:
    owner = TestClient(app)
    client = TestClient(app)
    assert client.get("/v1/keys").status_code == 401
    code = access.pair_code()
    assert owner.post("/access/pair", json={"code": code}).status_code == 200
    assert client.post("/access/pair", json={"code": code}).status_code == 401
    assert client.get("/v1/models").status_code == 401
    token = owner.post("/v1/keys", json={"name": "assistant"}).json()["key"]
    keys = owner.get("/v1/keys")
    assert token not in keys.text
    assert token.encode() not in journal.DB.read_bytes()
    client.headers["Authorization"] = "Bearer " + token
    assert client.get("/v1/models").status_code == 200
    for name in ["keys", "history", "dashboard", "routing"]:
        assert client.get("/v1/" + name).status_code == 401
    assert owner.delete("/v1/keys/" + keys.json()[0]["id"]).status_code == 204
    assert client.get("/v1/models").status_code == 401
    assert TestClient(app).get("/v1/models").status_code == 401


def test_usage_and_cache(monkeypatch):
    usage = ollama.usage({"prompt_eval_count": 17, "eval_count": 4, "eval_duration": 200000000})
    monkeypatch.setattr(ollama, "chat", lambda *args: ("hello", usage))
    client = TestClient(app)
    payload = {"model": "auto", "messages": [{"role": "user", "content": "Hi"}]}
    path = "/v1/chat/completions"
    assert client.post(path, json=payload).json()["usage"]["total_tokens"] == 21
    assert client.post(path, json=payload).json()["usage"] is None
    cached, measured = journal.recent()
    assert cached["usage"] is None
    assert measured["usage"]["first_token_ms"] is None
    assert measured["usage"]["generation_ns"] == 200000000


def test_stream_usage(monkeypatch):
    async def stream(*args):
        yield "Hello"
        yield ollama.usage({"prompt_eval_count": 20, "eval_count": 1, "eval_duration": 70000000})

    monkeypatch.setattr(ollama, "stream_chat", stream)
    payload = {
        "model": "auto",
        "messages": [{"role": "user", "content": "Hi"}],
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    response = TestClient(app).post("/v1/chat/completions", json=payload)
    frames = [line[6:] for line in response.iter_lines() if line]
    assert json.loads(frames[-2])["usage"]["completion_tokens"] == 1
    assert journal.recent()[0]["usage"]["first_token_ms"] >= 0
