# RSE Implementation Roadmap

**Project:** Rahat Security Engine (RSE)  
**Working branch:** `main` (feature work on dedicated branches)  
**Operating mode:** Read-only analysis, synthetic fixtures, evidence-first findings  
**Last updated:** 2026-12-12

## Mission

Build a defensive analyzer tailored to Rahat Öyrən's security model. RSE must identify review-worthy weaknesses without executing target code, reading production data, probing networks, modifying the target application, or deploying changes.

## Delivery gates

| Gate | Scope | Status | Exit evidence |
|---|---|---|---|
| G0 — Repository safety foundation | Scope allowlist, path traversal protection, symlink handling, bounded reads, audit redaction, CI | Complete | Unit tests and CI pass |
| G1 — Python security signals | TLS verification, subprocess shell use, likely literal credentials, interpolated SQL, JWT verification, JWT signing keys, credentialed wildcard CORS | Complete | Rule-specific positive and negative tests; implementation split into `rse/rules/` mixins |
| G2 — API authorization review | Identify sensitive FastAPI-style routes without visible local/router-level dependencies | Initial | Informational-only rule; global middleware and external policy are not inferred |
| G3 — Tenant/RBAC review | Build conservative checks and synthetic examples for school scope, ownership, role assignment, and object-level authorization | Initial | `RSE-API-002` reviews ID-only sensitive-record lookups; `RSE-API-003` reviews sensitive writes without visible role/permission guards; synthetic positive/negative tests added |
| G4 — Authentication lifecycle review | Password reset, email verification, JWT expiry/issuer/audience, token invalidation, rate-limit review signals | Initial | `RSE-AUTH-001`/`002` review disabled JWT claims; `003` reviews weak randomness; `004`/`005` review visible expiry and single-use invalidation; `006` reviews visible rate-limit controls; synthetic positive/negative tests added |
| G5 — Frontend review | React/TypeScript AST checks for unsafe HTML rendering, browser credential storage, dynamic code execution, URL credential exposure, console leakage, and initial local taint flows | Initial | Isolated TypeScript compiler API scanner added under `frontend/`; Node 24, TypeScript 5.9.3, lockfile, CLI, and synthetic positive/negative tests added; intra-procedural `RSE-FE-006` source-to-sink tracking is initial; bounded same-file summaries cover uniquely named function declarations with simple parameter-to-return and call-argument-to-parameter flows; cross-file, alias, method, callback, and object-field flows remain out of scope; narrowly recognizes explicit DOMPurify.sanitize calls and const aliases for HTML sinks only |
| G6 — Reporting and regression | Stable JSON report, severity/confidence summaries, baseline comparison, reproducible rule metadata | Planned | Snapshot tests and documented report schema |
| G7 — Controlled integration proposal | Read-only integration design with explicit input scope and no target writes | Blocked by scope gate | Separate written approval before any target-repository access |

## Current implementation

- Python parsing uses the standard-library AST; scanned source is never imported or executed.
- File reads are bounded and use no-follow, descriptor-relative opens where supported.
- Audit JSONL output redacts sensitive fields, including password, passwd, secret, token, API-key, and authorization fields.
- Findings distinguish severity from confidence. The route authorization review rule is informational, not a confirmed vulnerability.
- CI runs deterministic unit tests on Python 3.12.

## Immediate execution sequence

Completed in the current foundation pass:
- Authorization and RBAC boundary tests for visible dependencies, role guards, and tenant-scoped query patterns.
- Authentication lifecycle review signals for token expiry, single-use invalidation, weak token randomness, and sensitive-route rate limiting.
- Async authentication handlers now receive the same weak-randomness review as synchronous handlers; a dedicated negative/positive regression fixture covers this path.
- Current validation: 49 unit tests pass; push and pull-request CI both pass on the current branch head.

Completed in the current modularization pass:
- Split API authorization/tenant/RBAC checks into `rse/rules/api.py`.
- Split authentication lifecycle checks into `rse/rules/auth.py`.
- Split hard-coded secret assignment checks into `rse/rules/secrets.py`.
- Kept scanner entrypoints, rule IDs, finding schema, and read-only behavior unchanged; all 49 Python and 10 frontend tests pass.

Completed in the current frontend pass:
- Added an isolated TypeScript compiler API scanner with a pinned Node 24 runtime line and TypeScript 5.9.3 dependency/lockfile.
- Added initial AST rules RSE-FE-001 through RSE-FE-005 and positive/negative synthetic tests.
- Added bounded, read-only file traversal and a JSON CLI; inspected code is never executed.
- Added Node test execution to CI alongside the Python suite.

Next:
1. Validate bounded same-file function summaries against additional negative fixtures and recursion/ambiguity limits.
2. Add focused tests for CLI explicit-root behavior and report schema stability.
3. Expand report metadata and regression baselines only after taint precision is stable.

## Non-negotiable boundaries

- Work only in this RSE repository and the dedicated feature branch.
- Never modify `azerr-44630/rahat-oyren` from this workflow.
- No production systems, production credentials, real student records, network scans, exploitation, or arbitrary command execution.
- No automatic remediation or deployment.
- Merge PRs into `main` only after explicit project-owner approval and successful validation.
- A finding is a review signal unless its evidence and validation establish otherwise.
