# Rahat Security Engine — Threat Model

**Status:** Initial baseline  
**Scope:** `azerr-44630/rahat-oyren` defensive security review, implemented from this separate repository  
**Engine repository:** `azerr-44630/cpp20-static-analyzer`  
**Default operating mode:** Read-only; evidence-driven; human-reviewed  
**Version:** 1.0

## 1. Purpose

Rahat Security Engine (RSE) is a repository-scoped defensive analysis project for identifying security weaknesses relevant to Rahat Öyrən. It is not a general-purpose autonomous agent, penetration-testing platform, network scanner, exploitation framework, or production remediation system.

RSE must produce reproducible findings with evidence, impact, confidence, and validation guidance. It must not make changes to the Rahat Öyrən application repository or production systems unless a separately approved, narrowly scoped workflow is introduced later.

## 2. Product and architecture context

Rahat Öyrən is an education platform built around a FastAPI backend, PostgreSQL, SQLAlchemy/Alembic, and a React frontend. Its security model includes schools/tenants, directors, teachers, students, assignments, submissions, and results.

Relevant policy assumptions:

- The platform complements, and does not replace, official education systems.
- Public registration is student-only; teacher accounts are provisioned through authorized school/admin workflows.
- A director is restricted to their own school.
- Teachers are restricted to explicitly authorized classes and learning records.
- Students may access only their own permitted records and shared learning material.
- Student data is minimized. National ID numbers, home addresses, and health data are not required platform data.
- No public teacher ranking or exposure of private student records is permitted.

These assumptions must be checked against the current application code and tests before being treated as verified implementation facts.

## 3. Security objectives

1. Prevent cross-school and cross-user access to private records.
2. Enforce authorization on the server for every protected operation.
3. Protect credentials, JWT signing material, reset tokens, and verification tokens.
4. Minimize collection, retention, logging, and exposure of student data.
5. Prevent common web/API, database, dependency, and configuration vulnerabilities.
6. Preserve trustworthy, tamper-evident-enough operational audit evidence without logging secrets or student content unnecessarily.
7. Keep RSE itself constrained, inspectable, and unable to silently alter application code or production state.

## 4. Assets

| Asset | Security concern |
|---|---|
| Student identity and profile data | Privacy, unauthorized disclosure |
| School, class, and membership relationships | Tenant isolation and privilege boundaries |
| Assignments, submissions, grades, and progress | Confidentiality and integrity |
| Password hashes and authentication credentials | Account compromise |
| JWT signing secrets and session tokens | Impersonation and session compromise |
| Email verification and password-reset tokens | Account takeover |
| Roles and permission assignments | Privilege escalation |
| Database, backups, and migrations | Bulk disclosure, corruption, recovery |
| Audit and security logs | Evidence integrity and sensitive-data leakage |
| Source code, CI workflows, dependencies, deployment configuration | Supply-chain and deployment compromise |
| RSE rules, reports, and generated artifacts | Analyzer integrity and false assurance |

## 5. Trust boundaries

- **TB-1 Public internet to application:** untrusted requests, automated abuse, malformed input.
- **TB-2 User to API:** authenticated identity is not equivalent to authorization for a requested object.
- **TB-3 School/tenant boundary:** one school's users and records must not be visible to another school.
- **TB-4 Frontend to backend:** client-side hiding or route guards are not security controls.
- **TB-5 Application to database:** query construction, database credentials, access scope, and migration privileges.
- **TB-6 Development/CI to production:** build artifacts, secrets, deployment permissions, and dependency provenance.
- **TB-7 RSE to target repository:** analyzer input is untrusted; RSE has no implicit authority to write to the target.
- **TB-8 Logs and backups:** operational copies can expose data even when the primary application is protected.

## 6. Threat scenarios

| ID | Threat | Potential impact | Required control / review |
|---|---|---|---|
| RSE-TH-001 | IDOR/BOLA: user changes an object identifier in an API request | Unauthorized access or modification of another user's record | Verify ownership and authorization server-side for every object operation |
| RSE-TH-002 | Director accesses another school's data | Cross-tenant disclosure or modification | Derive school scope from trusted server-side membership; enforce it in every query and mutation |
| RSE-TH-003 | Teacher accesses an unassigned class or student | Disclosure or alteration of learning records | Check explicit class/assignment scope on every relevant endpoint |
| RSE-TH-004 | Weak, missing, or exposed JWT signing secret | Token forgery and account impersonation | Require strong production secret from secret storage; never commit or log it; validate signature, expiry, and claims |
| RSE-TH-005 | Password-reset or email-verification flow can be abused | Account takeover or account-state manipulation | High-entropy single-use tokens, expiry, purpose binding, rate limits, safe responses, and invalidation after use |
| RSE-TH-006 | User-controlled role or school fields are trusted during registration/update | Privilege escalation or tenant reassignment | Allowlist writable fields; assign privileged roles and memberships only through authorized server workflows |
| RSE-TH-007 | SQL injection or unsafe dynamic query construction | Data disclosure, modification, or database compromise | Parameterized ORM/query usage; review raw SQL and dynamic identifiers |
| RSE-TH-008 | Stored or reflected XSS in user-generated content | Session abuse, data exposure, or malicious actions | Context-aware output encoding, safe rendering, input constraints, and appropriate browser protections |
| RSE-TH-009 | Insecure CORS or token storage/session handling | Cross-origin abuse or token theft | Explicit origin allowlist; secure cookie/session design or documented token storage protections |
| RSE-TH-010 | Sensitive data appears in API responses, logs, exports, or errors | Privacy breach and unnecessary data retention | Response schemas, redaction, minimal logging, safe error handling, export authorization |
| RSE-TH-011 | Vulnerable or compromised dependency/build action | Application compromise or malicious release | Dependency inventory, version review, lockfiles, trusted CI actions, and update validation |
| RSE-TH-012 | Missing rate limits or abuse controls on authentication endpoints | Brute force, enumeration, denial of service | Rate limits, generic responses, monitoring, and proportionate abuse controls |
| RSE-TH-013 | Audit records are incomplete, forgeable, or contain secrets | Weak incident investigation or secondary data leak | Structured events, restricted write access, integrity protections, and redaction |
| RSE-TH-014 | Database backups or development fixtures expose real student data | Bulk privacy breach | Encrypted and access-controlled backups; synthetic test data; defined retention and deletion |

## 7. Mandatory authorization model

Authorization must be deny-by-default and enforced by the backend.

- Authentication establishes who is making the request; it does not establish access to every object.
- Every protected read, create, update, delete, export, and bulk operation must validate role, tenant, object ownership, and action scope as applicable.
- A director may administer only their own school and its authorized records.
- A teacher may access only assigned classes and permitted learning records.
- A student may access only their own private records and explicitly shared learning resources.
- Role, school, class membership, and ownership must not be trusted merely because they were supplied by the browser.
- Public registration must not permit self-assignment of teacher, director, or administrator privileges.
- Tests must include negative cases across users, roles, and school boundaries.

## 8. Data protection requirements

- Collect only data needed for the educational purpose.
- Do not introduce national ID numbers, home addresses, health data, or other unnecessary sensitive fields.
- Do not place passwords, tokens, signing secrets, or full student submissions in logs.
- Use synthetic fixtures for analyzer and regression tests.
- Restrict exports and bulk operations with the same authorization rules as ordinary API access.
- Define retention and deletion behavior before introducing new personal-data stores.
- Treat backups, debug output, traces, and analytics as potential copies of personal data.

## 9. RSE operating permissions and safety boundaries

RSE must follow these constraints:

1. Read-only by default.
2. Analyze only explicitly configured repository paths and approved source inputs.
   - Source reads reject symlink traversal and enforce regular-file and size checks at read time; descriptor-relative no-follow opens are used where supported.
3. Do not scan public or private networks, enumerate hosts, or probe production services.
4. Do not perform OSINT, credential discovery, exploitation, or arbitrary web fetching as part of the core analyzer.
5. Do not execute untrusted repository scripts, build hooks, or binaries automatically.
6. Do not read environment secrets or attempt to extract credentials.
7. Do not modify target repositories, open deployment workflows, or deploy fixes automatically.
8. Do not ingest production student records; use synthetic or safely redacted fixtures.
9. Do not claim a vulnerability is confirmed without reproducible evidence.
10. Keep analyzer permissions, inputs, and outputs auditable.

Legacy generic scanning and web/OSINT capabilities are out of scope for the RSE baseline. In particular, any network-scanning path must remain disabled and must not bypass the allowlist or authorization controls.

## 10. Unified finding format

Every finding should use a consistent structure:

- `id`: stable rule/finding identifier
- `title`: concise issue description
- `severity`: Critical, High, Medium, Low, or Informational
- `confidence`: evidence-based confidence, not model fluency
- `category`: authentication, authorization, tenant isolation, input handling, data exposure, dependency, configuration, logging, or analyzer safety
- `location`: repository-relative file and line/range when available
- `evidence`: minimal relevant code/configuration excerpt or test result
- `impact`: realistic consequence
- `preconditions`: conditions required for the issue to be exploitable
- `recommendation`: actionable defensive remediation
- `validation`: test or review needed to verify the issue and the fix
- `status`: New, Confirmed, False Positive, Accepted Risk, or Resolved

A finding without evidence must be labeled as a hypothesis or review note, not a confirmed vulnerability.

## 11. Risk and confidence

Severity and confidence are separate dimensions.

- Severity reflects potential impact and exposure.
- Confidence reflects the strength and completeness of evidence.
- Heuristic scores must not be presented as proof.
- A high score must not trigger automatic code modification.
- Findings involving student data, cross-tenant access, authentication, or privilege escalation receive priority for manual review.
- False positives and accepted risks must retain their rationale and validation history.

## 12. Validation and regression

- Prefer deterministic static checks and isolated tests.
- Use synthetic users, schools, classes, and records to test authorization boundaries.
- Include both positive and negative authorization cases.
- Verify that tests fail before a fix and pass after a fix where practical.
- Do not test against production accounts or real student records.
- Do not infer runtime exploitability from a source-code pattern alone.
- Record tool versions, rule versions, inputs, and execution outcomes for reproducibility.

## 13. Delivery gates

RSE should progress through these gates:

1. **Foundation:** repository inventory, documented scope, safe defaults, and threat model.
2. **Core controls:** permission model, path allowlist, input validation, safe file handling, and structured audit events.
3. **Unified analyzer:** deterministic parsers/checks and a stable finding schema.
4. **Rahat Öyrən checks:** authentication, authorization/RBAC, tenant isolation, API, database, frontend, dependencies, and configuration.
5. **Regression:** synthetic fixtures and tests for every high-priority rule.
6. **Reporting:** evidence-backed reports with severity, confidence, and remediation guidance.
7. **Integration proposal:** separately reviewed read-only integration; no production access or automatic remediation.

No gate is complete solely because files or rules have been created. Completion requires tests and observable evidence.

## 14. Implemented Python API checks

The current AST analyzer includes the following conservative signals:

- `RSE-PY-001`–`RSE-PY-004`: TLS verification, subprocess shell usage, likely hard-coded credentials, and interpolated SQL at recognized database execution calls.
- `RSE-PY-005`: explicit `verify_signature=False` inside recognized JWT decode options.
- `RSE-PY-006`: `CORSMiddleware` configured with a literal wildcard origin and `allow_credentials=True`.
- `RSE-PY-007`: a literal key passed as the key argument to a recognized JWT encode/signing call. Decode-side public keys are not flagged by this rule.
- `RSE-API-001`: informational review signal for selected sensitive route paths with no visible `Depends`/`Security` declaration or recognized `APIRouter`-level dependency. Global middleware and external authorization layers are not inferred, so this is not a vulnerability confirmation.
- `RSE-API-002`: low-severity review signal for selected sensitive FastAPI-style routes that perform an ID-oriented lookup of `Student`, `Submission`, `Grade`, or `Assignment` without a visible tenant predicate or recognized tenant-scope helper in the same function. A separate service layer, middleware, or wrapper may enforce the boundary; the rule does not infer those controls and does not confirm IDOR.
- `RSE-API-003`: low-severity review signal for selected sensitive write routes (`POST`, `PUT`, `PATCH`, `DELETE`) without a visible role/permission helper, role comparison, or recognized router-level role dependency. Authentication-only dependencies do not satisfy this check. External policy layers and service-level guards are not inferred.
- `RSE-AUTH-001`: high-severity signal when a recognized JWT decode call explicitly sets `verify_exp=False`.
- `RSE-AUTH-002`: medium-severity signal when a recognized JWT decode call explicitly sets `verify_aud=False` or `verify_iss=False`. Separate claim-validation layers are not inferred.
- `RSE-AUTH-003`: medium-severity signal when a function named for reset/verification uses Python's `random` module. The analyzer cannot prove that the generated value is actually a security token; the result requires review.

These checks are syntax-based signals, not complete semantic analysis. They may miss aliases, dynamically assembled configuration, wrapper functions, and framework-specific abstractions. They do not establish whether a route is reachable or whether a decoded token is trusted. Every result requires contextual review.

## 14. Assumptions and open questions

- The architecture and policy context above are planning inputs and must be revalidated against the current Rahat Öyrən repository.
- Exact endpoint authorization coverage is not established by this threat model.
- Deployment topology, production secret storage, backup controls, email provider behavior, and monitoring configuration require separate verification.
- Any future write-capable integration requires a new explicit scope, approval, and audit trail.

## 15. Baseline decision

RSE is a Rahat Öyrən-specific, repository-scoped, read-only-by-default defensive analyzer. Its first security priority is server-side authorization and school/tenant isolation, followed by authentication/session security and prevention of sensitive-data exposure. Automated fixes, network scanning, production access, and autonomous deployment are excluded from this baseline.
