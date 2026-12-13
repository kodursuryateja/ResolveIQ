# Operations guide

This document covers the runtime, observability and recovery procedures added in
Phase 4. It reflects what the code actually does; anything not implemented is
listed as a limitation rather than implied.

---

## 1. Workflow runtime and concurrency

ResolveIQ executes investigations in an **in-process bounded worker pool**.

| Property | Value |
|---|---|
| Pool | `concurrent.futures.ThreadPoolExecutor` |
| Size | `MAX_CONCURRENT_WORKFLOWS` (default `4`, minimum `1`) |
| Checkpoints | One SQLite connection **per worker thread**, WAL mode |
| Lock wait | `CHECKPOINT_BUSY_TIMEOUT_MS` (default `30_000`) |
| Per-request lock | One lock per investigation serialises its own start/resume |
| Reporting | `/api/health` and `/api/metrics` expose active/capacity |

### Why per-thread checkpointers

LangGraph's `SqliteSaver` wraps a single `sqlite3` connection. Sharing it across
threads is unsafe, which is why Phase 3 serialised every graph invocation behind
one global lock. Phase 4 instead gives each worker its own connection to the same
checkpoint file. SQLite WAL mode allows concurrent readers and short serialised
writes; the busy timeout makes a writer wait rather than fail with
`database is locked`. The checkpoint file is created once and switched to WAL
under a module lock, because concurrent `PRAGMA journal_mode=WAL` on a fresh file
races.

Each investigation still has its own lock, so a re-submitted resume can never run
twice against the same thread id. A newer start/resume bumps a generation counter
and supersedes an older in-flight run.

### What this does and does not give you

- **Does:** two or more independent investigations progress at the same time in
  one API process; a slow live Gemini call no longer blocks unrelated requests.
- **Does not:** provide multi-process or multi-replica execution. That requires a
  shared checkpointer (for example PostgreSQL) and an external queue/worker.
  SQLite is a single-host file.

Tune with care: each worker can hold a live model call and a database session.
Four is a safe default for the free tier; raise it after load testing.

---

## 2. Metrics and health

### Liveness / readiness

| Endpoint | Purpose | Auth |
|---|---|---|
| `GET /api/health` | version, database, knowledge backend, active/capacity | public |
| `GET /api/ready` | database, knowledge index, model, tools | public |
| `GET /api/metrics` | operational counters and rates | `settings:read` |

`/api/metrics` is tenant-scoped: an operator in one organisation sees that
organisation's investigations, never another tenant's. It is not a replacement
for a platform-wide admin dashboard.

Example response (values are illustrative):

```json
{
  "version": "4.0.0",
  "environment": "production",
  "uptime_seconds": 3600,
  "workflows": { "active": 1, "peak_since_start": 2, "capacity": 4 },
  "investigations": {
    "total": 12,
    "terminal": 9,
    "verified_resolutions": 3,
    "verified_resolution_rate": 0.3333,
    "mean_latency_ms": 48000,
    "by_status": { "completed": 6, "awaiting_approval": 2, "failed": 1 }
  },
  "knowledge": { "documents": 10, "chunks": 42, "backend": "chroma" },
  "llm": {
    "configured": true,
    "model": "gemini-3.5-flash",
    "fallback_model": "gemini-3.5-flash-lite"
  }
}
```

The endpoint returns JSON rather than Prometheus exposition text so it can be
consumed without an extra dependency. Scrape it from your monitoring agent and
map the fields you need.

### Signals worth alerting on

| Signal | Suggested condition |
|---|---|
| `workflows.active` | `>= capacity` for several minutes → backlog |
| `workflows.peak_since_start` | unexpectedly high → check pool sizing |
| `investigations.by_status.failed` | increasing → inspect audit/logs |
| `verified_resolution_rate` | sustained drop → verification or tool regression |
| `/api/ready` | `ready: false` → remove from load balancer |
| `/api/health.database` | not `ok` → database incident |

---

## 3. Continuous integration

`.github/workflows/ci.yml` runs on pushes to `main`, pull requests and manual
dispatch:

1. **Backend** — Python 3.13, `pip install -r backend/requirements.txt`,
   `python -m pytest tests -q`.
2. **Frontend** — Node 22, `npm ci`, `npx tsc --noEmit`, `npm run test -- --run`,
   `npm run build`.
3. **E2E** — builds the SPA, starts uvicorn with
   `GEMINI_API_KEY=""` and the deterministic fallback, waits for `/api/health`,
   installs Chromium and runs the four Playwright journeys. No paid model calls
   are made.

Failure artefacts (Playwright report and traces) are uploaded when the E2E job
fails. Image publishing and registry push are intentionally not included; they
need an approval and registry credentials.

---

## 4. Backup and restore

Backups contain customer data. The `backups/` directory is git-ignored; never
commit or share an archive.

### Create a backup

The stack must be running.

```bash
./scripts/backup.sh
# or:
BACKUP_DIR=/secure/path ./scripts/backup.sh
```

This writes three files under `backups/`:

- `postgres-<stamp>.sql` — `pg_dump --no-owner --no-privileges`
- `app-data-<stamp>.tgz` — `/app/backend/data` (Chroma index, checkpoints, uploads)
- `manifest-<stamp>.txt` — stamp, git commit and file names

### Restore a backup

Restore is destructive and asks you to type the stamp.

```bash
./scripts/restore.sh 20261210T101500Z
# automated drill only:
./scripts/restore.sh 20261210T101500Z --yes
```

It replaces the PostgreSQL database, replaces the application data directory and
restarts the app. Verify recovery with:

```bash
curl -fsS http://127.0.0.1:8002/api/ready
```

### Recommended drill

1. Raise a request and note its incident number.
2. Run `scripts/backup.sh`.
3. Raise and approve a second request (so state diverges).
4. Restore the backup from step 2.
5. Confirm the second request is gone and the first is intact, then check
   `/api/ready` and `/api/metrics`.

---

## 5. Dependency security

The shipped SPA contains no known advisories: `react-router-dom` is `7.18.7`.

Release 6.1.0 upgraded the development toolchain to **Vite 8** (Rolldown),
**Vitest 5** and `@vitejs/plugin-react` 6, which removed the six advisories that
previously lived in `vitest` → `vite`/`esbuild`/`tinypool`/`vitest-node`.
`npm audit` — with and without development dependencies — now reports **0
vulnerabilities**. Re-check before a release:

```bash
cd frontend
npm audit
```

---

## 6. Operational limitations

1. **Single process.** The worker pool is in-process; replicas do not share it.
2. **SQLite checkpoints.** Concurrent threads are supported; multiple hosts are
   not. Move to a PostgreSQL checkpointer before scaling out.
3. **Embedded Chroma.** No separate vector service; reindexing runs in the app.
4. **Free-tier Gemini pacing.** Live investigations can take minutes; the client
   spaces calls after a 429.
5. **No payments, email/SMS or live GitHub writes.** Deliberate, pending explicit
   product/provider decisions.
6. **Shell scripts are POSIX-only.** Windows operators use
   `scripts/backup.ps1` / `restore.ps1`, which execute the same dump/archive
   contract.

---

## 7. Phase 5 release operations

### Migration check before and after an upgrade

```bash
docker exec defaultproject-app-1 python -m alembic -c /app/backend/alembic.ini current
docker exec defaultproject-app-1 python -m alembic -c /app/backend/alembic.ini check
```

A managed database must report "No new upgrade operations detected". A legacy
database is normalised and stamped automatically on startup; see
[`DEPLOYMENT.md`](DEPLOYMENT.md).

### Backup/restore drill (2026-12-10)

- Backup `20261210T052911Z`: 3,120,041-byte PostgreSQL dump, 1,694,191-byte
  application archive, manifest with UTC stamp and git commit.
- Restored into `resolveiq_restore_drill`; a throwaway app container on port 8004
  booted against it, logged in and listed all 7 investigations.
- Production was not modified. The drill container and database were removed.

### Reproducible image build

```bash
docker buildx build --progress=plain --load -t resolveiq:local .
```

Verified exit 0 (945 MB, uid 10001). The image was started separately and passed
health, readiness, SPA and login checks before promotion. Two consecutive builds
succeeded.

### Release 6.1.0 health

```json
{"status":"ok","version":"6.1.0","database":"ok","llm_configured":false,
 "knowledge_backend":"chroma","active_workflows":0,"max_concurrent_workflows":4}
```

Readiness (`/api/ready`):

```json
{"ready":true,"checks":{"database":"ok","knowledge_index":"ok",
 "llm":"not_configured (deterministic fallback)","tools":"7 registered"}}
```

### Known operational risks

- Free-tier model quota can end a live run; the timeline records a `degraded`
  event and the mode changes to deterministic. Monitor `/api/metrics` and the
  timeline rather than assuming uninterrupted model access.
- A single application worker means a restart interrupts in-flight graphs; the
  checkpointer and resume endpoint recover them.
- The demo password and seeded users must be disabled before shared use. In
  production the app refuses to seed unless
  `ALLOW_DEMO_SEEDING_IN_PRODUCTION=true` is explicitly set.
