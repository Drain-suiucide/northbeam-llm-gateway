# Northbeam LLM Gateway

> A policy-first LLM gateway that routes by task, privacy, residency, quality, cost, and reliability — with every decision observable.

**Status:** portfolio v0.1, local deterministic demo. The gateway uses synthetic model providers and configured pricing; it does not call external model APIs or claim real invoice savings.

## The differentiator

Most gateways answer “which model should receive this request?” Northbeam asks a stricter question: **what is the safest and cheapest model this request is allowed to reach?**

PII detection is a routing signal, not an afterthought. A prompt containing an email or IBAN is redacted before provider routing and can only use an EU-region model. Low-risk classification and summarization use the economy route. Higher quality requirements use the quality route. Provider failure escalates through a visible cascade. Exact cache hits are explicit, never semantic guesses.

This creates a portfolio artifact around platform judgment: privacy, cost, quality, reliability, and telemetry are one policy decision.

## Run the visual control plane

```bash
uv sync --extra dev
uv run uvicorn app.main:app --reload --port 8040
```

Open `http://127.0.0.1:8040/`. Try the normal classification request, then add an email address or IBAN. The dashboard will show redaction and EU routing. Enable simulated provider failure to see the cascade to `atlas-eu`. Submit the same request twice to see exact-cache behavior.

## Architecture

```text
OpenAI-style internal request
          |
          v
PII detector + redactor -> residency policy
          |
          v
Task classifier + quality floor
          |
          v
Exact cache -> budget guard -> model route
          |
          +--> swift-eu (economy)
          +--> atlas-eu (quality / EU)
          +--> atlas-global (quality / non-PII only)
          |
          v
Fallback + trace + cost accounting
```

The API exposes `POST /v1/chat/completions`, `GET /v1/dashboard`, and `GET /health`. The response includes the selected model, route reason, provider region, redacted prompt, estimated cost, latency, cache state, fallback state, remaining budget, and a decision trace.

## Quality gate

```bash
uv run ruff check .
uv run mypy app scripts
uv run pytest
uv run python scripts/evaluate.py
```

The project has six policy tests and a six-case cost-quality regression set covering economy routing, PII masking, EU residency, exact cache, provider cascade, and non-negative budgets.

## Build vs buy

A production team may use LiteLLM or another established gateway for provider compatibility. The custom value here is deliberately above the transport layer: domain-specific routing policy, PII/residency enforcement, project budgets, deterministic cascade rules, and evidence-based cost-quality reporting. A production version should integrate with the chosen gateway rather than rebuild provider adapters without a reason.

## Production upgrade path

Add Redis for distributed rate limits and circuit breakers, PostgreSQL for durable usage accounting, OpenTelemetry plus Langfuse/Phoenix for traces, a real tokenizer for token-based cost, provider-specific EU endpoints, secret management, signed project budgets, and a streaming-compatible OpenAI API adapter. Semantic caching should remain opt-in because a similar prompt can have a materially different answer.

The remote MCP boundary, if used by Projects 1–4, should follow the current OAuth 2.1 and Protected Resource Metadata requirements documented in `docs/mcp-sources.md`; this local gateway intentionally does not pretend to implement remote OAuth.

## Local HTTP transport regression

Run `python -m unittest discover -s tests -p test_transport.py` with project dependencies.
The tests create local endpoints, send synthetic JSON and count complete POST bodies
separately. No credentials or external providers are involved.

| Primary | Primary POSTs | Backup POSTs | Result |
| --- | ---: | ---: | --- |
| Connection refused | 0 | 1 | ok |
| Disconnect after POST | 1 | 0 | outcome_unknown |
| Stall after POST (250 ms attempt, 5 s total) | 1 | 0 | outcome_unknown |
| HTTP 403 | 1 | 0 | http_error |
| HTTP 200 | 1 | 0 | ok |

Only a connect error permits another attempt. The caller should reconcile unknown
outcomes before considering a retry. The deadline bounds the request attempts.

For a manual check, run two private test listeners accepting POST /infer on
127.0.0.1 and set NORTHBEAM_TEST_PORTS to their ports in order (e.g. 9011,9012)
before launching the local dashboard. Use Send test POST. Each click starts a
new check (1 second per attempt, 5 seconds total). Leave this disabled on shared
deployments. The diagnostic uses a fixed synthetic prompt, independently of
the simulated chat route, cache and cost metrics.

## Request history and analytics

Open **History & analytics** or GET `/v1/history` to inspect completed demo requests.
The local SQLite file `requests.sqlite3` stores the project name, request ID, UTC timestamp,
task, route metadata, simulated latency and estimated cost. It excludes prompts, answers
and user IDs. Use non-sensitive project names. All local clients share the journal.
Keep this demo on loopback because there is no authentication.

The view covers 30 UTC calendar days including today. Older entries are removed on the
next write. Filters update the totals, charts and list together. Cache hits count toward
the source model's request total and add zero provider cost. Failure simulation bypasses
the cache. The transport probe is separate from LLM usage.

## Local inference with Ollama

Start Ollama on 127.0.0.1:11434 and reload the router. The Inference menu
lists installed llama3.2:3b and llama3.1:8b models, with Auto selected by default when a supported model is installed.
Auto uses a local heuristic on redacted text. It selects 8B for reasoning or code
cues in English or Russian, multiple questions, lists of at least three items,
or long inputs (1200 characters for classification and summarization, 600 otherwise).
Shorter routine requests use 3B. If only one model is installed, Auto uses it.
Manual selection bypasses these rules. Check Reason in the result or request history.
For API routing, send "model": "auto".
Select Simulation for the original policy demo and failure simulation.
The API defaults to simulation. To run locally, include "model": "llama3.2:3b"
or "model": "llama3.1:8b" in POST /v1/chat/completions.

The adapter sends redacted text to the local Ollama chat endpoint only.
It never downloads weights or uses a paid fallback. It sets a 4096-token
context and limits generation to 512 tokens. Long prompts may be truncated.
LOCAL identifies the host, without a geographic residency guarantee.
Local rows show measured latency and zero provider fees. The dashboard also
includes simulated costs from demo requests. Keep both services on loopback.

## Streaming and cancellation

The router streams local responses in Auto and manual modes. **Stop generation**
disconnects the upstream request and leaves the partial text visible until the next
submission. Only completed generations enter the cache and journal.

Clients can POST the same local request body to `/v1/chat/stream` and read newline-delimited
JSON. A fresh generation sends model and reason, then delta frames, followed by a result.
Cache hits send one result. A terminal error frame or a missing result means the response
is incomplete. Close the stream to cancel. Simulation continues to use `/v1/chat/completions`.

## Local fallback

In Auto, if the selected model fails before returning text, Northbeam tries the other
installed local model once. Both models run on the same Ollama service, so an outage
of the service can affect both. A manual selection stays pinned. Cancellation or an
error after the first streamed text never triggers another attempt.

The stream sends a second model frame with `fallback: true` when switching.
A successful retry produces one history entry with the total latency, the responding
model and both attempts in the trace. Fallback answers are not cached, so a later
request can use the preferred model again.
