# ADR 003: Build a thin policy layer, not a provider gateway from scratch

**Status:** Accepted  
**Date:** 2026-09-16

## Context

Provider compatibility, streaming, retries, and API normalization are expensive to reproduce. Mature open-source gateways already solve much of that surface.

## Decision

Keep the portfolio implementation focused on policy: task routing, PII/residency, cascade decisions, budgets, cache semantics, and cost-quality evidence. A production deployment should sit beside or extend a proven provider gateway.

## Consequences

The design demonstrates platform judgment instead of reinventing commodity transport code. The local demo remains small, deterministic, and easy to test.
