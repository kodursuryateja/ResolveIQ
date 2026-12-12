# Build status

**Release:** 6.0.0
**Date:** 2026-12-11
**Branch:** `main`
**Status:** complete for the authorised scope; running and verified locally on
host port `8002`.

---

## Summary

Phase 6 implements the supplied interface reference. The sign-in surface is now
a centred frosted-glass card over a Deep Storm network field and 3D
constellation, using the exact five-swatch palette (Deep Storm `#1E293B`, Storm
Gray `#344054`, Steel Blue `#7EA5C7`, Pale Sky `#DCEAF7`, Cloud White
`#F8FAFC`). Registration, demo-account access and every existing workflow remain
intact; the change is visual, and the release version is **6.0.0**.

Phase 5 was the final integration and verification phase. It added an
authoritative Alembic migration path, repaired a cross-investigation checkpoint
defect found by the live audit, fixed a column-width failure that could leave an
execution record stuck in `running`, produced a reproducible Docker build, ran a
real backup/restore drill, completed a full live investigation with human
approval and independent verification, captured the final screenshot set and
wrote the documentation suite.

The application is healthy at <http://127.0.0.1:8002>. No public deployment was
performed because no hosting account, domain or registry credentials were
provided or authorised.

## Verified evidence

### Automated tests (final run)

| Suite | Command | Result |
|---|---|---|
| Backend | `python -m pytest tests -q` | **74 passed**, 3 warnings, 24.99 s |
| Frontend build | `npm run build` | TypeScript + Vite passed, 18.48 s |
| Frontend unit | `npm run test` | **18 passed** in 4 files, 7.20 s |
| End-to-end | `npx playwright test` (deterministic server) | **5 passed**, 26.4 s |

Backend coverage includes auth/RBAC, tenancy isolation, lifecycle, RAG,
workflow/approval, requester-aware approval metadata and decision notifications
(scenarios A–F), claim verification, evaluation, job titles, model reliability,
concurrency, cancellation, friendly request-validation messages and the Phase 5
integrity regressions.

### Sign-in experience (added after the 6.0.0 interface pass)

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
(min 10 characters, upper, lower, digit; symbol recommended) and the form
pre-validates before posting, so the reported 9-character password is rejected
inline with "Password needs at least 10 characters". Server-side 422 responses
also name the failing field and rule, and the UI maps `error.fields` to inline
field errors. A one-click strong-password suggestion and copyable tenant join
codes complete the form. The status pill reads the real `/api/health` response
rather than displaying ornamental telemetry.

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
| Reproducible build | `docker buildx build --progress=plain --load -t resolveiq:local .` exit 0 (Phase 6 rebuild on the release tree) |
| Image | 945 MB, non-root uid 10001, Python 3.13 slim + built SPA, `sha256:8ff72b06a8ae` |
| Container | `defaultproject-app-1`, healthy, `0.0.0.0:8002->8000/tcp`, recreated from the 6.0.0 image |
| Health | `{"status":"ok","version":"6.0.0",...}` |
| Readiness | database ok, knowledge index ok, LLM configured, 7 tools |
| SPA | `GET /` and `GET /login` return 200; `assets/login-background.svg` returns 200 |
| Login | `admin@resolveiq.demo` succeeds inside the built image |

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
| FastAPI API (69 operations, 61 paths) | Complete | Version 6.0.0; measured from `/api/openapi.json` |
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
| CI workflow | Verified | Run `48731602022` on `0024262`: backend, frontend and deterministic E2E all succeeded |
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
- **Dev-tool dependency advisories:** `npm audit --omit=dev` reports 0; the
  full audit reports 6 (2 critical, 1 high, 3 moderate) in Vitest/Vite/esbuild/
  tinypool. They affect the local dev/test toolchain, not the shipped bundle.
  The fix is a Vitest 5 major upgrade.
- **Public deployment** is blocked by authorisation and credentials, not by the
  application.
- **Phase 1 screenshots** do not exist in Git history; none were fabricated.
- **Single application worker** with an in-process pool; horizontal scaling
  would need a shared queue and checkpointer.
- The demo password and seeded accounts must be changed/disabled before any
  shared deployment.

## Phase gate

Authorised Phase 5 scope: **met**. The app is running, verified, documented,
screenshotted, backed up, restorable and reproducible. External/public
deployment is **deferred pending explicit authorisation and credentials**.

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
