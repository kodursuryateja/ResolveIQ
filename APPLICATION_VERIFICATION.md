# Application verification

**Verified:** 2026-12-11
**Build:** ResolveIQ 5.0.0 — Phase 5 (final integration and production verification)
**Reviewer:** implementation agent, against the running application

This file records what was actually executed, on which build, and what was
observed. Where something could not be verified it is listed under
"Not verified" instead of being implied.

> **Phase 5 supersedes the Phase 4 counts below.** The final release added the
> Alembic migration path, fixed two live defects (shared checkpoint threads and
> a truncated resolution-status column), completed a full live investigation,
> produced a reproducible Docker build, executed a backup/restore drill and
> captured the final screenshots. The authoritative Phase 5 evidence is in
> [docs/FINAL_VERIFICATION.md](docs/FINAL_VERIFICATION.md). Headline results:
> backend **70 passed**, frontend **13 passed** plus a clean build, Playwright
> **4 passed**, live `INC-2026-0008` `completed` / `resolved_verified` with zero
> degraded events, and `alembic check` clean on fresh, legacy and production
> databases.

---

## 1. Environment under test

| Item | Value |
|---|---|
| Host | Windows, PowerShell |
| Backend | FastAPI on Python 3.13, app version `5.0.0` |
| Frontend | React 18 + TypeScript + Vite, production build |
| Database | PostgreSQL 16 (Docker Compose); SQLite for unit/E2E fixtures |
| Container | `resolveiq:local`, non-root uid 10001, host port **8002** → container 8000 |
| Reasoning | Live Google Gemini `gemini-3.5-flash` (fallback `gemini-3.5-flash-lite`); deterministic fallback labelled separately |
| Vector store | ChromaDB in Docker, 3072-dimension Gemini embeddings; SQLite cosine fallback in some test runs |

Host port 8000 and the surrounding ports belong to other running projects and
were not touched. ResolveIQ was exercised through `http://127.0.0.1:8002`.

---

## 2. Automated results

| Suite | Command | Result |
|---|---|---|
| Backend | `backend/.venv/Scripts/python.exe -m pytest tests -q` | **70 passed** (36.96 s cold, 16.38 s warm; Phase 5) |
| Frontend unit/component | `npm run test -- --run` | **13 passed** (3 files) |
| Type check | `npx tsc --noEmit` | **clean** (via `npm run build`) |
| Production build | `npm run build` | **passed** (9.77 s) |
| End-to-end | `npx playwright test` | **4 passed** (21.7 s, deterministic test instance) |

### What the backend suite covers

- **Phase 3 job titles and role requests:** catalogue grouping and lookup,
  technical titles requesting but never granting a responder role, unknown titles
  rejected, custom “Other” requiring a description, profile edits unable to
  escalate, cross-tenant and non-admin decisions denied, and administrator
  approval updating the role while revoking sessions.
- **Model reliability:** primary→fallback selection, retryable status handling,
  429 `retryDelay` parsing, timeout/backoff bounds and deterministic degradation.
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

### Phase 4 concurrency and operations

- **Per-thread checkpointers:** a test starts two threads and asserts they receive
  distinct `SqliteSaver` objects and distinct `sqlite3` connections.
- **Genuine parallelism:** two investigations are created while the graph is
  replaced by a barrier-backed stub. Both invocations must reach
  `threading.Barrier(2)` before either can return. Under the Phase 3 global lock
  the first call would deadlock and time out; both complete here, on different
  worker threads, and the peak active count reaches at least two.
- **Terminal status persistence:** the runtime finaliser now writes the status the
  graph returns, so a successful stub run cannot remain `created`.
- **Metrics:** `/api/metrics` is 401 without a token, 403 for a customer, and 200
  for an operator; the payload reports worker capacity and tenant-scoped counts.
- **Health:** `/api/health` reports `version=4.0.0` and
  `max_concurrent_workflows=4`.

### Fixed during Phase 4 verification

The first concurrency test exposed a real SQLite race: two fresh checkpoint
connections both ran `PRAGMA journal_mode=WAL` and one failed with
`database is locked`. WAL is now initialised once under a module lock and later
connections only set a busy timeout. The Phase 3 workaround that serialised graph
execution behind a process-wide lock has been removed.

---

## 3. End-to-end journeys

`frontend/e2e/app.spec.ts` (4 journeys, run against a deterministic local instance
so **no paid model calls** are made by the test suite):

1. **Five roles, five dashboards.** Signs in as admin, responder, approver,
   customer and vendor in turn and asserts each lands on a distinct heading and
   sees its own navigation links (for example `Users & roles` only for admin,
   `Approval queue` for approver, `Raise a request` for customer).
2. **Every shared view renders.** Administrator visits dashboard, new request,
   approvals, register, knowledge, evaluation, audit, settings, organisation
   console, billing, notifications and profile, plus the in-app 404. An unknown
   `/api/*` route still returns HTTP 404 (the SPA fallback does not swallow it).
3. **Job title requests a role; only an administrator grants it.** A new user
   opens the grouped searchable combobox, selects **Software Engineer**, and sees
   “Requests: IT Responder” and “administrator verification required”. After
   registration the account still lands in the **customer** workspace. An
   administrator opens *Role requests*, sees the pending title/role with the
   assigned role unchanged, approves **IT Responder**, and the member re-signs in
   to the responder workspace. Approval also revokes the prior session.
4. **Real investigation, real gate, honest outcome.** A **customer** raises a
   request; a **different administrator** signs in, opens the same workspace,
   sees the genuine LangGraph interrupt (`Human approval` / `Sensitive action
   paused`), approves it, and the UI reports `Demo execution · unverified` and
   the demo-adapter label. It never claims a verified fix.

The separation-of-duties step is intentional: the API forbids approving a
request you raised, so the test proves that rule instead of working around it.

### Live provider verification (separate from E2E)

A full investigation was run manually against the real Gemini API (free tier)
through the live container configuration:

| Measure | Result |
|---|---|
| Mode | `live` |
| Calls / tokens | 11 / 27,623 |
| State / resolution | `completed` / `resolved_verified` |
| Duration | 273,485 ms |
| Degraded events | 0 |
| Verification | groundedness 0.60, citation validity 1.00; 10 claims (6 supported, 4 insufficient) |

The run recovered from a `504 DEADLINE_EXCEEDED` and a read timeout. A unit
evaluation run completed 6/6 cases with `pass_rate=1.0`. The deterministic path
remains available and labelled; it was used only for automated tests.

---

## 4. Live API isolation checks

Performed against a locally running `uvicorn` instance (SQLite, deterministic
mode) with bearer tokens for the seeded users. Status codes are actual responses.
The Docker/PostgreSQL stack was checked separately: Northwind administrator saw
7 requests (4 seeded plus earlier verification requests), Contoso saw 0, the
cross-tenant read returned 404, the health endpoint was `ok`, the SPA returned
200 and an unknown API route returned 404. Phase 3 re-checks confirmed the
migration left 9 users with a non-null `requested_role` and `approved` status.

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
| Health endpoint in Docker | `200`, `{"status":"ok","version":"4.0.0","database":"ok","llm_configured":true,"knowledge_backend":"chroma","active_workflows":0,"max_concurrent_workflows":4}` |

The tenant read returns **404**, not 403, so the API does not confirm that a
record exists in another tenant.

---

## 5. Visual review

Captured from the running application on 2026-12-10 and stored in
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
| `job-title-dropdown.jpeg` | Phase 3 grouped, searchable job-title combobox: visible group headings, role badges and keyboard focus. |
| `admin-role-requests.jpeg` | Phase 3 role-request queue: Software Engineer requests IT Responder while the assigned role remains Business user. |
| `profile-role-pending.jpeg` | Phase 3 member profile: pending-request banner, role preview, verification requirement and unchanged permissions. |

Observations from the review:

- Typography, spacing and the Storm Gray / Pale Sky tokens are consistent across
  all five dashboards; status badges use the same colours as Phase 1.
- Each dashboard is visibly different in metrics, copy, nav and quick actions —
  this is not the same page with a hidden button.
- Loading states render skeletons rather than empty data; empty states explain
  what will appear and why.
- The login page contains no left-hand promotional panel and uses only local
  assets (`frontend/public/assets/login-background.svg`).
- The job-title control is visibly a separate field from the account role: the
  pending screen shows the requested role and the current role side by side, so
  the UI never implies that choosing a title granted access.

---

## 6. Docker verification

- The stack (`defaultproject-app-1` + `defaultproject-db-1`) is **healthy** on
  host port **8002**; `/api/health` returns
  `{"status":"ok","version":"5.0.0","database":"ok","llm_configured":true,"knowledge_backend":"chroma","active_workflows":0,"max_concurrent_workflows":4}`.
- Container environment uses `LLM_MODEL=gemini-3.5-flash` and
  `LLM_FALLBACK_MODEL=gemini-3.5-flash-lite`; the API key is injected from the
  ignored `backend/.env` through Compose's `--env-file` and is never printed.
- The idempotent migration added the Phase 3 columns to the pre-existing
  PostgreSQL volume without deleting data. The organisation backfill initially
  failed on PostgreSQL with `AmbiguousParameter: inconsistent types deduced for
  parameter $1` (a bound value reused as `text` and `varchar`); explicit casts
  fixed it. Re-verified in the database: **9 users, 0 null `requested_role`, all
  `approved`**. Phase 4 did not alter the schema.
- Knowledge was rebuilt from 512 to 3072 dimensions (10 documents) on startup.
- Existing `devmind-*` and `changeguard-ai-*` containers were left running on
  their own ports.
- The worker pool reports `max_concurrent_workflows=4`; `/api/metrics` is
  reachable with an operator token and returns tenant-scoped counts.

### Reproducible image build (Phase 5)

The Phase 4 build limitation was resolved. `docker buildx build
--progress=plain --load -t resolveiq:local .` completed with exit code 0. The
resulting 945 MB image runs as uid 10001, was started independently on port 8005,
and passed health, readiness, SPA (`GET /` 200) and login checks. It also
reported `resolution_status` length 64 and imported the repair module. The image
was then promoted to the running stack on port 8002. Two consecutive clean
builds succeeded (the `buildcheck` image and the final 5.0.0 image).

---

## 7. Not verified (stated honestly)

1. **Full live evaluation sweep.** The deterministic/unit case layer ran
   completely (6/6). A full workflow evaluation over all cases was not run to
   exhaustion because the free tier allows 20 primary-model requests per day and
   each case runs a full investigation. One complete live investigation was
   verified instead.
2. **Real GitHub write.** The adapter is a labelled demo; no external repository
   was modified.
3. **Email/SMS notifications.** Intentionally in-app only.
4. **Payments.** Billing is read-only demonstration data with
   `payment_processing = false`; no gateway or checkout exists.
5. **Multi-replica scale.** Investigations now run concurrently inside one
   process, but a multi-replica deployment still needs a Postgres checkpointer
   and an external queue.
6. **Development-toolchain advisories.** The shipped React Router advisory is
   fixed (7.18.7). Remaining `npm audit` findings are in Vitest/Vite/esbuild; the
   suggested remediation is a breaking Vitest major upgrade and was not applied.
   Production dependencies report 0 vulnerabilities.
7. **Backup/restore.** Executed on this Windows host with the PowerShell scripts:
   backup `20261210T052911Z` restored into `resolveiq_restore_drill` and served
   by a throwaway container on port 8004 (login and 7 investigations verified).
8. **Live Gemini re-run.** Completed in Phase 5 (`INC-2026-0008`, mode `live`,
   zero degraded events). The primary model was restored after the run.
9. **Accessibility audit with assistive technology.** Keyboard and semantic
   checks were manual only; no screen-reader session was run.
10. **External deployment/registry push.** Not authorised and not performed.

---

## 8. Reproduce this verification

```bash
# Backend
cd backend && .venv/Scripts/python.exe -m pytest tests -q

# Frontend
cd frontend && npx tsc --noEmit && npm run test -- --run && npm run build

# Full stack on host port 8002 (uses the local image)
docker compose --env-file backend/.env up -d --no-build
# health: http://127.0.0.1:8002/api/health

# Deterministic E2E (port 8000, no paid calls)
cd frontend && npx playwright test
```

`playwright.local.ts` is a local, gitignored convenience config that points at
port 8002 so it does not collide with other services on this machine.
