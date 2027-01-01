import json
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing
from pathlib import Path
from time import perf_counter

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import access, compat, journal, ollama, rules
from app.gateway import MODELS, execute, finish, prepare, stats
from app.schemas import DashboardStats, GatewayRequest, GatewayResponse, HealthResponse, Usage

app = FastAPI(title="Northbeam LLM Gateway", version="0.1.0", docs_url=None, redoc_url=None)
app.add_middleware(access.Guard)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
app.include_router(access.router)
BASE_DIR = Path(__file__).resolve().parent.parent
app.mount("/static", StaticFiles(directory=BASE_DIR / "app" / "static"), name="static")


@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(BASE_DIR / "app" / "static" / "index.html")


@app.get("/docs", include_in_schema=False)
def local_docs() -> FileResponse:
    return FileResponse(BASE_DIR / "app" / "static" / "docs.html")


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(
        status="ok", mode="demo + optional local Ollama", configured_models=len(MODELS)
    )


@app.get("/v1/models")
def list_models() -> dict:
    return compat.models(ollama.available())


@app.get("/v1/routing")
def routing() -> rules.Rules:
    return rules.load()


@app.put("/v1/routing")
def save_routing(settings: rules.Rules) -> rules.Rules:
    return rules.save(settings)


@app.post("/v1/chat/completions", response_model=None)
async def completion(payload: compat.Completion | GatewayRequest, http: Request):
    chat = isinstance(payload, compat.Completion)
    request = payload.request() if isinstance(payload, compat.Completion) else payload
    request._principal = getattr(http.state, "client_id", "owner")
    if request.model != "demo" and request.simulate_provider_failure:
        raise HTTPException(422, "Failure simulation requires demo mode.")
    try:
        if isinstance(payload, compat.Completion) and payload.stream:
            return await stream_response(
                request, True, bool((payload.stream_options or {}).get("include_usage"))
            )
        result = await run_in_threadpool(execute, request)
        return compat.completion(result) if chat else result
    except ollama.LocalError as exc:
        if chat:
            return JSONResponse(
                {"error": {"message": str(exc), "type": "server_error"}}, status_code=503
            )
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


@app.post("/v1/chat/stream", response_class=StreamingResponse)
async def stream_completion(payload: GatewayRequest, http: Request) -> StreamingResponse:
    payload._principal = getattr(http.state, "client_id", "owner")
    if payload.model == "demo" or payload.simulate_provider_failure:
        raise HTTPException(422, "Streaming requires a local model.")
    try:
        return await stream_response(payload, False)
    except ollama.LocalError as exc:
        raise HTTPException(503, str(exc)) from exc


async def stream_response(
    payload: GatewayRequest, chat: bool, include_usage: bool = False
) -> StreamingResponse:
    plan = await run_in_threadpool(prepare, payload)

    async def events() -> AsyncGenerator[dict, None]:
        if isinstance(plan, GatewayResponse):
            yield dict(result=plan.model_dump())
            return
        attempt = plan
        try:
            while True:
                yield dict(
                    model=attempt.selected, reason=attempt.reason, fallback=bool(attempt.failed)
                )
                parts: list[str] = []
                metrics = None
                first_ms = None
                try:
                    async with aclosing(
                        ollama.stream_chat(attempt.selected, payload.task, attempt.inference)
                    ) as stream:
                        async for text in stream:
                            if isinstance(text, Usage):
                                metrics = text.model_copy(update={"first_token_ms": first_ms})
                                continue
                            if not text:
                                continue
                            if not parts:
                                first_ms = round((perf_counter() - plan.started) * 1000)
                            parts.append(text)
                            yield dict(delta=text)
                    answer = "".join(parts).strip()
                    if not answer:
                        raise ollama.LocalError("Ollama returned an empty answer.")
                    break
                except ollama.LocalError as exc:
                    if parts:
                        raise
                    attempt = attempt.retry(exc)
        except ollama.LocalError as exc:
            yield dict(error=str(exc))
            return
        result = await run_in_threadpool(finish, attempt, answer, metrics)
        yield dict(result=result.model_dump())

    async def encode() -> AsyncIterator[str]:
        async with aclosing(events()) as source:
            if chat:
                async for packet in compat.sse(source, include_usage):
                    yield packet
            else:
                async for event in source:
                    yield json.dumps(event, ensure_ascii=False) + "\n"

    return StreamingResponse(
        encode(),
        media_type="text/event-stream" if chat else "application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
