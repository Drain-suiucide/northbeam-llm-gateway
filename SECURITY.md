# Northbeam security model

Northbeam is a **single-owner local gateway**. Run it on a trusted host. Keep HTTP on loopback and do not forward its port or the Ollama port to the internet. The [public demo](https://northbeam-router-demo.ruralturnip32.chatgpt.site/) is a separate static simulator. It has no connection to an installation.

## Access boundaries

| Caller | Access |
|---|---|
| Unpaired browser | Static interface, health, local reference, OpenAPI schema and pairing form |
| Paired owner | Chat, model discovery, history, settings, transport diagnostics and key management |
| Application key | Chat and model discovery only |

The gateway checks access before parsing API bodies. A new database starts locked. Owner pairing requires local command access and a one-time code valid for five minutes. A new pairing replaces the owner session. Browser sessions last 30 days. Use the same hostname and port when returning.

- Issue a separate key per application. The raw key is shown once. The database stores a digest.
- To replace a key, issue a new one, update the client and revoke the previous one. Revocation applies to new requests. A stream already running can finish.
- If an owner session is exposed, pair again and review all issued keys. Re-pairing does not revoke applications automatically.
- Treat the machine, local processes and other services on the same host as trusted. Browser cookies are host-scoped, not isolated by TCP port. Keep the one-time pairing link, browser profile and SQLite files private.

## Data handling

The journal records routing metadata, project labels and timing. It excludes prompts, answers and user identifiers. The view covers 30 UTC calendar days. Older records are pruned on the next completed request. Settings and credential records have separate lifetimes.

The in-memory cache holds up to 256 completed responses per process, including their redacted prompts and answers. It separates applications by server-assigned key ID. Restarting clears it. Cache sharing within one application also depends on the client-supplied user ID. Use distinct keys where a trust boundary is needed.

Redaction matches a limited set of email, phone and IBAN patterns. It can miss personal data and is not a compliance guarantee. Use non-sensitive project names. Local inference sends inputs to the configured Ollama service. Ollama and operating-system logging are outside the gateway's controls.

## Reporting a concern

Use GitHub private vulnerability reporting if available, or contact the maintainer privately. Include the affected commit, runtime and a minimal example using invented data. Never put credentials, pairing links, database files or real prompts in a public issue.
