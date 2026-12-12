# React and TypeScript Analysis

**Status:** Initial AST-backed implementation added; review rules remain intentionally conservative.

## Parser and runtime

- Parser: official TypeScript compiler API, pinned to exact package version `5.9.3`.
- Runtime: Node.js 24 LTS line, constrained in `frontend/package.json` to `>=24 <25`.
- Dependency lock: `frontend/package-lock.json`; CI uses `npm ci`.
- The frontend analyzer is isolated under `frontend/`; it does not import or execute inspected application code.

## Safe processing model

- Parse source text only with the TypeScript compiler API.
- Supported source extensions: `.ts`, `.tsx`, `.js`, and `.jsx`.
- Skip dependency trees, hidden directories, generated output, symlinks, unsupported extensions, and files larger than 1 MiB.
- Open candidate files with no-follow semantics where supported, verify regular-file type and enforce a bounded read.
- Parse errors are reported as skipped files, not crashes.
- No network access, package installation from inspected repositories, bundling, transpile-and-run, or auto-fix is performed by the scanner.
- Findings are low-confidence review signals, not proof of exploitability. Sanitizers, CSP, wrappers, and custom abstractions may affect actual risk.

## Implemented rules

| Rule | AST evidence | Review focus |
|---|---|---|
| RSE-FE-001 | JSX `dangerouslySetInnerHTML` or direct DOM `innerHTML` assignment | Trace source trust and sanitization |
| RSE-FE-002 | Credential-like key passed to `localStorage.setItem` or `sessionStorage.setItem` | Review XSS exposure, token lifetime, and HttpOnly-cookie alternatives |
| RSE-FE-003 | Calls to `eval` or construction using `new Function` | Trace whether untrusted input reaches dynamic execution |
| RSE-FE-004 | Credential-like key passed to a recognized URLSearchParams `set` call | Prevent credentials in URLs |
| RSE-FE-005 | Credential-like identifier passed directly to a `console` call | Review log and telemetry disclosure |

The initial implementation intentionally avoids claiming that every storage write or HTML injection is exploitable. It does not yet perform interprocedural taint analysis or prove that a value is an authentication credential.

## Tests

Synthetic positive and negative tests cover each initial rule, ordinary safe storage, text rendering, comments/strings that resemble dangerous code, and malformed source. CI runs these tests with Node 24 and the pinned compiler package.

## Usage

From the repository root:

```bash
cd frontend
npm ci
npm test
npm run scan -- /path/to/approved/source
```

The scan command emits JSON findings and skipped-file diagnostics. Only explicitly supplied directories are scanned; the Rahat Öyrən application repository is not accessed by this workflow.
