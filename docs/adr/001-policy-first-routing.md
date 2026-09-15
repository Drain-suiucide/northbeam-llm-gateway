# ADR 001: Make policy part of routing, not a post-processing filter

**Status:** Accepted  
**Date:** 2026-09-16

## Context

A provider choice made before PII and residency checks can leak sensitive data. A cost optimizer that ignores quality can reduce spend while silently degrading product behavior.

## Decision

Inspect task type, quality floor, PII, and residency before selecting a model. The policy engine emits a reason and trace with every request. PII forces EU routing and redaction before provider execution.

## Consequences

Privacy and routing are testable in one contract. The policy engine is more opinionated than a generic proxy, but that is the product value of this layer.
