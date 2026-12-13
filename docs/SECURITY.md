# Security model

This document describes the controls that exist in the code, how they are
tested, and which risks remain. It deliberately avoids claiming controls that
are not implemented.

---

## 1. Trust boundaries

- **Browser:** untrusted. The SPA holds a bearer token in `localStorage`; it
  renders only what the API returns and never decides permissions.
- **API:** the only authority for authentication, authorisation, tenancy,
  approval and redaction.
- **Agent runtime:** can call only the registered allowlisted tools. It cannot
  open arbitrary URLs or execute shell commands.
- **Database:** holds credentials hashes, tenant data, approvals, executions and
  audit records. Not published to the host in the Compose stack.
- **External services:** Gemini and optional GitHub, reached over TLS with
  server-side credentials.

## 2. Authentication

| Control | Implementation |
|---|---|
| Password storage | PBKDF2-HMAC-SHA256 with per-password salt and high iteration count (`backend/app/security.py`) |
| Session | Signed JWT with expiry, user id, role and `token_version` |
| Revocation | Password change, role change, status change and logout increment `token_version`; existing tokens stop validating |
| Session list | Users can list and revoke individual sessions |
| Rate limiting | Login and investigation creation are rate limited |
| Registration | Public registration can only create a `customer`; join code binds the organisation |

Tokens are sent in the `Authorization` header. The SSE stream authenticates the
same way; the token is never embedded in a URL or query string.

## 3. Authorisation and tenancy

- Permissions are a server-owned set per role (`backend/app/security.py`), and
  every router uses `require(permission)` or `require_role(...)`.
- The five roles are `customer`, `admin`, `responder`, `approver`, `vendor`.
- Every list, detail, event stream, report, conversation, notification,
  approval, attachment and billing response is scoped to the caller's
  organisation, ownership or vendor assignment.
- Cross-tenant access returns `404`, not `403`, to avoid confirming existence.
- Vendor users see only assigned work and permitted knowledge.
- Job titles are **not** roles. A title change creates a request; only an
  administrator of the same tenant can approve it, and approval revokes the
  user's sessions.

Coverage: `test_enterprise_isolation.py` (11 tests) and
`test_job_titles_and_roles.py` (7 tests) exercise cross-tenant and escalation
attempts.

## 4. Approval and separation of duties

- State-changing tools require an approval; the gate is server-side.
- Risk matrix: low/medium -> admin, approver, responder; high -> admin,
  approver; critical -> admin.
- The approver must be a **different user** from the requester, in the same
  organisation, with the required permission.
- The decision must echo the approval's parameter hash; a mismatch is `409`.
- Write actions are single-attempt and idempotent; a duplicate delivery cannot
  repeat the side effect.
- Execution verification is independent of the tool's own claim.

## 5. Tool and network safety

- Tools are registered explicitly; there is no generic "fetch this URL" tool.
- `check_service_health` accepts only allowlisted hosts
  (`ALLOWLISTED_HOSTS`, default `httpbin.org`, `api.github.com`,
  `status.github.com`, `example.com`).
- Private, loopback and link-local targets are blocked; redirects are not
  followed blindly.
- Timeouts and typed parameters bound every call.
- Live network access can be disabled entirely (`ENABLE_LIVE_NETWORK=false`).
- GitHub write actions use the demo adapter unless a real token/repo is
  configured; the adapter returns `verified: false` and is labelled in the UI.

## 6. Output safety and hallucination control

- Claims are verified against retrieved evidence and tool output before they
  reach the report; unsupported claims are removed.
- Every citation id must exist; citation validity is measured.
- Structured output is schema-validated before persistence.
- Provider errors, quota exhaustion and fallback are surfaced as `degraded`
  events and mode labels rather than hidden.
- The UI never upgrades an unverified execution to "resolved".

## 7. Secrets and data handling

- `backend/.env` is git-ignored and was never committed. It holds the Gemini key
  and the application secret.
- The Gemini key is not written to logs, API responses or the frontend bundle.
  `/api/settings` returns configuration without secrets.
- Tool responses and errors are redacted before persistence/display.
- The database is not published on a host port; it is reachable only on the
  Compose network.
- Screenshots and documentation contain only demo data and demo credentials.

## 8. Web hardening

- Security headers are applied by the FastAPI middleware.
- CORS is restricted by `ALLOWED_ORIGINS`.
- The SPA is same-origin; the API is not a public CORS-open service.
- Inputs are validated by Pydantic; SQLAlchemy parameterises queries.
- React escapes rendered content; the app does not use `dangerouslySetInnerHTML`
  for model output.
- Unknown SPA routes render an in-app 404; unknown API routes return a real 404.

## 9. Audit

Security-relevant actions write an immutable-style `AuditLog` row with actor,
action, target, IP and user agent, plus a `WorkflowEvent` for the case timeline.
The audit page supports filtering and CSV export. Approvals record who decided,
when, the note and the parameter hash.

## 10. Dependency and supply-chain posture

- `npm audit --omit=dev`: **0 vulnerabilities** in production dependencies.
- `npm audit` (including dev/test tooling): **0 vulnerabilities**. Release 6.1.0
  upgraded Vitest 2 → 5 and Vite 6 → 8, removing the six advisories previously
  reported in Vitest/Vite/esbuild/tinypool.
- Python dependencies are pinned in `backend/requirements.txt`; the image is
  built from `python:3.13-slim` and runs as a non-root user (uid 10001).
- No container registry push or public deployment was performed.

## 11. Known limitations

| Limitation | Impact | Mitigation / next step |
|---|---|---|
| No MFA | Password-only sign-in | Add TOTP/WebAuthn for privileged roles |
| Demo credentials are seeded | Anyone with host access can sign in; production seeding is now refused unless explicitly opted in | `SEED_DEMO_USERS=false` for real deployments; rotate `DEMO_PASSWORD`; leave `ALLOW_DEMO_SEEDING_IN_PRODUCTION` false |
| JWT in `localStorage` | XSS would expose the token | Strict CSP, short expiry, no third-party scripts; consider HttpOnly cookies |
| No external WAF / TLS terminator | The local stack is HTTP on 8002 | Terminate TLS and add a WAF before public exposure |
| Dev-tool advisories | None in 6.1.0 | `npm audit` reports 0 after the Vite 8 / Vitest 5 upgrade |
| Single application worker | In-process workflow pool | Horizontal scaling needs a shared queue/checkpointer |

## 12. Reporting a vulnerability

Do not open a public issue with exploit details. Contact the maintainer listed
in the repository profile with a description, reproduction and impact. This is a
demonstration project; no bug bounty is offered.
