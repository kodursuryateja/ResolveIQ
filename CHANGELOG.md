# Changelog

All notable changes to ResolveIQ are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
semantic versioning for application releases.

---

## [6.2.0] — 2026-12-14 — Durable Render + Neon cloud deployment

### Added

- **`render.yaml`** defines a single free Render Docker web service with a
  `/api/health` check, generated `SECRET_KEY`, and prompted
  `DATABASE_URL` / `GEMINI_API_KEY` secrets. No disk, paid plan or domain.
- **PostgreSQL LangGraph checkpoints**
  (`langgraph-checkpoint-postgres==2.0.25`): pending approvals, clarifications
  and in-flight graph state survive container restarts and redeploys. The
  checkpointer uses a small `psycopg_pool` pool and is selected automatically
  when `DATABASE_URL` is PostgreSQL (`CHECKPOINT_BACKEND=auto`).
- **Configurable knowledge backend** (`KNOWLEDGE_BACKEND`):
  `sqlite-cosine` reads the chunks and Gemini embeddings already stored in
  PostgreSQL, avoiding Chroma's ephemeral on-disk index and its memory cost.
- Cloud deployment guide at `docs/RENDER_NEON_DEPLOYMENT.md`.

### Changed

- The container honours Render's injected `PORT` and still defaults to `8000`
  for Docker Compose.
- PostgreSQL engine tuning: bounded pool, pre-ping and connection recycling for
  managed/serverless databases.
- Free-tier profile: one worker, two concurrent investigations, two checkpoint
  connections and a 120 requests/minute per-client HTTP limit.

### Tests

- Added cloud configuration regressions for DSN normalisation, checkpoint
  backend selection and the low-memory vector backend.

---

## [6.1.5] — 2026-12-14 — Fast failover when a model misses its deadline

### Fixed

- A `504 DEADLINE_EXCEEDED` response is now **terminal for that model within the
  call**. The client used to retry it three times at the full request deadline
  before trying the fallback, so one agent node could wait minutes and an
  investigation looked as if it had hung.
- A model that misses its deadline is skipped for **120 seconds** process-wide,
  so the remaining agent nodes go directly to the working fallback instead of
  re-stalling on the same model.

### Changed

- The per-request deadline default is **30 seconds** (was 60). A healthy model
  still answers in seconds; a stalled one fails over quickly.
- The default primary model is **`gemini-3.5-flash-lite`**, with
  `gemini-3-flash-preview` as the last-resort fallback. The preview model
  repeatedly returned `504` and exhausts its 20-request daily free-tier quota.
- Daily-quota `429` handling is unchanged: the provider's retry delay sets the
  cooldown and short per-minute limits still retry with bounded backoff.

### Tests

- Added deadline regressions: one attempt then fallback, cooldown for later
  calls, and a fail-fast error when every model stalls.

---

## [6.1.4] — 2026-12-14 — Personal notifications pop out at sign-in

### Added

- Signing in now opens a **notification pop-up** with that account's own unread
  notifications: the count, request id, type badge and a direct link to the
  record. Rows are scoped by `user_id` on the server, so the pop-up can never
  show another person's or organisation's inbox.
- **Live arrivals** appear as a dismissible toast while the session is open, and
  the header bell is highlighted in amber with the unread count until the inbox
  is read.
- The pop-up can **mark everything read** or open the full in-app inbox in one
  click.

### Changed

- Dismissing the pop-up is remembered for the browser session; a fresh sign-in
  always surfaces unread items again, while a reload does not nag.

### Documentation

- README, API reference and build status describe the sign-in pop-up and the
  unread-only list, and the regression suite covers unread scoping and
  cross-organisation isolation.

---

## [6.1.3] — 2026-12-14 — Faster investigations, explicit approval gate and AI assistant

### Added

- A role-aware **Ask ResolveIQ** assistant is available on every signed-in page.
  It answers only from records the caller may already read, discloses whether a
  live model or the deterministic rules engine produced the answer, and never
  approves, executes or mutates anything.
- Each role gets its own **“Try an example”** prompts in the assistant and its
  own prefilled example requests on the New request form (customer,
  administrator, responder, approver and vendor).
- A persistent **Approval gate** card explains the mandatory human control even
  before an approval exists, and turns into the full decision card when one is
  raised.

### Changed

- A request that is paused for clarification or administrator approval now
  shows a prominent amber banner at the top of the workspace, with a direct
  “Answer now” / “Review decision” action. The clarification box scrolls into
  view and receives focus automatically.
- When an approval is created, the organisation's **administrators and
  approvers are notified** in-app, with the request id, title and a deep link.
  Separation of duties is still enforced at decision time.
- Approval copy consistently names “an administrator or approver in your
  organisation” instead of an unspecified authorised role.

### Fixed

- An investigation no longer spends roughly a minute per agent retrying a model
  whose **daily quota is exhausted**. A process-wide cooldown skips that model
  immediately and uses the configured fallback; per-minute rate limits still
  back off normally. When every model is blocked the client fails fast instead
  of sleeping through retry hints measured in hours.
- The approval list's `notifications_sent` counter now counts decision
  notifications only, so pre-decision gate notifications do not inflate it.

### Documentation

- README, API reference, deployment guide and build status describe the
  assistant endpoints, the approval gate behaviour and the model cooldown.

---

## [6.1.2] — 2026-12-13 — Live model activation and accurate fallback wording

### Fixed

- Docker Compose now receives `GEMINI_API_KEY` from the repository-root `.env`.
  A key that existed only in `backend/.env` was never passed to the container,
  so `/api/health` reported `llm_configured: false` and every investigation ran
  deterministically even though the key was valid.
- The default primary model is `gemini-3-flash-preview` with
  `gemini-3.5-flash-lite` as fallback and a 60-second deadline.
  `gemini-3.5-flash` spent its whole output budget on internal reasoning and
  could exceed the previous 45-second deadline before emitting text.
- Sidebar and investigation-banner copy describes the rules engine without
  asserting that no API key exists, and no longer tells operators to set a key
  on historical deterministic runs.
- Embedding indexing raises instead of silently mixing hashing and Gemini
  vectors. A transient query failure falls back for that call only, and startup
  repairs only documents whose stored vector dimension is wrong.

### Documentation

- README explains the difference between the Compose root `.env` and
  `backend/.env`, and records the live verification run.

---

## [6.1.1] — 2026-12-13 — Review feedback fixes

### Changed

- The password minimum is now **8 characters** (uppercase, lowercase and digit
  still required; symbol optional) across registration, password change,
  administrator-created accounts, the live meter and the server 422 message.
- The Approval Center shows inline **Approve / Reject** actions for rows the
  current user may decide, and explains every blocked decision with a precise
  reason (`separation_of_duties`, `risk_ceiling`, `missing_permission`,
  `tenant_scope`, `request_unavailable`, `not_pending`).
- The deterministic reasoning engine titles order-cancellation reports from the
  described symptoms instead of the placeholder "Unspecified service
  disruption", and only claims a payment-capture failure when the report
  mentions the payment path. Existing rows with that placeholder are repaired
  once at startup from their stored request text.
- The deterministic-mode banner describes the rule-based engine without
  assuming why the run was deterministic.
- The investigation workspace labels SSE state as **live stream**,
  **connecting stream**, **stream retrying** or **stream complete**, and
  explicitly releases finished stream readers.
- The job-title chooser scrolls only its option list and contains wheel/touch
  scrolling, so the page no longer scrolls behind the dropdown.

### Documentation

- README lists demo emails and the shared demo password together and adds a
  role-by-role example ticket script for reviewing each workspace.

---

## [6.1.0] — 2026-12-13 — Hardened authentication and operations

### Added

- A dependency-free 3D constellation behind the sign-in card
  (`LoginScene.tsx`): 46 nodes on a Fibonacci sphere, perspective projection,
  depth sorting, depth shading and pointer parallax, with a static frame under
  `prefers-reduced-motion`.
- A frosted-glass sign-in surface with saturated backdrop blur, top highlight
  and sheen, plus matching glass treatment for fields, tabs and the demo panel.
- A visible demonstration-account hand-off: card glow, field flash, collapsed
  chooser, focused email field and a reduced-motion-aware toast naming the
  filled account.
- A live password meter and rule checklist (`PasswordMeter.tsx`), one-click
  strong-password suggestion, inline field errors mapped from server `fields`,
  copyable join codes and a Caps Lock hint.
- A production demo-seeding guard: `seed_users()` fails closed and
  `demo_credentials()` returns nothing when `ENVIRONMENT=production` is combined
  with `SEED_DEMO_USERS=true` unless
  `ALLOW_DEMO_SEEDING_IN_PRODUCTION=true` is also set.
- `backend/tests/test_production_guards.py` (5 tests) and a Playwright journey
  for the demo credential hand-off.

### Changed

- Toolchain upgraded to **Vite 8** (Rolldown), **Vitest 5** and
  `@vitejs/plugin-react` 6. The production build is faster (~3.6 s) and smaller
  (~388 kB main bundle, 124 kB gzip).
- API and UI version advanced to **6.1.0** / **v6.1**.
- The Compose review stack now opts in explicitly to demo seeding in production
  and logs a startup warning.
- Request-validation failures name the failing field and rule instead of
  surfacing an opaque payload message.

### Security

- `npm audit` reports **0 vulnerabilities**, including the development
  toolchain (previously 6 in Vitest/Vite/esbuild/tinypool).
- Demo accounts can no longer be created silently in production.

### Verified

- Backend **79 passed** (26.13 s); frontend **18 passed** (5.16 s); production
  build passed (2.62 s); Playwright **6 passed** (31.5 s).
- Live container healthy on port 8002 with `/api/health` version `6.1.0`; data
  preserved (10 users, 12 investigations).
- Login evidence regenerated (desktop glass/3D, mobile, password guidance,
  inline validation and the demo hand-off).

---

## [6.0.0] – 2026-12-11 – Phase 6: reference-aligned authentication experience

### Added

- A centred Cloud White sign-in card over a generated Deep Storm network field,
  matching the supplied design reference: brand mark, "Welcome back", labelled
  email/password fields, dark navy action and "Secure enterprise workspace"
  footer.
- `frontend/public/assets/login-background.svg`: an accessible, decorative
  constellation background using Steel Blue and Pale Sky signals.
- `frontend/src/pages/Login.test.tsx`: two component tests covering the new
  entry point and the demonstration-account disclosure.
- `frontend/scripts/capture-phase6.mjs` and 8 authentication/design screenshots
  (desktop, registration, demo accounts and 390 px mobile).
- Approval Center now exposes the persisted requester (name, job title,
  authorised work email, organisation), request id, original submission time,
  approval id/time, assigned responder and proposed action in the queue and
  detail. The decision row is immutable and history also shows the subsequent
  request status.
- Durable approval-decision notifications for the requester (and the responder
  for reject/change), with unread badge, header bell, notification history, mark
  read / mark all read, request navigation and a caller-scoped SSE stream.
- `frontend/scripts/capture-phase6-approvals.mjs` and 10 approval/notification
  screenshots (queue, details, history, workflow, dashboard, bell and the three
  decision cards).

### Changed

- The sign-in surface now uses the five reference swatches as its visual system:
  Deep Storm `#1E293B`, Storm Gray `#344054`, Steel Blue `#7EA5C7`,
  Pale Sky `#DCEAF7` and Cloud White `#F8FAFC`.
- Email/password fields gained mail and lock affordances; the primary button is
  taller and Deep Storm, with a visible arrow.
- Registration, role-request guidance, demo-account preselection and tenant
  security copy were re-laid out inside the reference card without removing any
  control.
- API and UI version advanced to **6.0.0** / **v6.0**.
- Approval decisions no longer overwrite `approvals.status`: the human decision
  stays `approved`/`rejected`/`changes_requested`, while execution and
  verification outcomes stay on the execution record. A partial (demo)
  execution keeps the request in progress, never resolved.
- Alembic `0004_notification_decision` and `0005_approval_decision_status`
  extend the schema and normalise legacy rows without deleting data.

### Verified

- Backend **73 passed**; frontend **15 passed** in 4 files; production build
  passed; Playwright **5 passed**.
- Desktop (1440 x 900) and mobile (390 x 844) sign-in/register layouts captured
  and reviewed, plus 10 approval/notification captures at 1500 x 1100.
- The running container is healthy on port 8002 with version 6.0.0.

---

## [5.0.0] – 2026-12-11 – Phase 5: final integration and production verification

### Added

- Alembic migration history: `0001_baseline`, `0002_legacy_reconcile` and
  `0003_resolution_status_width`, applied automatically on startup with legacy
  database stamping.
- `backend/app/repair.py`, an idempotent startup repair for investigations that
  shared a LangGraph checkpoint thread.
- `scripts/backup.ps1` and `scripts/restore.ps1` for Windows hosts, mirroring the
  shell scripts.
- `backend/tests/test_phase5_integrity.py` (3 regression tests).
- `frontend/scripts/capture-phase5.mjs` and 25 Phase 5 screenshots.
- Architecture diagrams, phase screenshot folders and the documentation suite
  (`WORKFLOW`, `HUMAN_APPROVAL`, `API_REFERENCE`, `SECURITY`, `DEPLOYMENT`,
  `USER_GUIDE`, `DEVELOPMENT_TIMELINE`, `FINAL_VERIFICATION`).
- Playwright configuration now skips its bundled web server when
  `PLAYWRIGHT_BASE_URL` is set, so the suite can target an existing stack.

### Changed

- API and UI version advanced to 5.0.0; the stale `v3.0` shell label replaced.
- Checkpoint thread ids are generated uniquely at insert and never rewritten
  from an unflushed primary key.
- The execution node persists failures defensively and the finaliser reads the
  persisted `ExecutionRecord` as the source of truth.
- Docker image rebuilt reproducibly with BuildKit and promoted to the running
  stack.

### Fixed

- Cross-investigation state leakage caused by `thread_id = inv-None`.
- `resolution_status` truncation (`VARCHAR(32)` vs a 37-character label) that
  left an execution record `running` after the tool had already executed.
- Stale execution state borrowed by a report after a failed run.
- Cancellation race between a late worker and a terminal status (conditional
  `persist_status` update).
- Legacy schema drift: missing indexes, foreign keys, nullability/defaults and
  the `allowed_roles` JSON type.

### Security

- Startup repair fails non-terminal investigations whose checkpoint state was
  shared and invalidates their pending approvals instead of executing them.
- Full audit confirms production dependencies have 0 known vulnerabilities;
  remaining advisories are confined to the dev/test toolchain and documented.

### Verified

- Backend 70 passed; frontend build + 13 Vitest tests; 4 Playwright journeys.
- Live `INC-2026-0008`: `completed` / `resolved_verified`, zero degraded events,
  human approval by a different user, real external probe.
- Fresh, legacy and production migrations clean; backup restored into an
  isolated database and served successfully.
- Reproducible Docker build exit 0; health, readiness, SPA and login verified.

---

## [4.0.0] – 2026-12-10 – Phase 4: concurrency, observability and operations

### Added

- **Concurrent workflow execution.** A bounded in-process worker pool
  (`MAX_CONCURRENT_WORKFLOWS`, default 4) replaces the Phase 3 global execution
  lock. Each worker thread owns its own LangGraph SQLite checkpointer (WAL mode +
  busy timeout), so independent investigations progress at the same time.
- **Operational metrics** at `GET /api/metrics` (permission `settings:read`,
  tenant-scoped): active and peak workers, capacity, investigation totals,
  verified-resolution rate, mean latency, knowledge index size and model
  configuration. `/api/health` now reports `max_concurrent_workflows`.
- **CI pipeline** (`.github/workflows/ci.yml`) for backend Pytest, frontend
  type-check/Vitest/build and a deterministic Playwright E2E job with no paid
  model calls.
- **Backup and restore tooling** (`scripts/backup.sh`, `scripts/restore.sh`) with a
  timestamped PostgreSQL dump, application-data archive and manifest.
- **Operations guide** (`docs/OPERATIONS.md`) covering the runtime model, metrics,
  alerting signals, CI, backup drills and dependency status.
- **Four Phase 4 backend tests** proving per-thread checkpointers, worker capacity in
  health, permission-checked metrics and genuine two-investigation concurrency
  (barrier-based; would deadlock under the old global lock).

### Changed

- Terminal workflow statuses (`completed`, `partially_completed`, `rejected`) are
  now persisted authoritatively by the runtime finaliser instead of relying only on
  the graph's report node.
- `react-router-dom` upgraded from v6 to **7.18.7**, removing the high-severity
  advisory from the shipped SPA.
- API version is `4.0.0`; `/api/health` and `/api/metrics` report it.
- Docker Compose forwards `MAX_CONCURRENT_WORKFLOWS` and
  `CHECKPOINT_BUSY_TIMEOUT_MS`.

### Fixed

- Two fresh checkpoint connections could race on `PRAGMA journal_mode=WAL` and
  fail with `database is locked`; WAL initialisation is now performed once under a
  lock.
- A workflow that returned a successful terminal status but did not persist it
  could remain `created`; the finaliser now records the returned terminal status.

### Security

- The React Router advisory is resolved; remaining `npm audit` findings are in the
  Vitest/Vite development toolchain and are documented.
- Metrics are permission-checked and tenant-scoped; no cross-tenant counts leak.
- No new external service, payment path, email/SMS delivery or live GitHub write
  was enabled.

---

## [3.0.0] – 2026-12-10 – Phase 3: job titles, secure role assignment and hardening

### Added

- **Server-owned job-title catalogue** (`backend/app/services/job_titles.py`) with
  six groups (business, technical, management, administrative, vendor, other),
  role requests, responsibilities and verification guidance. The browser never
  invents a title: ids are validated by the API.
- **Searchable grouped job-title combobox** (`JobTitleCombobox.tsx`) with keyboard
  navigation, grouped results, role/responsibility preview, mobile layout and a
  custom "Other" title that still requires verification.
- **Secure role-request workflow**: self-registration always creates a `customer`;
  a privileged title records `requested_role` + `role_status="pending"`; only an
  administrator can approve or reject it. Approval updates the assigned role,
  increments `token_version` (revoking live sessions) and writes an audit event.
- **Admin role-request queue** and pending/rejected banners on the member profile.
- **Phase 3 schema migration** adding `job_title_id`, `requested_role`,
  `role_status` and `verification_status` with backfill for existing accounts.
- **Hardening headers**: Content-Security-Policy, COOP, Permissions-Policy and the
  existing security headers, with Swagger/ReDoc CDN assets explicitly allowed.
- **Model-reliability controls**: bounded primary→fallback model fallback, explicit
  HTTP timeout, retry classification, provider `retryDelay` parsing, adaptive
  429 pacing and honest deterministic fallback.
- **Embedding compatibility check** that recreates the Chroma collection and
  reindexes knowledge when the provider dimension changes.
- **13 new automated tests**: 7 job-title/role tests and 4 LLM reliability tests on
  the backend; `JobTitleCombobox.test.tsx` on the frontend; a fourth Playwright
  journey for title request + administrator approval.

### Changed

- Default Gemini model is now `gemini-3.5-flash` with `gemini-3.5-flash-lite` as
  fallback. The retired `gemini-2.5-flash` is no longer used.
- API version is `3.0.0`; `/api/health` reports it.
- Demo seeding is gated by `SEED_DEMO_USERS`; the demonstration chooser is clearly
  labelled and the login form is never pre-filled.

### Fixed

- Retired-model 404s, 503/504 provider failures and free-tier 429 limits no
  longer break a run: they retry, pace or degrade with a visible label.
- A stale 512-dimension Chroma index was detected at startup and rebuilt for the
  3072-dimension embedding model.
- Profile role-request resolution now records the requested role when an
  administrator approves a title that matches the already-assigned role.

### Security

- Password hashing (PBKDF2), revocable JWT sessions, rate limiting, CSRF/CORS
  controls, input validation, RBAC and tenant isolation remain enforced.
- No secrets are committed or logged; `.env` files stay ignored.
- Payments, email/SMS and paid external services remain disabled.

---

## [2.0.0] – 2026-12-09 – Phase 2: multi-tenant enterprise roles

### Added

- **Five canonical roles** — `customer`, `admin`, `responder`, `approver`,
  `vendor` — with an explicit permission map and per-role approval ceilings.
  Legacy `requester`/`viewer` values normalise to `customer`.
- **Real multi-tenancy** — organisations, membership, vendor records and scoped
  queries for requests, timelines, SSE, reports, approvals, knowledge, audit,
  notifications and billing. Cross-tenant reads return 404.
- **Registration and account lifecycle** — public self-registration restricted to
  the `customer` role and a tenant join code; admin-only creation of privileged
  users and vendors; profile editing; account status; last-login tracking.
- **Session management** — revocable JWT sessions (`token_version`), logout,
  inactive-account rejection, session records with IP/user agent.
- **Service-request lifecycle** — persisted transitions through `submitted`,
  `triaged`, `in_progress`, `awaiting_customer`, `awaiting_approval`, `resolved`,
  `closed`, `failed`, `escalated`, with actor, note, timestamp and role checks.
- **Assignment and conversation** — responder assignment to a colleague and/or
  vendor, priority, tenant-scoped messages with notifications to the other party.
- **In-app notifications** — per-user inbox, unread count, read/read-all, tenant
  scoping. No email or SMS delivery.
- **Billing (architecture only)** — plans, usage, invoices and a read-only
  summary; `payment_processing` is permanently `false`. No gateway, checkout,
  refund or paid-service path.
- **Role-specific dashboards** — genuinely different metrics, queues, panels and
  navigation for all five roles, with post-login redirect to the right dashboard.
- **New pages** — Notifications, Profile, Organisation console (admin) and
  Billing (read-only demonstration).
- **Lifecycle history and conversation tabs** in the investigation workspace.
- **Idempotent schema migration** (`app/migrations.py`) that adds Phase 2 columns
  and backfills tenant identifiers without deleting existing data; works on
  SQLite and PostgreSQL.
- **Two seeded tenants** — Northwind Retail and Contoso Health — with seven demo
  users, vendors, billing stubs and join codes, all labelled as demonstration.
- **Test coverage** — backend suite grew from 41 to **52 tests**, including a
  dedicated enterprise-isolation module; frontend unit tests grew to **12**.
- **Documentation** — `APPLICATION_VERIFICATION.md`, `CHANGELOG.md`, this release,
  updated README, build status and traceability, plus local screenshots and
  reference images under `docs/`.

### Changed

- Investigation responses now include organisation, lifecycle, priority,
  assignment, customer-visible lifecycle history and messages.
- Workflow start/approval now records real lifecycle transitions instead of
  assigning the status directly.
- Login page rebuilt as a minimal centred form on a text-free local SVG
  background, with a labelled demo-account chooser and registration tab. The form
  no longer pre-fills credentials.
- Navigation, identity block, notification bell and profile menu are role-aware.
- Incident history is presented as a tenant-scoped service-request register.
- Default Docker host port remains configurable (`APP_PORT`, default 8002) so
  other local services keep their ports.

### Fixed

- Rejected investigations no longer flash a terminal status before the report is
  written; cancellation is durable and cannot be overwritten by a late worker.
- LangGraph's SQLite checkpointer shares one connection, which made concurrent
  graph invocations intermittently fail. Graph execution is now serialised, and
  graph construction is guarded. Two consecutive full backend runs passed.
- PostgreSQL migration failures (boolean defaults, aborted transactions) fixed
  with dialect-neutral DDL and savepoints.
- Session/role races in the frontend now wait for session restoration before
  redirecting; revoked or stale tokens return the user to login.

### Security

- Every protected endpoint validates authentication, role, organisation
  membership, resource ownership/assignment and permission **server-side**.
  Frontend guards are cosmetic.
- Vendors cannot list billing, manage users, create requests or approve actions.
- An approver cannot decide a request they raised (separation of duties).
- Public registration cannot request or receive a privileged role.
- Demo credentials are only listed when `SEED_DEMO_USERS=true`; enabling demo
  seeding in `ENVIRONMENT=production` now logs an explicit warning.

### Not included (deliberately)

- Live payments or paid plans.
- Email/SMS/push notification delivery.
- External deployment, registry push or repository remote configuration.

---

## [1.0.0] — 2026-12-09 — Phase 1: agentic vertical slice

### Added

- FastAPI + LangGraph investigation engine with 15 nodes, conditional routing,
  bounded replanning, durable checkpoints and resumable human-approval interrupts.
- Real external health probes with SSRF protection, allowlisted tools, typed
  schemas, timeouts and retries; labelled demo GitHub adapter.
- Enterprise RAG with ChromaDB primary, SQLite cosine fallback, Gemini/hash
  embeddings, citations and corpus management.
- Claim-level verification (citation existence, overlap, contradiction) and
  honest recommended/executed/verified separation.
- Risk-based approval matrix, parameter-hash integrity, idempotency and audit.
- Evaluation lab with a versioned dataset, per-case assertions and honest nulls.
- React SPA with the original nine pages, Storm Gray / Pale Sky design system,
  SSE live workspace and responsive layout.
- Docker Compose stack (app + PostgreSQL), CI workflow and Phase 1 documentation.

### Notes

- Live Gemini was not configured because no API key was supplied; the labelled
  deterministic reasoner was used instead.
- Docker TLS limitations on this host were documented; the committed Dockerfile
  keeps the standard dependency install path.
