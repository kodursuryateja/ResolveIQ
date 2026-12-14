# API reference

ResolveIQ exposes a JSON API under `/api`. The running container also serves the
compiled SPA on the same origin and interactive OpenAPI at `/api/docs`
(Swagger) and `/api/redoc`.

- Base URL (host): `http://127.0.0.1:8002/api`
- Content type: `application/json` (report downloads may return Markdown)
- Auth: `Authorization: Bearer <access_token>`
- Version: `6.1.5`

All data is scoped to the authenticated user's organisation. Cross-tenant reads
return `404`, not `403`, so resource existence is not leaked.

---

## 1. Authentication

### `POST /auth/login`

```json
{ "email": "admin@resolveiq.demo", "password": "ResolveIQ!2026" }
```

Returns `access_token`, `token_type`, expiry and a `user` object (id, name,
email, role, organisation, job title, status). A session row is created and the
token carries the user's current `token_version`.

### `POST /auth/register`

Creates a **customer** account only. Body: full name, email, password, join code
and job title id. A job title is a *requested* role, not an access grant. The
response is a normal session inside the organisation matching the join code.

### Other auth endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/auth/me` | Current user and permissions |
| GET | `/auth/profile` | Full profile |
| PATCH | `/auth/profile` | Update name/job title |
| POST | `/auth/password` | Change password (revokes other sessions) |
| POST | `/auth/logout` | Revoke the current session |
| GET | `/auth/sessions` | List active sessions |
| DELETE | `/auth/sessions/{session_id}` | Revoke one session |
| GET | `/auth/activity` | Recent account activity |
| GET | `/auth/job-titles` | Grouped, searchable catalogue |
| GET | `/auth/demo-accounts` | Labelled demo credentials |

## 2. Investigations

| Method | Path | Purpose |
|---|---|---|
| GET | `/investigations` | List visible requests (filters: status, severity, q, limit, offset) |
| POST | `/investigations` | Create and start an investigation |
| GET | `/investigations/{id}` | Detail, report summary, counters |
| GET | `/investigations/{id}/events` | SSE stream of persisted `WorkflowEvent` rows |
| GET | `/investigations/{id}/timeline` | Full timeline, approval, execution, transitions |
| GET | `/investigations/{id}/report` | Structured report |
| GET | `/investigations/{id}/messages` | Tenant-scoped conversation |
| POST | `/investigations/{id}/messages` | Add an operator message |
| GET | `/investigations/{id}/transitions` | Service-request lifecycle history |
| POST | `/investigations/{id}/transition` | Move lifecycle state (RBAC checked) |
| POST | `/investigations/{id}/assign` | Assign owner/vendor |
| POST | `/investigations/{id}/cancel` | Cancel; invalidates pending approval |
| POST | `/investigations/{id}/clarify` | Answer a clarification and resume |
| POST | `/investigations/{id}/resume` | Resume a paused graph |

### Create request

```json
{
  "request": "Checkout API returns intermittent 503 responses. Investigate and recommend a safe remediation.",
  "business_context": "Mobile checkout is 60% of revenue.",
  "affected_services": ["api-gateway"]
}
```

`201` returns the investigation, including `id`, `incident_key`, `status`,
`thread_id`, `mode` and timestamps. Processing continues asynchronously.

### Timeline shape (abridged)

```json
{
  "investigation": { "id": "...", "status": "awaiting_approval", "mode": "live" },
  "events": [
    { "seq": 1, "type": "node_start", "agent": "Interpretation Agent", "title": "..." },
    { "seq": 9, "type": "retrieval", "title": "Retrieved 5 knowledge chunks" },
    { "seq": 14, "type": "degraded", "title": "Provider quota exhausted; deterministic fallback" }
  ],
  "approval": {
    "id": "...", "action_type": "recheck_service_health", "risk": "low",
    "params_hash": "8c2abda9870a...", "status": "pending", "can_decide": false
  },
  "execution": null,
  "tool_invocations": [ { "tool_name": "check_service_health", "status": "success" } ]
}
```

SSE events are replayed from the database by sequence number, so reconnect does
not lose progress. The browser authenticates the stream with a bearer header
during the fetch; the token is never placed in the URL.

## 3. Assistant

| Method | Path | Purpose |
|---|---|---|
| GET | `/assistant` | Role-aware greeting, mode disclosure, permission-filtered context and role-specific suggestions/examples |
| POST | `/assistant/chat` | Ask a question; answers only from records the caller may read |

```json
{ "message": "Which approvals are waiting for my decision?" }
```

The reply includes `reply`, `mode` (`live` or `deterministic`), follow-up
`suggestions` and in-app `links`. The assistant is **read-only**: it cannot
approve, assign, execute or mutate anything. Without a Gemini key it answers
from the same permission-filtered snapshot with a deterministic response and
says so.

## 4. Approvals

| Method | Path | Purpose |
|---|---|---|
| GET | `/approvals` | Queue (default pending, filters by status/risk) with requester, request id, submission time, responder and proposed action |
| GET | `/approvals/{id}` | One approval with exact parameters and authorised requester identity |
| GET | `/approvals/{id}/history` | Immutable decision plus execution/verification outcome |
| POST | `/approvals/{id}/decision` | `approve`, `reject` or `request_changes`; writes requester notifications in the same transaction |

```json
{
  "decision": "approve",
  "note": "Evidence reviewed; rollback is documented.",
  "expected_params_hash": "8c2abda9870a..."
}
```

Rules: permission, risk matrix, same tenant, **different user from the
requester**, matching parameter hash, not already decided. Reject/request-changes
never execute the tool. See [HUMAN_APPROVAL.md](HUMAN_APPROVAL.md).

## 5. Knowledge

| Method | Path | Purpose |
|---|---|---|
| GET | `/knowledge/documents` | List corpus documents |
| POST | `/knowledge/documents` | Create a document (admin/responder) |
| GET | `/knowledge/documents/{id}` | Document detail |
| DELETE | `/knowledge/documents/{id}` | Delete |
| POST | `/knowledge/documents/{id}/reindex` | Re-embed into Chroma |
| POST | `/knowledge/search` | Semantic search (tenant scoped) |
| GET | `/knowledge/stats` | Counts and backend status |
| POST | `/knowledge/reseed` | Restore the labelled demo corpus (admin) |

## 6. Evaluation

| Method | Path | Purpose |
|---|---|---|
| GET | `/evaluations/dataset` | Dataset version and cases |
| POST | `/evaluations/run` | Start a run (`include_workflow`, `categories`) |
| GET | `/evaluations/runs` | Run history |
| GET | `/evaluations/runs/{run_id}` | Results and aggregate metrics |
| GET | `/evaluations/latest` | Most recent run |

Metrics are `null` when the denominator is zero; the UI renders "Unavailable"
rather than a fabricated score. Metrics include groundedness, citation validity,
task completion, tool success, structured-output validity, root-cause accuracy,
approval compliance, workflow failure rate, recovery success, pass rate and
latency.

## 7. Administration

| Method | Path | Purpose |
|---|---|---|
| GET | `/admin/organization` | Organisation summary |
| GET | `/admin/users` | Members (filter by role/status) |
| POST | `/admin/users` | Create privileged user |
| PATCH | `/admin/users/{id}` | Role/status change (revokes sessions) |
| DELETE | `/admin/users/{id}` | Deactivate |
| GET | `/admin/vendors` | Vendor accounts |
| POST | `/admin/vendors` | Create vendor |
| GET | `/admin/role-requests` | Pending job-title role requests |
| POST | `/admin/role-requests/{user_id}/decision` | Approve/reject a requested role |

## 8. Audit, notifications, billing, integrations

| Method | Path | Purpose |
|---|---|---|
| GET | `/audit` | Paginated audit log (filters, CSV export via UI) |
| GET | `/audit/actions` | Distinct action names |
| GET | `/notifications` | Caller-scoped persisted inbox (decision metadata included); `unread_only=true` powers the sign-in pop-up |
| GET | `/notifications/unread-count` | Badge count |
| GET | `/notifications/stream` | Caller-scoped SSE: `notification` and `unread` events |
| POST | `/notifications/{id}/read` | Mark read |
| POST | `/notifications/read-all` | Mark all read |
| DELETE | `/notifications/{id}` | Dismiss |
| GET | `/billing/summary` | Read-only demonstration billing |
| GET | `/integrations/status` | GitHub/live-network configuration |
| POST | `/integrations/check` | Safe connectivity check |

## 9. System

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness, version, database, LLM, worker capacity |
| GET | `/ready` | Database, knowledge index, LLM, tools |
| GET | `/metrics` | Request/workflow counters (operator) |
| GET | `/settings` | Effective non-secret configuration and matrices |
| GET | `/tools` | Registered tool catalogue |
| GET | `/stats/overview` | Tenant dashboard aggregates |
| GET | `/openapi.json` | Machine-readable schema |
| GET | `/docs`, `/redoc` | Interactive documentation |

## 10. Errors

```json
{ "detail": "Role 'customer' lacks permission 'approval:decide'" }
```

| Status | Meaning |
|---|---|
| 400 | Invalid input or decision |
| 401 | Missing/expired/revoked token |
| 403 | Authenticated but not permitted |
| 404 | Not found **or** outside the caller's tenant |
| 409 | Conflict: hash mismatch, already decided, duplicate |
| 422 | Pydantic validation error |
| 429 | Rate limit |
| 500 | Unhandled server error (request id in logs) |

Rate limiting is per user/IP (`RATE_LIMIT_PER_MINUTE`, default 240). Investigation
creation has a separate limit.

## 11. Trying it

```bash
TOKEN=$(curl -s -X POST http://127.0.0.1:8002/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin@resolveiq.demo","password":"ResolveIQ!2026"}' \
  | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")

curl -s http://127.0.0.1:8002/api/health
curl -s http://127.0.0.1:8002/api/investigations?limit=5 -H "Authorization: Bearer $TOKEN"
```

On Windows PowerShell:

```powershell
$body = @{ email = 'admin@resolveiq.demo'; password = 'ResolveIQ!2026' } | ConvertTo-Json
$login = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8002/api/auth/login' `
  -ContentType 'application/json' -Body $body
$headers = @{ Authorization = "Bearer $($login.access_token)" }
Invoke-RestMethod 'http://127.0.0.1:8002/api/investigations?limit=5' -Headers $headers
```
