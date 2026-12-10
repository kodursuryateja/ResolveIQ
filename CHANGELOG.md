# Changelog

All notable changes to ResolveIQ are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
semantic versioning for application releases.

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
