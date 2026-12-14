# RSE SAST Baseline — 2026-12-14

## Scope and evidence

This baseline was produced by the first successful `RSE Security Scans` run on branch `security/sast-secrets-scanning` (commit `775b6bc80cf5cb23d81cc1591c757bcb08c2c59b`).

- Bandit: 14 findings in report-only mode.
- Semgrep (`p/python`, `p/secrets`): 2 findings in report-only mode.
- Gitleaks: 0 SARIF results on the full-history checkout used by the workflow.
- npm audit: 0 known vulnerabilities in the locked frontend dependency tree.
- pip-audit: not run; this repository has no Python dependency manifest or lockfile.

These are tool observations, not 16 confirmed vulnerabilities. The reports are retained as workflow artifacts for 14 days. The Gitleaks SARIF artifact reported zero results.

## Bandit triage

| Rule | Location | Initial severity | Triage |
|---|---|---:|---|
| B307 — eval | `brain/tool_manager.py:31` | Medium | **Review required.** `eval(param)` is a dynamic code-execution sink. The current `main.py` entrypoint is the read-only RSE CLI; the legacy reasoning engine uses `ToolManager` for URL cleanup, and no call to `execute_tool("calculator", ...)` was established in this pass. Do not treat this as confirmed remotely exploitable without tracing callers and trust boundaries. Prefer a safe arithmetic AST evaluator if the calculator tool is reactivated. |
| B701 — Jinja autoescape | `skills/code_generator.py:25` | High | **Contextual false-positive candidate.** The generator writes Python source files (`.py`), not browser HTML. HTML autoescaping would corrupt generated source. Separately review template trust, template-name validation, and output-path construction before treating the module as safe. |
| B310 — URL open | `brain/online_engine.py:14` | Medium | **Likely false-positive candidate.** The request URL is constructed from a fixed HTTPS DuckDuckGo endpoint; the finding is not evidence that an attacker controls the URL scheme. |
| B404 — subprocess import | `brain/tool_manager.py:6` | Low | **Not a vulnerability by itself.** Bandit reports the import; no subprocess invocation was identified in the inspected module. |
| B311 — pseudo-random generator | Conversation and Micro-LLM modules | Low | **Contextual review.** Observed use is for response selection/sampling, not password, session, reset, or verification tokens. Do not use this randomness for security tokens. |
| B110 — try/except/pass | `core/micro_llm.py:149` | Low | **Hardening candidate.** Silent failure can hide model-load errors; use safe structured logging or an explicit degraded-state signal without exposing sensitive data. |
| B105/B106 — hard-coded password strings | `tests/test_audit.py` | Low | **Test-fixture false positives.** Values are deliberate synthetic redaction test inputs, not credentials. |

## Semgrep triage

| Rule | Location | Triage |
|---|---|---|
| Insecure HTTP request | `brain/tool_manager.py:180` | **Likely false positive.** The matched `http://` text is removed from an input string before a request that uses an `https://` URL; the match is not the transport scheme of the request. |
| Jinja autoescape disabled | `skills/code_generator.py:25` | **Contextual false-positive candidate.** The template output is Python source, not HTML. Review whether templates and template variables are trusted; do not enable HTML escaping blindly for source-code generation. |

## Secret and dependency checks

- Gitleaks returned zero findings in the scanned repository history. This does not inspect GitHub server-side reflogs or external copies/forks.
- npm audit returned zero vulnerabilities for the current locked frontend dependency tree (one direct dependency in the lockfile).
- Python package SCA is not yet covered. Add a real, maintained Python dependency manifest and lockfile before enabling `pip-audit`; do not invent an empty dependency set.

## Actions

1. Keep Bandit and Semgrep report-only until findings are triaged and a stable baseline is agreed.
2. Add a regression rule for dynamic `eval`/`exec` sinks in RSE; require data-flow review before marking exploitability confirmed.
3. If the legacy calculator is brought back into an active execution path, replace `eval` with a narrowly scoped arithmetic parser and test it.
4. Review the legacy code generator's template-name and output-path handling independently of the Semgrep autoescape alert.
5. Add Python SCA when the project has a proper lockfile.
6. Promote high-confidence, well-tested rules to blocking CI gates in a later change.

## Limitations

This baseline scans the analyzer repository, not a live Rahat Öyrən deployment. It is not a DAST test, penetration test, complete Git reflog audit, or proof that the application is secure. All heuristic findings require manual validation.
