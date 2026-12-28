# Existing Agent and Learning Modules: Safety Audit and Remediation Status

**Review basis:** Static source inspection and regression testing on 2026-12-28.  
**Scope:** Agent loop, experience learner, inference engine, risk decision engine, knowledge graph, rule memory, knowledge retrieval, tool adapters, model training, reasoning router, sandbox simulator, audit logging and frontend scanner.  
**Status:** The original blockers below have been remediated in merged PRs. This does not make the system a production autonomous defense platform.

## Original findings and remediation

| Finding | Remediation | Status |
|---|---|---|
| Confidence increased with repeated examples; legacy `SUCCESS` rows were trusted | Legacy rows move to `PENDING_REVIEW`; only explicitly reviewed successes can be used as examples; repetition no longer creates confidence | Remediated in PR #26 |
| Risk engine could recommend automatic source changes from heuristic scores | Automatic authorization removed; priority is explicitly not a calibrated risk probability; all findings require human review | Remediated in PR #26 |
| Knowledge-graph migration dropped incompatible tables | Incompatible tables are renamed to preserved legacy tables inside a transaction; no automatic table drop | Remediated in PR #26 |
| Agent/inference modules expected stale analyzer fields | Adapters use current Tree-sitter finding contract and map finding types to graph concepts | Remediated in PR #26 |
| Rule memory activated learned rules without review | New and re-proposed rules remain pending; only reviewed/approved rules enter evaluation | Remediated in PR #27 |
| Tool calculator executed arbitrary expressions with `eval` | Replaced with a bounded AST arithmetic evaluator; names, calls, attributes and non-arithmetic syntax are rejected | Remediated in PR #27 |
| HTTP fetch paths could reach private addresses or follow unsafe redirects | Pinned public-IP-only HTTP(S) helper; standard ports, DNS validation, connection pinning, redirect revalidation, size/time limits | Remediated in PR #27 |
| Knowledge facts were trusted without provenance; DPAPI seeding dropped the facts table | Facts are pending by default, retrieval requires reviewer approval, seeding is additive/idempotent | Remediated in PR #28 |
| Syntax errors and heuristic non-matches were labeled clean; simulation erased findings | Results now distinguish review/no-pattern-match/informational states; simulation never clears findings and never executes code | Remediated in PR #28 |
| Model trained automatically and accepted unreviewed corpora/legacy weights | Training requires reviewer/source evidence; legacy weights without provenance are rejected; model JSON is bounded and validated | Remediated in PR #29 |
| Generic prompts were sent to external web search | Generic prompts stay local; external search requires an explicit search request | Remediated in PR #29 |
| License marker and audit log were symlink/secret-exposure risks | Symlink checks, private marker/log files, and common credential redaction added | Remediated in PR #29 |
| Frontend scanner accepted symlink roots and had weak resource bounds | Root-path symlink rejection, strict UTF-8, file/byte/depth limits, bounded direct analysis | Remediated in PR #30 |

## Current boundaries

- The risk engine emits human-review decisions, not automatic containment.
- The priority field is an ordering aid, not a calibrated probability.
- The knowledge graph contains curated review hints; it does not establish exploitability.
- Knowledge facts and learned rules remain inactive until explicit review provenance is recorded.
- The public-only HTTP helper is a bounded GET client, not a WAF/CDN/firewall integration.
- The bundled MicroLLM is a small token-transition model, not a transformer or general-purpose LLM.
- The sandbox simulator does not execute untrusted code and is not an OS/container isolation boundary.
- The C++ analyzer performs syntax-tree checks, not compiler-semantic, type, ownership, or interprocedural analysis.
- The frontend analyzer is bounded and heuristic; skipped or unsupported syntax must not be interpreted as clean.
- No live response adapter, production telemetry, firewall rule mutation, account blocking, or deployment is enabled.

## Remaining work

1. Define typed, versioned event, finding, evidence, decision and audit contracts.
2. Build a deterministic policy governor independent of any model.
3. Implement observe-only anomaly detection with route/tenant/time-aware baselines and labelled evaluation.
4. Measure false positives, false negatives, alert volume and detection delay.
5. Build human triage, review roles, evidence provenance and reversible feedback.
6. Implement simulated response adapters with TTL, idempotency, blast-radius caps, postcondition checks, rollback and kill switch.
7. Add read-only integrations and failure/load tests before considering any write capability.

Until those gates pass, experimental agent and learning modules are not trusted autonomous security controls.
