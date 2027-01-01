# Northbeam LLM Gateway

[**Try the interactive demo**](https://northbeam-router-demo.ruralturnip32.chatgpt.site/) · [API and routing guide](docs/operations.md) · [Security](SECURITY.md) · [Test report](docs/audit.md)

Northbeam routes text requests between two local Llama models. For each answer you can see which model ran, why it was chosen, how long the first token took and whether the gateway retried or served a cached result.

**Try it in a minute.** Send the sample ticket twice to see a cache hit. Then enable **Simulate provider failure**, send it again and open **History & analytics → Fallback**. The public demo runs entirely in your tab with synthetic answers and metrics. Reload to reset it.

![The public Northbeam demo classifying an order ticket and explaining the route](docs/images/router.png)

## How a local request travels

```mermaid
flowchart TD
    UI[Paired browser] --> Gate[FastAPI access checks]
    API[Client with Bearer key] --> Gate
    Gate --> Policy[Redaction and routing rules]
    Policy --> Cache{Cached for this client?}
    Cache -- Hit --> Result[Completed response]
    Cache -- Miss --> Model[Local Ollama · 3B or 8B]
    Model -- Success --> Result
    Model -- Auto fails before output --> Retry[Try the other installed model once]
    Retry -- Success --> Result
    Result --> Journal[(SQLite metadata and token usage)]
```

**Auto** uses the task, redacted text length and English or Russian complexity cues. You can set a preferred model per task or pin a model for one request. A manual selection stays pinned. Once streaming starts, a failure ends the stream so the answer never switches models halfway through.

## Run locally

Choose one setup. The API requires authentication from the first launch. Keep the service on loopback. No paid provider account is required.

### Docker Compose

With Docker running, execute these commands from the repository root.

```sh
docker compose up --build -d --wait
docker compose exec gateway python -m app.access
```

Enter the one-time code in [Settings → API keys](http://127.0.0.1:8040/#routing). Open the [router](http://127.0.0.1:8040/) to send a request. Stop with `docker compose down`. The named volume retains settings, credentials and history.

### Python 3.11+ and uv

```sh
uv sync --extra dev
uv run --extra dev uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal run `uv run --extra dev python -m app.access --open`. This opens the [native dashboard](http://127.0.0.1:8000/#routing) and pairs the browser. The native database and Docker volume are independent.

### Connect Ollama

Start Ollama on the host. Pull only the models you need. Install both to exercise local fallback.

```sh
ollama pull llama3.2:3b
ollama pull llama3.1:8b
```

Reload the router. Without a supported model you can still use **Simulation**. Compose uses `host.docker.internal:11434`. On Linux, check reachability from the trusted Docker bridge before using local inference. Keep Ollama off public interfaces.

## Connect a client

Create an application key in **Settings → API keys**. Copy it once into the client's secret store.

| Setting | Value |
|---|---|
| Base URL | `http://127.0.0.1:8040/v1` for Docker or `http://127.0.0.1:8000/v1` for native |
| Authorization | `Bearer <Northbeam client key>` |
| Model | `auto`, `llama3.2:3b` or `llama3.1:8b` |
| Chat | Text Chat Completions with JSON or SSE streaming |

See the [Python client example](docs/operations.md#text-chat-completions). Each installation serves a local read-only reference at `/docs` and the schema at `/openapi.json`.

## Inspect a decision

Filter by project, time, model or route. Expand a row to inspect the trace. Token counts and generation speed come from Ollama when available. The screenshot below shows the public simulator's sample data.

![Sample request volume, latency, token measurements, model distribution and request history](docs/images/analytics.png)

## Verify the checkout

```sh
uv sync --frozen --extra dev
uv run --frozen --extra dev ruff check .
uv run --frozen --extra dev mypy app scripts
uv run --frozen --extra dev pytest
uv run --frozen --extra dev python scripts/evaluate.py
```

The [six routing fixtures](reports/latest-eval.md) check deterministic decisions. They do not measure model quality, financial savings or geographic residency. To build the browser-only demo, run `python demo/build.py path/to/empty/output`.
