# RSE CI Security Scanning

## Scope

The `RSE Security Scans` workflow adds automated, read-only checks for the analyzer repository:

- Bandit: Python security linting.
- Semgrep: Python security and secrets rules.
- Gitleaks: secret patterns across the checked-out Git history.
- npm audit: advisories affecting the locked frontend dependency tree.
- Dependabot: weekly update proposals for GitHub Actions and frontend npm packages.

The workflow does not execute scanned Python source, contact Rahat Öyrən production endpoints, modify application data, or deploy anything.

## Baseline/report-only behavior

Bandit and npm audit are intentionally report-only during initial adoption. Semgrep produces a report without being configured as a blocking gate. Gitleaks remains a failing check when it detects a credential pattern; any finding must be triaged without copying secret values into issues, logs, or chat.

Reports are uploaded as workflow artifacts for 14 days. A clean tool exit is not proof that the repository is free of vulnerabilities: rules have coverage limits and findings require human validation.

## Dependency coverage limitation

The current repository has a locked npm dependency manifest under `frontend/`, but no Python dependency manifest or lockfile at the repository root. Therefore this workflow does not run `pip-audit` against an invented or empty Python dependency set. Add a maintained Python dependency manifest and lock strategy before enabling Python SCA as a release gate.

## Rollout

1. Collect initial reports and triage existing findings.
2. Establish an approved baseline and document accepted false positives.
3. Add rule-specific tests and promote selected high-confidence checks to blocking status.
4. Add Python dependency auditing once a real dependency lockfile exists.
5. Pin third-party GitHub Actions to verified full commit SHAs as a separate hardening task; Dependabot is configured to propose updates.

## Operational safety

- Never paste detected secret values into PR comments or reports.
- If a real credential is confirmed exposed, rotate it through its owner-managed secret system and invalidate affected sessions/tokens as appropriate.
- Do not rotate production keys merely because a scanner emitted an unverified pattern.
- Gitleaks history coverage depends on the checkout and repository history available to the workflow; GitHub server-side reflogs are not exposed by the normal repository API.


See [the first SAST baseline and triage](SAST_BASELINE_2026-12-14.md) for the initial Bandit, Semgrep, Gitleaks, and npm audit results.
