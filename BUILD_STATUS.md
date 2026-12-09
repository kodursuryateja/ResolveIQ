# Build status

**Last updated:** 2026-12-09
**Phase:** 2 — secure multi-tenant enterprise platform
**Version:** 2.0.0
**Gate:** Phase 2 implemented and locally verified; awaiting user permission for Phase 3

---

## Summary

ResolveIQ is now a multi-tenant platform with five role-specific workspaces built
around the Phase 1 agentic investigation engine. A customer, administrator, IT
responder, approver and vendor each sign in to a different dashboard, navigation
set, metric set and data scope. Every protected endpoint enforces authentication,
role, organisation membership, ownership/assignment and permission on the server;
the frontend guards only prevent dead ends.

The investigation engine is unchanged in purpose: real retrieval, real diagnostic
calls, a genuine human-approval interrupt, claim verification and honest
recommended/executed/verified semantics. No feature is simulated. Where an
integration is intentionally fictional (GitHub adapter) or unavailable (no Gemini
key), the product labels the state and refuses to claim a verified outcome.

Billing exists as architecture only (read-only demonstration data, payments
disabled). Notifications are in-app only. No external deployment or repository
push has been performed.

---

## Verified evidence

### Automated tests

| Suite | Command | Result |
|---|---|---|
| Backend | `backend/.venv/Scripts/python.exe -m pytest -q` | **52 passed** (two consecutive full runs) |
| Frontend unit/component | `npm run test -- --run` | **12 passed** (2 files) |
| Type check | `npx tsc --noEmit` | **clean** |
| Production build | `npm run build` | **passed**, code-split chunks |
| End-to-end | `npx playwright test --config playwright.local.ts` | **3 passed** against the Docker stack |

The E2E suite proves the five-role split, every shared view, the in-app 404, and
a real investigation raised by a customer and approved by a **different**
administrator. The final badge is `Demo execution · unverified` — never a
resolved claim.

### Tenant and role checks (live API)

- Northwind administrator: 7 requests. Contoso administrator: 0 requests.
- Contoso administrator reading a Northwind request: **404**.
- Vendor before assignment: 0 requests; after responder assignment: 1 request.
- Vendor calling `/api/admin/users` or `/api/billing/summary`: **403**.
- Customer calling `/api/admin/users`: **403**.
- Customer → responder assignment → vendor comment → customer read: full
  lifecycle and message chain verified, transitions persisted.
- Unknown `/api/*` route: **404** (SPA fallback does not swallow it).

### Docker

- Multi-stage image built from the committed Dockerfile; app and PostgreSQL 16
  came up healthy on host port **8002** (other local projects keep 8000/5000/etc).
- `/api/health` → `200`, `database: ok`, version `2.0.0`.
- The E2E suite ran against the container, not a dev server.
- The idempotent migration upgraded the pre-existing PostgreSQL volume without
  deleting data. Dialect issues (boolean defaults, aborted transaction after a
  failed `ALTER`) were fixed and re-verified.
- `Dockerfile` retains the standard `pip install -r requirements.txt` path; the
  host-prefetched wheelhouse workaround used earlier remains an environment
  limitation, not a committed change.

### Visual review

Captured from the running application into `docs/screenshots/`: login,
demonstration chooser, registration, and all five role dashboards. Each dashboard
differs in metrics, copy, queues and quick actions. See
`APPLICATION_VERIFICATION.md` §5.

---

## Component status

| Area | State | Notes |
|---|---|---|
| Authentication | Complete | PBKDF2 hashes, JWT bearer, revocable sessions, last login, logout. |
| Roles & RBAC | Complete | Five roles, explicit permission map, risk ceilings, server-side `require`. |
| Multi-tenancy | Complete | Org scoping on lists/details/SSE/reports/approvals/RAG/notifications/billing; cross-tenant 404. |
| Registration | Complete | Public sign-up creates `customer` only, via tenant join code; privileged roles admin-only. |
| Service-request lifecycle | Complete | Persisted transitions, actor and note, role/ownership checks, immutable history. |
| Assignment & conversation | Complete | Responder/vendor assignment, priority, tenant-scoped messages, notifications. |
| Notifications | Complete | In-app inbox, unread count, read/read-all. No email/SMS. |
| Billing | Architecture only | Plans/usage/invoices seeded, read-only; `payment_processing=false`; no gateway. |
| Role dashboards | Complete | Five distinct dashboards with role-aware nav and post-login redirect. |
| Admin console | Complete | Org-scoped member list, role assignment, vendor registration, tenant record. |
| Investigation API | Complete | Scoped create/list/detail/timeline/SSE/cancel/clarify/report/assign/messages. |
| LangGraph workflow | Complete | 15 nodes, conditional routing, bounded replan, checkpoints, interrupt/resume. |
| Gemini integration | Complete, unconfigured | Real client with retry/timeout/budget; no key supplied, deterministic mode labelled. |
| Deterministic fallback | Complete | Structured rule-based reasoner; `mode="deterministic"` persisted and displayed. |
| RAG | Complete | Chroma primary, SQLite cosine fallback, Gemini/hash embeddings, ACL, citations. |
| External tools | Complete | Allowlisted, typed, timed out, retried, SSRF-guarded; live health probe. |
| GitHub integration | Demo adapter | Labelled; real client exists but live mode is not enabled. |
| Human approval | Complete | Risk matrix, params-hash integrity, idempotency, separation of duties, audit. |
| Verification | Complete | Citation existence, overlap, contradiction; unsupported claims removed. |
| Evaluation | Complete | Versioned dataset, per-case assertions, honest nulls. |
| Frontend | Complete | Five dashboards + shared pages, Storm Gray/Pale Sky, responsive, accessible states. |
| Observability | Complete | Request IDs, structured errors, redacted logs, audit trail. |
| Docker / Compose | Complete | Multi-stage image, PostgreSQL, volumes, healthchecks, configurable host port. |
| CI | Complete (local) | Workflow definition retained; commands run locally in this phase. |
| Documentation | Complete | README, architecture, status, traceability, verification, changelog. |

---

## Notable fixes in this phase

- **Checkpointer concurrency:** LangGraph's `SqliteSaver` shares one SQLite
  connection; concurrent graph invocations intermittently timed out. Graph
  execution is serialised and graph construction guarded. Two full suite runs
  passed afterwards. A Postgres checkpointer is still required for multi-worker
  scale.
- **Cancellation:** a cancelled investigation can no longer be overwritten by a
  late worker or a rejected-node status flash.
- **Migration safety:** PostgreSQL-compatible boolean defaults and savepoints
  prevent one failed `ALTER` from aborting the whole upgrade.
- **Login hygiene:** credentials are never pre-filled; demo accounts require an
  explicit click in a clearly labelled panel.

---

## Honest gaps and risks

1. **Gemini key not provided.** All reasoning and embeddings use the labelled
   deterministic fallback. The live provider path has not been observed.
2. **GitHub live mode not enabled.** The adapter is a labelled demo; enabling it
   needs `GITHUB_TOKEN`/`GITHUB_REPO` and explicit authorisation because it writes
   externally.
3. **Graph execution is serialised in-process.** True horizontal scale needs an
   external queue and a Postgres checkpointer.
4. **Chroma embedded.** No separate vector service.
5. **Billing has no payments.** Intentionally, pending an explicit product
   decision and provider choice.
6. **No email/SMS notifications.** Intentionally in-app only.
7. **Migration helper, not Alembic.** Idempotent and data-preserving, but a mature
   deployment should move to versioned migrations.
8. **Demo seeding in Compose.** `SEED_DEMO_USERS` defaults to `true` for review.
   Set it to `false` before handling real data; a production-mode warning is
   logged if it is left on.
9. **No repository remote.** Phase 2 is committed locally only at the time of
   writing; push requires the repo URL and a fine-grained token from the user.
10. **No assistive-technology audit.** Keyboard/semantic checks were manual.

---

## Phase gate

Phase 2 is complete locally: tests green, production build green, Docker stack
verified, visual review captured, docs updated. Per the working agreement, no
Phase 3 work starts until the user reviews this phase and explicitly authorises
the next one. Repository push also waits for the remote URL and token.

---

## How to reproduce this status

```bash
# Backend
cd backend && .venv/Scripts/python.exe -m pytest -q

# Frontend
cd frontend && npx tsc --noEmit && npm run test -- --run && npm run build

# Full stack on a free host port (8000 is used by another project here)
docker compose up -d --build
# health: http://127.0.0.1:8002/api/health

# E2E against the running stack
cd frontend && npx playwright test --config playwright.local.ts
```

`playwright.local.ts` is a local, gitignored convenience config targeting port
8002. The committed `playwright.config.ts` keeps the standard port 8000 for CI.
