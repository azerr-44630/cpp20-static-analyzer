# RSE Implementation Roadmap

**Project:** Rahat Security Engine (RSE)  
**Operating mode:** Read-only, evidence-first analysis with synthetic fixtures  
**Last verified against GitHub:** 2026-12-28

## Mission

Build a defensive analyzer tailored to Rahat Öyrən's security model. RSE identifies review-worthy weaknesses without executing target code, reading production data, probing networks, modifying the target application, or deploying changes.

## Delivery status

| Gate | Scope | Status | Evidence / boundary |
|---|---|---|---|
| G0 | Repository safety foundation | Complete | Explicit roots, bounded reads, symlink controls, audit redaction |
| G1–G4 | Python AST, API authorization, tenant ownership, authentication lifecycle | Implemented, heuristic | Python/API/AUTH rules; findings require human validation |
| G5 | React/TypeScript AST and bounded taint | Implemented, bounded | TypeScript compiler API; documented same-file and sanitizer limits |
| G6 | Reporting and regression | Initial contract complete | Stable JSON; baseline/diff and rule metadata remain open |
| G7 | C++20 syntax AST | In progress | Tree-sitter C++ parser integrated on feature branch; semantic/type analysis is not implemented |
| G8 | Controlled target integration | Approval-gated | No Rahat Öyrən application access or production data in this workstream |

## C++ analyzer scope and limitations

The legacy CppASTAnalyzer used line-oriented regular expressions and was not an AST analyzer. It is being replaced with Tree-sitter C++ syntax-tree traversal. The parser identifies selected new expressions and calls to risky C allocation/string APIs while ignoring comments and string literals.

This is syntax analysis, not compiler semantic analysis:
- It does not prove a buffer overflow, ownership leak, use-after-free, or exploitability.
- It does not perform type checking, interprocedural data flow, or control-flow analysis.
- Malformed translation units are skipped rather than analyzed from partial syntax trees.
- Files are bounded to 2 MiB and symlinks are skipped.
- No inspected source is imported, executed, compiled, or modified.
- Automatic fixes remain disabled.

## Immediate sequence

1. Establish parser-backed positive/negative C++ fixtures and keep them in CI.
2. Validate the pinned Tree-sitter runtime and C++ grammar versions on Python 3.12 CI.
3. Expand syntax rules for pointer ownership, unsafe casts, integer/buffer boundaries, and lifetime-sensitive constructs only with reproducible fixtures.
4. Add optional compiler diagnostics as a separate, explicitly sandboxed validation stage; do not equate syntax parsing with compilation or type safety.
5. Review report-only SAST/dependency artifacts before enforcing baselines.
6. Define report baseline/diff semantics after finding behavior is stable.

## Non-negotiable boundaries

- Work only in this RSE repository and dedicated feature branches.
- Never modify azerr-44630/rahat-oyren from this workflow.
- No production systems, credentials, student records, network scans, exploitation, arbitrary command execution, auto-fixes, or deployment.
- Findings are review signals unless independent validation establishes otherwise.
- Merge only after all relevant CI checks pass and the project owner approves.
