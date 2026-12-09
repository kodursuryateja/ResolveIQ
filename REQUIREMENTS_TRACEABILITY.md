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
| P17 | Each phase: tests, build, backend verify, visual review, docs, commit, push, verify, report | Tests/build/Docker/visuals done; docs updated; commit prepared | push pending credentials (no remote configured) | Met except push |
| P18 | Data-preserving migration | `app/migrations.py` idempotent column additions + backfill | PostgreSQL volume upgraded; suite green | Met |
| P19 | Durable, honest workflow semantics retained | `agents/workflow.py`, `agents/graph.py`, `services/verification.py` | workflow tests; E2E `Demo execution · unverified` | Met |

---

## Traceability notes

- **Gemini**: the integration is implemented, but without a key the live provider
  path is not exercised. The deterministic path is asserted, and the UI never
  presents it as Gemini output.
- **GitHub**: the demo adapter is the active path. A real client exists but was
  not enabled because it would perform external writes without authorisation.
- **Docker**: validated locally with Docker 29.6.2 / Compose v5.3.1 — image
  built, stack healthy on host port 8002, SPA and API served, and the E2E suite
  run against the container. On this machine the Docker VM could not finish TLS
  handshakes to the Python package CDN, so the pinned wheels were prefetched on
  the host and installed from a local wheelhouse for the build; the committed
  Dockerfile keeps the standard `pip install -r requirements.txt` step. No
  external registry push or hosted deployment was performed.
- **Push pending**: no git remote is configured and no token was provided, so
  the Phase 2 commit could not be pushed or remote-synced during this phase.
- **Billing**: plans, usage and invoices are demonstration data. There is no
  payment gateway, checkout, refund or paid-service path; `payment_processing`
  is always `false` pending an explicit product decision.
- **Notifications**: in-app only. No email, SMS or paid delivery provider is
  wired.
- **Demo accounts**: the labelled chooser is served only when
  `SEED_DEMO_USERS=true`. Real deployments must disable seeding; a warning is
  logged if demo seeding is left on in production mode.
