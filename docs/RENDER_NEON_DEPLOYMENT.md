# Deploying ResolveIQ to Render + Neon (free tier)

This guide deploys ResolveIQ as **one unified Docker web service** on Render's
free plan, backed by a **Neon free-tier PostgreSQL** database. No laptop, Docker
Desktop, tunnel, custom domain, paid plan or persistent disk is required.

```
 Internet ──HTTPS──► Render free web service (Docker container)
                      ├─ FastAPI API (/api/*)
                      ├─ Built React SPA (all other routes)
                      └─ LangGraph agent workflow (2 concurrent runs)
                               │
                               ▼
                       Neon PostgreSQL (free tier)
                      ├─ application tables + migrations
                      ├─ knowledge chunks + Gemini embeddings
                      ├─ notifications, approvals, audit
                      └─ LangGraph checkpoint tables
```

The container filesystem is disposable. Everything that must survive a restart
lives in Neon:

- users, organisations, investigations, events, approvals, notifications, audit;
- knowledge documents, chunks and embeddings (retrieval runs against these
  rows with `KNOWLEDGE_BACKEND=sqlite-cosine`, so no persistent Chroma disk is
  needed);
- LangGraph workflow checkpoints, including paused approvals and clarifications
  (`CHECKPOINT_BACKEND=postgres`).

If the database is empty, startup runs Alembic migrations, creates the
LangGraph checkpoint tables and seeds the verified demo accounts and fictional
knowledge corpus. Seeding is idempotent.

---

## 1. Create the Neon database (free)

1. Sign in at <https://console.neon.tech> (GitHub sign-in is fine). No card is
   required.
2. Create a project:
   - **Name:** `resolveiq`
   - **PostgreSQL version:** 16 or newer
   - **Region:** `AWS ap-southeast-1 (Singapore)` to match Render's Singapore
     region (any region works; latency is better when matched).
3. Open **Connect** and copy the **pooled** connection string (host contains
   `-pooler`), for example:

   ```
   postgresql://resolveiq_owner:...@ep-xxx-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require
   ```

   The direct endpoint also works. ResolveIQ disables psycopg's named prepared
   statements for PostgreSQL, so both Neon endpoints are compatible.

4. ResolveIQ accepts the URL exactly as Neon copies it: a plain
   `postgresql://` URL is normalised to the installed psycopg 3 driver. Keep the
   password URL-encoded exactly as Neon shows it.

> **Free-tier note:** Neon's free compute suspends after inactivity and wakes on
> the next connection. The app uses `pool_pre_ping` and a pooled checkpointer,
> so reconnects are automatic.

---

## 2. Deploy on Render (free)

1. Sign in at <https://dashboard.render.com> with GitHub. No card or paid plan
   is required.
2. Authorise Render to read the `kodursuryateja/ResolveIQ` repository (public
   repositories need read-only access).
3. Choose **New → Blueprint**, select the repository and the `main` branch.
   Render reads [`render.yaml`](../render.yaml) and shows one free Docker web
   service named `resolveiq` with health check `/api/health`.
4. Render prompts for the two secrets marked `sync: false`:
   - `DATABASE_URL` — the Neon URL from step 1 (`postgresql+psycopg://...`);
   - `GEMINI_API_KEY` — the existing Google AI Studio key.
5. Keep the plan on **Free** and click **Apply**. The first Docker build takes a
   few minutes (React build + Python dependencies).
6. When the deploy turns green, the URL is:

   ```
   https://resolveiq.onrender.com
   ```

   If Render reports that the service name is already taken globally, change
   `name` in `render.yaml` to `resolveiq-ai` or `resolveiq-demo` (and update
   `ALLOWED_ORIGINS`), commit, and re-sync the Blueprint. The free URL is fixed
   for the life of the service.

### What `render.yaml` configures

| Setting | Value | Why |
|---|---|---|
| Runtime / plan | Docker / free | One container serves API + SPA. |
| Health check | `/api/health` | Render watches the real readiness endpoint. |
| `CHECKPOINT_BACKEND` | `postgres` | Workflow state, approvals and clarifications survive restarts. |
| `KNOWLEDGE_BACKEND` | `sqlite-cosine` | Reads embeddings from PostgreSQL; no Chroma RAM/ephemeral index. |
| `MAX_CONCURRENT_WORKFLOWS` | `2` | Fits the free 0.1 CPU / 512 MB instance. |
| `CHECKPOINT_POOL_SIZE` | `2` | Bounds Neon connections. |
| `RATE_LIMIT_PER_MINUTE` | `120` | Per-client HTTP limit; auth and request creation have their own buckets. |
| `FORWARDED_ALLOW_IPS` | `*` | Rate limiting sees the real client IP behind Render's proxy. |
| `SECRET_KEY` | generated | Unique JWT signing key, never stored in git. |
| `SEED_DEMO_USERS`, `ALLOW_DEMO_SEEDING_IN_PRODUCTION` | `true` | Seeds the labelled demo accounts on a fresh database. |

No custom build command is needed: the existing multi-stage `Dockerfile` builds
the React SPA and installs the Python runtime. The container listens on Render's
injected `PORT` (and still defaults to `8000` for local Docker Compose).

---

## 3. Verify the deployment

```bash
BASE=https://resolveiq.onrender.com

# 1. Service is healthy and running the expected release
curl -s $BASE/api/health

# 2. Demo sign-in works
curl -s -X POST $BASE/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin@resolveiq.demo","password":"ResolveIQ!2026"}'

# 3. Knowledge index is populated and uses Gemini embeddings
#    (use the access_token from step 2)
curl -s $BASE/api/knowledge/stats -H "Authorization: Bearer $TOKEN"
```

Expected health shape:

```json
{"status":"ok","version":"6.2.0","database":"ok","llm_configured":true,
 "knowledge_backend":"sqlite-cosine","active_workflows":0,
 "max_concurrent_workflows":2}
```

End-to-end verification covers:

- all five roles signing in and seeing their own workspaces;
- a fresh **live** AI investigation completing with evidence and citations;
- human approval flow reaching `execute` and finishing;
- pending approval **and** notifications still present after a Render restart
  (Manual Deploy → Restart service, or a redeploy);
- knowledge statistics unchanged after restart.

---

## 4. Free-tier behaviour and safeguards

- **Cold start:** Render's free web service spins down after 15 minutes without
  traffic. The next request wakes it; the first response can take 30–60 seconds.
  This is normal for the free plan.
- **No paid resources:** `render.yaml` requests no disk, database add-on, paid
  instance, custom domain or auto-scaling. Neon is on its free plan.
- **Secrets:** `DATABASE_URL`, `GEMINI_API_KEY` and the generated `SECRET_KEY`
  are stored only in the Render dashboard environment. Rotating
  `GEMINI_API_KEY` or `DATABASE_URL` is a dashboard edit followed by a deploy.
- **Quota protection:** each investigation is capped at 26 model calls, two
  workflows run concurrently, and the HTTP/login/upload limiters protect the
  public endpoint. The demo accounts and password are public by design and the
  UI labels the stack as demonstration data.
- **Data durability:** all business data, embeddings and checkpoints live in
  Neon. Restarting or redeploying the Render container does not lose users,
  investigations, approvals, notifications or the knowledge index.
- **Backups:** Neon's dashboard provides point-in-time restore on paid plans;
  on the free tier run `pg_dump` against the Neon URL to take a manual backup
  (see `scripts/backup.sh` for the SQL dump command shape).

---

## 5. Alternative: manual Render setup without a Blueprint

If you prefer not to use the Blueprint:

1. **New → Web Service → Build and deploy from a Git repository**.
2. Repository `kodursuryateja/ResolveIQ`, branch `main`, **Runtime: Docker**.
3. Region: Singapore; Instance type: **Free**.
4. Dockerfile path `./Dockerfile`, Docker context `.`, health check
   `/api/health`.
5. Add the environment variables from [`render.yaml`](../render.yaml), replacing
   `DATABASE_URL` and `GEMINI_API_KEY` with your real values and generating a
   long random `SECRET_KEY`.
6. Create the service. Render builds the existing `Dockerfile` unchanged.
