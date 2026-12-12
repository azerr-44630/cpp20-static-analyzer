# RSE Implementation Roadmap

**Project:** Rahat Security Engine (RSE)  
**Working branch:** `security-engine-foundation`  
**Operating mode:** Read-only analysis, synthetic fixtures, evidence-first findings  
**Last updated:** 2026-12-12

## Mission

Build a defensive analyzer tailored to Rahat Öyrən's security model. RSE must identify review-worthy weaknesses without executing target code, reading production data, probing networks, modifying the target application, or deploying changes.

## Delivery gates

| Gate | Scope | Status | Exit evidence |
|---|---|---|---|
| G0 — Repository safety foundation | Scope allowlist, path traversal protection, symlink handling, bounded reads, audit redaction, CI | Complete | Unit tests and CI pass |
| G1 — Python security signals | TLS verification, subprocess shell use, likely literal credentials, interpolated SQL, JWT verification, JWT signing keys, credentialed wildcard CORS | Complete | Rule-specific positive and negative tests |
| G2 — API authorization review | Identify sensitive FastAPI-style routes without visible local/router-level dependencies | Initial | Informational-only rule; global middleware and external policy are not inferred |
| G3 — Tenant/RBAC review | Build conservative checks and synthetic examples for school scope, ownership, role assignment, and object-level authorization | Initial | `RSE-API-002` reviews ID-only sensitive-record lookups; `RSE-API-003` reviews sensitive writes without visible role/permission guards; synthetic positive/negative tests added |
| G4 — Authentication lifecycle review | Password reset, email verification, JWT expiry/issuer/audience, token invalidation, rate-limit review signals | Initial | `RSE-AUTH-001`/`002` review disabled JWT claims; `003` reviews weak randomness; `004`/`005` review visible expiry and single-use invalidation; `006` reviews visible rate-limit controls; synthetic positive/negative tests added |
| G5 — Frontend review | React/TypeScript checks for unsafe HTML rendering, token exposure patterns, insecure browser storage signals, and API error/data leakage | Design | TypeScript compiler API selected as parser; safe-processing model and initial rule candidates documented in `docs/FRONTEND_ANALYSIS_DESIGN.md`; implementation and parser pinning remain pending |
| G6 — Reporting and regression | Stable JSON report, severity/confidence summaries, baseline comparison, reproducible rule metadata | Planned | Snapshot tests and documented report schema |
| G7 — Controlled integration proposal | Read-only integration design with explicit input scope and no target writes | Blocked by scope gate | Separate written approval before any target-repository access |

## Current implementation

- Python parsing uses the standard-library AST; scanned source is never imported or executed.
- File reads are bounded and use no-follow, descriptor-relative opens where supported.
- Audit JSONL output redacts sensitive fields, including password, passwd, secret, token, API-key, and authorization fields.
- Findings distinguish severity from confidence. The route authorization review rule is informational, not a confirmed vulnerability.
- CI runs deterministic unit tests on Python 3.12.

## Immediate execution sequence

1. Finish the authorization-review rule boundary tests, including router-level dependencies and route path variants.
2. Expand synthetic RBAC and tenant-isolation fixtures to cover role checks, update/delete paths, helper aliases, and service-layer authorization; do not use real student or school data.
3. Introduce separate, testable rule modules before the Python scanner grows further.
4. Expand authentication-lifecycle checks with explicit false-positive limits; current rules are review signals, not proof of missing external controls.
5. Implement a TypeScript compiler API-backed parser in an isolated analyzer package, with pinned Node/package versions and no execution of scanned code.
6. Add React/TypeScript AST rules with positive/negative synthetic fixtures.
7. Expand report metadata and regression baselines only after the rule set is stable.

## Non-negotiable boundaries

- Work only in this RSE repository and the dedicated feature branch.
- Never modify `azerr-44630/rahat-oyren` from this workflow.
- No production systems, production credentials, real student records, network scans, exploitation, or arbitrary command execution.
- No automatic remediation or deployment.
- Keep PR #1 open as Draft; do not merge to `main` autonomously.
- A finding is a review signal unless its evidence and validation establish otherwise.
