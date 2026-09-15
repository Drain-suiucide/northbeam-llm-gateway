from fastapi.testclient import TestClient

from app.gateway import CACHE, HISTORY
from app.main import app

client = TestClient(app)


def setup_function() -> None:
    CACHE.clear()
    HISTORY.clear()


def test_health_and_dashboard() -> None:
    assert client.get("/health").json()["configured_models"] == 3
    assert "Route every request" in client.get("/").text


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
