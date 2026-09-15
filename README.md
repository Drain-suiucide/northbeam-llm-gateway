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
