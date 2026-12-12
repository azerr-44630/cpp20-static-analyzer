# React and TypeScript Analysis Design

**Status:** Design only; no frontend parser dependency or runtime rule has been added.

## Parser decision

Use the official TypeScript compiler API (the typescript package) as the parser for .ts, .tsx, .js, and .jsx source when the frontend analyzer is implemented. It provides syntax trees for both TypeScript and JSX without executing application code. Pin the exact package version and commit the lockfile in the dedicated analyzer package at implementation time.

Do not use broad regular expressions as the primary parser. Regex may be used only as a cheap prefilter; every finding must be anchored to AST nodes and source locations.

## Safe processing model

- Parse source text only. Never import, bundle, transpile-and-run, or evaluate inspected application code.
- Reuse the repository allowlist, no-follow file access, size limits, and audit redaction policy.
- Exclude dependency trees, generated bundles, minified assets, build output, environment files, and secrets.
- Treat parse errors as skipped files with a bounded diagnostic; do not crash the scan.
- Findings are review signals. Framework wrappers, sanitizers, CSP, server-side controls, and custom storage abstractions may change the actual risk.

## Initial rule candidates

| Rule | AST evidence | Review focus |
|---|---|---|
| RSE-FE-001 | JSX attribute or DOM assignment that reaches dangerouslySetInnerHTML / innerHTML | Confirm source trust and sanitization; do not assume every use is exploitable |
| RSE-FE-002 | Auth/session token value written to localStorage or sessionStorage | Review XSS exposure, token lifetime, and whether an HttpOnly cookie design is available |
| RSE-FE-003 | Calls to eval, new Function, or string-based timer execution | Trace whether attacker-controlled input can reach dynamic execution |
| RSE-FE-004 | Sensitive token or credential included in URL/query construction or client logs | Check browser history, referrers, telemetry, and log exposure |
| RSE-FE-005 | API error object or raw server response rendered/logged without controlled shaping | Review accidental disclosure of stack traces, internal identifiers, and personal data |

## Test requirements

Each rule must have positive and negative TSX/JSX fixtures, including:
- harmless literal content and sanitized HTML;
- token-like values that are not authentication credentials;
- safe wrappers and approved abstractions;
- comments and ordinary strings that resemble dangerous code;
- syntax errors and oversized files;
- source locations and stable rule identifiers.

## Delivery gate

Frontend implementation begins only after:
1. the parser dependency and supported Node version are pinned;
2. the scanner can parse TS/TSX without executing it;
3. the file scope and exclusion rules are shared with the Python scanner;
4. positive/negative synthetic tests and CI are in place.

No Rahat Öyrən frontend source is scanned as part of this design phase.
