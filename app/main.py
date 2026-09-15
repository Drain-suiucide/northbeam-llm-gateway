from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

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
    return HealthResponse(status="ok", mode="policy-first / deterministic-demo", configured_models=len(MODELS))


@app.post("/v1/chat/completions", response_model=GatewayResponse)
def completion(payload: GatewayRequest) -> GatewayResponse:
    return execute(payload)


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
