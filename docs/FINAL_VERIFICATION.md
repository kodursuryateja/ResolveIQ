# Final verification — Release 6.1.0

**Date:** 2026-12-13
**Release:** 6.1.0
**Code commit:** `eeca527` (verified by CI run `49076580747`)
**Branch:** `main` (pushed; local and remote hashes matched)
**Runtime:** <http://127.0.0.1:8002>

This document records what was executed, on which build, and what was actually
observed. Anything that could not be verified is classified as partial or
blocked rather than implied.

---

## 0. Release 6.1.0 delta

Release 6.1.0 collects the post-6.0.0 authentication work already documented in
sections 8 and 9, then closes the two engineering gaps carried forward from the
reference build:

| Item | Before | 6.1.0 |
|---|---|---|
| `npm audit` | 6 findings (2 critical, 1 high, 3 moderate) in Vitest/Vite/esbuild/tinypool | **0 findings** |
| Toolchain | Vite 6.4.6, Vitest 2.1.9, plugin-react 4.7 | **Vite 8.4.2 (Rolldown), Vitest 5.1.2, plugin-react 6.3.1** |
| Build time / bundle | ~18 s / ~403 kB (128 kB gzip) | **~3.6 s / ~388 kB (124 kB gzip)** |
| Production demo seeding | Warned and seeded anyway | **Refused unless `ALLOW_DEMO_SEEDING_IN_PRODUCTION=true`** |
| Demo hand-off E2E | Not covered | **Playwright journey asserts fill, collapse and toast** |
| Body of tests | 74 backend / 5 E2E | **79 backend / 6 E2E** |

The API and UI report **6.1.0** / **v6.1**. The live container was rebuilt from
the 6.1.0 tree, recreated, and retained all data (10 users, 12 investigations).

---

## 1. Environment

| Item | Value |
|---|---|
| Host | Windows 11, PowerShell 7, Docker Desktop |
| Application | FastAPI + Python 3.13, React 18 + TypeScript + Vite |
| Database | PostgreSQL 16 in Compose; SQLite for unit/E2E fixtures |
| Container | `defaultproject-app-1`, image `resolveiq:local`, non-root uid 10001 |
| Host port | **8002** -> container 8000 |
| Reasoning | Gemini `gemini-3.5-flash`, fallback `gemini-3.5-flash-lite` |
| Model used for the final live proof | `gemini-3.5-flash-lite` (primary free-tier daily quota exhausted), primary restored afterwards |
| Other services | `devmind-*` and `changeguard-ai-*` left untouched on their own ports |

Host port 8000 belongs to another running project and was not used for the
application under test. The deterministic E2E server used port 8010.

## 2. Test results

| Suite | Command | Result |
|---|---|---|
| Backend | `python -m pytest tests -q` | **74 passed**, 3 warnings, 24.99 s (Phase 6 run) |
| Frontend type check | `tsc -b` (inside `npm run build`) | **passed** |
| Frontend production build | `npm run build` | **passed**, 18.48 s |
| Frontend unit/component | `npm run test` | **18 passed** in 4 files, 7.20 s |
| End-to-end | `npx playwright test` | **5 passed**, 26.4 s |

### What the backend suite covers

- Auth, password change, session revocation, RBAC and rate limiting
- Cross-tenant isolation and ownership/assignment checks
- Service-request lifecycle, cancellation and assignment
- Knowledge retrieval, document management and tenant scoping
- LangGraph workflow, clarification, resume and approval
- Claim verification, citation validity and contradiction detection
- Evaluation API, metrics and null-denominator behaviour
- Job titles and secure role requests
- Model reliability, retry, fallback and budget limits
- Concurrent execution, per-thread checkpointers, metrics and cancellation
- **Phase 5 regressions:** unique checkpoint threads per investigation,
  resolution-status width, and the shared-checkpoint repair

### What the frontend suite covers

- The 3D sign-in entry point, demo-account disclosure and credential fill (`Login.test.tsx`), including the visible hand-off: the chooser collapses and a status names the account whose credentials are now in the form
- Password policy feedback: a 9-character password is explained and blocked before any request, a compliant password scores "Strong", and the suggester emits a compliant value
- Formatting helpers, domain components and the searchable job-title combobox
- Five role dashboards with role-specific navigation
- Every shared page, the in-app 404 and a real API 404
- Registration -> requested role -> administrator approval -> responder access
- A full investigation that pauses for approval and never claims a verified fix

## 3. Live investigation proof

`INC-2026-0008`, investigation id `0a01835882b8466b`, executed 2026-12-10 with
`gemini-3.5-flash-lite` as primary (free-tier quota on the main model was
exhausted). The request described intermittent 503s on the public checkout API.

| Field | Observed |
|---|---|
| Mode | `live` |
| Status | `completed` |
| Resolution | `resolved_verified` |
| Incident type / severity | `api_outage` / `critical` |
| Latency | 66,146 ms |
| Model calls / tokens | 10 / 28,481 |
| Tool invocations | 18 |
| Knowledge retrieval events | 7 |
| Degraded events | **0** |
| Report structured-output validity | valid |
| Groundedness | 0.60 |
| Citation validity | 1.00 |
| Approval | id `b020c0092f7e4ff5`, action `recheck_service_health`, risk `low` |
| Approver | Ravi Deshmukh (`approver@resolveiq.demo`), different from the requester |
| Parameter hash | `8c2abda9870a...` (matched) |
| Execution | `succeeded`, `is_demo = false` |
| Verification | independent probe interpretation, verified |

Visual record:
`docs/screenshots/phase-5/10-investigation-overview.jpeg`.
Machine-readable proof (outside the repository):
`phase5_live_proof3.json` in the operator's temp directory.

## 4. Defects found and fixed during this phase

### 4.1 Shared LangGraph checkpoint (`inv-None`)

The thread id was derived from `inv.id` before the database generated it, so
every investigation stored `inv-None` and LangGraph reused one checkpoint.
State from one request could appear in another.

Fix:

- create the row with a unique `inv-<time_ns>` id at insert and never rewrite it,
- repair legacy rows at startup (`backend/app/repair.py`),
- fail non-terminal affected investigations with an explanation and invalidate
  their pending approvals rather than executing against untrusted state,
- three regression tests in `backend/tests/test_phase5_integrity.py`.

Seven production rows were repaired on startup.

### 4.2 `resolution_status` truncation

`mitigated_pending_business_verification` is 37 characters; the column was
`VARCHAR(32)`. PostgreSQL raised `StringDataRightTruncation` after the external
tool had already run, leaving the execution record `running`.

Fix:

- Alembic `0003_resolution_status_width` widens the column to 64,
- the execution node catches post-start failures, persists `failed` with the
  error and a verification object, and emits an error event,
- the finaliser reads the persisted `ExecutionRecord` instead of possibly stale
  graph state.

### 4.3 Cancellation race

A late worker could overwrite a terminal status. `persist_status` now performs a
conditional database update; the full suite and a 6/6 stress loop pass.

### 4.4 Stale UI version

The shell hard-coded `v3.0` while the API reported `4.0.0`. Both are now 5.0.0.

### 4.5 Opaque registration validation

A real registration attempt with the password `Surya@123` failed with
`Request failed — The request payload is invalid.` The password did not meet the
minimum length (10 characters at the time of the audit; the current policy
requires 8), so the API correctly returned 422
with `fields[0].loc = body.password`, but the interface discarded the field
detail. Fixed at three layers: the backend validation handler now returns
`Password must be at least 8 characters long.` while preserving the
`validation_error` code and `fields`, the form maps server field errors inline,
and the client blocks invalid passwords before sending, with a live policy meter
and rule checklist. Regression tests cover the backend message and the
frontend block (`Login.test.tsx`, `test_auth.py`).

## 5. Migrations

| Database | Action | Result |
|---|---|---|
| Fresh PostgreSQL 16 | `alembic upgrade head` | 22 tables; `alembic check` clean |
| Legacy pre-Alembic PostgreSQL (clone of production) | normalise, stamp, upgrade | reached `0003_resolution_status_width`; row counts preserved |
| Production `resolveiq` | startup upgrade | `0003_resolution_status_width`; 9 users / 7 investigations / 10 docs preserved; check clean |
| Fresh SQLite | upgrade | clean; 22 tables |

Revisions:

- `0001_baseline` — full schema.
- `0002_legacy_reconcile` — indexes, foreign keys, nullability/defaults, JSON
  type for `allowed_roles`, timestamptz alignment.
- `0003_resolution_status_width` — `VARCHAR(64)`.

The legacy idempotent `migrate()` remains as a bridge for objects outside the
early revision history.

## 6. Docker reproducibility

| Check | Result |
|---|---|
| Build command | `docker buildx build --progress=plain --load -t resolveiq:local .` |
| Exit code | **0** (verified on two consecutive clean builds and again on the committed tree) |
| Image size | 945 MB |
| Runtime user | `resolveiq`, uid 10001 |
| Independent boot | port 8005, `/api/health` ok, `/api/ready` all ok, SPA 200, login ok |
| Promoted runtime | `defaultproject-app-1`, `0.0.0.0:8002->8000/tcp` |
| Health | `{"status":"ok","version":"6.1.0",...}` |
| Readiness | database ok, knowledge index ok, deterministic fallback labelled, 7 tools |

The Phase 4 build blocker (BuildKit gRPC failure / stalled `npm ci`) no longer
reproduces with BuildKit's plain progress path.

### Release 6.1.0 rebuild on the release tree

The 6.1.0 image was rebuilt from the hardened release tree with the same
command (exit **0**, `resolveiq:local` = `sha256:f7eadb691e88`, 945 MB, non-root
uid 10001) and the running stack was recreated from it with its volumes intact.
Verification against <http://127.0.0.1:8002>:

| Check | Result |
|---|---|
| Container | `defaultproject-app-1` healthy, `0.0.0.0:8002->8000/tcp`, image `sha256:f7eadb691e88` |
| `/api/health` | `{"status":"ok","version":"6.1.0","database":"ok","llm_configured":false,...}` (labelled deterministic fallback) |
| `/api/ready` | `{"ready":true,...}` — database, knowledge index, deterministic fallback, 7 tools |
| `GET /` and `GET /login` | **200**, serving the Vite 8 bundle |
| `GET /assets/login-background.svg` | **200** |
| API login | `admin@resolveiq.demo` → 200, role `admin`; 7 demo accounts listed |
| Data preserved | 10 users, 12 investigations, 160 audit rows after recreate |
| Migrations | `alembic current` = `0005_approval_decision_status (head)` |
| Visual | Live 8002 sign-in shows the frosted-glass card, 3D scene and demo credential hand-off; captures regenerated in `docs/screenshots/phase-6/login/` |

## 7. Backup and restore drill

- Backup stamp `20261210T052911Z`.
- PostgreSQL dump: 3,120,041 bytes.
- Application data archive: 1,694,191 bytes.
- Manifest: UTC stamp, git commit, paths.
- Restore target: isolated database `resolveiq_restore_drill` (production not
  touched).
- Verification: throwaway container on port 8004 booted against the restored
  database, `/api/health` ok, login ok, 7 investigations listed, `INC-2026-0006`
  detail and resolution intact.
- The drill container and database were removed.

Event counts differed (497 restored vs 509 live) because the backup was taken
before the final live investigation; this is expected for a point-in-time
snapshot, not data loss.

## 8. UI and accessibility

### Phase 6 reference alignment

- The sign-in screen is a centred frosted-glass card over a local Deep Storm
  network artwork and 3D constellation. It uses the five reference swatches
  exactly: Deep Storm `#1E293B`, Storm Gray `#344054`, Steel Blue `#7EA5C7`,
  Pale Sky `#DCEAF7` and Cloud White `#F8FAFC`. The translucent surface,
  saturated backdrop blur and top highlight keep the dark scene visible while
  preserving label contrast.
- Choosing a demonstration account performs an explicit hand-off: the card
  glows, both fields flash, the chooser collapses, focus moves to the email
  field and a toast confirms that the named account's credentials are filled
  in. Under `prefers-reduced-motion` the toast fades instead of sliding.
- Eight Phase 6 screenshots were captured from the running build by
  `frontend/scripts/capture-phase6.mjs` into `docs/screenshots/phase-6/`:
  desktop sign-in, expanded demo accounts, registration, administrator and
  responder dashboards, approval desk, and 390 px mobile sign-in/registration.
  Five additional login captures — desktop glass/3D, mobile, password guidance,
  inline validation and the demo credential hand-off — are produced by
  `frontend/scripts/capture-phase6-login.mjs` into
  `docs/screenshots/phase-6/login/`.
- The demo-account chooser, registration form, role-request guidance, password
  visibility toggle and API error/notice regions are all still present and
  functional.
- Keyboard/focus checks were manual; the tabs expose `aria-selected`, fields
  have labels, and no control is hidden at mobile width. No screen-reader
  session was run (classified partial).

### Phase 5 evidence (preserved)

- 25 screenshots captured from the 5.0.0 build by
  `frontend/scripts/capture-phase5.mjs`.
- Historical Phase 2 (8) and Phase 3 (3) screenshots preserved; Phase 1 and
  Phase 4 have explanatory READMEs because no genuine images exist.
- Verified visually: login, registration, five dashboards, request form,
  investigation timeline/evidence/report/conversation, approvals, knowledge,
  evaluation, audit, settings, admin console, role requests, billing,
  notifications, profile and 404.

## 9. CI

The Phase 5 run **48710150897** on commit `f05f91b` completed successfully
(backend, frontend and deterministic E2E).

The Phase 6 release commit `8ffefa3` was tested by run **48717553660**
(<https://github.com/kodursuryateja/ResolveIQ/actions/runs/48717553660>),
which completed with conclusion **success**:

| Job | Result |
|---|---|
| Backend tests | success |
| Frontend checks (tsc, Vitest, production build) | success |
| End-to-end (deterministic, no paid model calls) | success |

The Phase 6 approval-and-notification work was then tested on commit `0024262`
by run **48731602022**
(<https://github.com/kodursuryateja/ResolveIQ/actions/runs/48731602022>),
which also completed with conclusion **success**:

| Job | Result |
|---|---|
| Backend tests | success |
| Frontend checks (tsc, Vitest, production build) | success |
| End-to-end (deterministic, no paid model calls) | success |

The 6.1.0 release (commit `eeca527`) was tested by run **49076580747**
(<https://github.com/kodursuryateja/ResolveIQ/actions/runs/49076580747>),
conclusion **success**:

| Job | Result |
|---|---|
| Backend tests (79, incl. production guards) | success |
| Frontend checks (tsc, 18 Vitest tests, Vite 8 production build) | success |
| End-to-end (6 deterministic journeys, incl. the demo hand-off) | success |

## 10. Requirement classification

| Requirement | Status | Evidence |
|---|---|---|
| Agentic multi-step reasoning | **Verified** | LangGraph 10-state graph; live run traversed interpret -> report |
| Enterprise knowledge retrieval | **Verified** | 7 retrieval events, Chroma + SQLite fallback, tenant scoping |
| External tools/APIs | **Verified** | 18 tool invocations incl. live HTTP probe; GitHub demo adapter labelled |
| Structured output | **Verified** | Schema-validated report; report JSON/Markdown export |
| Human-in-the-loop approval | **Verified** | Live approval by a different user; risk matrix, hash, idempotency |
| Hallucination checks | **Verified** | Claim support and citation verification; groundedness 0.60, citation 1.00 |
| Evaluation metrics | **Partially verified** | 6/6 deterministic cases, pass rate 1.0; one full live run measured; full live sweep quota-bound |
| Failure handling | **Verified** | Degradation events, execution failure persistence, cancellation guard, tests |
| Production-ready service | **Partially verified** | Reproducible image, migrations, health, backup, security controls; no public hosting |
| Preserve prior phases/data | **Verified** | Row counts preserved; additive migrations; linear Git history |
| Durable migrations | **Verified** | Fresh, legacy and production clean; 22 tables |
| Reproducible Docker build | **Verified** | Exit 0, independent boot, promoted to 8002 |
| Backup/restore drill | **Verified** | Isolated restore served by a throwaway container |
| Screenshots | **Verified** (with historical gap) | 25 Phase 5, 8 Phase 2, 3 Phase 3; Phase 1/4 notes |
| Reference-aligned interface (Phase 6) | **Verified** | Centred Cloud White card on Deep Storm network field; exact five-swatch palette; 8 Phase 6 screenshots; `Login.test.tsx` |
| Documentation suite | **Verified** | README + root reports + 10 docs + architecture SVGs + Phase 6 provenance |
| Backend tests | **Verified** | 79 passed (26.13 s), incl. production guards |
| Frontend tests/build | **Verified** | 18 passed in 4 files; production build passed (2.62 s) |
| E2E tests | **Verified** | 6 passed (31.5 s), incl. the demo hand-off |
| GitHub sync | **Verified** | local `main` == `origin/main` at the 6.1.0 head |
| CI execution | **See section 9** | GitHub Actions run on the 6.1.0 head |
| Public deployment | **Blocked** | No authorised hosting account/domain/registry credentials |
| Full live evaluation sweep | **Partial** | Free-tier quota (20 primary requests/day) |
| Dev-toolchain advisories | **Verified** | Upgraded to Vite 8 / Vitest 5; `npm audit` reports 0 |
| Screen-reader audit | **Partial** | Manual keyboard/semantic checks only |

## 11. Reproduce this verification

```powershell
# 1. Tests
cd backend
.\.venv\Scripts\python.exe -m pytest tests -q
cd ..\frontend
npm run build
npm run test

# 2. Deterministic E2E (no paid model calls)
#    Start a server with LLM disabled, or let Playwright boot one on :8000
$env:PLAYWRIGHT_BASE_URL = "http://127.0.0.1:8010"
npx playwright test

# 3. Live stack
docker ps --filter name=defaultproject
curl http://127.0.0.1:8002/api/health
curl http://127.0.0.1:8002/api/ready

# 4. Migrations
docker exec defaultproject-app-1 python -m alembic -c /app/backend/alembic.ini current
docker exec defaultproject-app-1 python -m alembic -c /app/backend/alembic.ini check

# 5. Reproducible image
docker buildx build --progress=plain --load -t resolveiq:local .

# 6. Backup / restore drill
.\scripts\backup.ps1
.\scripts\restore.ps1 -Stamp <stamp> -Database resolveiq_restore_drill -Recreate -Force
```

## 12. Honest closure

The authorised scope is complete: the application runs, the live agent path is
proven, approvals are genuine, migrations are durable, the image is
reproducible, a backup restores, the UI is documented and the code is on
`origin/main`. Release 6.1.0 additionally removed every `npm audit` finding and
made production demo seeding fail closed. The only blocked item is
external/public deployment, which requires explicit authorisation plus hosting
and registry credentials. The remaining partial items are stated above and are
not disguised as complete.
