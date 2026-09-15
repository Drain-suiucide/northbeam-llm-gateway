# Gateway cost-quality evaluation

The deterministic regression set validates economy routing, EU residency, and cascade fallback.

| Case | Expected | Actual | Result |
|---|---|---|---|
| classify-01 | swift-eu | swift-eu / EU | PASS |
| classify-02 | swift-eu | swift-eu / EU | PASS |
| extract-pii-03 | EU | atlas-eu / EU | PASS |
| answer-04 | atlas-eu | atlas-eu / EU | PASS |
| summarize-05 | swift-eu | swift-eu / EU | PASS |
| failure-06 | atlas-eu | atlas-eu / EU | PASS |

**Route contract match:** 6/6 (100%)

## Portfolio boundary

The demo reports configured pricing and estimated cost. A production report should join these traces with real project evals, quality scores, provider invoices, p95 latency, and cache hit distributions before claiming savings.
