# RSE Service Contract v1 (Proposal)

**Status:** Proposed; not implemented or deployed.  
**Version:** `1.0.0`  
**Purpose:** Define a narrow, authenticated, read-only interface for a future Rahat Öyrən backend integration.

This document is a design contract only. The current analyzer is a local CLI. No HTTP server, route, token authentication, job store, or deployment is provided by this repository today.

## 1. Security boundary

- The service analyzes only an explicitly supplied source snapshot. It never clones arbitrary URLs, fetches remote repositories, scans networks, or executes repository code.
- The backend must obtain the snapshot from an approved repository integration. A user-supplied URL is not an acceptable source of authority.
- V1 accepts only Python `.py` and `.pyi` source files. Reject symlinks at snapshot collection time, path traversal, absolute paths, duplicate normalized paths, secret files, and files outside the allowlist. Frontend TypeScript analysis remains a separate future integration step.
- No student profiles, learning memory, assignments, submissions, grades, production database records, or user uploads are permitted.
- No write-back, patch generation, auto-fix, deployment, or production access.
- The service runs in an isolated worker with no outbound network access and resource limits. It must not execute scanned code.
- Findings are static-analysis signals requiring human review, not proof of exploitability.

## 2. Transport and authentication

- HTTPS only outside local development.
- Authenticate every request with `Authorization: Bearer <service-token>`. Tokens are service credentials, not user credentials.
- Never put credentials in URLs, query strings, request bodies, logs, or error messages.
- Enforce request-body limits before parsing. Reject oversized bodies with `413`.
- Apply per-token rate limits and bounded worker concurrency.
- Require an `Idempotency-Key` on job creation. Repeated submissions with the same key and same authenticated principal return the original job; a different payload with the same key returns `409`.
- Return a request correlation identifier. Audit principal, action, timestamp, job ID, source revision, and outcome; do not audit file contents or tokens.

## 3. API proposal

These routes are proposed and do not exist yet.

### Create a job

`POST /v1/analysis-jobs`

Headers:
- `Authorization: Bearer <token>`
- `Content-Type: application/json`
- `Idempotency-Key: <opaque-client-generated-value>`

Body: see `schemas/analysis-job-request.v1.schema.json`.

Limits:
- Maximum 500 files.
- Maximum 1 MiB per file.
- Maximum 5 MiB aggregate UTF-8 content.
- Only UTF-8 Python source text; reject NUL bytes and invalid UTF-8.
- Each path must be repository-relative and normalized using POSIX separators.
- Reject empty snapshots.

Success: `202 Accepted`, response follows `schemas/analysis-job-response.v1.schema.json` with `status: queued`.

### Read job status/result

`GET /v1/analysis-jobs/{job_id}`

The caller may read only jobs created by its service principal. Return `404` for unknown and unauthorized job IDs to avoid disclosing job existence.

A queued/running job returns status and timestamps, with no partial findings. A completed job returns a stable report object. Failed jobs return a machine-readable error code without stack traces, local paths, secrets, or source excerpts.

## 4. Job lifecycle

Allowed transitions:

`queued -> running -> completed`

or

`queued -> failed`, `running -> failed`.

Terminal states are immutable. Jobs have a bounded retention period (proposed: 30 days); deletion/retention must be configurable and documented before deployment. No indefinite source snapshot retention. Prefer deleting source content immediately after analysis and retaining only the report metadata/findings for the approved retention period.

## 5. Finding contract

Each finding must contain:
- stable `id` and `rule_version`;
- concise `title`;
- `severity`: `critical|high|medium|low|informational`;
- `confidence`: numeric score from `0.0` to `1.0`, preserving the current analyzer model;
- `category`;
- repository-relative `location.path` and optional line range;
- minimal `evidence` excerpt (bounded, no secrets);
- `impact`, `preconditions`, `recommendation`, and `validation`;
- `status`: `new` for findings emitted by the current scanner;

A heuristic result must never be labeled a confirmed vulnerability by default. A missing result means only that no enabled rule emitted a finding; it is not proof that the code is secure.


## 5.1 Mapping from the current analyzer model

V1 analysis is Python-only; the existing TypeScript analyzer is not invoked by this service contract. Frontend analysis requires a separately reviewed service-worker integration.\n\nThe current `Finding` model is not identical to the wire schema. The service adapter must normalize it explicitly; it must not silently serialize internal dataclasses as the public API:

- Map internal severity values `Critical`, `High`, `Medium`, `Low`, and `Informational` to wire values `critical`, `high`, `medium`, `low`, and `informational`.
- Preserve the numeric confidence score in the inclusive range `0.0–1.0`; do not convert it to an invented confidence band.
- Parse the current `path:line` location string into `location.path` and `location.start_line`. Omit `end_line` unless a rule provides one.
- Map the current `New` finding status to wire status `new`. Do not expose internal review-state values as API values until their workflow semantics are defined.
- Populate `rule_version` from a maintained rule registry/version map. If no version is available, fail report construction rather than inventing one.

For queued/running jobs, `findings` is an empty array and `error` is null. For completed jobs, `error` is null. For failed jobs, `findings` is an empty array and `error` is a stable error object.

## 6. Errors

Use stable error codes: `invalid_request`, `unauthorized`, `forbidden`, `payload_too_large`, `rate_limited`, `conflict`, `job_not_found`, `analysis_failed`, `temporarily_unavailable`.

Responses must not include stack traces, environment variables, tokens, absolute filesystem paths, or full source files.

## 7. Versioning and compatibility

- The URL major version is `/v1`.
- Additive optional response fields are compatible within v1.
- Removing/renaming fields or changing semantics requires a new major version.
- Every report records analyzer version, rule-set version, schema version, source revision, and completion time.
- Unknown request fields are rejected to avoid ambiguous interpretation.

## 8. Required tests before implementation approval

1. Missing/invalid/expired credentials are rejected.
2. Unauthorized callers cannot read another principal's jobs.
3. Idempotency behavior is deterministic.
4. Oversized body, file count, file size, and aggregate size are rejected.
5. Absolute paths, traversal, backslashes, duplicate normalized paths, NUL bytes, invalid UTF-8, disallowed extensions, and secret filenames are rejected.
6. No network access and no scanned-code execution are possible in the worker.
7. Job state transitions and retention are tested.
8. Findings conform to the versioned schema and evidence is bounded/redacted.
9. Error responses contain no stack traces, secrets, or local paths.
10. Synthetic fixtures only; no Rahat production or student data.

## 9. Implementation decision gate

This proposal does not authorize enabling `RSE_ENABLED`. Before implementation:
1. Review this contract against the actual repository snapshot acquisition method and deployment environment.
2. Implement and test the service in an isolated worker.
3. Add authentication, authorization, rate limits, audit events, retention, and schema validation.
4. Add a backend client and platform-admin-only workflow using a stub service first.
5. Run staging tests with a synthetic repository.
6. Keep the feature disabled until a separate release decision.

