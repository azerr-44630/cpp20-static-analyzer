# Existing Agent and Learning Modules: Initial Safety Audit

**Review basis:** Static source inspection of `agent_loop.py`, `experience_learner.py`, `inference_engine.py`, `risk_decision_engine.py`, and `knowledge_graph.py` on 2026-12-28.
**Status:** Findings are preliminary code-review evidence, not proof of runtime exploitation. These modules must not control production security actions.

## Stop-the-line findings

### 1. Confidence is not evidence-calibrated
`experience_learner.py` raises confidence as a function of the number of stored examples (`0.70 + count * 0.05`) up to 0.99. Repetition does not prove correctness, independence, or generalization. The learner also treats the legacy default status `SUCCESS` as successful experience. This can make confidence look high without independent validation.

**Required correction:** confidence must come from a calibrated evaluation set with reviewed labels, sample sufficiency, and uncertainty bounds. Unknown outcomes must remain unknown; no default-success labels.

### 2. Decision engine can recommend automatic source changes
`risk_decision_engine.py` emits `AUTO_FIX_RECOMMENDED` from a simple rule score and a confidence value derived from whether a prior recommendation exists. That is not a safe authorization model and is unrelated to live-attack containment.

**Required correction:** recommendations and permissions must be separate. Keep all write actions disabled. A deterministic policy governor must veto actions unless scope, evidence, authorization, expiry, rollback, and health checks all pass.

### 3. Knowledge graph migration may destroy existing data
`knowledge_graph.py` drops `agent_knowledge` and `knowledge_links` when their columns differ from the expected schema. A schema mismatch should not cause destructive table deletion.

**Required correction:** versioned, transactional, backup-aware migrations; never drop user data automatically. Add migration tests for old, partial, and unexpected schemas.

### 4. Agent module API drift
`agent_loop.py` expects legacy analyzer methods and finding keys, while the parser-backed analyzer has a different interface. `inference_engine.py` and `risk_decision_engine.py` also assume legacy finding shapes. This indicates these agent paths may not be compatible with the current analyzer.

**Required correction:** define a typed, versioned finding contract and add end-to-end tests before reconnecting these modules.

### 5. Risk scores are arbitrary heuristics
The current risk engine uses fixed values (70/40) and graph-edge counts as multipliers. These values are not empirically calibrated, do not model business context, and may overstate certainty.

**Required correction:** represent severity, confidence, impact, and data sufficiency separately. Explain each factor and test calibration against labelled fixtures.

## Required audit and remediation order

1. Inventory every agent, AutoFixer, memory, model, tool, and integration entry point.
2. Identify all filesystem, database, subprocess, network, and external API side effects.
3. Add regression tests proving read-only behavior and no automatic execution or writes.
4. Replace confidence inflation and success-by-default semantics.
5. Replace destructive schema-reset logic with safe migrations.
6. Reconcile the analyzer finding schema and retire stale entry points.
7. Add typed event, evidence, decision, and audit contracts.
8. Only then implement anomaly detection and response simulation.

Until these gates pass, experimental learning and decision modules remain isolated demonstrations. They are not trusted autonomous security controls.
