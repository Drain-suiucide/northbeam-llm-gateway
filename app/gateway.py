import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from app.schemas import GatewayRequest, GatewayResponse, TaskType

BASE_DIR = Path(__file__).resolve().parent.parent
MODELS = json.loads((BASE_DIR / "config/models.json").read_text(encoding="utf-8"))["models"]
DAILY_BUDGET_CENTS = 500.0
CACHE: dict[str, GatewayResponse] = {}
HISTORY: list[GatewayResponse] = []


@dataclass(frozen=True)
class Route:
    model: dict[str, object]
    reason: str
    pii: bool


def detect_pii(prompt: str) -> bool:
    return bool(re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+|\+?\d[\d ()-]{7,}|\b[A-Z]{2}\d{2}[A-Z0-9]{10,}\b", prompt))


def redact(prompt: str) -> tuple[str, bool]:
    redacted = re.sub(r"\b[A-Z]{2}\d{2}[A-Z0-9]{10,}\b", "<IBAN>", prompt)
    redacted = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "<EMAIL>", redacted)
    redacted = re.sub(r"\+?\d[\d ()-]{7,}", "<PHONE>", redacted)
    return redacted, redacted != prompt


def choose_route(payload: GatewayRequest, pii: bool) -> Route:
    if pii:
        candidates = [model for model in MODELS if model["region"] == "EU"]
        reason = "PII detected → EU residency policy"
    elif payload.task in {TaskType.classify, TaskType.summarize} and payload.quality_floor <= 0.85:
        candidates = [model for model in MODELS if model["tier"] == "economy"]
        reason = "low-risk task → economy route"
    else:
        candidates = [model for model in MODELS if model["tier"] == "quality"]
        reason = "quality floor → quality route"
    model = max(candidates, key=lambda item: float(str(item["quality"])))
    return Route(model, reason, pii)


def _cost(model: dict[str, object], prompt: str) -> float:
    tokens_in = max(1, len(prompt.split()))
    tokens_out = 45
    return (tokens_in / 1_000_000 * float(str(model["input_per_1m"])) + tokens_out / 1_000_000 * float(str(model["output_per_1m"]))) * 100


def execute(payload: GatewayRequest) -> GatewayResponse:
    started = perf_counter()
    pii = payload.contains_pii if payload.contains_pii is not None else detect_pii(payload.prompt)
    safe_prompt, redacted = redact(payload.prompt)
    key = hashlib.sha256(f"{payload.project}|{payload.task}|{safe_prompt}|{payload.quality_floor}".encode()).hexdigest()
    if key in CACHE:
        cached = CACHE[key].model_copy(update={"request_id": str(uuid4()), "cache_hit": True, "trace": [*CACHE[key].trace, "exact_cache:hit"]})
        HISTORY.append(cached)
        return cached
    route = choose_route(payload, pii)
    trace = ["policy:inspect_task", f"pii:{'detected' if pii else 'none'}", f"route:{route.model['id']}"]
    fallback = False
    model = route.model
    if payload.simulate_provider_failure:
        fallback = True
        model = next(item for item in MODELS if item["id"] == "atlas-eu")
        trace.extend(["provider:swift-eu timeout", "cascade:escalated_to_atlas-eu"])
    cost = _cost(model, safe_prompt)
    answer = f"Demo response from {model['id']} for {payload.task.value}: {safe_prompt[:180]}"
    if redacted:
        answer += " (protected identifiers were redacted before provider routing)"
    response = GatewayResponse(request_id=str(uuid4()), answer=answer, model=str(model["id"]), provider_region=str(model["region"]), route_reason=route.reason, cache_hit=False, fallback_used=fallback, pii_detected=pii, redacted_prompt=safe_prompt, estimated_cost_cents=round(cost, 4), latency_ms=round((perf_counter() - started) * 1000 + float(str(model["p95_ms"])) / 10), budget_remaining_cents=round(max(0, DAILY_BUDGET_CENTS - sum(item.estimated_cost_cents for item in HISTORY) - cost), 4), trace=trace)
    CACHE[key] = response
    HISTORY.append(response)
    return response


def stats() -> dict[str, int | float]:
    total = len(HISTORY)
    cost = sum(item.estimated_cost_cents for item in HISTORY)
    return {"requests_today": total, "cost_today_cents": round(cost, 4), "cache_hit_rate": round(sum(item.cache_hit for item in HISTORY) / total, 2) if total else 0, "fallback_rate": round(sum(item.fallback_used for item in HISTORY) / total, 2) if total else 0, "pii_redactions": sum(item.pii_detected for item in HISTORY), "budget_remaining_cents": round(max(0, DAILY_BUDGET_CENTS - cost), 4)}
