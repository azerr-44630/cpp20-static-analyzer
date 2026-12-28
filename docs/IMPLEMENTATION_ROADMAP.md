# RSE Implementation Roadmap

**Project:** Rahat Security Engine (RSE)  
**Operating mode:** Defensive, evidence-first engineering; read-only by default  
**Last verified against GitHub:** 2026-12-28

## Mission

Evolve RSE from a source-code security analyzer into a modular defensive security platform that can detect suspicious behavior, understand operational context, explain decisions, coordinate with humans, and eventually perform narrowly scoped reversible responses. The platform must remain safe and predictable when uncertain or compromised.

RSE is not currently a live network IDS/SIEM/WAF controller. Production telemetry and write-capable integrations are not enabled. Work remains within this repository; do not modify `azerr-44630/rahat-oyren` in this workstream.

## Delivery status

| Gate | Scope | Status | Evidence / boundary |
|---|---|---|---|
| G0 | Repository safety foundation | Complete, bounded | Explicit roots, bounded reads, symlink controls, audit redaction; no guarantee against every concurrent filesystem race |
| G1–G4 | Python AST, API authorization, tenant ownership, authentication lifecycle | Implemented, heuristic | Findings require human validation |
| G5 | React/TypeScript AST and bounded taint | Implemented, bounded | Parser-based analysis, source-size/file-count/depth limits; same-file and sanitizer limits documented |
| G6 | Reporting and regression | Initial contract complete | Stable JSON; baseline/diff and rule metadata remain open |
| G7 | C++20 syntax AST | Implemented on main | Tree-sitter parser, bounded reads and regression tests; not semantic/type analysis |
| G8 | Autonomous defense architecture | Design baseline merged | See `AUTONOMOUS_DEFENSE_ARCHITECTURE.md`; no runtime controls |
| G9 | Existing agent/learning safety | Initial blockers remediated | PR #26: review-gated learning, non-destructive migrations, current finding contract, no auto-fix authorization |
| G9.1 | Tool execution and network safety | Foundational controls merged | PR #27: bounded arithmetic parser, public-IP-pinned HTTP, redirect revalidation, normalized allowlist |
| G9.2 | Knowledge integrity and sandbox verdicts | Foundational controls merged | PR #28: approved-fact retrieval, no destructive fact reset, honest review-only sandbox outcomes |
| G9.3 | Model poisoning and prompt privacy | Foundational controls merged | PR #29: reviewed model training, model schema/provenance checks, no implicit external search |
| G9.4 | Frontend scan scope and target validation | Foundational controls merged | PR #30: root symlink checks, strict UTF-8, resource limits, IP/domain validation |
| G10 | Deterministic event + policy core | Initial slice implemented on feature branch; review/CI pending | Versioned event/evidence/decision contracts; deterministic observe-only policy; no response actions |
| G11 | Behavioral anomaly detection | Not started | Shadow mode, robust baselines, labelled evaluation and false-positive budgets |
| G12 | Human review + feedback workflow | Partial foundation | Learning/fact review provenance exists; centralized triage, reviewer roles and reversible feedback workflow remain open |
| G13 | Reversible response simulation | Not started | Current sandbox is a text-only simulator, not an isolated execution environment or response adapter; TTL, idempotency, rollback and kill switch remain open |
| G14 | Read-only integrations and scale | Not started | Public-only bounded HTTP helper exists; WAF/CDN/firewall/SIEM/app-log adapters and load/failure testing remain open |
| G15 | Approved limited live response | Blocked by design gates | Human authorization and least privilege required |

## C++ analyzer scope and limitations

The legacy CppASTAnalyzer used line-oriented regular expressions and was not an AST analyzer. It has been replaced with Tree-sitter C++ syntax-tree traversal. The parser identifies selected `new` expressions and calls to risky C allocation/string APIs while ignoring comments and string literals.

This is syntax analysis, not compiler semantic analysis:
- It does not prove a buffer overflow, ownership leak, use-after-free, or exploitability.
- It does not perform type checking, interprocedural data flow, or control-flow analysis.
- Malformed translation units are skipped rather than analyzed from partial syntax trees.
- Files are bounded to 2 MiB and symlinks are skipped.
- No inspected source is imported, executed, compiled, or modified.
- Automatic fixes remain disabled.

## Immediate execution sequence

1. Complete the remaining entrypoint/integration audit, including any dormant legacy modules and data files.
2. Define typed, versioned event, finding, evidence, decision, and audit schemas.
3. Implement deterministic observe-only policy evaluation and redaction with replayable fixtures.
4. Build robust route/tenant/time-aware baselines and evaluate in shadow mode against benign and labelled malicious data.
5. Extend human triage, reviewed feedback, provenance, and reversible learning into an operator workflow.
6. Build simulated response adapters with explicit scope, TTL, idempotency, rollback, blast-radius limits, and a global kill switch.
7. Add read-only WAF/CDN/firewall/SIEM/application-log integrations and load/failure tests.
8. Consider live response only after every prior gate passes and the owner explicitly authorizes it.

## Non-negotiable safety boundaries

- The owner intentionally keeps this repository public for visibility while reserving reuse rights. Public visibility does not itself grant an open-source license. No open-source license is granted; add a reviewed proprietary/All Rights Reserved license before accepting outside reuse requests.
- Work only in this RSE repository and dedicated feature branches.
- Never modify `azerr-44630/rahat-oyren` from this workflow.
- No production systems, credentials, student records, network scans, exploitation, arbitrary command execution, automatic source fixes, or deployment.
- Telemetry ingestion must be explicitly authorized and privacy-minimized.
- Detectors produce evidence, not actions. A deterministic safety governor must control all actions.
- Default to observe-only; fail closed to observe-only if policy, audit, health, or response verification fails.
- High-impact actions require human approval; account disablement and broad blocks must never be driven by anomaly scores alone.
- Findings and anomaly scores are review signals unless independently validated.
- Confidence cannot increase merely because an example or recommendation was repeated.
- Migrations must preserve data; no automatic destructive schema resets.
- Merge only after relevant CI checks pass and the project owner approves.

## Definition of done

No gate is complete based on a demo or a green unit-test run alone. Each gate needs reproducible tests, threat-model review, documented limitations, measured false-positive/false-negative behavior where applicable, failure-mode evidence, auditability, privacy checks, and operator instructions.

The 70–80% automation target is a later operational metric, not an initial design assumption. Automation percentage must never override safety, precision, or recoverability.
