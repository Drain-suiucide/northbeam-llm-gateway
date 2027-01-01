import json
from collections.abc import AsyncIterator
from contextlib import aclosing
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from app import journal, ollama
from app.gateway import MODELS, execute, finish, prepare, stats
from app.schemas import DashboardStats, GatewayRequest, GatewayResponse, HealthResponse

app = FastAPI(title="Northbeam LLM Gateway", version="0.1.0")
BASE_DIR = Path(__file__).resolve().parent.parent
app.mount("/static", StaticFiles(directory=BASE_DIR / "app" / "static"), name="static")


@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(BASE_DIR / "app" / "static" / "index.html")


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(
        status="ok", mode="demo + optional local Ollama", configured_models=len(MODELS)
    )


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


def frame(**data: object) -> str:
    return json.dumps(data, ensure_ascii=False) + "\n"


@app.post("/v1/chat/stream", response_class=StreamingResponse)
async def stream_completion(payload: GatewayRequest) -> StreamingResponse:
    if payload.model == "demo" or payload.simulate_provider_failure:
        raise HTTPException(422, "Streaming requires a local model.")
    try:
        plan = await run_in_threadpool(prepare, payload)
    except ollama.LocalError as exc:
        raise HTTPException(503, str(exc)) from exc

    async def events() -> AsyncIterator[str]:
        if isinstance(plan, GatewayResponse):
            yield frame(result=plan.model_dump())
            return
        attempt = plan
        try:
            while True:
                yield frame(
                    model=attempt.selected, reason=attempt.reason, fallback=bool(attempt.failed)
                )
                parts: list[str] = []
                try:
                    async with aclosing(
                        ollama.stream_chat(attempt.selected, payload.task, attempt.safe_prompt)
                    ) as stream:
                        async for text in stream:
                            if not text:
                                continue
                            parts.append(text)
                            yield frame(delta=text)
                    answer = "".join(parts).strip()
                    if not answer:
                        raise ollama.LocalError("Ollama returned an empty answer.")
                    break
                except ollama.LocalError as exc:
                    if parts:
                        raise
                    attempt = attempt.retry(exc)
        except ollama.LocalError as exc:
            yield frame(error=str(exc))
            return
        result = await run_in_threadpool(finish, attempt, answer)
        yield frame(result=result.model_dump())

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
