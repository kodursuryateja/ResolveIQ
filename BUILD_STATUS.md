# Build status

**Last updated:** 2026-12-10
**Phase:** 4 — concurrency, observability and operational maturity
**Version:** 4.0.0
**Gate:** Phase 4 implemented and verified; awaiting explicit approval for Phase 5

---

## Summary

Phase 4 turns ResolveIQ from a single-investigation demonstration into a service
that can run several investigations at once and be operated. The Phase 3 global
graph-execution lock is removed; a bounded in-process worker pool executes
independent investigations concurrently, and each worker thread owns its own
LangGraph SQLite checkpoint connection (WAL plus busy timeout). A barrier-based
test proves two investigations are genuinely in flight at the same time.

The phase also adds tenant-scoped operational metrics, a GitHub Actions pipeline,
backup/restore tooling, an operations guide and the React Router 7 upgrade that
removes the high-severity advisory from the shipped bundle. Phase 1/2/3 code,
database records, workflow behaviour and Git history are preserved; the schema was
not reset and no volume was dropped.

---

## Verified evidence

### Automated tests

| Suite | Command | Result |
|---|---|---|
| Backend | `backend/.venv/Scripts/python.exe -m pytest tests -q` | **67 passed** (35.66 s) |
| Frontend unit/component | `npm run test -- --run` | **13 passed** (3 files) |
| Type check | `npx tsc --noEmit` | **clean** |
| Production build | `npm run build` | **passed**, code-split chunks |
| End-to-end | `npx playwright test` | **4 passed** (22.1 s) |

The new Phase 4 backend tests are:

- `test_each_worker_owns_its_own_checkpointer` — two threads get distinct saver and
  connection objects.
- `test_health_reports_worker_capacity` — health exposes version and capacity.
- `test_metrics_are_permission_checked_and_tenant_scoped` — 401 anonymous, 403
  customer, 200 operator, scoped totals.
- `test_two_investigations_execute_concurrently` — both graph invocations reach a
  `threading.Barrier`, which can only release if the worker pool is genuinely
  parallel. This test would deadlock under the Phase 3 global lock.

The four Playwright journeys still pass unchanged: five role dashboards, every
shared view and the in-app 404, the job-title request → administrator approval
journey, and a real investigation approved by a different administrator that ends
as `Demo execution · unverified`.

### Concurrency verification

The runtime was changed in three places:

1. `agents/graph.py` — checkpointers and compiled graphs are thread-local.
2. `agents/workflow.py` — a `ThreadPoolExecutor` (size
   `MAX_CONCURRENT_WORKFLOWS`, default 4) replaces per-request threads and the
   global `_graph_execution_lock`.
3. `agents/workflow.py` — the finaliser now persists the terminal status returned
   by the graph, so a successful run cannot remain `created`.

A real SQLite race was found by the new test: two fresh connections racing on
`PRAGMA journal_mode=WAL` produced `database is locked`. WAL is now initialised
exactly once under a lock; per-connection settings are limited to a busy timeout.

### Live Gemini execution

Phase 3's live run remains the provider evidence and is not re-run here to avoid
unnecessary paid/free-tier calls:

| Measure | Value |
|---|---|
| Mode | `live` |
| Model calls / tokens | 11 / 27,623 |
| Final state / resolution | `completed` / `resolved_verified` |
| Duration | 273,485 ms |
| Degraded events | 0 |

The deterministic path (no key) was used for the Phase 4 E2E suite, so no paid
model calls were made during automated verification.

### Docker and service state

- `defaultproject-app-1` and `defaultproject-db-1` are **healthy** on host port
  **8002**.
- `GET /api/health` returns
  `{"status":"ok","version":"4.0.0","database":"ok","llm_configured":true,"knowledge_backend":"chroma","active_workflows":0,"max_concurrent_workflows":4}`.
- PostgreSQL 16; existing data and the Phase 3 migration remain intact.
- Other projects (`devmind-*`, `changeguard-ai-*`) were left running on their own
  ports.

---

## Component status

| Area | State | Notes |
|---|---|---|
| Authentication / RBAC | Complete | Unchanged from Phase 3; all tests still pass. |
| Job titles & role requests | Complete | Unchanged; catalogue remains server-owned. |
| Multi-tenancy | Complete | Metrics use the same tenant-scoped access helper as other endpoints. |
| LangGraph workflow | Complete | Concurrency-safe; per-thread checkpointers; terminal status persisted. |
| Workflow concurrency | Complete | Bounded in-process pool, default 4; barrier test proves parallelism. |
| Observability | Complete | `/api/metrics` plus health/readiness capacity fields. |
| CI | Complete (definition) | Backend, frontend and deterministic E2E jobs; pushed with the repo. |
| Backup / restore | Complete (tooling) | Scripts and manifest; not executed here because Bash is unavailable on this host. |
| Dependency security | Improved | React Router 7.18.7; remaining advisories are dev-only. |
| Gemini integration | Complete, live | Unchanged from Phase 3; deterministic E2E avoids paid calls. |
| Docker / Compose | Complete (local image path) | Healthy stack on 8002; build limitation below. |
| Documentation | Complete | README, operations guide, status, traceability, verification, changelog. |

---

## Notable fixes in this phase

- **Global serialisation removed:** independent investigations no longer queue
  behind one lock.
- **Checkpoint race:** WAL is initialised once; concurrent savers use per-thread
  connections with a busy timeout.
- **Status persistence:** terminal statuses returned by the graph are written by
  the finaliser.
- **Shipped advisory:** `react-router-dom` moved to 7.18.7 and the SPA still
  type-checks, tests and builds.
- **Worker teardown:** the pool is shut down on application shutdown after the
  bounded drain window.

---

## Honest gaps and risks

1. **Standard Docker image build was unstable in this environment.** BuildKit
   failed with `frontend grpc server closed unexpectedly`; the classic builder
   stalled at `npm ci`. The running image was produced by committing the verified
   Phase 4 runtime and production `frontend/dist` onto the last known-good local
   image. The committed multi-stage `Dockerfile` is unchanged; rebuild it on a
   machine with stable BuildKit/network access before release.
2. **Concurrency is in-process only.** Multiple replicas need a shared
   checkpointer (PostgreSQL) and an external queue/worker.
3. **Remaining `npm audit` advisories** are in the Vitest/Vite development
   toolchain (not shipped); the proposed fix is a breaking Vitest major upgrade.
4. **Backup scripts were not executed** because this host has no usable Bash.
   They are syntax-reviewed only; run the documented drill on a Linux/Git Bash
   host.
5. **Free-tier Gemini pacing** makes live investigations slow; a paid key removes
   the pacing need.
6. **Chroma is embedded**; no separate vector service.
7. **No payments, email/SMS or live GitHub writes.** Deliberate.
8. **No external deployment or registry push** was performed.
9. **Migration helper, not Alembic.** Idempotent and data-preserving, but a
   mature deployment should move to versioned migrations.

---

## Phase gate

Phase 4 is complete locally: tests green, production build green, Docker stack
healthy on 8002, concurrency proven, metrics verified, E2E passing, and
documentation updated. Per the working agreement, Phase 5 does not start until the
user reviews this phase and explicitly authorises it.

---

## How to reproduce this status

```bash
# Backend
cd backend && .venv/Scripts/python.exe -m pytest tests -q

# Frontend
cd frontend && npx tsc --noEmit && npm run test -- --run && npm run build

# Docker stack on host port 8002 (uses the local image)
docker compose --env-file backend/.env up -d --no-build
# health:    http://127.0.0.1:8002/api/health
# readiness: http://127.0.0.1:8002/api/ready
# metrics:   http://127.0.0.1:8002/api/metrics (operator token)

# E2E (deterministic; no paid calls)
cd frontend && npx playwright test
```

The committed `playwright.config.ts` targets port 8000 for CI. A local, gitignored
`playwright.local.ts` targets 8002 for manual runs.
