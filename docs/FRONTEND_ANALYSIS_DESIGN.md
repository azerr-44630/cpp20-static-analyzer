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


## Initial intra-procedural taint prototype

`RSE-FE-006` tracks selected browser/request sources (`location.search`, `location.href`, `event.target.value`, `req.query`, `request.url`) through simple local variable assignments and aliases within one function scope. It reports when such values reach selected HTML, dynamic-code, credential-like storage, or sensitive URL-parameter sinks. It does not perform interprocedural analysis, control-flow/path-sensitive reasoning, destructuring or object-field tracking, framework-specific source discovery, or sanitizer modeling. Findings are low-confidence review signals; a recognized sanitizer is not automatically treated as safe.


## Narrow HTML sanitizer recognition

The taint prototype recognizes only an explicit `DOMPurify.sanitize(value)` call as a sanitizer for HTML sinks. A `const` initialized by that call, and further `const` aliases of that value, are treated as sanitized for `innerHTML` and JSX `dangerouslySetInnerHTML` flow reporting. This recognition is deliberately narrow:
- A generic function named `sanitize` is not trusted.
- Sanitizer recognition suppresses only the `RSE-FE-006` taint-flow signal at HTML sinks; `RSE-FE-001` remains as a review prompt.
- It does not sanitize values for `eval`, `Function`, credential storage, URL parameters, or other contexts.
- It does not validate DOMPurify configuration, hooks, version, or runtime behavior. Human review is still required.
- Reassignment-based aliases and imported/renamed sanitizer bindings are not modeled.


## Bounded same-file interprocedural taint prototype

The current RSE-FE-006 prototype adds conservative summaries for uniquely named local function declarations in the same source file:
- Tainted arguments can seed the corresponding simple identifier parameter when a local call site passes a tainted value.
- A parameter is summarized as return-tainting only when the analyzer can trace it through local aliases to a return expression.
- Summaries and call-site parameter propagation iterate with a fixed bound; function declarations with ambiguous duplicate names and declarations with more than eight parameters are excluded.
- Function aliases, imported functions, methods, callbacks, destructured parameters, object-field flows, and cross-file calls are not modeled.
- Direct recursion, mutual recursion, and wrappers that depend on recursive declarations are excluded from return summaries; no interprocedural taint path is inferred through those functions.
- A function parameter is not considered tainted merely because the function contains a sink; a tainted call argument must reach it.
- Findings remain low-confidence review signals. The analyzer does not execute inspected code or infer runtime dispatch.
