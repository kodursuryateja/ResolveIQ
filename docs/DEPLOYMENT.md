# Deployment guide

ResolveIQ ships as a single application image plus PostgreSQL. The image builds
the React SPA and serves it from FastAPI, so the browser talks to one origin.

---

## 1. Host requirements

- Docker Desktop / Docker Engine with BuildKit (validated with `docker buildx`)
- 2 vCPU and 2 GB RAM minimum (the image is ~945 MB; the model index and
  PostgreSQL add data volume usage)
- Port `8002` free (the app listens on container port `8000`)
- Outbound HTTPS to `generativelanguage.googleapis.com` and the allowlisted tool
  hosts, if live mode is enabled

## 2. Configuration

Copy the example and set the two required secrets:

```bash
cp .env.example .env
# SECRET_KEY=<random 32+ bytes>
# GEMINI_API_KEY=<Google AI Studio key>
```

The Compose stack reads `.env` from the repository root. This repository's
operator used `--env-file backend/.env`; either location works as long as the
file is git-ignored.

| Variable | Default | Notes |
|---|---|---|
| `APP_PORT` | `8002` | Host port |
| `ENVIRONMENT` | `production` | Label only |
| `SECRET_KEY` | `change-me-before-deploying` | **Must** be replaced |
| `DATABASE_URL` | Compose sets PostgreSQL | SQLAlchemy URL |
| `GEMINI_API_KEY` | empty | Empty -> labelled deterministic mode |
| `LLM_MODEL` | `gemini-3.5-flash-lite` | Primary model |
| `LLM_FALLBACK_MODEL` | `gemini-3-flash-preview` | Used on primary errors |
| `LLM_EMBEDDING_MODEL` | `gemini-embedding-001` | Knowledge embeddings |
| `LLM_TIMEOUT_SECONDS` | `30` | Per-call deadline; stalled models fail over |
| `LLM_TIMEOUT_COOLDOWN_SECONDS` | `120` | Skip a model that missed its deadline |
| `ALLOW_DETERMINISTIC_FALLBACK` | `true` | Fallback is always labelled |
| `ENABLE_LIVE_NETWORK` | `true` | Disable for offline drills |
| `ALLOWLISTED_HOSTS` | `httpbin.org,api.github.com,status.github.com,example.com` | SSRF allowlist |
| `GITHUB_TOKEN` / `GITHUB_REPO` | empty | Optional; otherwise demo adapter |
| `SEED_DEMO_USERS` | `true` | Set `false` for real deployments |
| `ALLOW_DEMO_SEEDING_IN_PRODUCTION` | `true` in Compose | Second opt-in; production refuses demo seeding unless this is set |
| `DEMO_PASSWORD` | `ResolveIQ!2026` | Change for shared environments |
| `RATE_LIMIT_PER_MINUTE` | `240` | Per user/IP |
| `MAX_CONCURRENT_WORKFLOWS` | `4` | Worker pool size |
| `CHECKPOINT_BACKEND` | `auto` | `postgres` when `DATABASE_URL` is PostgreSQL; `sqlite` for the legacy local file |
| `CHECKPOINT_POOL_SIZE` | `4` | PostgreSQL checkpoint pool size |
| `CHECKPOINT_BUSY_TIMEOUT_MS` | `30000` | SQLite checkpoint lock wait |
| `KNOWLEDGE_BACKEND` | `auto` | `sqlite-cosine` on free cloud hosts (no Chroma index/disk) |
| `EVALUATION_ENABLED` | `true` | Evaluation Lab |

Secrets are never returned by the API or written to logs.

## 3. Build and start

```bash
# Reproducible build (BuildKit is required for the npm cache mount)
docker buildx build --progress=plain --load -t resolveiq:local .

# Start database + application
docker compose --env-file backend/.env up -d --no-build

# Or let Compose build it
docker compose --env-file backend/.env up -d --build
```

The application waits for the database health check, runs migrations, seeds the
demo tenant (if enabled) and starts on `0.0.0.0:8000`.

Verify:

```bash
curl http://127.0.0.1:8002/api/health
curl http://127.0.0.1:8002/api/ready
# Open http://127.0.0.1:8002 and sign in
```

Expected health shape:

```json
{"status":"ok","version":"6.1.5","database":"ok","llm_configured":true,
 "knowledge_backend":"chroma","active_workflows":0,"max_concurrent_workflows":4}
```

### Render + Neon free tier

See [`RENDER_NEON_DEPLOYMENT.md`](RENDER_NEON_DEPLOYMENT.md) for the complete
free-tier deployment: Neon PostgreSQL, Render Blueprint, PostgreSQL-backed
LangGraph checkpoints, the low-memory vector backend, health checks and the
restart-durability verification.

### Model cooldowns: quota and deadlines

When the provider reports an exhausted **daily** quota (or a retry hint longer
than `LLM_RETRY_MAX_SLEEP_SECONDS`), the client marks that model unavailable for
a bounded cooldown and immediately uses `LLM_FALLBACK_MODEL`. This keeps an
investigation from spending a minute per agent on retries that cannot succeed.
Short per-minute rate limits still use bounded backoff.

A `504 DEADLINE_EXCEEDED` (or a client timeout) is also terminal for that model
within the call: the fallback is tried immediately instead of repeating the full
`LLM_TIMEOUT_SECONDS` wait, and the model is skipped for
`LLM_TIMEOUT_COOLDOWN_SECONDS`. Cooldowns are process-local and clear
automatically; restart the API to clear them early.

### In-app assistant

`GET /api/assistant` and `POST /api/assistant/chat` power the **Ask ResolveIQ**
widget. They reuse the configured Gemini key when present and otherwise answer
deterministically from the same permission-filtered snapshot. The assistant is
read-only and cannot approve, execute or mutate records.

## 4. Database migrations

Alembic is the authoritative schema history:

| Revision | Purpose |
|---|---|
| `0001_baseline` | Full schema for a fresh database (22 tables) |
| `0002_legacy_reconcile` | Adds missing indexes/FKs, fixes nullability/defaults and the `allowed_roles` JSON type for databases created by the pre-Alembic `create_all` helper |
| `0003_resolution_status_width` | Widens `investigations.resolution_status` from 32 to 64 characters |

Startup behaviour (`backend/app/schema_migrations.py`):

1. Fresh database -> `alembic upgrade head`.
2. Database with application tables but no `alembic_version` -> normalise,
   stamp `0001_baseline`, then upgrade to head.
3. Already-managed database -> normal `upgrade head`.
4. The legacy idempotent `migrate()` still runs as a bridge for tables/columns
   not covered by an early revision; it is safe to run repeatedly.

Run manually:

```bash
docker exec defaultproject-app-1 python -m alembic -c /app/backend/alembic.ini upgrade head
docker exec defaultproject-app-1 python -m alembic -c /app/backend/alembic.ini current
docker exec defaultproject-app-1 python -m alembic -c /app/backend/alembic.ini check
```

`check` must print "No new upgrade operations detected" on a managed database.
It was verified on a fresh database, a legacy database and the production
database before this release.

## 5. Upgrade procedure

```bash
git pull --ff-only
docker buildx build --progress=plain --load -t resolveiq:local .
docker compose --env-file backend/.env up -d --no-build --force-recreate app
docker logs --tail 50 defaultproject-app-1
curl http://127.0.0.1:8002/api/ready
```

Migrations run automatically. Take a backup first (section 7) for any change that
adds a revision.

## 6. Rollback

```bash
# Image rollback: retag the previous image, then recreate
docker tag resolveiq:previous resolveiq:local
docker compose --env-file backend/.env up -d --no-build --force-recreate app

# Schema rollback (only if the release notes require it)
docker exec defaultproject-app-1 python -m alembic -c /app/backend/alembic.ini downgrade 0002_legacy_reconcile
```

`0002` is intentionally a no-op on downgrade (it only adds indexes/constraints).
`0003` restores the 32-character column after mapping longer labels to
`unresolved`; prefer restoring a backup over downgrading in production.

## 7. Backup and restore

Shell (Linux/macOS/WSL):

```bash
./scripts/backup.sh
./scripts/restore.sh --stamp 20261210T052911Z --database resolveiq_restore_drill --recreate
```

PowerShell (Windows host):

```powershell
.\scripts\backup.ps1
.\scripts\restore.ps1 -Stamp 20261210T052911Z -Database resolveiq_restore_drill -Recreate -Force
```

A backup contains a PostgreSQL dump, an application-data archive (Chroma index,
checkpoints, uploads) and a manifest with the UTC stamp and git commit. Restore
into an isolated database for a drill; pass `-RestoreAppData` only when you
intend to replace the live application volume.

Drill performed for this release: backup `20261210T052911Z` restored into
`resolveiq_restore_drill`, then a throwaway container on port 8004 booted against
it. Login succeeded and all 7 investigations were readable. See
[FINAL_VERIFICATION.md](FINAL_VERIFICATION.md).

## 8. Operations

- Liveness: `GET /api/health`
- Readiness: `GET /api/ready` (database, knowledge index, LLM, tools)
- Metrics: `GET /api/metrics`
- Logs: `docker logs -f defaultproject-app-1`
- Data volumes: `resolveiq-data`, `resolveiq-db`

See [OPERATIONS.md](OPERATIONS.md) for concurrency, SSE replay and incident
procedures.

## 9. Security before exposure

1. Replace `SECRET_KEY` and `DEMO_PASSWORD`.
2. Set `SEED_DEMO_USERS=false` and `ALLOW_DEMO_SEEDING_IN_PRODUCTION=false`.
3. Terminate TLS at a reverse proxy and restrict `ALLOWED_ORIGINS`.
4. Do not publish the PostgreSQL port.
5. Set `ENABLE_LIVE_NETWORK` and the host allowlist deliberately.
6. Review [SECURITY.md](SECURITY.md).

## 10. Deployment status

The application is deployed and verified **locally** at
`http://127.0.0.1:8002` on this host. A public/cloud deployment was **not**
performed: no hosting account, domain or registry credentials were provided or
authorised, and the brief prohibited public deployment without explicit
approval. The Compose stack is therefore the deployment deliverable; it is
reproducible on any Docker host with the configuration above.
