import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from app import journal, ollama
from app.schemas import GatewayRequest, GatewayResponse, TaskType

BASE_DIR = Path(__file__).resolve().parent.parent
MODELS = json.loads((BASE_DIR / "config/models.json").read_text(encoding="utf-8"))["models"]
CACHE: dict[str, GatewayResponse] = {}


@dataclass(frozen=True)
class Route:
    model: dict[str, object]
    reason: str
    pii: bool


def detect_pii(prompt: str) -> bool:
    return bool(
        re.search(
            r"[\w.+-]+@[\w-]+\.[\w.-]+|\+?\d[\d ()-]{7,}|\b[A-Z]{2}\d{2}[A-Z0-9]{10,}\b", prompt
        )
    )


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
    return (
        tokens_in / 1_000_000 * float(str(model["input_per_1m"]))
        + tokens_out / 1_000_000 * float(str(model["output_per_1m"]))
    ) * 100


@dataclass(frozen=True)
class LocalPlan:
    payload: GatewayRequest
    selected: str
    safe_prompt: str
    reason: str
    key: str
    started: float
    pii: bool
    redacted: bool


def prepare(payload: GatewayRequest) -> LocalPlan | GatewayResponse:
    started = perf_counter()
    pii = payload.contains_pii if payload.contains_pii is not None else detect_pii(payload.prompt)
    safe_prompt, redacted = redact(payload.prompt)
    selected: str = payload.model
    reason = "Manual selection in Ollama."
    if payload.model == "auto":
        selected, reason = ollama.choose(payload.task, safe_prompt)
    key = hashlib.sha256(
        json.dumps(
            [
                payload.model,
                selected,
                payload.project,
                payload.user_id,
                payload.task,
                safe_prompt,
                payload.quality_floor,
                pii,
            ]
        ).encode()
    ).hexdigest()
    if key in CACHE and not payload.simulate_provider_failure:
        original = CACHE[key]
        cached = original.model_copy(
            update={
                "request_id": str(uuid4()),
                "cache_hit": True,
                "fallback_used": False,
                "estimated_cost_cents": 0.0,
                "latency_ms": round((perf_counter() - started) * 1000),
                "route_reason": "Exact cache hit. "
                + (reason if payload.model != "demo" else "No provider call."),
                "trace": ["policy:inspect_task", "exact_cache:hit", f"source:{original.model}"],
            }
        )
        return journal.record(payload, cached)
    if payload.model != "demo":
        if payload.simulate_provider_failure:
            raise ValueError("Failure simulation requires demo mode.")
        return LocalPlan(payload, selected, safe_prompt, reason, key, started, pii, redacted)
    route = choose_route(payload, pii)
    trace = [
        "policy:inspect_task",
        f"pii:{'detected' if pii else 'none'}",
        f"route:{route.model['id']}",
    ]
    fallback = False
    model = route.model
    if payload.simulate_provider_failure:
        fallback = True
        model = next(item for item in MODELS if item["id"] == "atlas-eu")
        trace.extend([f"provider:{route.model['id']} timeout", "cascade:escalated_to_atlas-eu"])
    cost = _cost(model, safe_prompt)
    answer = f"Demo response from {model['id']} for {payload.task.value}: {safe_prompt[:180]}"
    if redacted:
        answer += " (protected identifiers were redacted before provider routing)"
    response = GatewayResponse(
        request_id=str(uuid4()),
        answer=answer,
        model=str(model["id"]),
        provider_region=str(model["region"]),
        route_reason=route.reason,
        cache_hit=False,
        fallback_used=fallback,
        pii_detected=pii,
        redacted_prompt=safe_prompt,
        estimated_cost_cents=round(cost, 4),
        latency_ms=round((perf_counter() - started) * 1000 + float(str(model["p95_ms"])) / 10),
        budget_remaining_cents=0,
        trace=trace,
    )
    if not fallback:
        CACHE[key] = response
    return journal.record(payload, response)


def stats() -> dict[str, int | float]:
    return journal.today()


def finish(plan: LocalPlan, answer: str) -> GatewayResponse:
    payload = plan.payload
    selected, reason = plan.selected, plan.reason
    pii, redacted = plan.pii, plan.redacted
    safe_prompt, started = plan.safe_prompt, plan.started
    local = GatewayResponse(
        request_id=str(uuid4()),
        answer=answer,
        model=selected,
        provider_region="LOCAL",
        route_reason=reason,
        cache_hit=False,
        fallback_used=False,
        pii_detected=pii,
        redacted_prompt=safe_prompt,
        estimated_cost_cents=0,
        latency_ms=round((perf_counter() - started) * 1000),
        budget_remaining_cents=0,
        trace=[
            "policy:inspect_task",
            "redaction:applied" if redacted else "redaction:unchanged",
            "selection:auto" if payload.model == "auto" else "selection:manual",
            f"ollama:{selected}",
            "generation:complete",
        ],
    )
    result = journal.record(payload, local)
    CACHE[plan.key] = result
    return result


def execute(payload: GatewayRequest) -> GatewayResponse:
    plan = prepare(payload)
    if isinstance(plan, GatewayResponse):
        return plan
    answer = ollama.chat(plan.selected, payload.task, plan.safe_prompt)
    return finish(plan, answer)
