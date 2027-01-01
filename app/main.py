from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import journal, ollama
from app.gateway import MODELS, execute, stats
from app.schemas import DashboardStats, GatewayRequest, GatewayResponse, HealthResponse

app = FastAPI(title="Northbeam LLM Gateway", version="0.1.0")
BASE_DIR = Path(__file__).resolve().parent.parent
app.mount("/static", StaticFiles(directory=BASE_DIR / "app" / "static"), name="static")


@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(BASE_DIR / "app" / "static" / "index.html")


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", mode="demo + optional local Ollama", configured_models=len(MODELS))


@app.post("/v1/chat/completions", response_model=GatewayResponse)
def completion(payload: GatewayRequest) -> GatewayResponse:
    if payload.model != "demo" and payload.simulate_provider_failure:
        raise HTTPException(422, "Failure simulation requires demo mode.")
    try:
        return execute(payload)
    except ollama.LocalError as exc:
        raise HTTPException(503, str(exc)) from exc


@app.get("/v1/local-models")
def local_models() -> list[str]:
    return ollama.available()


@app.get("/v1/dashboard", response_model=DashboardStats)
def dashboard_stats() -> DashboardStats:
    values = stats()
    return DashboardStats(
        requests_today=int(values["requests_today"]),
        cost_today_cents=float(values["cost_today_cents"]),
        cache_hit_rate=float(values["cache_hit_rate"]),
        fallback_rate=float(values["fallback_rate"]),
        pii_redactions=int(values["pii_redactions"]),
        budget_remaining_cents=float(values["budget_remaining_cents"]),
    )


@app.post("/v1/transport-check")
async def transport_check() -> dict[str, object]:
    from dataclasses import asdict
    from os import environ

    from app.transport import deliver

    # Fixed synthetic data only. Callers cannot select targets or submit prompts.
    try:
        ports = [int(p) for p in environ.get("NORTHBEAM_TEST_PORTS", "").split(",")]
        if len(set(ports)) != 2 or len(ports) != 2 or not all(1024 <= p <= 65535 for p in ports):
            raise ValueError
    except ValueError:
        raise HTTPException(503, "Configure two local test ports first.") from None
    return asdict(await deliver(ports, {"prompt": "Synthetic transport check"}))


@app.get("/v1/history")
def history() -> list[dict[str, object]]:
    return journal.recent()
