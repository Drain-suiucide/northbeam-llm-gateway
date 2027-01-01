# Northbeam release review

Scope covers the local FastAPI application, browser client, Compose configuration, Python lockfile, Git history and public simulator. This is a defensive code and configuration review with functional checks. It is not a penetration test or a certification for internet exposure.

## Changes verified

| Area | Finding | Resolution |
|---|---|---|
| First launch | Local API was available until first pairing | Protected endpoints now require a session or an allowed key from startup |
| Cache isolation | Application identity was missing from the cache key | Server-assigned key ID separates clients, with a 256-entry process limit |
| Redaction policy | A negative caller flag could suppress the PII routing signal | A matched identifier always sets the signal |
| Browser | Local documentation loaded third-party scripts | Local schema viewer, same-origin scripts, frame denial, host and origin checks, no-store responses |
| Container | Runtime had a writable root filesystem | Non-root user, read-only root, dropped capabilities, no privilege escalation and a dedicated data volume |
| Dependencies | Advisory matches for certifi and pytest | Updated to 2026.11.20 and 9.2.0 respectively. A follow-up pip-audit found no known matches in the 33 locked registry packages |

## Evidence

- 29 tests passed, including five transport subtests. Six deterministic routing fixtures matched. Ruff and mypy passed.
- A clean browser session paired with an isolated gateway, issued and revoked a disposable key and streamed a local Ollama answer. The key could discover models but could not read history. Revocation blocked new requests.
- The deployed simulator returned HTTP 200 without login in Edge and from a Linux container. At 320, 390, 768 and 1440 CSS pixels the browser exercised routing, cache hits, fallback, filtering and settings. Observed requests stayed on the demo host. These checks used one physical computer, not a second phone or an independent network.
- The Windows listeners for the native gateway, Docker publication and Ollama were bound to IPv4 loopback. Compose health and SQLite integrity checks passed.
- A pattern scan of 102 distinct file versions across the eight preceding commits found no matching common token signatures, private keys or database filenames. This scan cannot rule out every kind of sensitive data.

## Limits

The dependency check covered locked Python packages, not every operating system package, model weight or external service. No live attack simulation, load testing or external network scanning was performed. API requests can consume local resources. Keep this service on a trusted host. See [the security model](../SECURITY.md) for credential recovery, retention and residual risks.

References: [OWASP REST Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html) and [Docker port publishing](https://docs.docker.com/engine/network/port-publishing/).
