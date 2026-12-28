# Rahat Security Engine (RSE)

RSE is a read-only, evidence-driven security analysis foundation intended for defensive review of Rahat Öyrən source code.

See [the implementation roadmap](docs/IMPLEMENTATION_ROADMAP.md) for delivery gates and the next execution sequence. The [frontend analysis design](docs/FRONTEND_ANALYSIS_DESIGN.md) documents the React/TypeScript parser and review rules.

## License and reuse

The repository is publicly visible for inspection, but public visibility is not a grant of permission to reuse the software. No open-source license is granted by this repository. Unless the copyright holder gives prior written permission, copying, modifying, redistributing, sublicensing, or commercial use of the project code is not authorized. GitHub's platform terms still apply to platform functionality such as displaying and forking public repositories. A dedicated proprietary license should be added after legal review. The existing `LICENSE_AGREEMENT.txt` is an acceptable-use notice, not a software copyright license.

## Safety model

- Explicit local repository root; no implicit target discovery.
- CLI requires an existing directory supplied by the caller and rejects a symlink root.
- Read-only source inspection only.
- Path traversal and symlink inputs are rejected.
- Source reads use no-follow file descriptors and descriptor-relative traversal where the platform supports it; file type and size are rechecked before reading.
- Environment secrets, databases, dependency trees, and build outputs are excluded.
- No network scanning, exploitation, arbitrary command execution, automatic fixes, or deployment.
- Findings are heuristic review signals, not proof of exploitability.

## Run

```bash
python -m rse.cli /path/to/approved/repository --json
```

Optional audit log:

```bash
python -m rse.cli /path/to/approved/repository --audit-log ./logs/rse-audit.jsonl
```

## JSON report contract

The `--json` output is an array of finding objects. Stable field names, order, and enum serialization are covered by `tests/test_models.py`; see `docs/REPORT_SCHEMA.md`.

## Tests

```bash
python -m unittest discover -s tests -v
```

## Initial checks

- `RSE-PY-001`: TLS verification disabled (`verify=False`).
- `RSE-PY-002`: subprocess shell usage (`shell=True`).
- `RSE-PY-003`: possible hard-coded credential assignment.
- `RSE-PY-004`: possible SQL built using f-string interpolation.
- `RSE-PY-005`: JWT signature verification explicitly disabled in recognized decode calls.
- `RSE-PY-006`: wildcard CORS origins combined with credentialed requests.
- `RSE-PY-007`: literal JWT signing key passed directly to a recognized encode call.
- `RSE-PY-008`: direct `eval()` or `exec()` call that may execute untrusted Python source; findings require data-flow validation.
- `RSE-API-001`: informational review signal for sensitive FastAPI routes without a visible local or router-level authorization dependency.
- `RSE-API-002`: low-confidence review signal for ID-only lookups of sensitive records without a visible school/tenant scope or recognized scope helper.
- `RSE-API-003`: low-confidence review signal for sensitive write routes without a visible role/permission guard.
- `RSE-API-004`: low-confidence review signal for ID-based learning-memory/profile lookups without visible user/owner scope; organization or school membership alone is not object ownership.
- `RSE-AUTH-001`: JWT decode explicitly disables expiration verification.
- `RSE-AUTH-002`: JWT decode explicitly disables issuer or audience verification.
- `RSE-AUTH-003`: reset/verification-token context uses Python's non-cryptographic `random` module.
- `RSE-AUTH-004`: low-confidence review signal when a password-reset/email-verification handler has no visible expiry check.
- `RSE-AUTH-005`: low-confidence review signal when a password-reset/email-verification handler has no visible single-use invalidation.
- `RSE-AUTH-006`: informational review signal when a login/reset/verification route has no visible rate-limit control.

Python checks use the standard-library AST parser; scanned modules are never imported or executed. Rule implementations are separated into `rse/rules/api.py`, `rse/rules/auth.py`, and `rse/rules/secrets.py`, while shared parsing and reporting stay in `rse/scanner.py`. Multiline calls are analyzed, while comments and ordinary string literals are not treated as executable syntax.

These checks are intentionally conservative and require human validation. The scanner does not execute inspected code.

## React and TypeScript analyzer

The isolated frontend analyzer uses the TypeScript compiler API and never executes inspected source:

```bash
cd frontend
npm ci
npm test
npm run scan -- /path/to/approved/source
```

It currently emits low-confidence review signals for dangerous HTML sinks, credential-like browser storage, dynamic code execution, credential-like URL parameters, sensitive console logging, and selected local source-to-sink flows (`RSE-FE-006`), including bounded same-file function parameter and return summaries. The taint prototype narrowly recognizes explicit `DOMPurify.sanitize()` calls for HTML sinks only; it does not treat arbitrary sanitizer-named functions as safe. See `docs/FRONTEND_ANALYSIS_DESIGN.md` for scope and limitations.
