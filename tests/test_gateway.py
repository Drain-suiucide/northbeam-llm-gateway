from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import access, journal
from app.gateway import CACHE
from app.main import app

client = TestClient(app, base_url="http://127.0.0.1")


@pytest.fixture(autouse=True)
def reset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(journal, "DB", tmp_path / "test.sqlite3")
    CACHE.clear()
    assert client.post("/access/pair", json={"code":access.pair_code()}).status_code == 200


def test_health_and_dashboard() -> None:
    assert client.get("/health").json()["configured_models"] == 3
    assert "Request router" in client.get("/").text


def test_low_risk_task_uses_economy_route() -> None:
    payload = client.post("/v1/chat/completions", json={"project":"triage","user_id":"u1","task":"classify","prompt":"Classify this request","quality_floor":0.78}).json()
    assert payload["model"] == "swift-eu"
    assert "economy" in payload["route_reason"]


def test_pii_forces_eu_and_redaction() -> None:
    payload = client.post("/v1/chat/completions", json={"project":"invoices","user_id":"u1","task":"extract","prompt":"Find account for anna@example.com IBAN DE89370400440532013000"}).json()
    assert payload["pii_detected"] is True
    assert payload["provider_region"] == "EU"
    assert "<EMAIL>" in payload["redacted_prompt"]
    assert "<IBAN>" in payload["redacted_prompt"]


def test_exact_cache_is_observable() -> None:
    request = {"project":"rag","user_id":"u1","task":"answer","prompt":"What is the delivery policy?"}
    first = client.post("/v1/chat/completions", json=request).json()
    second = client.post("/v1/chat/completions", json=request).json()
    assert first["cache_hit"] is False
    assert second["cache_hit"] is True
    assert "exact_cache:hit" in second["trace"]


def test_provider_failure_cascades_to_eu_quality_model() -> None:
    payload = client.post("/v1/chat/completions", json={"project":"rag","user_id":"u1","task":"answer","prompt":"Complex policy question","simulate_provider_failure":True}).json()
    assert payload["fallback_used"] is True
    assert payload["model"] == "atlas-eu"
    assert "cascade:escalated_to_atlas-eu" in payload["trace"]


def test_budget_is_never_negative() -> None:
    payload = client.post("/v1/chat/completions", json={"project":"rag","user_id":"u1","task":"answer","prompt":"Budget check"}).json()
    assert payload["budget_remaining_cents"] >= 0


def test_journal_and_cost() -> None:
    data = dict(project="shipping", task="classify", prompt="Secret message", user_id="private-user")
    first = client.post("/v1/chat/completions", json=data).json()
    cached = client.post("/v1/chat/completions", json=data).json()
    fallback = client.post("/v1/chat/completions", json=data | {"simulate_provider_failure": True}).json()
    response = client.get("/v1/history")
    assert "Secret message" not in response.text and "private-user" not in response.text
    rows = response.json()
    assert [r["id"] for r in rows] == [fallback["request_id"], cached["request_id"], first["request_id"]]
    assert rows[0]["fallback"] and not rows[0]["hit"]
    assert rows[1]["cost"] == 0 and rows[1]["hit"]
    assert cached["budget_remaining_cents"] == first["budget_remaining_cents"]
    totals = client.get("/v1/dashboard").json()
    assert totals["cost_today_cents"] == round(rows[0]["cost"] + rows[2]["cost"], 4)
    assert totals["cache_hit_rate"] == totals["fallback_rate"] == 1 / 3
    with journal.connect() as db:
        db.execute("UPDATE requests SET at='2000-01-01'")
    assert client.get("/v1/history").json() == []
    assert client.get("/v1/dashboard").json()["requests_today"] == 0


def test_local_generation(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import ollama

    calls = []

    def generate(model, task, prompt):
        calls.append((model, prompt))
        return "Local answer", None

    monkeypatch.setattr(ollama, "chat", generate)
    url = "/v1/chat/completions"
    data = dict(project="mail", user_id="test", prompt="Contact test@example.com", task="answer")
    client.post(url, json=data)
    local = data | {"model": "llama3.2:3b"}
    result = client.post(url, json=local).json()
    assert result["answer"] == "Local answer" and result["provider_region"] == "LOCAL"
    assert result["estimated_cost_cents"] == 0
    assert client.post(url, json=local).json()["cache_hit"]
    assert calls == [("llama3.2:3b", "Contact <EMAIL>")]
    assert client.post(url, json=data | {"model": "unknown"}).status_code == 422
    assert client.post(url, json=local | {"simulate_provider_failure": True}).status_code == 422

    def fail(*args):
        raise ollama.LocalError("Unavailable")

    monkeypatch.setattr(ollama, "chat", fail)
    assert client.post(url, json=data | {"model": "llama3.1:8b"}).status_code == 503


def test_auto_and_manual_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import ollama

    small, large = ollama.MODELS
    installed = list(ollama.MODELS)
    monkeypatch.setattr(ollama, "available", lambda: installed)
    monkeypatch.setattr(ollama, "chat", lambda model, task, prompt: (model, None))
    url = "/v1/chat/completions"
    data = dict(project="router", user_id="test", task="answer", model="auto")

    def send(prompt: str, **options: str):
        return client.post(url, json=data | {"prompt": prompt} | options)

    assert send("What is RAM?").json()["model"] == small
    assert send("What is RAM?", model=large).json()["model"] == large
    prompt = "Сравни две архитектуры"
    assert send(prompt).json()["model"] == large
    cached = send(prompt).json()
    assert cached["cache_hit"] and "Auto:" in cached["route_reason"]
    manual = send(prompt, model=small).json()
    assert manual["model"] == small and "Manual" in manual["route_reason"]
    assert send("Why? How?").json()["model"] == large
    assert send("text " * 150).json()["model"] == large
    assert send("text " * 150, task="summarize").json()["model"] == small
    installed.remove(large)
    single = send(prompt).json()
    assert single["model"] == small and not single["cache_hit"]
    installed.clear()
    assert send(prompt).status_code == 503


def test_stream_and_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    import json

    from app import ollama

    async def stream(model, task, prompt):
        assert prompt == "Write to <EMAIL>"
        yield "Добрый"
        yield " день!"

    monkeypatch.setattr(ollama, "stream_chat", stream)
    data = dict(project="mail", user_id="test", task="answer", prompt="Write to test@example.com",
                model="llama3.2:3b")
    url = "/v1/chat/stream"
    response = client.post(url, json=data)
    assert response.headers["content-type"].startswith("application/x-ndjson")
    frames = [json.loads(line) for line in response.iter_lines()]
    assert frames[0]["model"] == data["model"]
    assert [f["delta"] for f in frames[1:-1]] == ["Добрый", " день!"]
    assert frames[-1]["result"]["answer"] == "Добрый день!"
    assert client.post(url, json=data).json()["result"]["cache_hit"]
    assert len(journal.recent()) == 2
    assert client.post(url, json=data | {"model": "demo"}).status_code == 422


def test_stream_error_discards_partial_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    import json

    from app import ollama

    async def stream(*args):
        yield "unfinished"
        raise ollama.LocalError("Connection lost")

    monkeypatch.setattr(ollama, "stream_chat", stream)
    data = dict(project="mail", user_id="test", task="answer", prompt="Hello", model="llama3.1:8b")
    response = client.post("/v1/chat/stream", json=data)
    assert json.loads(response.text.splitlines()[-1]) == {"error": "Connection lost"}
    assert not CACHE and not journal.recent()


@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("complex_task", [False, True])
def test_local_fallback(monkeypatch, streaming, complex_task):
    import json

    from app import ollama

    models = list(ollama.MODELS)
    primary, backup = reversed(models) if complex_task else models
    monkeypatch.setattr(ollama, "available", lambda: models)
    calls = []

    def chat(model, task, prompt):
        calls.append(model)
        assert prompt.endswith("<EMAIL>")
        if model == primary:
            raise ollama.LocalError("Ollama timed out.")
        return "backup answer", None

    async def stream(*args):
        yield chat(*args)[0]

    monkeypatch.setattr(ollama, "chat", chat)
    monkeypatch.setattr(ollama, "stream_chat", stream)
    prompt = ("Analyze" if complex_task else "Contact") + " test@example.com"
    data = dict(project="mail", user_id="test", task="answer", prompt=prompt, model="auto")
    if streaming:
        response = client.post("/v1/chat/stream", json=data)
        frames = [json.loads(line) for line in response.iter_lines()]
        assert frames[1]["fallback"] and frames[1]["model"] == backup
        result = frames[-1]["result"]
    else:
        result = client.post("/v1/chat/completions", json=data).json()
    assert calls == [primary, backup]
    assert result["fallback_used"] and result["model"] == backup
    assert primary in result["route_reason"] and result["answer"] == "backup answer"
    assert not CACHE and len(journal.recent()) == 1
    assert journal.today()["fallback_rate"] == 1


@pytest.mark.parametrize("scenario", ["manual", "partial", "single", "both"])
def test_stream_fallback_limits(monkeypatch, scenario):
    import json

    from app import ollama

    models = list(ollama.MODELS)
    monkeypatch.setattr(ollama, "available", lambda: models[:1] if scenario == "single" else models)
    calls = []

    async def stream(model, task, prompt):
        calls.append(model)
        if scenario == "partial":
            yield "partial"
        raise ollama.LocalError("Unavailable")

    monkeypatch.setattr(ollama, "stream_chat", stream)
    data = dict(project="mail", user_id="test", task="answer", prompt="Hello",
                model=models[0] if scenario == "manual" else "auto")
    response = client.post("/v1/chat/stream", json=data)
    assert "error" in json.loads(response.text.splitlines()[-1])
    assert calls == (models if scenario == "both" else models[:1])
    assert not CACHE and not journal.recent()
