# Development timeline

ResolveIQ was built in six phases, followed by the 6.1.0 hardening release. Each
phase was committed to `main` only after its tests and a live verification pass.
This record is deliberately factual: it includes the defects found during
verification and what was changed.

---

## Phase 1 - agentic vertical slice (2026-12-09, v1.0.0)

**Commit:** `e772212` (`feat(phase-1): ResolveIQ agentic incident investigation
platform`), followed by `58dbbf7` documenting the commit.

Delivered:

- FastAPI + SQLAlchemy backend and the first React shell.
- LangGraph investigation graph: interpret, plan, retrieve, diagnose, analyse,
  resolve, approval interrupt, execute, verify, report.
- Gemini integration with a labelled deterministic fallback.
- Enterprise knowledge retrieval, allowlisted HTTP tools and GitHub demo tools.
- Claim-level verification and the first evaluation dataset.
- Structured report, workflow events and approval records.

Verification: backend test suite, a live provider call, and a manual walkthrough
from request to report.

No Phase 1 screenshots survive in Git; see
`docs/screenshots/phase-1/README.md`.

## Phase 2 - multi-tenant enterprise platform (2026-12-09, v2.0.0)

**Commit:** `6f20bbf` (`feat(phase2): multi-tenant roles, dashboards and
lifecycle`), merged through `dea7bfa`.

Delivered:

- Five roles (customer, admin, responder, approver, vendor) with server-side
  RBAC and organisation scoping.
- Role-specific dashboards and navigation.
- Persisted service-request lifecycle, assignment, conversation and audit.
- Full-screen minimal login, registration, Storm Gray / Pale Sky design system.
- Notifications, billing demonstration, admin console, profile and sessions.

Verification: isolation tests (cross-tenant reads return 404), Playwright role
journeys, visual review. Screenshots: `docs/screenshots/phase-2/`.

## Phase 3 - job titles, role assignment and hardening (2026-12-10, v3.0.0)

**Commit:** `098776e` (`Phase 3: job titles, secure role assignment, and
production hardening`).

Delivered:

- Searchable, grouped job-title catalogue.
- Job titles are not roles: registration records a *requested* role.
- Administrator approval of role requests, with session revocation.
- Additional security headers, rate limiting and redaction.
- Knowledge management and evaluation lab refinement.

Verification: `test_job_titles_and_roles.py` (7 tests) plus Playwright journeys.
Screenshots: `docs/screenshots/phase-3/`.

## Phase 4 - concurrency, observability and operations (2026-12-10, v4.0.0)

**Commit:** `741ddc4` (`Phase 4: concurrent execution, observability, and
operations`).

Delivered:

- Bounded in-process workflow pool (`MAX_CONCURRENT_WORKFLOWS`, default 4).
- Per-thread SQLite checkpointers with WAL and busy timeout.
- Per-investigation locks, cancellation, resume and SSE replay.
- Metrics, health/readiness separation, structured logs and request ids.
- Operations guide, backup/restore shell scripts and incident procedures.
- Fixed a cancellation check-then-write race with a conditional status update.

Verification: `test_phase4_operations.py`, a 6/6 cancellation stress loop, and
the full suite (67 tests at that time).

## Phase 5 - final integration and production verification (2026-12-11, v5.0.0)

**Commit:** the Phase 5 commit on `main` (see `git log`).

### Added

- **Alembic** as the authoritative migration path (`0001_baseline`,
  `0002_legacy_reconcile`, `0003_resolution_status_width`) with automatic
  upgrade/stamp on startup.
- `backend/app/repair.py`: idempotent startup repair for shared checkpoint
  threads.
- `scripts/backup.ps1` and `scripts/restore.ps1` (Windows equivalents of the
  shell scripts), plus a real restore drill.
- `backend/tests/test_phase5_integrity.py`: three regression tests for the
  defects below.
- `frontend/scripts/capture-phase5.mjs`: reproducible screenshot capture.
- Architecture SVGs, Phase 5 screenshot set and the documentation suite.

### Fixed during final verification

1. **Shared LangGraph checkpoint (`inv-None`).** The thread id was built from
   `inv.id` before the database generated it, so every investigation shared one
   checkpoint. This leaked graph state between unrelated requests. Creation now
   uses a unique `inv-<time_ns>` at insert and the id is never rewritten;
   existing rows are repaired at startup. Non-terminal affected rows are failed
   with an explanation and pending approvals invalidated rather than executed
   against untrusted state. Seven production rows were repaired.
2. **`resolution_status` truncation.** The executor writes
   `mitigated_pending_business_verification` (37 chars) into a `VARCHAR(32)`.
   PostgreSQL raised `StringDataRightTruncation` *after* the tool ran, leaving
   the execution record `running`. The column is now 64 chars (revision `0003`)
   and the execution node persists failures defensively.
3. **Stale execution state in the report.** The finaliser now reads the
   persisted `ExecutionRecord` as the source of truth instead of graph state.
4. **Stale UI version label.** `v3.0` in the shell was replaced with `v5.0`; the
   API version is `5.0.0`.

### Verified

- Backend: **70 passed**.
- Frontend: TypeScript/Vite build passed, **13 Vitest tests passed**.
- E2E: **4 Playwright journeys passed** against a deterministic server.
- Live: `INC-2026-0008`, mode `live`, `completed` / `resolved_verified`,
  10 model calls, 28,481 tokens, real probe, human approval by a different user,
  zero degraded events.
- Migrations: fresh, legacy and production databases clean; 22 tables.
- Docker: reproducible build exit 0; health/ready/SPA/login verified.
- Backup: dump + app archive restored into an isolated database and served by a
  throwaway container.

See [FINAL_VERIFICATION.md](FINAL_VERIFICATION.md) for the evidence table.

## Phase 6 - reference-aligned authentication experience (2026-12-11, v6.0.0)

**Commit:** `8ffefa387c92d58842df2b35008a7b6eb8bd0df4` — "Phase 6: align
authentication with the supplied reference (6.0.0)"; CI run `48717553660`
succeeded.

The supplied reference showed a centred white card on a dark navy field of
network nodes, with five palette swatches. The existing tokens already matched
those swatches exactly, so the phase concentrated on the authentication surface
and on making the reference language explicit across the product.

### Delivered

- A new generated network artwork
  (`frontend/public/assets/login-background.svg`): Deep Storm base, Steel Blue
  signal lines, Pale Sky nodes and scientific rings.
- A rebuilt sign-in card (`frontend/src/pages/Login.tsx`): brand mark, wordmark,
  "Welcome back", labelled email/password with mail and lock affordances, a dark
  navy action and the "Secure enterprise workspace" footer.
- Registration, the demonstration-account disclosure and the tenant-security
  guidance were re-laid out inside the same card without removing controls.
- `frontend/src/pages/Login.test.tsx`: two component tests for the entry point
  and the demo-account preselection.
- `frontend/scripts/capture-phase6.mjs` and eight screenshots, including 390 px
  mobile views.
- Version 6.0.0 in the API and `v6.0` in the shell.

### Verified

- Backend: **70 passed** (21.14 s).
- Frontend: **15 passed** in 4 files (6.39 s) and a clean TypeScript/Vite build
  (6.08 s).
- E2E: **4 Playwright journeys passed** (21.7 s).
- Visual: desktop 1440×900 and mobile 390×844 reviewed; no clipped controls.
- Container: rebuilt and healthy on port 8002 with `/api/health` version
  `6.0.0`.

See [FINAL_VERIFICATION.md](FINAL_VERIFICATION.md) for the current evidence
table.

## Release 6.1.0 - hardening, glass sign-in and closure (2026-12-13)

**Commit:** `169c908`, `a1918bf`, `04e93df` and `eeca527` on `main`; CI run
`49076580747` passed.

This release collects the post-6.0.0 authentication work and closes the two
engineering gaps that were carried forward: development-toolchain advisories and
silent demo seeding in production.

### Delivered

- Frosted-glass sign-in card with saturated backdrop blur, top highlight and
  sheen; fields, tabs and the demo panel share the treatment.
- Dependency-free 3D constellation with perspective projection, depth shading
  and pointer parallax, plus reduced-motion, hidden-tab and DPR guards.
- Visible demo credential hand-off: card glow, field flash, collapsed chooser,
  focused email field and a confirmation toast.
- Live password meter, inline server-field errors, strong-password suggestion,
  copyable join codes and a Caps Lock hint.
- Production demo-seeding guard with a second explicit opt-in; the Compose review
  stack opts in and warns at startup.
- Playwright coverage of the demo hand-off and 5 backend guard tests.

### Fixed / hardened

- Registration no longer shows "The request payload is invalid." for a short
  password; the server names the field and rule and the UI renders it inline.
- Playwright sign-in navigation retries until the fresh form renders, removing
  the `ERR_ABORTED` flake seen when switching roles.
- Vite 8 / Vitest 5 upgrade removes all 6 development-toolchain advisories.

### Verified

- Backend **79 passed**; frontend **18 passed**; build passed; Playwright
  **6 passed**; `npm audit` **0**.
- Container rebuilt and healthy on port 8002 with version `6.1.0`; 10 users and
  12 investigations preserved.
- Desktop and 390 px login captures regenerated.

See [FINAL_VERIFICATION.md](FINAL_VERIFICATION.md) for the evidence table.

---

## Cross-phase decisions

| Decision | Rationale |
|---|---|
| Keep the deterministic reasoner | The app must remain demonstrable without a paid/live key, and every fallback artefact is labelled |
| Demo GitHub adapter | Avoids unauthorised external writes while still exercising the approval and verification path |
| Alembic plus legacy bridge | Existing databases had real data; a hard reset was not acceptable |
| Single application image | Simplifies deployment and keeps the SPA and API on one origin |
| No public deployment | Not authorised; no hosting credentials were provided |

## Known gaps carried forward

- Full live evaluation across all workflow cases is quota-bound on the free
  tier; the unit/deterministic layer runs completely, and one full live
  investigation was verified end to end.
- Horizontal scaling needs a shared queue and a non-SQLite checkpointer.
- Public deployment remains unauthorised and without credentials.
- Billing and outbound email/SMS remain intentional architecture-only
  boundaries, not unfinished code paths.
