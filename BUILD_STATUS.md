# Build status

**Release:** 6.2.0
**Date:** 2026-12-14
**Branch:** `main`
**Status:** cloud deployment ready; local stack still running and verified on
host port `8002`, with the Render + Neon deployment pending the dashboard steps.

---

## Current patch — 6.2.0 (2026-12-14)

ResolveIQ is packaged for a durable free-tier cloud deployment. Workflow state
moved from a container-local SQLite file to PostgreSQL
(`langgraph-checkpoint-postgres`), so pending approvals, clarifications and
in-flight graph state survive restarts and redeploys. The vector backend can now
read the Gemini embeddings already stored in PostgreSQL (`KNOWLEDGE_BACKEND=sqlite-cosine`)
instead of Chroma's ephemeral on-disk index, which saves memory and removes the
need for a paid persistent disk. The container honours Render's injected `PORT`,
exposes `/api/health`, normalises Neon's `postgresql://` URL to the bundled
psycopg 3 driver, and tunes the PostgreSQL pool for serverless databases.
`render.yaml` defines a single free Docker web service with no paid add-ons.

Verified locally with a production image against a separate PostgreSQL
database: **108 backend tests**, **22 frontend tests**, `tsc` and a production
build; a live investigation paused at `awaiting_approval`, the container was
restarted, and the pending approval, notifications and checkpoints were intact
and resumed to `partially_completed`. A live model call fell back to the
deterministic engine during the rehearsal because Gemini's free quota returned
`503`/`429`; the fallback path is labelled in the UI.

The Render dashboard deployment and public-URL verification follow in
`docs/RENDER_NEON_DEPLOYMENT.md`.

---

## Previous patch — 6.1.5 (2026-12-14)

Investigations now fail over in seconds instead of minutes. Live logs showed the
primary `gemini-3-flash-preview` model returning `504 DEADLINE_EXCEEDED` (and
exhausting its 20-request daily free-tier quota). The client treated the deadline
as retryable and repeated the full 60-second wait three times per agent node
before trying the fallback, which is why a request appeared to hang. A deadline is
now terminal for that model in the call: the fallback is tried immediately and the
stalled model is skipped for 120 seconds so later nodes do not re-stall. The
per-request deadline is 30 seconds, and `gemini-3.5-flash-lite` (which answered in
~2.4 s) is the default primary with the preview model as last-resort fallback.
Daily-quota `429` cooldowns and bounded per-minute retries are unchanged.

Verified with **101 backend tests**, **22 frontend tests**, **9 Playwright
journeys**, a production frontend build and a rebuilt container serving
`/api/health` version `6.1.5` with existing data preserved.

---

## Previous patch — 6.1.4 (2026-12-14)

Notifications are now personal and prominent. When a user signs in, their own
unread notifications open in a focused pop-up with the count, request id, type
badge and a deep link. Anything that arrives during the session appears as a
dismissible toast and raises the header bell immediately. The list is fetched
with `unread_only=true` and scoped server-side by `user_id`, so another user's or
organisation's inbox can never appear. Dismissal is remembered for the browser
session: a reload does not nag, while the next sign-in surfaces unread items
again.

Verified with **98 backend tests**, **22 frontend tests**, **9 Playwright
journeys**, a production frontend build and a rebuilt container serving
`/api/health` version `6.1.4` with existing data preserved.

---

## Previous patch — 6.1.3 (2026-12-14)

Latency and usability patch. After the free-tier daily quota for the primary
model was exhausted, every agent retried it with long delays before reaching
the fallback, so a request took minutes after submission. A process-wide model
cooldown now skips an exhausted model immediately and uses the fallback; short
per-minute rate limits still back off normally.

The human gate is now explicit: a persistent **Approval gate** card is always
present in the workspace, paused requests show a prominent amber banner, and
creating an approval notifies the organisation's administrators and approvers
with the request id, title and deep link. Clarification requests highlight and
focus the answer box.

A role-aware **Ask ResolveIQ** assistant answers from permission-filtered
records, discloses whether a live model or the rules engine replied, and never
executes or approves anything. Each role has its own “Try an example” prompts
and one-click prefilled request scenarios.

Verified with **97 backend tests**, **18 frontend tests**, **8 Playwright
journeys**, a production frontend build and a rebuilt container serving
`/api/health` version `6.1.3` with existing data preserved.

The previous patch (6.1.1) remains in effect: the 8-character password minimum,
inline approval actions with precise decision blocks, contained job-title
scrolling, honest deterministic titles, real SSE state and README demo
credentials.

---

## Summary

Release 6.1.0 closed the engineering gaps carried forward from the reference
build. The sign-in surface remains a frosted-glass card over a Deep Storm network
field and 3D constellation, using the exact five-swatch palette (Deep Storm
`#1E293B`, Storm Gray `#344054`, Steel Blue `#7EA5C7`, Pale Sky `#DCEAF7`,
Cloud White `#F8FAFC`). That release added production-safe demo seeding,
end-to-end coverage of the demo credential hand-off, and a Vite 8 / Vitest 5
toolchain with **0 `npm audit` findings**. Every existing workflow, demo account
and test remained intact; the 6.1.0 baseline is preserved by the 6.1.5 patch.

Phase 5 was the final integration and verification phase of the original build.
It added an authoritative Alembic migration path, repaired a cross-investigation
checkpoint defect found by the live audit, fixed a column-width failure that
could leave an execution record stuck in `running`, produced a reproducible
Docker build, ran a real backup/restore drill, completed a full live
investigation with human approval and independent verification, captured the
final screenshot set and wrote the documentation suite.

The application is healthy at <http://127.0.0.1:8002>. No public deployment was
performed because no hosting account, domain or registry credentials were
provided or authorised.

## Verified evidence

### Automated tests (final run)

| Suite | Command | Result |
|---|---|---|
| Backend | `python -m pytest tests -q` | **98 passed**, 3 warnings |
| Frontend build | `npm run build` | TypeScript + Vite 8 passed |
| Frontend unit | `npm run test` | **22 passed** in 5 files |
| End-to-end | `npx playwright test` (deterministic server) | **9 passed** |
| Dependency audit | `npm audit` | **0 vulnerabilities** (production and development) |

Backend coverage includes auth/RBAC, tenancy isolation, lifecycle, RAG,
workflow/approval, requester-aware approval metadata and decision notifications
(scenarios A–F), claim verification, evaluation, job titles, model reliability,
concurrency, cancellation, friendly request-validation messages, production
demo-seeding guards and the Phase 5 integrity regressions.

### Sign-in experience (released in 6.1.0)

The sign-in surface now renders a dependency-free 3D constellation
(`frontend/src/components/LoginScene.tsx`): 46 nodes distributed on a Fibonacci
sphere, an edge graph, perspective projection, depth-based shading and
pointer/tilt parallax. It renders a single static frame under
`prefers-reduced-motion` or on coarse pointers, pauses while the tab is hidden
and caps device pixel ratio at 2, so it costs nothing on low-power devices.

The sign-in card is frosted glass: a translucent white surface, saturated
backdrop blur, a top highlight and a soft internal sheen, tuned so the dark
scene reads through without reducing label contrast. Choosing a demonstration
account transfers its credentials with a visible transition — the card glows,
both inputs flash, the chooser collapses, focus moves to the email field and a
confirmation toast names the account that is now filled in. The animation
degrades to a simple fade under `prefers-reduced-motion`.

Registration now explains policy instead of failing opaque. A live meter
(`frontend/src/components/PasswordMeter.tsx`) mirrors the backend rule
(min 8 characters, upper, lower, digit; symbol recommended) and the form
pre-validates before posting, so a 7-character password is rejected
inline with "Password needs at least 8 characters". Server-side 422 responses
also name the failing field and rule, and the UI maps `error.fields` to inline
field errors. A one-click strong-password suggestion and copyable tenant join
codes complete the form. The status pill reads the real `/api/health` response
rather than displaying ornamental telemetry.

### Production safety and toolchain

- Demo seeding now fails closed in production: `seed_users()` raises before any
  database write unless `ALLOW_DEMO_SEEDING_IN_PRODUCTION=true` is also set. The
  account-listing endpoint returns nothing when the guard blocks seeding. The
  Compose review stack opts in explicitly and logs a startup warning; real
  deployments must disable both demo settings.
- `backend/tests/test_production_guards.py` covers the pure policy, the explicit
  opt-in, the disabled path, the fail-closed startup and the hidden credential
  listing.
- Vite was upgraded from 6 to **8** (Rolldown) and Vitest from 2 to **5**;
  `@vitejs/plugin-react` moved to 6. `npm audit` now reports **0
  vulnerabilities** across production and development dependencies.
- The build is faster and smaller: the production build completes in ~3.6 s and
  the main bundle is ~388 kB (124 kB gzip), down from ~403 kB (128 kB gzip).
- A new Playwright journey selects Ava Mensah and asserts the filled email,
  password, collapsed chooser and confirmation toast.

### Live Gemini execution

`INC-2026-0008` (`0a01835882b8466b`), executed 2026-12-10:

| Field | Value |
|---|---|
| Mode | `live` (zero degraded events) |
| Status | `completed` |
| Resolution | `resolved_verified` |
| Incident type / severity | `api_outage` / `critical` |
| Latency | 66,146 ms |
| Model calls / tokens | 10 / 28,481 |
| Tool invocations | 18 |
| Knowledge retrievals | 7 |
| Approval | `recheck_service_health`, risk `low`, params hash `8c2abda9870a...` |
| Decided by | Ravi Deshmukh (`approver@resolveiq.demo`), a different user |
| Execution | `succeeded`, `is_demo = false` |
| Groundedness / citation validity | 0.60 / 1.00 |

The model was `gemini-3.5-flash-lite` for this run because the primary model's
free-tier daily quota (20 requests) was exhausted. The primary
(`gemini-3.5-flash`) was restored afterwards. The screenshot
`docs/screenshots/phase-5/10-investigation-overview.jpeg` is this run.

### Migrations

| Database | Result |
|---|---|
| Fresh PostgreSQL 16 | `upgrade head`, 22 tables, `alembic check` clean |
| Legacy pre-Alembic PostgreSQL | normalised, stamped `0001_baseline`, upgraded to `0003_resolution_status_width`, data preserved |
| Production `resolveiq` | `0003_resolution_status_width`; `alembic check` clean; 9 users / 7 investigations / 10 knowledge documents intact |
| Fresh SQLite | `upgrade head`, check clean |

Revision `0002_legacy_reconcile` adds the indexes, foreign keys, nullability,
defaults and JSON type that the old `create_all` helper could not apply to
existing tables. Revision `0003` widens `resolution_status` to 64 characters.

### Docker and service state

| Check | Result |
|---|---|
| Reproducible build | `docker compose up -d --build app` completed on the 6.1.5 release tree |
| Image | `resolveiq:local`, 206.9 MB, non-root uid 10001, Python 3.13 slim + built SPA, `sha256:3792f8e74a6b` |
| Container | `defaultproject-app-1`, healthy, `0.0.0.0:8002->8000/tcp`, recreated from the 6.1.5 image with volumes preserved |
| Health | `{"status":"ok","version":"6.1.5","database":"ok","llm_configured":true,"knowledge_backend":"chroma","active_workflows":0,"max_concurrent_workflows":4}` |
| Readiness | `{"ready":true,"checks":{"database":"ok","knowledge_index":"ok","llm":"configured","tools":"7 registered"}}` |
| SPA | `GET /` and `GET /login` return 200; the served bundle is `index-J3bxLcHH.js`, shows “Live model mode” and `v6.1.5` |
| Login | `admin@resolveiq.demo` succeeds inside the built image |
| Notification pop-up | Signed in as `approver@resolveiq.demo`; the dialog showed that user's own 2 unread approval notifications with request ids `INC-2026-0024` and `INC-2026-0022`, and the header bell was highlighted amber |
| Data after redeploy | 14 users, 26 investigations, 10 knowledge documents and 66 notifications preserved; the smoke run added `INC-2026-0027` |
| Latency smoke run | `INC-2026-0027` (live, `gemini-3.5-flash-lite`) finished `partially_completed` in **46 s** with 10 model calls; no deadline stall or minutes-long retry occurred |

The sign-in pop-up captured on the live deployment is at
`docs/screenshots/phase-6/notifications/login-notification-popup.jpeg`: the
dialog lists the approver's own two unread approval notifications, their request
ids and the amber-highlighted header bell.

### Backup and restore drill

Backup `20261210T052911Z` (PostgreSQL dump 3,120,041 bytes + application data
archive 1,694,191 bytes + manifest) was restored into an isolated database
`resolveiq_restore_drill`. A throwaway container booted against it on port 8004:
health ok, login ok, all 7 investigations readable, `INC-2026-0006` detail
intact. The drill container was removed; production was untouched.

### Visual evidence

Phase 6: 18 screenshots in `docs/screenshots/phase-6/`. The authentication set
(8) is captured by `frontend/scripts/capture-phase6.mjs`; the approval and
notification set (10) by `frontend/scripts/capture-phase6-approvals.mjs` against
the deterministic backend. They cover the sign-in card, expanded demonstration
accounts, registration, administrator/responder dashboards, the approval desk,
390 px mobile views, the requester-aware approval queue and detail, immutable
Approval History, the post-decision workflow, the requester dashboard, the
unread bell and the three decision notification cards.

Phase 5: 25 screenshots in `docs/screenshots/phase-5/`, captured by
`frontend/scripts/capture-phase5.mjs`. Historical Phase 2 and Phase 3
screenshots are preserved in their phase folders. Phase 1 and Phase 4 have
explanatory READMEs instead of fabricated images.

### Phase 6 interface details

- The sign-in card is centred at 420 px, with a 26 px radius, translucent glass
  surface and a deep shadow, over a generated SVG network field
  (`frontend/public/assets/login-background.svg`) and the 3D constellation.
- Inputs use translucent Cloud White surfaces, Pale Sky borders and Steel Blue
  focus rings; the primary action is Deep Storm with a white label.
- The five reference swatches are already the canonical Tailwind tokens
  (`storm.deep`, `storm.DEFAULT`, `steel.DEFAULT`, `sky.pale`, `cloud`).
- `frontend/src/pages/Login.test.tsx` asserts the heading, labels, tabs, secure
  footer, demo-account disclosure, credential fill and the confirmation that the
  chooser collapses and names the filled account.
- Mobile layout verified at 390 x 844; no control is hidden or disabled by the
  redesign.

## Component status

| Component | Status | Notes |
|---|---|---|
| FastAPI API (69 operations, 61 paths) | Complete | Version 6.1.0; measured from `/api/openapi.json` |
| LangGraph workflow | Complete | Unique per-investigation checkpoints; resume/interrupt |
| Gemini integration | Complete | Primary + fallback; labelled degradation |
| Human approval | Complete | Risk matrix, separation of duties, hash, idempotency |
| Verification / hallucination checks | Complete | Claim and citation verification |
| Knowledge retrieval | Complete | Chroma + SQLite fallback |
| Multi-tenant RBAC | Complete | 5 roles, server-side scoping |
| Evaluation lab | Complete | 6-case dataset, persisted metrics, null when undefined |
| Audit and notifications | Complete | CSV export, in-app inbox |
| Alembic migrations | Complete | `0001` -> `0002` -> `0003` -> `0004` -> `0005` |
| Backup/restore | Complete | Shell + PowerShell; drill executed |
| Docker image | Complete | Reproducible BuildKit build |
| CI workflow | Verified | Run `49298794464` on `bfae9d0`: backend, frontend and deterministic E2E all succeeded |
| Public deployment | Not authorised | No hosting credentials; local stack is the deliverable |

## Notable fixes in this phase

1. Shared LangGraph checkpoint (`thread_id = inv-None`) leaked state between
   investigations. Creation now uses a unique id; startup repairs existing rows;
   non-terminal affected rows are failed and their pending approvals invalidated.
2. `resolution_status VARCHAR(32)` truncated a 37-character label after the
   tool ran. Widened to 64 and failure persistence hardened.
3. The finaliser now reads the persisted execution record rather than possibly
   stale graph state.
4. Cancellation uses a conditional database update, so a late worker cannot
   overwrite a terminal status.
5. The stale `v3.0` UI label was replaced and the API version advanced to 5.0.0.

## Honest gaps and risks

- **Full live evaluation across all workflow cases** was not run to exhaustion:
  each case consumes live quota and the free tier allows 20 primary-model
  requests per day. The deterministic/unit case layer runs completely (6/6), and
  one full live investigation was verified end to end.
- **Live Gemini quota** is the free tier (20 primary-model requests per day), so
  the full live evaluation suite cannot be run to exhaustion in one day. The
  deterministic/unit case layer runs completely (6/6), and one full live
  investigation (`INC-2026-0015`) was verified end to end with 13 Gemini calls.
  Open-weight fallbacks (`gemini-3.5-flash-lite`) keep the flow running during a
  quota spike, and the rules engine remains available when the provider is
  unreachable.
- **Public deployment** is blocked by authorisation and credentials, not by the
  application.
- **Phase 1 screenshots** do not exist in Git history; none were fabricated.
- **Single application worker** with an in-process pool; horizontal scaling
  would need a shared queue and a non-SQLite checkpointer.
- Demo accounts are now refused in production unless explicitly opted in. The
  Compose review stack opts in because it is a labelled demonstration; it must
  never handle real data.

## Phase gate

Authorised scope: **met**. The app is running, verified, documented,
screenshotted, backed up, restorable and reproducible. The 6.1.0 hardening work
closed the development-toolchain advisories and the production demo-seeding
risk. External/public deployment is **deferred pending explicit authorisation
and credentials**. No further internal phase remains; the outstanding items are
externally blocked or intentional product boundaries.

## How to reproduce this status

```powershell
# Backend
cd backend
.\.venv\Scripts\python.exe -m pytest tests -q

# Frontend
cd ..\frontend
npm run build
npm run test

# Deterministic E2E (starts nothing if PLAYWRIGHT_BASE_URL points at a server)
$env:PLAYWRIGHT_BASE_URL = "http://127.0.0.1:8010"
npx playwright test

# Running stack
docker ps --filter name=defaultproject
curl http://127.0.0.1:8002/api/health
curl http://127.0.0.1:8002/api/ready

# Migrations
docker exec defaultproject-app-1 python -m alembic -c /app/backend/alembic.ini current
docker exec defaultproject-app-1 python -m alembic -c /app/backend/alembic.ini check

# Backup / restore drill
.\scripts\backup.ps1
.\scripts\restore.ps1 -Stamp <stamp> -Database resolveiq_restore_drill -Recreate -Force
```

Detailed evidence: [FINAL_VERIFICATION.md](docs/FINAL_VERIFICATION.md).
