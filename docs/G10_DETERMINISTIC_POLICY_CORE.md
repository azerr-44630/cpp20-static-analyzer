# G10 — Deterministic event and observe-only policy core

**Status:** Partial implementation; initial core merged in PR #32; bounded batch/replay slice is under review in PR #33.  
**Version:** Event schema `1.0`; policy `1.0`.

## Implemented contract

- `SecurityEvent` is immutable and versioned. Event/source/tenant/asset identifiers are bounded opaque identifiers; tenant and asset references must be pseudonymous.
- Event timestamps must be timezone-aware. Both observation and receipt times are retained so clock skew can be measured rather than silently normalized away.
- `Evidence` is immutable, bounded, attributable, and tied to exactly one event. It is an observation, not an instruction or verdict.
- Serialization redacts secret-like content using the existing shared audit redactor.
- `EventBatch` bounds event count and canonical serialized size, rejects duplicate event IDs, and provides deterministic JSON serialization for replay fixtures.
- Evidence ingestion is bounded by item count and serialized size. Evidence must reference an event in the evaluation scope; duplicate evidence identifiers are rejected.
- `ObserveOnlyPolicy` sorts evidence identifiers and produces a stable decision identifier for replay.
- The policy always returns `mode=observe_only` and `action=none`. Evidence may require human review; it can never authorize a response.

## Explicitly not implemented

- No telemetry collector, network listener, SIEM/WAF/CDN/firewall integration, queue, database, or persistence layer.
- No durable cross-batch deduplication store. Duplicate event IDs are rejected only within one batch.
- No anomaly score, risk probability, model/LLM dependency, automatic block, challenge, account action, or external side effect.
- No claim of production readiness or attack detection accuracy.

## Next G10 work

1. Define a versioned audit envelope and tamper-evidence strategy.
2. Add property/fuzz tests for malformed inputs, timestamp skew, oversized payloads, duplicate/reordered events, and secret redaction.
3. Add replay fixtures that cover clock skew, late arrival, duplicate submissions across batches, and partial evidence.
4. Review the contract against the threat model before marking G10 complete.
