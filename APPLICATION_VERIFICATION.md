# Application verification

**Verified:** 2026-12-09
**Build:** ResolveIQ 2.0.0 — Phase 2 (multi-tenant enterprise roles)
**Reviewer:** implementation agent, against the running application

This file records what was actually executed, on which build, and what was
observed. Where something could not be verified it is listed under
"Not verified" instead of being implied.

---

## 1. Environment under test

| Item | Value |
|---|---|
| Host | Windows, PowerShell |
| Backend | FastAPI on Python 3.13, app version `2.0.0` |
| Frontend | React 18 + TypeScript + Vite, production build |
| Database | PostgreSQL 16 (Docker Compose); SQLite for unit/E2E fixtures |
| Container | `resolveiq:local`, non-root uid 10001, host port **8002** → container 8000 |
| Reasoning | Deterministic fallback (no `GEMINI_API_KEY` present) — labelled in the UI |
| Vector store | ChromaDB in Docker; SQLite cosine fallback in some test runs |

Host port 8000 and the surrounding ports belong to other running projects and
were not touched. ResolveIQ was exercised through `http://127.0.0.1:8002`.

---

## 2. Automated results

| Suite | Command | Result |
|---|---|---|
| Backend | `backend/.venv/Scripts/python.exe -m pytest -q` | **52 passed** (two consecutive full runs: 16.2 s, 16.9 s) |
| Frontend unit/component | `npm run test -- --run` | **12 passed** (2 files) |
| Type check | `npx tsc --noEmit` | **clean** |
| Production build | `npm run build` | **passed** |
| End-to-end | `npx playwright test --config playwright.local.ts` | **3 passed** |

### What the backend suite covers

- Registration rules: public sign-up always creates a `customer` in the tenant
  matching the join code; privileged role requests are ignored; unknown join
  codes fail; duplicate emails fail; weak passwords fail.
- Authentication: wrong password, inactive account, revoked session, token
  version bump and logout revocation.
- Tenant isolation: a second tenant's administrator cannot list, read, transition,
  comment on, approve or download another tenant's request.
- Vendor scope: vendors only see requests explicitly assigned to their vendor.
- Lifecycle: persisted `submitted → … → escalated` transitions, allowed/denied
  actors, cross-tenant denial, and immutable history.
- Assignments and conversation: responder assignment notifies the right people;
  messages are tenant-checked and notify the other party.
- Notifications: unread counts, read/read-all, tenant scoping.
- Billing: read-only summary, `payment_processing = false`, role checks.
- RAG ACL: private tenant documents are never returned to another tenant.
- Existing Phase 1 coverage: workflow, approval integrity, verification,
  evaluation, audit, SSRF guard, redaction.

### Stability fix found during verification

The cancel test intermittently timed out when the whole suite ran longer.
Root cause: LangGraph's `SqliteSaver` wraps a single `sqlite3` connection, which
is not safe for concurrent graph invocations from multiple worker threads. The
worker now serialises graph execution behind a process-wide lock (documented in
`app/agents/workflow.py`) and graph construction is guarded. Two consecutive
full-suite runs then passed. This is a correctness fix, not a test relaxation:
a Postgres checkpointer is still required for true multi-worker concurrency.

---

## 3. End-to-end journeys

`frontend/e2e/app.spec.ts` against the Docker stack:

1. **Five roles, five dashboards.** Signs in as admin, responder, approver,
   customer and vendor in turn and asserts each lands on a distinct heading and
   sees its own navigation links (for example `Users & roles` only for admin,
   `Approval queue` for approver, `Raise a request` for customer).
2. **Every shared view renders.** Administrator visits dashboard, new request,
   approvals, register, knowledge, evaluation, audit, settings, organisation
   console, billing, notifications and profile, plus the in-app 404. An unknown
   `/api/*` route still returns HTTP 404 (the SPA fallback does not swallow it).
3. **Real investigation, real gate, honest outcome.** A **customer** raises a
   request; a **different administrator** signs in, opens the same workspace,
   sees the genuine LangGraph interrupt (`Human approval` / `Sensitive action
   paused`), approves it, and the UI reports `Demo execution · unverified` and
   the demo-adapter label. It never claims a verified fix.

The separation-of-duties step is intentional: the API forbids approving a
request you raised, so the test proves that rule instead of working around it.

---

## 4. Live API isolation checks

Performed against a locally running `uvicorn` instance (SQLite, deterministic
mode) with bearer tokens for the seeded users. Status codes are actual responses.
The Docker/PostgreSQL stack was checked separately: Northwind administrator saw
4 seeded requests, Contoso saw 0, the cross-tenant read returned 404, the health
endpoint was `ok`, the SPA returned 200 and an unknown API route returned 404.

| Check | Result |
|---|---|
| Northwind admin lists requests | `200`, 7 items (tenant total 7) |
| Contoso admin lists requests | `200`, 0 items (tenant total 0) |
| Vendor lists requests before assignment | `200`, 0 items |
| Customer creates a request | `201`, `INC-2026-0008`, lifecycle `submitted` |
| Customer reads own lifecycle history | `200`, 1 transition (`submitted`) |
| Responder assigns request to vendor + self | `200`, lifecycle `in_progress`, priority `high`, vendor `Acme Cloud Services` |
| Vendor lists requests after assignment | `200`, 1 item |
| Vendor posts a message | `201` |
| Customer reads the message | `200`, 1 message, author shown correctly |
| Contoso admin reads a Northwind request | `404` |
| Vendor calls `/api/admin/users` | `403` |
| Vendor calls `/api/billing/summary` | `403` |
| Customer calls `/api/admin/users` | `403` (`lacks permission 'user:read'`) |
| Northwind admin reads workspace timeline | `200`, 60 persisted events |
| Health endpoint in Docker | `200`, `{"status":"ok","version":"2.0.0","database":"ok"}` |

The tenant read returns **404**, not 403, so the API does not confirm that a
record exists in another tenant.

---

## 5. Visual review

Captured from the running application on 2026-12-09 and stored in
`docs/screenshots/`:

| Screenshot | What it verifies |
|---|---|
| `login.jpeg` | Minimal full-screen login: text-free local abstract background, centred form, no promotion panel, no pre-filled credentials. |
| `demo-accounts.jpeg` | Labelled demonstration chooser: two tenants, all seven demo users with role chips, join codes, explicit "demo" badge. |
| `register.jpeg` | Self-registration form: organisation selection, role explanation, and the server-side rule that sign-up only creates a business user. |
| `dashboard-admin.jpeg` | Organisation control room: member count, tenant-only activity, role distribution, plan seats, honest live/demo indicators. |
| `dashboard-responder.jpeg` | Responder command centre: unassigned queue, my work, pending approvals, lifecycle distribution. |
| `dashboard-approver.jpeg` | Approval desk: pending decisions, risk ceilings, immutable recent decisions. |
| `dashboard-customer.jpeg` | Customer workspace: own requests only, lifecycle explainer, in-app updates, read-only plan. |
| `dashboard-vendor.jpeg` | Vendor portal: assigned-only work, collaboration rules, no approval authority, demonstration-vendor label. |

Observations from the review:

- Typography, spacing and the Storm Gray / Pale Sky tokens are consistent across
  all five dashboards; status badges use the same colours as Phase 1.
- Each dashboard is visibly different in metrics, copy, nav and quick actions —
  this is not the same page with a hidden button.
- Loading states render skeletons rather than empty data; empty states explain
  what will appear and why.
- The login page contains no left-hand promotional panel and uses only local
  assets (`frontend/public/assets/login-background.svg`).

---

## 6. Docker verification

- `docker compose build app` completed using the committed multi-stage pipeline
  (Node build → Python runtime).
- The stack (`app` + `db`) came up with PostgreSQL healthy and the app reachable
  on host port 8002.
- `/api/health` returned `200` with `database: ok`.
- The compiled SPA was served from the same origin; the E2E suite above ran
  against this container, not a dev server.
- The idempotent migration added the Phase 2 columns to the pre-existing
  PostgreSQL volume without deleting data. Dialect differences found during the
  first attempt (boolean defaults, nested transactions) were fixed with
  PostgreSQL-compatible DDL and savepoints.
- Existing `devmind-*` and `changeguard-ai-*` containers were left untouched.

---

## 7. Not verified (stated honestly)

1. **Live Gemini reasoning/embeddings.** No API key was provided. The live path
   compiles and has retry/timeout handling, but no real Gemini response has been
   observed in this environment.
2. **Real GitHub write.** The adapter is a labelled demo; no external repository
   was modified.
3. **Email/SMS notifications.** Intentionally in-app only.
4. **Payments.** Billing is read-only demonstration data with
   `payment_processing = false`; no gateway or checkout exists.
5. **Horizontal scale.** Graph execution is serialised in-process; a multi-worker
   deployment needs a Postgres checkpointer and an external queue.
6. **GitHub remote push.** No remote URL or token was provided, so the Phase 2
   commit is local only at the time of writing.
7. **Accessibility audit with assistive technology.** Keyboard and semantic
   checks were manual only; no screen-reader session was run.

---

## 8. Reproduce this verification

```bash
# Backend
cd backend && .venv/Scripts/python.exe -m pytest -q

# Frontend
cd frontend && npx tsc --noEmit && npm run test -- --run && npm run build

# Full stack on a free host port
docker compose up -d --build
# then, with the stack healthy on :8002
cd frontend && npx playwright test --config playwright.local.ts
```

`playwright.local.ts` is a local, gitignored convenience config that points at
port 8002 so it does not collide with other services on this machine.
