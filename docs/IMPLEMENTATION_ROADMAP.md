# RSE Implementation Roadmap

**Project:** Rahat Security Engine (RSE)  
**Working branch:** `main` (feature work on dedicated branches)  
**Operating mode:** Read-only analysis, synthetic fixtures, evidence-first findings  
**Last verified against GitHub:** 2026-12-28

## Mission

Build a defensive analyzer tailored to Rahat Öyrən's security model. RSE identifies review-worthy weaknesses without executing target code, reading production data, probing networks, modifying the target application, or deploying changes.

## Current verified delivery status

| Gate | Scope | Status | Evidence / remaining boundary |
|---|---|---|---|
| G0 — Repository safety foundation | Explicit scope, safe paths, symlink handling, bounded reads, audit redaction, CI | Complete | Permission and scanner tests; read-only source handling |
| G1 — Python security signals | AST-based Python security checks | Implemented | `RSE-PY-001`–`008`; rule-specific synthetic positive/negative tests |
| G2 — API authorization review | FastAPI route authentication visibility | Implemented, heuristic | `RSE-API-001`; middleware/external policy is not inferred |
| G3 — Tenant, ownership and RBAC review | School/tenant scope, object ownership, role guards | Implemented, heuristic | `RSE-API-002`–`004`; recent IDOR and control-flow regressions in PRs #17–#18 |
| G4 — Authentication lifecycle review | JWT claims, reset/verification expiry, single-use invalidation, weak randomness, rate-limit visibility | Implemented, heuristic | `RSE-AUTH-001`–`006`; visibility is not proof that runtime controls are effective |
| G5 — React/TypeScript review | TypeScript compiler API AST rules and bounded taint analysis | Implemented, deliberately bounded | `RSE-FE-001`–`006`; same-file summaries, recursion exclusions and sanitizer-context limits documented |
| G6 — Reporting and regression | Stable JSON findings and CLI contract | Initial contract complete | PR #20 locks CLI root handling and JSON field/enum serialization; baseline comparison and richer rule metadata remain open |
| G7 — Controlled target integration | Approved, read-only integration design | Not started / approval-gated | No Rahat Öyrən repository access, production data, or target integration in this workstream |

## Recent completed work

- PR #17: strengthened IDOR checks for learning-memory/profile resources and SQLAlchemy `session.get(Model, id)`; kept tenant membership distinct from per-user object ownership.
- PR #18: strengthened inline RBAC control-flow analysis so a role comparison alone or an unrelated nested exception cannot suppress a review finding.
- PR #19: excluded direct recursion, mutual recursion, and wrappers depending on recursive functions from bounded frontend return-taint summaries.
- PR #20: hardened explicit CLI roots and stabilized the finding JSON contract.
- Python source is parsed with the standard-library AST; frontend source is parsed with the TypeScript compiler API. Inspected application code is not imported, executed, bundled, or transpiled and run.
- Security scans (Bandit, Semgrep, npm audit, Gitleaks) currently produce report-only baselines. A successful workflow means the scan jobs completed; it does not mean every reported finding has been triaged or that the tools are enforcing a clean-security gate.

## Immediate execution sequence

1. Keep the full Python and frontend test suites running on pull requests and every push to `main`.
2. Preserve deterministic synthetic positive/negative regression fixtures for every rule; investigate false negatives and false positives before adding broad heuristics.
3. Review and triage the report-only SAST, dependency, and secret-scan artifacts; document accepted findings and only then consider enforcement gates.
4. Extend analysis only where a concrete Rahat Öyrən threat model and a reproducible synthetic fixture justify it. Prioritize object ownership vs tenant scope, authentication lifecycle, and frontend source-to-sink boundaries.
5. Define report baseline/diff semantics and rule metadata only after the finding contract and analysis behavior are stable.
6. Keep controlled target-repository integration blocked until separately approved in writing.

## Non-negotiable boundaries

- Work only in this RSE repository and dedicated feature branches.
- Never modify `azerr-44630/rahat-oyren` from this workflow.
- No production systems, production credentials, real student records, network scans, exploitation, or arbitrary command execution.
- No automatic remediation or deployment.
- Findings are review signals unless evidence and independent validation establish otherwise.
- Do not claim a gate complete solely because CI is green; completion requires documented behavior, negative as well as positive tests, and known limitations.
- Merge PRs into `main` only after explicit project-owner approval and successful validation.
