# ADR 002: Use exact cache before semantic cache

**Status:** Accepted  
**Date:** 2026-09-16

## Context

Semantic cache can return a plausible answer to a similar but materially different question. That is dangerous for policy, finance, and operational requests.

## Decision

The gateway hashes the authenticated client ID, requested and selected models, project, user ID, task, redacted input, inference options, quality floor and PII flag. A single process holds up to 256 entries. A new client key starts a separate cache namespace. Any future semantic cache must be opt-in, domain-scoped, and evaluated for false reuse.

## Consequences

Cache behavior is conservative and reproducible. Hit rate may be lower than an aggressive semantic cache, but correctness remains visible.
