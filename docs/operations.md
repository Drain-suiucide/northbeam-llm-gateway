# Northbeam operations guide

[Setup](../README.md) | [Security](../SECURITY.md)

## Token analytics

Ollama supplies input and output token counts. The generation rate is total
output tokens divided by total measured generation seconds. First-token latency
measures gateway time to first nonempty text chunk, including routing and model
load. Only streaming requests report this measurement. Cache hits, simulations
and older rows without measurements are excluded. Chat Completions reports
`usage` when available. Set `stream_options={"include_usage": True}` with
`stream=True` to receive a final usage chunk with an empty choices list.

## Text Chat Completions

Set NORTHBEAM_API_KEY to a Northbeam key issued by the Compose instance. With the Python
`openai` package installed, try the following example.

```python
import os
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8040/v1", api_key=os.environ["NORTHBEAM_API_KEY"])
print([model.id for model in client.models.list().data])
messages = [{"role": "user", "content": "Compare RAM and disk in one sentence."}]
for event in client.chat.completions.create(model="auto", messages=messages, stream=True):
    print(event.choices[0].delta.content or "", end="", flush=True)
```

Use a separate key per application. Keep provider credentials out of the gateway.
`GET /v1/models` lists installed models and Auto when available.
`POST /v1/chat/completions` accepts a model and text messages with user, assistant,
system or developer roles. Developer messages map to system. The adapter redacts
each turn and uses the latest user message for the Answer rule. Up to 20,000
characters are accepted across the conversation. Context limits still apply.
Supported options include stream (SSE), temperature, top_p, user, n=1 and either
max_tokens or max_completion_tokens. Omit stream for a JSON response.
Tools, multimodal content and the Responses API are outside
this subset. The native prompt-based payload still returns Northbeam telemetry.

## Auto routing settings

Settings apply to all clients of this gateway instance. Select a preferred model per
task, or leave Auto to use length thresholds and optional complexity detection.
Enabling fallback allows one other installed model when a preference is unavailable
or fails before any output. Manual requests always stay pinned. Save to apply to
new requests. Restore defaults fills the form and requires Save to persist.
`GET /v1/routing` reads the settings. Send the full edited JSON to `PUT /v1/routing`
to replace them. Omitted fields take their defaults.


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

Only a connection error or connection timeout permits another attempt in this diagnostic. The caller should reconcile unknown
outcomes before considering a retry. The deadline bounds the request attempts.

For a manual check, run two private test listeners accepting POST /infer on
127.0.0.1 and set NORTHBEAM_TEST_PORTS to their ports in order (e.g. 9011,9012)
before launching the local dashboard. Use Send test POST. Each click starts a
new check (1 second per attempt, 5 seconds total). Leave this disabled on shared
deployments. The diagnostic uses a fixed synthetic prompt, independently of
the simulated chat route, cache and cost metrics.

## Request history and analytics

Open **History & analytics** or GET `/v1/history` to inspect completed requests.
The local SQLite file `requests.sqlite3` stores the project name, request ID, UTC timestamp,
task, route metadata, latency, usage when available and estimated cost. It excludes prompts, answers
and user IDs. Use non-sensitive project names. The owner can see metadata for all clients. Use loopback only.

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
context and defaults to 512 output tokens. Long prompts may be truncated.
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
