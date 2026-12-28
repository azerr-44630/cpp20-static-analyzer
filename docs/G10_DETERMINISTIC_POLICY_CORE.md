# G10 — Deterministic event and observe-only policy core

**Status:** Initial contract slice implemented on a feature branch; CI and review pending.  
**Version:** Event schema `1.0`; policy `1.0`.

## Implemented contract

- `SecurityEvent` is immutable and versioned. Event/source/tenant/asset identifiers are bounded opaque identifiers; tenant and asset references must be pseudonymous.
- Event timestamps must be timezone-aware. Both observation and receipt times are retained so clock skew can be measured rather than silently normalized away.
- `Evidence` is immutable, bounded, attributable, and tied to exactly one event. It is an observation, not an instruction or verdict.
- Serialization redacts secret-like content using the existing shared audit redactor.
- `ObserveOnlyPolicy` sorts evidence identifiers, rejects duplicate identifiers and cross-event evidence, and produces a stable decision identifier for replay.
- The policy always returns `mode=observe_only` and `action=none`. Evidence may require human review; it can never authorize a response.

## Explicitly not implemented

- No telemetry collector, network listener, SIEM/WAF/CDN/firewall integration, queue, database, or persistence layer.
- No anomaly score, risk probability, model/LLM dependency, automatic block, challenge, account action, or external side effect.
- No claim of production readiness or attack detection accuracy.

## Next G10 work

1. Add bounded batch ingestion and replay fixture format.
2. Add event integrity/provenance and duplicate-event handling semantics.
3. Define a versioned audit envelope and tamper-evidence strategy.
4. Add property/fuzz tests for malformed inputs, timestamp skew, oversized payloads, duplicate/reordered events, and secret redaction.
5. Review the contract against the threat model before marking G10 complete.
