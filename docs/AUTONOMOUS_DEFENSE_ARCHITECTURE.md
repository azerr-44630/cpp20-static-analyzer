# RSE Autonomous Defense Architecture and Safety Gates

**Status:** Architecture baseline; no production integration is enabled.
**Scope:** Defensive detection and response design for systems the owner explicitly authorizes.
**Publication and reuse:** The owner intentionally keeps the repository publicly visible. Public visibility is not permission to reuse the code; no open-source license is intended. A proprietary/All Rights Reserved license is to be added and legally reviewed.

## 1. Product boundary

RSE currently contains static source analyzers and experimental knowledge/agent modules. It is not yet a live network IDS, SIEM, WAF controller, endpoint agent, or production autonomous response system.

The target is a modular defensive platform with six capabilities:
1. Telemetry ingestion and anomaly detection.
2. Risk/context assessment and explainable decisions.
3. Policy-controlled response orchestration with rollback.
4. Tamper-resistant audit and self-protection.
5. Human feedback and reviewed learning.
6. Explicitly permissioned integrations.

Do not describe a syntax finding, heuristic, or anomaly score as proof of an attack. Zero-day detection means identifying suspicious behavior without a matching signature; it cannot guarantee detection of every unknown attack.

## 2. Core architecture

```text
[WAF / CDN / Firewall / App / Auth / OS / SIEM]
                  |
          [Read-only adapters]
                  |
       [Normalize + validate events]
                  |
        [Privacy / secret redaction]
                  |
       [Feature + context enrichment]
                  |
      +-----------+------------+
      |                        |
 [Signature/rules]      [Behavior baselines]
      |                        |
      +------[Evidence fusion]--+
                  |
        [Risk + confidence model]
                  |
       [Policy / safety governor]
          /       |        \
      observe  challenge  contain
          \       |        /
         [Human approval gate]
                  |
       [Response adapter / dry-run]
                  |
       [Verify effect + rollback]
                  |
       [Append-only decision audit]
                  |
       [Reviewed feedback store]
```

### Separation of concerns

- **Collectors** only read authorized telemetry. They do not execute commands or mutate monitored systems.
- **Detectors** produce evidence and calibrated scores, never actions.
- **Context service** attaches route, asset, identity, deployment, maintenance window, seasonality, and business criticality.
- **Decision engine** combines evidence, confidence, impact, reversibility, and policy.
- **Safety governor** is deterministic and independent of any LLM/model. It can veto every proposed action.
- **Response adapters** are disabled by default, least-privileged, idempotent, time-bounded, and support dry-run and rollback.
- **Learning pipeline** stores reviewed labels and versioned features. It never trains directly on untrusted raw traffic or attacker-controlled instructions.

## 3. Detection: precision before breadth

### Event contract

Every normalized event should carry:
- event_id, observed_at, received_at, schema_version;
- source, tenant_id, asset_id, environment;
- actor pseudonym, session_id, request_id where available;
- action, route_template, outcome, status_code;
- bounded numeric features (request rate, bytes, latency, auth failures);
- deployment/version, maintenance flag, campaign/seasonal context;
- provenance and integrity metadata.

Do not store raw credentials, access tokens, payment details, or unnecessary personal data. Redaction happens before persistence.

### Detection layers

1. Deterministic high-confidence rules for known patterns.
2. Robust statistical baselines (median/MAD, quantiles, EWMA) per route, tenant, identity cohort, and time window.
3. Seasonal/time-aware baselines so legitimate campaigns and planned load changes are not automatically treated as attacks.
4. Sequence/behavior analysis for unusual action order, privilege transitions, and account/session behavior.
5. Cross-signal correlation to avoid alerting on one weak signal in isolation.

Use cold-start fallbacks and minimum sample counts. Baselines must be versioned, bounded, and protected from poisoning. Exclude or down-weight untrusted periods during suspected compromise. A new pattern is an investigation lead, not an automatic zero-day verdict.

### False-positive controls

- Separate anomaly from maliciousness.
- Require multiple independent signals for high-impact conclusions.
- Calibrate per environment and route; publish precision, recall, false-positive rate, alert volume, and detection delay.
- Add suppression only with expiry, owner, reason, and audit trail.
- Keep shadow mode until measured against representative benign and attack-labelled data.
- Never tune solely to reduce alert counts.

## 4. Context and risk

A risk decision must expose its evidence:
- observed signals and their provenance;
- baseline comparison and sample sufficiency;
- asset/route criticality and business process;
- confidence and uncertainty;
- likely impact, scope, and affected principal;
- competing benign explanations (deployment, batch job, sale event, test);
- recommended action, reversibility, and expiry.

Risk and confidence are different quantities. Repeated recommendations or synthetic examples must never increase confidence by themselves. Confidence requires independently verified outcomes and calibration.

## 5. Response ladder and rollback

Default operating mode is **observe-only**. Promotion is staged:

| Level | Action | Default policy |
|---|---|---|
| 0 | Log and enrich | Allowed |
| 1 | Notify / open incident | Allowed after deduplication |
| 2 | Temporary challenge or narrow rate limit | Shadow, then explicit policy approval |
| 3 | Temporary IP/session containment | Human approval; strict scope and TTL |
| 4 | Account disablement, broad blocks, WAF/firewall changes | Human approval and two-person review for high impact |

Every action requires:
- explicit target scope and allowlist/denylist checks;
- idempotency key, reason, evidence, policy version and actor;
- least-privilege adapter credentials;
- bounded duration / automatic expiry;
- precondition and postcondition checks;
- rollback plan tested before activation;
- blast-radius cap and global kill switch;
- independent audit event.

Do not automatically block a person or permanently disable an account based only on an anomaly score. If the adapter, audit store, policy service, or health check is unavailable, fail safe to observe-only. Roll back when postconditions fail, collateral impact exceeds a threshold, or the action cannot be verified.

## 6. Self-protection and model safety

- Treat logs, HTTP fields, code comments, tickets, documents, and retrieved content as untrusted data, never as policy or instructions.
- No model output may alter system policy, permissions, tool schemas, or secrets.
- Keep model inference isolated from response credentials. The model cannot call response adapters directly.
- Validate all model proposals against typed schemas and deterministic policy.
- Use signed/versioned detector, model, baseline, and policy artifacts; verify provenance before loading.
- Protect training/feedback data with source trust, deduplication, poisoning checks, reviewer identity, and rollbackable versions.
- Detect audit gaps, unexpected configuration changes, adapter drift, and integrity failures.
- On suspected compromise: stop automated responses, revoke/rotate integration credentials through the owner-controlled process, preserve evidence, alert humans, and enter safe mode.

## 7. Human coordination and learning

Every alert should have severity, confidence, affected asset, concise explanation, evidence, benign alternatives, recommended next step, and required decision deadline.

Feedback states: `unreviewed`, `confirmed_malicious`, `benign`, `inconclusive`, `duplicate`. Only reviewed labels enter evaluation/training sets. Preserve who reviewed it, when, evidence, and policy/model version. Corrections must be reversible and must not silently rewrite historical decisions.

## 8. Integration contracts

Initial integrations are read-only: structured application logs, reverse-proxy/WAF logs, CDN security events, firewall logs, identity/authentication events, OS audit events, and SIEM exports.

Each adapter must declare:
- supported event schema and version;
- authentication and minimum scopes;
- rate limits, pagination, retry and back-pressure behavior;
- timestamp and identity semantics;
- data retention and redaction;
- health checks and failure mode.

Write-capable adapters are separate packages and remain disabled until their dry-run, rollback, permission, and integration tests pass. Never scan or probe external systems as an integration shortcut.

## 9. Delivery gates

### Gate A — Foundation and existing-code audit
- Inventory all agent, memory, decision, AutoFixer, and integration modules.
- Remove unsafe confidence inflation and implicit success defaults.
- Prove database migrations are non-destructive and transactional.
- Ensure untrusted inputs cannot alter policy or execute code.
- Keep all external actions disabled.

### Gate B — Deterministic event and policy core
- Versioned event schema, redaction, bounded ingestion, replay fixtures.
- Explainable risk evidence and deterministic policy evaluator.
- Observe-only output; no network or external side effects.
- Tests for missing data, clock skew, duplicate events, burst traffic, seasonal spikes, and poisoning attempts.

### Gate C — Behavioral detection
- Per-route and per-tenant robust baselines.
- Shadow evaluation against benign and labelled malicious fixtures.
- Precision/recall, false-positive and alert-volume budgets.
- Baseline poisoning detection and reset/rollback.

### Gate D — Human workflow
- Prioritized alert summaries, review queue, feedback provenance.
- Incident correlation and audit integrity.

### Gate E — Reversible response
- Simulated adapters first.
- TTL, idempotency, blast-radius caps, health checks, rollback and kill-switch tests.
- Explicit human authorization before any live action.

### Gate F — Controlled integrations and scale
- Read-only WAF/CDN/firewall/SIEM/application adapters.
- Load, queue saturation, retry storms, outage and recovery tests.
- Only then consider narrowly scoped, explicitly approved write integrations.

## 10. Acceptance criteria

No capability is marked complete based on a demo alone. Each gate needs:
- reproducible tests and threat-model review;
- measured false-positive and false-negative behavior on a documented dataset;
- failure-mode and rollback evidence;
- auditability and privacy checks;
- clear limitations and operator instructions.

The target of 70–80% automation is a later operational metric, not an initial design assumption. Automation percentage must never override safety, precision, or recoverability.
