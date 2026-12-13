# Requirements traceability

Every requirement is mapped to the code that implements it and the check that
verifies it. “Demo” entries are intentionally fictional and labelled in the
product; they are not claimed as live integrations.

| # | Requirement | Implementation | Verification | Status |
|---|---|---|---|---|
| 1 | Agentic platform for enterprise IT incident investigation | `backend/app/agents/*`, `backend/app/routers/investigations.py`, `frontend/src/pages/InvestigationWorkspace.tsx` | `tests/test_workflow_api.py`, Playwright investigation journey | Met |
| 2 | LangGraph multi-step state machine with conditional routing | `agents/graph.py` (15 nodes, conditional edges), `agents/nodes.py` | `test_full_investigation_with_approval_and_verification` | Met |
| 3 | Bounded replanning and clarification | `graph.py` (`replan`, `route_after_analyze`), `nodes.py` (`interpret_node`) | workflow tests; ambiguity case in evaluation dataset | Met |
| 4 | Durable checkpoints and resumable interrupt | `agents/graph.py` (`SqliteSaver`), `agents/workflow.py` | `test_full_investigation…` (pause → approve → resume) | Met |
| 5 | Gemini reasoning + structured output | `agents/llm.py`, `agents/prompts.py`, `agents/schemas.py` | unit contracts; skipped live calls without a key | Implemented, unconfigured |
| 6 | Honest offline fallback | `agents/fallback.py`, `config.allow_deterministic_fallback` | `mode == "deterministic"` asserted in workflow test | Met |
| 7 | Per-investigation LLM budgets | `config.py`, `agents/llm.py`, `nodes.py` | settings exposure test; workflow completion within budget | Met |
| 8 | Enterprise RAG with citations | `knowledge/embeddings.py`, `store.py`, `service.py`, `tools/knowledge.py` | `tests/test_knowledge.py` (search, citations, upload, delete, RBAC) | Met |
| 9 | Chroma primary + SQLite cosine fallback | `knowledge/store.py` | backend reported in health/stats; `test_seeded_corpus_is_indexed` | Met |
| 10 | Gemini embeddings + deterministic fallback | `knowledge/embeddings.py` | backend label surfaced in API/UI | Met |
| 11 | Real external tool calls | `tools/health.py`, `tools/github.py`, `tools/base.py` | live trace: `check_service_health` 1527 ms, demo flags on GitHub | Met |
| 12 | Tool allowlist, schemas, timeout, retry | `tools/base.py`, `routers/system.py` `/tools` | `test_tool_registry_is_allowlisted_and_has_no_credentials` | Met |
| 13 | SSRF / metadata / redirect protection | `tools/health.py` (`assert_safe_url`, redirect validation) | `test_ssrf_guard_blocks_internal_and_unsupported_targets` | Met |
| 14 | No destructive actions | `tools/*` (only `github_create_issue` writes; no shell/restart/DB mutation) | tool registry test; architecture review | Met |
| 15 | Human approval before state change | `agents/nodes.py` (`await_approval`), `routers/approvals.py` | `test_unauthorised_approval_is_denied_server_side` | Met |
| 16 | Server-side RBAC | `security.py` (roles, permissions, `can_approve`) | `tests/test_auth.py`, `test_security_and_verification.py` | Met |
| 17 | Risk-based approval matrix | `security.py`, `/settings` exposure | `test_risk_approval_matrix_is_least_privilege` | Met |
| 18 | Approval parameter integrity + idempotency | `routers/approvals.py` (`params_hash`, idempotent replay) | stale-hash 409 and duplicate-decision assertions | Met |
| 19 | Rejection prevents all execution | `graph.py` (`rejected`), `routers/approvals.py` | `test_rejection_prevents_all_execution` | Met |
| 20 | Request-changes re-planning | `graph.py` (`request_changes_node`, max 1 round) | covered by approval flow; UI action + worker resume | Met |
| 21 | Hallucination / citation verification | `services/verification.py`, `agents/nodes.py` (`verify_node`) | 3 verification unit tests + live groundedness 67% | Met |
| 22 | Recommended vs executed vs verified | `models.ResolutionStatus`, `nodes.py` report builders, `domain.tsx` badges | workflow test asserts `demo_execution_unverified` and `verified=false` | Met |
| 23 | Evaluation with real metrics, no fabricated scores | `evaluation/dataset.py`, `runner.py`, `routers/evaluations.py` | `tests/test_evaluation_api.py` (nulls when denominator 0) | Met |
| 24 | Evaluation Lab UI | `frontend/src/pages/EvaluationLab.tsx` | Playwright page visit; unit-only run smoke | Met |
| 25 | Nine required pages | `frontend/src/pages/*`, routes in `App.tsx` | Playwright static-views test + investigation workspace journey | Met |
| 26 | Flagship three-panel workspace | `frontend/src/pages/InvestigationWorkspace.tsx` | Playwright investigation journey | Met |
| 27 | Real-time progress | `routers/investigations.py` SSE, `lib/stream.ts` | SSE assertions in `test_timeline_and_report_contracts`; live UI updates | Met |
| 28 | Storm Gray / Pale Sky premium UI | `index.css` tokens, `ui/primitives.tsx`, `layout/AppShell.tsx` | visual build; Playwright screenshots on failure | Met |
| 29 | React + TS + Vite + Tailwind + Framer Motion + Recharts + Lucide | `frontend/package.json`, configs, pages | `npm run build`, `npm test` | Met |
| 30 | FastAPI + Pydantic + SQLAlchemy | `backend/app/*`, `requirements.txt` | 52 backend tests | Met |
| 31 | SQLite dev → PostgreSQL production | `db.py`, portable models, `psycopg[binary]`, compose `DATABASE_URL` | SQLite tests; Compose stack | Met |
| 32 | Authentication without leaking secrets | `security.py` (JWT), `redact.py`, settings router | `test_settings_response_never_leaks_secrets`, redaction tests | Met |
| 33 | Audit trail | `services/audit.py`, `routers/audit.py`, `AuditLogs.tsx` | `test_audit_access_control_and_contents` | Met |
| 34 | Backend tests (Pytest) | `backend/tests/` | **52 passed** (Phase 2 total) | Met |
| 35 | Frontend tests (Vitest) | `src/lib/format.test.ts`, `src/components/domain.test.tsx` | **12 passed** (Phase 2 total) | Met |
| 36 | E2E tests (Playwright) | `frontend/e2e/app.spec.ts`, `playwright.config.ts` | **3 passed** (Phase 2 total) | Met |
| 37 | Docker deployment | `Dockerfile`, `.dockerignore`, `docker-compose.yml` | image built; compose stack healthy on host port 8002; E2E run inside the stack | Met |
| 38 | GitHub Actions CI | `.github/workflows/ci.yml` (backend, frontend, e2e) | workflow definition reviewed; commands run locally | Met |
| 39 | Environment templates, secrets ignored | `.env.example`, `backend/.env.example`, `.gitignore`, `.dockerignore` | `git status` shows no `.env`; settings test | Met |
| 40 | Documentation | `README.md`, `docs/ARCHITECTURE.md`, this file, `BUILD_STATUS.md` | manual review | Met |
| 41 | Demo data labelled | `knowledge/seed_docs.py`, `tools/github.py`, UI notices | `is_demo` flags in trace; UI labels | Met |
| 42 | GitHub integration (demo for now) | `tools/github.py` demo adapter + real REST client | live trace shows `demo=True`; no real write | Met (demo) |
| 43 | No fake agent progress or metrics | Persisted `WorkflowEvent`, computed metrics, null handling | SSE/timeline tests, evaluation null assertions, live trace | Met |
| 44 | Each phase ends with tests, status docs, local commit | Phase 1: tests green, docs updated, commit `e772212` | `git log` | Met for Phase 1 |

---

## Phase 2 — secure multi-tenant enterprise platform

| # | Requirement | Implementation | Verification | Status |
|---|---|---|---|---|
| P1 | Five genuinely different roles | `security.py` (`ROLE_PERMISSIONS`, `can_approve`), `frontend/src/pages/Dashboard.tsx`, `layout/AppShell.tsx` | Playwright five-role journey; `test_risk_approval_matrix_is_least_privilege` | Met |
| P2 | Role-specific dashboard, nav, metrics, pages and data | `Dashboard.tsx` (five variants), role-aware groups in `AppShell.tsx` | Playwright asserts distinct headings and links per role; screenshots in `docs/screenshots/` | Met |
| P3 | Post-login redirect to the correct dashboard | `Login.tsx` → `/`; `DashboardPage` selects by canonical role | Playwright five-role journey | Met |
| P4 | Real backend auth + persistence (unique ID, email, role, org, status, profile, activity, permissions, sessions) | `models.py`, `security.py`, `migrations.py`, `routers/auth.py` | 52 backend tests incl. `test_enterprise_isolation.py`; live login/session checks | Met |
| P5 | No fake auth or hardcoded role switching | All authorisation via bearer session; permissions returned by API; UI reads server state | `test_protected_endpoint_requires_token`, RBAC tests, cross-tenant tests | Met |
| P6 | Public registration cannot grant privileged roles | `routers/auth.py` forces `customer`; join code resolves tenant; admin assigns other roles | registration tests (`test_public_registration...`, invalid code, role escalation ignored) | Met |
| P7 | Every protected endpoint validates auth, role, org, ownership/assignment, permission | `security.require`, `services/access.py` (`can_access_investigation`, `org_scope`), scoped routers | `tests/test_enterprise_isolation.py` across list/detail/timeline/transition/messages/approvals/RAG/billing/admin | Met |
| P8 | Cross-tenant isolation for requests, incidents, reports, approvals, documents, notifications, billing | org filters in every router; 404 on foreign records; RAG ACL in `knowledge/service.py` | isolation matrix in `APPLICATION_VERIFICATION.md` §4; automated tests | Met |
| P9 | Lifecycle with persisted transitions and role visibility | `services/access.py` (`ALLOWED_LIFECYCLE_TRANSITIONS`, `record_transition`), workspace UI | lifecycle tests; live transitions inspected; workspace lifecycle history card | Met |
| P10 | Activity timeline and conversation | `WorkflowEvent`, `StatusTransition`, `InvestigationMessage`; timeline endpoint; workspace tabs | Playwright conversation check; message/notification tests | Met |
| P11 | In-app notifications only | `Notification` model, `notifications.py`, bell + inbox page | unread/read/read-all tests; Playwright notifications page | Met |
| P12 | Billing architecture without live payments | `billing.py`, `BillingAccount/Plan/Invoice`, `Billing.tsx`; `payment_processing=false` | billing summary test; visual review; no gateway code | Met (design only) |
| P13 | Administrative control of users, roles, vendors, tenant | `routers/admin.py`, `AdminConsole.tsx` | admin/vendor tests; Playwright admin console; cross-tenant 403/404 | Met |
| P14 | Preserve Storm Gray / Pale Sky, accessibility and minimal login | `index.css` tokens, `ui/primitives.tsx`, `Login.tsx`, local SVG assets | production build, screenshots, manual keyboard/semantic review | Met (no AT audit) |
| P15 | Local visual assets only | `frontend/public/assets/*.svg`, `docs/reference-images/`, `docs/screenshots/` | files present; no remote image URLs in login | Met |
| P16 | Do not disturb other running services | `docker-compose.yml` `${APP_PORT:-8002}`; verification used 8002 | `docker ps`; health on 8002 | Met |
| P17 | Each phase: tests, build, backend verify, visual review, docs, commit, push, verify, report | Tests/build/Docker/visuals done; docs updated; commit pushed | remote `main` matched local HEAD | Met |
| P18 | Data-preserving migration | `app/migrations.py` idempotent column additions + backfill | PostgreSQL volume upgraded; suite green | Met |
| P19 | Durable, honest workflow semantics retained | `agents/workflow.py`, `agents/graph.py`, `services/verification.py` | workflow tests; E2E `Demo execution · unverified` | Met |

---

## Phase 3 — job titles, secure role assignment and production hardening

| # | Requirement | Implementation | Verification | Status |
|---|---|---|---|---|
| P20 | Separate job title from system role | `models.User.job_title_id`, `requested_role`, `role_status`; `services/job_titles.py` | `tests/test_job_titles_and_roles.py`; Playwright role-request journey | Met |
| P21 | Searchable grouped job-title dropdown with preview and keyboard navigation | `components/JobTitleCombobox.tsx`, `Login.tsx`, `Profile.tsx`, `AdminConsole.tsx` | `JobTitleCombobox.test.tsx`; Playwright search/select journey; manual keyboard review | Met |
| P22 | Grouped catalogue: business, technical, management, administrative, vendor, other | server-owned `JOB_TITLES` catalogue and groups | catalogue API test; UI groups | Met |
| P23 | Selecting a title never grants privileged access | registration forces `customer`; profile writes `pending`; API ignores client role | `test_technical_title_requests_but_never_grants_responder`, `test_profile_edit_requests_role_but_cannot_escalate` | Met |
| P24 | Only admins assign admin/approver/responder/vendor | `POST /admin/users`, `PATCH /admin/users/{id}`, `POST /admin/role-requests/{id}/decision` all require `user:manage` | role-request tests incl. forged decision 403 and cross-tenant 404 | Met |
| P25 | Admin approval updates role and revokes live sessions | `admin.py` increments `token_version` on decision; JWT carries `ver` | `test_admin_approves_role_request_inside_own_tenant`; re-login permission check | Met |
| P26 | Unknown titles and free-text escalation rejected | `resolve_job_title()` + API validation; `other` requires 2–120 chars | `test_unknown_title_and_other_without_description_are_rejected` | Met |
| P27 | Custom "Other" title supported without privilege | `OTHER_JOB_TITLE` maps to `customer` and requires verification | catalogue test; UI custom field | Met |
| P28 | Live Gemini execution and structured output | `agents/llm.py`, `agents/schemas.py`; primary `gemini-3.5-flash`, fallback `gemini-3.5-flash-lite` | live investigation: `mode=live`, 11 calls, 27,623 tokens, `resolved_verified` | Met (free-tier key) |
| P29 | Timeout, retry/backoff, bounded fallback and honest degradation | HTTP timeout; retryable classification; RetryInfo-aware backoff; adaptive 429 pacing; deterministic fallback labelled | `tests/test_llm_reliability.py` (4 tests); live run recovered from a 504 | Met |
| P30 | Embedding backend/index consistency | `knowledge/store.recreate()`, `ensure_embedding_compatibility()` on startup | startup log: dimension changed 512 → 3072, 10 documents reindexed | Met |
| P31 | Security hardening retained and extended | CSP, COOP, Permissions-Policy, security headers, rate limits, RBAC, input validation, audit | backend tests; `npm audit`; manual header review | Met (see limitations) |
| P32 | Data-preserving migration for Phase 3 fields | `migrations.py` adds/backfills `job_title_id`, `requested_role`, `role_status`, `verification_status` | PostgreSQL startup migration log; existing users backfilled approved | Met |
| P33 | Backend tests (Pytest) | `backend/tests/` incl. `test_job_titles_and_roles.py`, `test_llm_reliability.py` | **63 passed** | Met |
| P34 | Frontend tests (Vitest) | `src/lib/format.test.ts`, `domain.test.tsx`, `JobTitleCombobox.test.tsx`, `pages/Login.test.tsx` | **15 passed** (Phase 6 total) | Met |
| P35 | E2E journey for title request + admin approval | `frontend/e2e/app.spec.ts` | Playwright journey; see verification report | Met |
| P36 | Documentation and GitHub sync | README, build status, traceability, verification, changelog | reviewed; local/remote commit hash matched | Met |

---

## Phase 4 — concurrency, observability and operational maturity

| # | Requirement | Implementation | Verification | Status |
|---|---|---|---|---|
| P37 | Independent investigations run concurrently | `agents/workflow.py` bounded `ThreadPoolExecutor`; global execution lock removed | barrier-based `test_two_investigations_execute_concurrently` | Met |
| P38 | Checkpoint storage is thread-safe | `agents/graph.py` thread-local `SqliteSaver`; WAL initialised once; busy timeout | `test_each_worker_owns_its_own_checkpointer`; full suite | Met |
| P39 | Runtime persists terminal statuses authoritatively | `_finalize` writes `completed` / `partially_completed` / `rejected` | concurrency test; existing workflow suite | Met |
| P40 | Operational metrics from real data | `GET /api/metrics` (tenant-scoped, `settings:read`); health reports capacity | `test_metrics_are_permission_checked_and_tenant_scoped` | Met |
| P41 | CI executes tests and build | `.github/workflows/ci.yml` (backend, frontend, deterministic E2E) | GitHub Actions run `48710150897` on `f05f91b`: all three jobs succeeded | Met |
| P42 | Backup and restore tooling | `scripts/backup.sh`, `scripts/restore.sh`, manifest, git-ignored archives | shell syntax review; documented drill | Met (tooling) |
| P43 | Resolve shipped dependency advisory | `react-router-dom` 7.18.7 | `npm audit`; `tsc`, Vitest and production build | Met |
| P44 | Operational documentation | `docs/OPERATIONS.md`; README, build status, changelog updated | document review | Met |
| P45 | Backend tests (Pytest) | `backend/tests/` incl. `test_phase4_operations.py` | **67 passed** | Met |
| P46 | Frontend tests/build retained | Vitest, `tsc --noEmit`, `vite build` | **15 passed**, clean, build passed | Met |

---

## Phase 5 — final integration and production verification

| # | Requirement | Implementation | Verification | Status |
|---|---|---|---|---|
| P47 | Preserve Phases 1–4 code, data, users, history and UI assets | additive changes only; existing DB rows retained | migrations preserved 9 users / 7 investigations / 10 knowledge documents; Git history linear | Met |
| P48 | Complete a live Gemini investigation end to end | `agents/llm.py`, workflow nodes, `check_service_health` | `INC-2026-0008`, mode `live`, `completed`, `resolved_verified`, 10 calls / 28,481 tokens, 0 degraded events | Met |
| P49 | Genuine human approval lifecycle | approval gate, risk matrix, separation of duties, parameter hash, idempotency | live run approved by a different user; reject/self-approval/hash-mismatch tests | Met |
| P50 | Professional, accessible UI without dead controls or placeholders | 16 pages, role-aware navigation, dialogs, exports | Playwright 4 journeys + 25 final screenshots; audit found no placeholder pages | Met |
| P51 | Durable, reproducible schema migrations | Alembic `0001`–`0003`, legacy stamping, startup upgrade | fresh, legacy and production databases; `alembic check` clean; 22 tables | Met |
| P52 | Reproducible Docker build | multi-stage `Dockerfile`, BuildKit cache mount, non-root runtime | `docker buildx build` exit 0; image booted healthy and served the SPA/login | Met |
| P53 | Backup and restore drill | `scripts/backup.ps1` / `restore.ps1` (and `.sh`), manifest | dump 3,120,041 B + data 1,694,191 B restored to isolated DB; throwaway app served 7 requests | Met |
| P54 | Screenshots for every phase | `docs/screenshots/phase-1..phase-5/` | 25 Phase 5 images; 8 Phase 2 and 3 Phase 3 preserved; Phase 1/4 READMEs state why none exist | Met (with historical gap stated) |
| P55 | Full documentation suite | README + root reports + `docs/{ARCHITECTURE,WORKFLOW,HUMAN_APPROVAL,API_REFERENCE,SECURITY,DEPLOYMENT,OPERATIONS,DEVELOPMENT_TIMELINE,USER_GUIDE,FINAL_VERIFICATION}.md` | documents reviewed against code and live evidence | Met |
| P56 | GitHub sync with verified hashes | commit + push to `origin/main`, no force push | local `HEAD` compared to `git ls-remote origin main` | Met |
| P57 | CI execution evidence | `.github/workflows/ci.yml` | GitHub Actions run queried after push; see `FINAL_VERIFICATION.md` | Verified after push |
| P58 | Backend tests | `pytest tests -q` | **70 passed** | Met |
| P59 | Frontend tests and build | `tsc -b`, `vite build`, `vitest run` | build passed; **15 passed** | Met |
| P60 | Browser journey tests | Playwright against a deterministic server | **4 passed** | Met |
| P61 | Evaluation metrics from real runs | evaluation runner and persisted runs | 6/6 deterministic cases, pass rate 1.0; live run groundedness 0.60 / citation 1.00; nulls where denominators are zero | Met (full live workflow sweep quota-bound) |
| P62 | Failure handling and honest degradation | node error capture, `degraded` events, deterministic fallback, execution failure persistence | dedicated tests + the Phase 5 defects found and fixed | Met |
| P63 | Agentic multi-step reasoning, retrieval, tools and structured output (official problem statement) | LangGraph graph, Chroma retrieval, 7-tool registry, schema-validated report | live investigation and backend suite | Met |
| P64 | Hallucination checks | claim-level support, citation existence, contradiction checks | groundedness and citation metrics on the live run; verification tests | Met |
| P65 | No unauthorised spend, payments, email/SMS, registry push or public deployment | no such integrations enabled or invoked | configuration review; no deployment performed | Met |

---

## Phase 6 — reference-aligned authentication experience

| # | Requirement | Implementation | Verification | Status |
|---|---|---|---|---|
| P66 | Match the supplied sign-in reference | `frontend/src/pages/Login.tsx`, `frontend/public/assets/login-background.svg` | Phase 6 screenshots `01-login`, `02-login-demo-accounts`, `03-register`; visual review at 1440×900 | Met |
| P67 | Use the reference palette exactly | Tailwind tokens `storm.deep` `#1E293B`, `storm.DEFAULT` `#344054`, `steel.DEFAULT` `#7EA5C7`, `sky.pale` `#DCEAF7`, `cloud` `#F8FAFC` | token review plus application-wide use in shell, cards, buttons and forms | Met |
| P68 | Preserve all authentication functions | sign-in, registration, role-request guidance, demo-account chooser and tenant enforcement | `Login.test.tsx`; Playwright role, registration and investigation journeys | Met |
| P69 | Accessible and responsive authentication | labelled fields, focus rings, tab semantics, 390 px layout | component test + mobile screenshots `07-login-mobile`, `08-register-mobile` | Met |
| P70 | No dead controls or placeholder screens | every control submits, reveals, switches or navigates; no placeholder copy added | code review + Playwright static-view journey | Met |
| P71 | Final screenshots for the redesign | `frontend/scripts/capture-phase6.mjs` | 8 JPEGs in `docs/screenshots/phase-6/` with provenance README | Met |
| P72 | Version, tests, docs and GitHub sync | version 6.1.0, README/BUILD_STATUS/CHANGELOG/traceability/verification/timeline docs | backend 79, frontend 18, build, Playwright 6; commit/push and CI recorded after the 6.1.0 commits | Met |
| P73 | Close development-toolchain advisories | Vite 8 + Vitest 5 + plugin-react 6 | `npm audit` 0 (production and development); tsc, 18 Vitest tests and production build pass | Met |
| P74 | Fail closed on production demo seeding | `backend/app/seed.py`, `backend/app/config.py`, `docker-compose.yml`, `.env.example` | `backend/tests/test_production_guards.py` (5 tests); Compose review stack opts in explicitly | Met |
| P75 | Visible demo credential hand-off | `frontend/src/pages/Login.tsx` (`applyDemoAccount`) | Playwright journey asserts filled fields, collapsed chooser and confirmation toast; `demo-account-filled.png` | Met |

---

## Traceability notes

- **Gemini**: live execution was verified in Phase 3 with a free-tier key.
  `gemini-3.5-flash` produced a complete investigation (`mode=live`, 11 model
  calls, 27,623 tokens, `resolved_verified`). A 504 was retried successfully.
  `gemini-2.5-flash` is retired and returns 404; it is no longer the default.
  The deterministic fallback remains available, clearly labelled, and is never
  presented as model output. Free-tier rate limits require adaptive pacing.
- **GitHub**: the demo adapter is the active path. A real client exists but was
  not enabled because it would perform external writes without authorisation.
- **Docker**: the Phase 4 stack is healthy on host port 8002 with PostgreSQL 16.
  The Phase 5 clean multi-stage build now succeeds on this host with
  `docker buildx build --progress=plain --load`: exit 0, 945 MB image, non-root
  runtime. The built image was booted independently (health, readiness, SPA and
  login verified) and promoted to the running stack. The earlier BuildKit
  `grpc`/`npm ci` failures were environmental and are no longer reproducible
  with BuildKit's plain progress path. No external registry push or hosted
  deployment was performed.
- **Concurrency**: Phase 4 replaces the single global execution lock with a
  bounded in-process pool and per-thread SQLite checkpoint connections. Tests
  prove two investigations occupy different workers and complete. This is
  concurrency inside one process; a shared checkpointer and external queue are
  still required for multiple replicas.
- **Git push**: Phase 1/2/3 history is on `origin/main`, and Phase 4 is committed
  and pushed with the local identity `Surya Teja <kodursuryatejaa@gmail.com>`. The
  push is verified by comparing `git rev-parse HEAD` with
  `git ls-remote origin refs/heads/main`; no force-push was used.
- **Dependencies**: the shipped React Router advisory was resolved by upgrading to
  7.18.7. Release 6.1.0 upgraded Vite 6 → 8 and Vitest 2 → 5, so the full
  `npm audit` (including development dependencies) now reports 0 findings; see
  `docs/OPERATIONS.md`.
- **Billing**: plans, usage and invoices are demonstration data. There is no
  payment gateway, checkout, refund or paid-service path; `payment_processing`
  is always `false` pending an explicit product decision.
- **Notifications**: in-app only. No email, SMS or paid delivery provider is
  wired.
- **Demo accounts**: the labelled chooser is served only when
  `SEED_DEMO_USERS=true`. Production seeding now fails closed unless
  `ALLOW_DEMO_SEEDING_IN_PRODUCTION=true` is also set as a second explicit
  opt-in; the Compose review stack opts in and logs a startup warning.
