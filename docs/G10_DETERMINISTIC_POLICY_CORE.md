# G10 — Deterministic event and observe-only policy core

**Status:** Partial implementation. PR #32 added event/evidence/decision contracts and deterministic observe-only policy; PR #33 added bounded batches and replay evaluation; PR #34 added hash-linked audit envelopes; PR #35 hardened schema and iterable boundaries.  
**Version:** Event schema `1.0`; policy `1.0`; audit envelope `1.0`.

## Implemented contract

- `SecurityEvent` is immutable and versioned. Event/source/tenant/asset identifiers are bounded opaque identifiers; tenant and asset references must be pseudonymous.
- Event and batch schema versions are validated. Event timestamps must be timezone-aware. Observation and receipt times are retained independently so clock skew and late arrival are measurable rather than silently normalized away.
- `Evidence` is immutable, bounded, attributable, and tied to exactly one event. It is an observation, not an instruction or verdict.
- Serialization redacts secret-like content using the existing shared audit redactor.
- `EventBatch` bounds event count, iterable consumption, and canonical serialized size; it rejects duplicate event IDs and provides deterministic JSON serialization for replay fixtures.
- Evidence ingestion bounds iterable consumption, item count, and serialized size. Evidence must reference an event in the evaluation scope; duplicate evidence identifiers are rejected.
- `ObserveOnlyPolicy` sorts evidence identifiers and produces a stable decision identifier for replay.
- The policy always returns `mode=observe_only` and `action=none`. Evidence may require human review; it can never authorize a response.

## Audit-chain proposal

- `AuditEnvelope` binds a normalized event, its bounded evidence, and its observe-only decision into a canonical SHA-256 hash record.
- Each envelope includes a sequence number and the preceding record hash. Verification checks sequence continuity, linkage, content hashes, and optionally a separately trusted expected head hash.
- Decision review metadata must agree with the evidence attached to the audit record.
- This is tamper-evidence, not tamper-proof storage. An unkeyed hash chain can be fully recomputed by an attacker who can rewrite the entire log. A trusted head hash must be anchored outside the writable log (for example, in a separately controlled system) to detect full-history replacement.
- No signing key, remote anchor service, immutable storage, or key rotation mechanism is implemented in this slice.

## Explicitly not implemented

- No telemetry collector, network listener, SIEM/WAF/CDN/firewall integration, queue, database, or persistence layer.
- No durable cross-batch deduplication store. Duplicate event IDs are rejected only within one batch.
- No anomaly score, risk probability, model/LLM dependency, automatic block, challenge, account action, or external side effect.
- No claim of production readiness or attack detection accuracy.

## Next G10 work

1. Add property/fuzz tests for malformed inputs, timestamp skew, oversized payloads, duplicate/reordered events, and secret redaction.
2. Define an externally anchored audit-head storage contract and recovery procedure.
3. Add replay fixtures for late arrival, duplicate submissions across batches, and partial evidence.
4. Review the contract against the threat model before marking G10 complete.
