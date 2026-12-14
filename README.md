# ResolveIQ

**Agentic AI for enterprise IT incident investigation and resolution.**

ResolveIQ is a **multi-tenant enterprise platform** with five role-specific
workspaces — customer, administrator, IT responder, approver and vendor — built
around a stateful, evidence-backed investigation engine. It interprets a
business-language request, builds a plan, retrieves internal runbooks, calls real
diagnostic APIs, forms evidence-linked hypotheses, verifies every factual claim,
and pauses for a human before any state-changing action. On top of that, every
request carries a persisted service-request lifecycle, tenant-scoped ownership,
assignment, conversation and audit history. The interface never presents a
recommendation as an executed or verified fix unless the backend can prove it.

> The seeded knowledge base, incident history and GitHub integration are
> deliberately fictional and labelled as demonstration data throughout the UI.
> When no Gemini key is configured the system runs a clearly labelled
> deterministic reasoner instead of pretending to call a model.

---

## Release 6.2.0 — durable Render + Neon cloud deployment

ResolveIQ can now run as a single public HTTPS service with no laptop, Docker
Desktop or tunnel in the loop. The unified container (FastAPI + built React SPA)
deploys to Render's free web-service plan and keeps all state in a Neon free-tier
PostgreSQL database.

| Area | Change |
|---|---|
| **Durable workflow state** | LangGraph checkpoints move from a container-local SQLite file to PostgreSQL via `langgraph-checkpoint-postgres`. Pending approvals, clarifications and in-flight graph state survive restarts and redeploys. |
| **Disposable container** | The vector index no longer depends on Chroma's on-disk directory. `KNOWLEDGE_BACKEND=sqlite-cosine` reads the chunk embeddings already stored in PostgreSQL, saving memory and removing the need for a paid persistent disk. |
| **Free-tier sizing** | One worker, a two-investigation concurrency cap, a small checkpoint connection pool and no Chroma/ONNX runtime keep the service inside Render's 512 MB / 0.1 CPU free instance. |
| **Dynamic port + health** | The container honours Render's injected `PORT` and exposes `/api/health` for platform health checks. |
| **Quota protection** | The per-IP HTTP limiter is set to 120 requests/minute, logins and request creation keep their own buckets, and each investigation retains its 26-call model budget. |
| **One-command deploy** | `render.yaml` defines the free web service, health check, non-secret environment and the two secrets Render prompts for. No paid plans, disks, add-ons or domains. |

The verified deployment is documented in
[`docs/RENDER_NEON_DEPLOYMENT.md`](docs/RENDER_NEON_DEPLOYMENT.md).

---

## Release 6.1.5 — investigations fail over in seconds, not minutes

Live investigations felt like they had hung because the primary model kept
missing its deadline. Each agent retried the stalled model three times at the
full 60-second deadline before falling back, so a single run could spend ten
minutes waiting on calls that were never going to answer. This patch treats a
deadline as a terminal answer for that model and moves on immediately.

| Area | Change |
|---|---|
| **Fast deadline failover** | A `504`/`DEADLINE_EXCEEDED` response now triggers the fallback at once instead of repeating the full wait. The stalled model is skipped for 120 s, so later agent nodes do not re-stall on it. |
| **Shorter deadline** | The per-request deadline is 30 s (was 60 s). A healthy model still answers in seconds; a dead one can no longer block a node for a minute per attempt. |
| **Working default model** | The default primary is `gemini-3.5-flash-lite`, which answered structured prompts in ~2.4 s. `gemini-3-flash-preview` is the last-resort fallback after repeatedly returning `504` and exhausting its 20-request daily free-tier quota. |
| **Quota behaviour unchanged** | Daily-quota `429`s still cool the model down with the provider's retry delay; short per-minute limits still retry with bounded backoff. |

Verified with **101 backend tests**, **22 frontend tests**, **9 Playwright
journeys**, a production frontend build and a rebuilt container. Existing users,
investigations, knowledge and volumes are preserved.

---

## Release 6.1.4 — personal notifications pop out at sign-in

Each account's inbox now announces itself. The moment a user signs in, their own
unread notifications open in a focused pop-up; anything that arrives while the
session is open appears as a dismissible toast, and the header bell stays
highlighted until the inbox is read.

| Area | Change |
|---|---|
| **Sign-in pop-out** | A dialog lists the signed-in user's unread notifications with count, request id, type and a link to the record. Dismissal is remembered for the browser session, so a reload does not nag but the next sign-in does. |
| **Live attention** | New notifications raised during a session surface as a toast and raise the bell's unread badge immediately. |
| **Per-user scoping** | The list is fetched with `unread_only` and filtered by the authenticated `user_id`; another user or organisation can never appear in the caller's pop-up. |
| **One-click actions** | The pop-up can mark everything read or open the full in-app inbox without losing the request id. |

Verified with **98 backend tests**, **22 frontend tests**, **9 Playwright
journeys**, a production frontend build and a rebuilt container. Existing users,
investigations, knowledge and volumes are preserved.

---

## Release 6.1.3 — faster investigations, explicit approval gate and AI assistant

A focused usability and latency patch. Live investigations were taking minutes
after the request was raised because every agent retried the primary model even
after its free-tier daily quota was exhausted. The approval requirement was
also easy to miss, and there was no in-app assistant.

| Area | Change |
|---|---|
| **Fast quota fallback** | A process-wide cooldown skips a model whose daily quota is exhausted and moves straight to the configured fallback. Short per-minute rate limits still retry with bounded backoff; when every model is blocked the run fails fast instead of sleeping for hours. |
| **Visible approval gate** | A persistent **Approval gate** card sits in the workspace right rail and becomes the full decision card when an approval is raised. Paused requests show a prominent amber banner with a direct action. |
| **Approver notification** | Creating an approval now notifies the organisation's administrators and approvers in-app, with the incident key, request title and deep link. Separation of duties is unchanged. |
| **Clarification highlight** | A request sent back for clarification shows a highlighted banner, scrolls the answer box into view and focuses it. |
| **AI assistant** | **Ask ResolveIQ** is a floating, role-aware assistant on every page. Answers are computed only from records the caller can read; the mode (live model or rules) is always disclosed and the assistant never executes or approves anything. |
| **Role-specific examples** | Every role gets individual “Try an example” prompts in the assistant and one-click prefilled scenarios on New request. |

Verified with **97 backend tests**, **18 frontend tests**, **8 Playwright
journeys**, a production frontend build and a rebuilt container. Existing
users, investigations, knowledge and volumes are preserved.

---

## Release 6.1.2 — live Gemini activation and fallback accuracy

A deployment and configuration patch. The Gemini key was present in
`backend/.env`, but Docker Compose only interpolates the repository-root
`.env`; the container therefore started with an empty key, every investigation
fell back to the rules engine, and the workspace banner implied that no key
existed. The key is now supplied to Compose, the default model answers within
the request deadline, and run-level wording no longer makes claims about server
configuration.

| Area | Fix |
|---|---|
| **Live reasoning** | Compose receives `GEMINI_API_KEY` from the root `.env`. `/api/health` reports `llm_configured: true` and investigations run with `mode: live`. |
| **Model defaults** | Primary `gemini-3-flash-preview`, fallback `gemini-3.5-flash-lite`, 60-second deadline. `gemini-3.5-flash` consumed its output budget on internal reasoning and exceeded the previous 45-second deadline. |
| **Honest fallback wording** | The sidebar and investigation banner describe the rules engine without asserting that no key exists, and the “set a key” instruction is gone from historical deterministic runs. |
| **Embedding consistency** | Indexing raises instead of silently mixing hashing and Gemini vectors, a transient query failure falls back for that call only, and startup repairs only the documents whose vector dimension is wrong. |
| **Documentation** | Clarified that Docker Compose reads the repository-root `.env`, while `backend/.env` is used only when the API runs directly from `backend/`. |

Verified with **89 backend tests**, **18 frontend tests**, **7 Playwright
journeys**, a production frontend build and a rebuilt container. A live
investigation (`INC-2026-0015`) completed with **13 Gemini calls**, **5
knowledge chunks and 12 tool evidence items**, paused for human approval, and
finished `resolved_verified`.

---

## Release 6.1.1 — review feedback fixes

A focused patch release addressing usability and wording issues found during
the review pass. No schema, data or permission model changed, so existing
volumes, users and investigations are preserved.

| Area | Fix |
|---|---|
| **Password policy** | Registration, password change and administrator-created accounts now accept **8 characters** (uppercase, lowercase and digit still required; symbol optional). The live meter, hints, client validation and server 422 message all match. |
| **Approval Center** | Reviewers with authority now get inline **Approve / Reject** actions on each pending row as well as in the detail dialog. When a decision is blocked, the API returns a machine-readable reason and the UI explains it precisely — separation of duties, risk ceiling, missing permission, tenant scope or non-pending state. |
| **Job-title chooser** | Keyboard navigation scrolls only the option list; the page no longer scrolls behind the open dropdown, and wheel/touch scrolling is contained at the list edges. |
| **Deterministic wording** | Order-cancellation reports are titled from what the reporter actually described instead of a placeholder such as "Unspecified service disruption". The deterministic-mode banner explains the rule-based engine honestly without assuming why a run was deterministic. |
| **Live stream status** | The workspace reports **live stream**, **connecting stream**, **stream retrying** or **stream complete** from the real SSE state instead of showing "stream closed" for every non-streaming view. Finished readers are released explicitly to avoid browser "stream closed" console noise. |
| **README** | Demo emails and the shared demo password are listed side by side, with a role-by-role example ticket script for reviewing each workspace. |

Verified with **85 backend tests**, **18 frontend tests**, **7 Playwright
journeys**, a production frontend build and a rebuilt container serving
`/api/health` version `6.1.1`.

---

## Release 6.1.0 — hardened authentication and operations

The final phase closes the engineering gaps carried forward from the reference
build. The product now has a frosted-glass sign-in card over the same Deep Storm
network field and 3D constellation, a visible demonstration-account hand-off,
production-safe demo seeding, and a dependency tree with **0 `npm audit`
findings**. The five-swatch palette remains the application's design-token
system, so navigation, cards, status colours and forms stay coherent with the
sign-in experience.

| Evidence | Result |
|---|---|
| **Sign-in** | Centred frosted-glass card, "Welcome back", dark navy action, "Secure enterprise workspace" footer |
| **Palette** | Deep Storm `#1E293B`, Storm Gray `#344054`, Steel Blue `#7EA5C7`, Pale Sky `#DCEAF7`, Cloud White `#F8FAFC` |
| **3D sign-in scene** | Dependency-free canvas constellation: 46 depth-sorted nodes on a Fibonacci sphere, perspective projection, depth shading and pointer parallax |
| **Glass surface** | Translucent white card with saturated backdrop blur, top highlight and sheen; labels keep their contrast over the dark scene |
| **Demo hand-off** | Clicking a demonstration account glows the card, flashes both fields, collapses the chooser, focuses the email field and confirms the filled account |
| **Registration guidance** | Live password meter, rule checklist, one-click strong-password suggestion and inline field errors |
| **Production safety** | Demo seeding is refused in production unless `ALLOW_DEMO_SEEDING_IN_PRODUCTION=true`; the Compose review stack opts in explicitly |
| **Honest status** | Sign-in shows the real `/api/health` state and version rather than decorative telemetry |
| **Approval Center** | Requester-aware queue and detail, immutable decision history, Approve / Reject / Request Changes |
| **Notifications** | Persistent per-recipient decision notifications with unread badge, bell menu, inbox and SSE delivery |
| **Responsive** | Desktop and 390 px mobile layouts verified; registration and demo accounts remain fully usable |
| **Frontend** | TypeScript + Vite 8 build passed; **18 Vitest 5 tests passed** (4 files); **0 audit findings** |
| **Backend / E2E** | **79 backend tests** passed (incl. production guards and approval scenarios); **6 Playwright journeys** passed |
| **UI evidence** | 22 Phase 6 screenshots in [`docs/screenshots/phase-6/`](docs/screenshots/phase-6/) (auth incl. the 3D scene, approvals, notifications) |
| **Release** | Application/API version **6.1.0**, shell footer **v6.1** |

Full evidence: [`docs/FINAL_VERIFICATION.md`](docs/FINAL_VERIFICATION.md) and
[`BUILD_STATUS.md`](BUILD_STATUS.md). The current stack runs at
<http://127.0.0.1:8002>.

---

## Release 5.0.0 — verified end to end

The final phase was a live, adversarial audit of the whole product, not a demo
run. It found and fixed two real defects (a shared LangGraph checkpoint that
leaked state between investigations, and a resolution-status column too narrow
for a 37-character label), added an authoritative Alembic migration path, and
completed a full live investigation.

| Evidence | Result |
|---|---|
| **Live investigation** | `INC-2026-0008`: mode `live`, `completed`, `resolved_verified`, critical API outage, 10 model calls, 28,481 tokens, 0 degraded events |
| **Human approval** | Separate approver, low-risk probe, parameter hash matched, execution independently verified |
| **Backend tests** | **70 passed** |
| **Frontend** | TypeScript + Vite build passed; **13 Vitest tests passed** |
| **Browser journeys** | **4 Playwright tests passed** |
| **Migrations** | `0001` → `0002` → `0003`; fresh, legacy and production databases clean; 22 tables |
| **Docker** | Reproducible BuildKit build exit 0; image booted healthy and promoted |
| **Backup/restore** | Dump + data archive restored into an isolated database and served by a throwaway container |
| **UI evidence** | 25 screenshots in [`docs/screenshots/phase-5/`](docs/screenshots/phase-5/) |
| **CI** | GitHub Actions run `48710150897`: backend, frontend and E2E all success |

Full evidence: [`docs/FINAL_VERIFICATION.md`](docs/FINAL_VERIFICATION.md) and
[`BUILD_STATUS.md`](BUILD_STATUS.md). The current stack runs at
<http://127.0.0.1:8002>.

---


## What makes it genuine

| Guarantee | How it is enforced |
|---|---|
| No simulated agent progress | Every step is emitted by executing LangGraph nodes and persisted as a `WorkflowEvent`; the UI tails the persisted log over SSE. |
| Real external API calls | `check_service_health` performs live HTTP probes against an allowlist, with SSRF blocking for private/link-local targets and redirects. |
| Human approval cannot be bypassed | The action gate is server-side: permission check + risk matrix + parameter-hash integrity + idempotency. Rejected requests never execute. |
| Recommended ≠ executed ≠ verified | Three separate fields (`recommended_remediation`, execution record, `resolution_status`) and a dedicated verification result. The demo GitHub adapter returns `verified: false`, producing `demo_execution_unverified`. |
| Hallucinations are removed, not hidden | Claim-level verification checks citation existence, content overlap and contradiction against tool output; unsupported claims are struck from the report. |
| Metrics are measured or null | Evaluation reports `null` (rendered as “Unavailable”) when a denominator is zero. No placeholder scores. |
| Tenant isolation is server-side | Every list, detail, timeline, SSE stream, report, download, notification, approval and billing response is scoped by the authenticated user's organisation, ownership or vendor assignment. Cross-tenant reads return 404. |
| Privileged roles cannot be self-assigned | Public registration only creates a `customer` account inside the organisation matching the join code. Admin, approver, responder and vendor accounts are created by an organisation administrator. |
| Job title is not a role | The server-owned job-title catalogue (grouped, searchable) records a *requested* role. A title change never escalates access; only an administrator of the same tenant can approve the request, and approval revokes existing sessions. |

---

## Architecture

```
React 18 + TypeScript + Vite + Tailwind + Framer Motion + Recharts
        │  fetch + bearer auth + SSE (token never in the URL)
        ▼
FastAPI + Pydantic + SQLAlchemy
        │
        ├── Auth & tenancy: PBKDF2 passwords, JWT sessions, five roles,
        │     org scoping, ownership/assignment checks, revocable token version
        │
        ├── Service-request lifecycle (persisted transitions) + audit + notifications
        │
        ├── LangGraph state machine (SQLite checkpointer, resumable interrupts)
        │     interpret → plan → retrieve → diagnose → analyse
        │     → resolve → approval (interrupt) → execute → verify → report
        │
        ├── Tool registry (allowlisted, typed, timed out, retried)
        │     ├── check_service_health      (live HTTP, SSRF-guarded)
        │     ├── enterprise_knowledge_search
        │     ├── github_* read tools        (demo adapter, labelled)
        │     └── github_create_issue        (approval required, idempotent)
        │
        ├── RAG: ChromaDB primary, SQLite cosine fallback
        │     Gemini embeddings when configured, deterministic hashing otherwise
        │
        └── SQLite (dev) / PostgreSQL (production) + audit log + evaluation runs
```

Full detail: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---

## Role-specific workspaces

Signing in redirects every user to a dashboard built for their role and nothing
else: navigation, metrics, queues and quick actions all differ.

| Role | Landing dashboard | What they can do |
|---|---|---|
| **Customer / business user** | Personal request summary | Raise a service request, follow its lifecycle, reply in the conversation, close resolved requests. Cannot see other users' requests or any admin surface. |
| **Administrator** | Organisation control room | Manage organisation members and vendors, review plan/usage, inspect audit trail and settings, oversee every request in the tenant. |
| **IT responder** | Responder command centre | Work assigned and unassigned requests, triage, assign to responders/vendors, set priority, run the agentic investigation, comment. |
| **Approver / IT manager** | Approval desk | Decide risk-scoped approvals, review verification evidence, monitor SLA and lifecycle state. Cannot raise requests for another user. |
| **Vendor / service provider** | Vendor workspace | See only requests assigned to their vendor, comment, and move work forward. No billing, user management or request creation. |

Shared pages: **New Investigation**, **Live Investigation Workspace** (three-panel
timeline / evidence / report plus lifecycle history and conversation), **Approval
Center**, **Incident History** (service-request register), **Knowledge Base**,
**Evaluation Lab**, **Audit Logs**, **Settings**, **Notifications**, **Profile**,
and the administrator-only **Organisation console** and **Billing**
(demonstration only, payments disabled).

All authorisation is enforced by the API. Frontend route guards exist only to
avoid showing dead ends.

---

## Job titles and role requests

A **job title** describes what a person does. The **system role** is a separate
authorisation decision. The two are deliberately not the same field:

- The catalogue is owned by the backend (`backend/app/services/job_titles.py`)
  and grouped as Business and customer, Technical, Management, Administrative,
  Vendor and Other. The API rejects unknown ids and free-text titles; `Other`
  requires a short custom description.
- Registration and profile edits may *request* a role by selecting a title. The
  account keeps its current role (`customer` for every new registration) and
  records `role_status="pending"` until an administrator decides.
- The Organisation console has a **Role requests** tab. Approving validates the
  target user belongs to the administrator's tenant, optionally enforces a
  vendor link, increments the user's token version (invalidating live sessions)
  and writes an audit record. Rejection leaves the assigned role unchanged.
- Selecting `Organization Administrator` therefore does **not** create an
  administrator. Only an existing administrator can grant that role.

The frontend combobox (`JobTitleCombobox.tsx`) is searchable, grouped, keyboard
accessible and shows the requested role, responsibilities and whether
administrator verification is required before the form is submitted.

---

## Quick start (local)

Requirements: Python 3.13+, Node 20+.

```bash
# Backend
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env          # optional: add GEMINI_API_KEY
uvicorn app.main:app --reload --port 8000

# Frontend (second terminal)
cd frontend
npm install
npm run dev                    # http://localhost:5173 (proxies /api → :8000)
```

The API docs are at <http://localhost:8000/api/docs>.

### Demo accounts

Two fictional tenants are seeded to prove isolation: **Northwind Retail** and
**Contoso Health**. Every seeded account uses the same demonstration password,
`ResolveIQ!2026` (11 characters, so it also satisfies the current minimum).

| Role | Email | Password | Organisation | Can approve |
|---|---|---|---|---|
| admin | `admin@resolveiq.demo` | `ResolveIQ!2026` | Northwind Retail | everything up to critical |
| approver | `approver@resolveiq.demo` | `ResolveIQ!2026` | Northwind Retail | low/medium/high |
| responder | `responder@resolveiq.demo` | `ResolveIQ!2026` | Northwind Retail | low/medium |
| customer | `customer@resolveiq.demo` | `ResolveIQ!2026` | Northwind Retail | no |
| vendor | `vendor@resolveiq.demo` | `ResolveIQ!2026` | Acme Cloud Services (Northwind) | no |
| admin | `admin@contoso.demo` | `ResolveIQ!2026` | Contoso Health | everything in Contoso only |
| customer | `customer@contoso.demo` | `ResolveIQ!2026` | Contoso Health | no |

Registration join codes: `RESOLVEIQ-NORTHWIND` and `RESOLVEIQ-CONTOSO`.
New passwords need **at least 8 characters**, including an uppercase letter, a
lowercase letter and a digit; a symbol is recommended but optional. The live
password meter mirrors the server rule.

Demo users and the labelled credential chooser only exist when
`SEED_DEMO_USERS=true` (as shipped for the review stack). Set it to `false` —
mandatory before handling real data — and the account-listing endpoint returns
nothing. The login form never pre-fills credentials; choosing a demo account is
an explicit click, and the hand-off is confirmed by a card glow, field flash,
collapsed chooser, focused email field and a short status toast. In production,
demo seeding is refused unless `ALLOW_DEMO_SEEDING_IN_PRODUCTION=true` is set as
a second, deliberate opt-in.

### Example ticket scenarios by role

These scripts exercise the full path from business request to approved,
verified resolution. Sign in as each account in turn (a private window keeps
sessions separate) and use **New Investigation** with the suggested text.

| Account | Example request | What to observe |
|---|---|---|
| `customer@resolveiq.demo` | *"Customers are experiencing payment failures at checkout and some orders are being cancelled. Please investigate and recommend a resolution."* — services `payment-service, checkout-api` | A business request is created with a request ID, lifecycle timeline and conversation. The customer sees only their own requests. |
| `responder@resolveiq.demo` | *"Employees cannot sign in to the internal application after this morning's release. Identify the cause and propose a fix."* — service `identity-service` | Triage, assignment and priority controls, the three-panel investigation workspace (timeline, evidence, report), and a remediation plan that pauses for approval. |
| `approver@resolveiq.demo` | Open the pending approval raised by the responder's investigation | Risk-scoped Approve / Reject / Request Changes, supporting evidence, parameter hash and the immutable decision history. |
| `admin@resolveiq.demo` | *"Order confirmations are delayed and a small number of orders were cancelled automatically. Investigate the order processing path."* | The full organisation control room: every tenant request, audit trail, members, vendors, role requests and settings. The Approval Center explains any decision it blocks (for example, you cannot approve a request you raised yourself). |
| `vendor@resolveiq.demo` | Any Northwind request assigned to **Acme Cloud Services** | The vendor workspace shows only requests assigned to that vendor, with commenting and no user, billing or request-creation surfaces. |
| `admin@contoso.demo` | Any request created by `customer@contoso.demo` | Complete tenant isolation: Contoso data is invisible to Northwind users and vice versa, including approvals and audit rows. |

The deterministic reasoning engine is always available, so these scenarios run
without a model key. Configure `GEMINI_API_KEY` to switch the same journeys to
live Gemini reasoning; every artefact is labelled with the mode that produced it.

---

## Docker

```bash
cp .env.example .env                   # root .env: set SECRET_KEY and GEMINI_API_KEY
docker buildx build --progress=plain --load -t resolveiq:local .
docker compose up -d --no-build
open http://localhost:8002
```

Docker Compose interpolates the **repository-root** `.env`. A key placed only
in `backend/.env` is not passed to the container; that file is used when the
API runs directly from `backend/`.

Compose runs two services:

- `app` — multi-stage image: Node builds the SPA, Python serves it and the API from one origin.
- `db` — PostgreSQL 16 with a healthcheck; the app waits for it before starting.

The host port defaults to **8002** (`APP_PORT`) because port 8000 is used by
another project on this machine; change `APP_PORT` to suit your environment.
State is kept in named volumes (`resolveiq-data`, `resolveiq-db`). The container
runs as a non-root user (uid 10001) and exposes a `/api/health` healthcheck.

The reproducible multi-stage build is verified on this host with BuildKit
(exit 0, 945 MB). Alembic runs automatically on startup; to inspect it:

```bash
docker exec defaultproject-app-1 python -m alembic -c /app/backend/alembic.ini current
docker exec defaultproject-app-1 python -m alembic -c /app/backend/alembic.ini check
```

To use SQLite instead, omit Compose and run the app directly; the schema is
portable because the models avoid SQLite-only types.

---

## Operational maturity

Phase 4 adds the pieces needed to run ResolveIQ as an operated service rather
than only a demonstration:

- **Concurrent investigations.** The Phase 3 global execution lock is gone.
  Independent investigations run on a bounded in-process worker pool
  (`MAX_CONCURRENT_WORKFLOWS`, default 4). Checkpoints use PostgreSQL when
  `DATABASE_URL` is PostgreSQL (`CHECKPOINT_BACKEND=auto`), or a thread-local
  SQLite file (WAL mode, busy timeout) for local development. A multi-replica
  deployment still needs an external queue, although its checkpoint state is
  already shared.
- **Metrics.** `GET /api/metrics` (permission `settings:read`, tenant-scoped)
  returns live worker occupancy, peak concurrency, investigation totals and
  verified-resolution rate, mean latency, knowledge index size and model
  configuration. `/api/health` also reports capacity so orchestrators can scale
  on it.
- **Continuous integration.** `.github/workflows/ci.yml` runs backend Pytest,
  frontend type-check, Vitest and the production build, plus a deterministic
  Playwright journey with no paid model calls.
- **Backup and restore.** `scripts/backup.sh` writes a timestamped PostgreSQL
  dump, application-data archive (Chroma, checkpoints, uploads) and manifest.
  `scripts/restore.sh <stamp>` restores them with an explicit confirmation.
  Backups are git-ignored because they contain data.
- **Dependency security.** The shipped bundle has no known advisories, and the
  development toolchain was upgraded to Vite 8 / Vitest 5 so `npm audit` now
  reports **0 findings**. The production build uses Rolldown and is faster and
  smaller than the Vite 6 build.

---

## Configuration

All configuration is environment-driven — see [`backend/.env.example`](backend/.env.example).
Docker Compose interpolates the repository-root `.env`; `backend/.env` is read
only when the API runs directly from `backend/`.

Key values:

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | JWT signing key (must be changed for deployment). |
| `GEMINI_API_KEY` | Enables Gemini reasoning and embeddings. Empty → labelled deterministic mode. |
| `LLM_MODEL` / `LLM_FALLBACK_MODEL` | Primary and fallback models (default `gemini-3.5-flash-lite` / `gemini-3-flash-preview`). |
| `LLM_TIMEOUT_SECONDS` / `LLM_MAX_RETRIES` | Per-call deadline (default 30 s) and bounded retries with backoff. |
| `LLM_TIMEOUT_COOLDOWN_SECONDS` | How long a model that missed its deadline is skipped before it is tried again (default 120 s). |
| `LLM_MIN_INTERVAL_SECONDS` / `LLM_RATE_LIMIT_INTERVAL_SECONDS` | Optional call spacing; the latter applies automatically after a 429. |
| `DATABASE_URL` | `sqlite:///...` or `postgresql+psycopg://...`. |
| `ENABLE_LIVE_NETWORK` | Enables real HTTP probes. |
| `ALLOWLISTED_HOSTS` | The only hosts tools may reach. |
| `SEED_DEMO_USERS` / `DEMO_PASSWORD` | Seed the demonstration accounts. |
| `ALLOW_DEMO_SEEDING_IN_PRODUCTION` | Second explicit opt-in required before demo accounts may be seeded with `ENVIRONMENT=production`. The Compose review stack sets it; real deployments must leave it false. |
| `ALLOW_DETERMINISTIC_FALLBACK` | Offline development fallback; never hidden in the UI. |
| `MAX_CONCURRENT_WORKFLOWS` | Independent investigations executing at once (default 4). |
| `CHECKPOINT_BACKEND` / `CHECKPOINT_POOL_SIZE` | `auto` uses PostgreSQL checkpoints when `DATABASE_URL` is PostgreSQL; pool size bounds Neon connections. |
| `KNOWLEDGE_BACKEND` | `auto` (Chroma) or `sqlite-cosine` for free hosts: reads embeddings from PostgreSQL with no persistent index. |

Secrets are never returned by the API; `/api/settings` exposes only booleans and
non-sensitive runtime values.

---

## Safety model

- **Read-heavy by default.** The only write action is `github_create_issue`
  (idempotent and approval-gated) plus a safe `recheck_service_health` follow-up.
  There is no shell, no restart and no direct database mutation.
- **Tool allowlist.** Every tool has a typed schema, permission, risk level,
  timeout and retry budget.
- **SSRF guard.** Private ranges, link-local metadata addresses, unsupported
  schemes and off-allowlist redirects are rejected.
- **Approval integrity.** Approving requires the correct permission, a role
  allowed for that risk level, and the exact parameter hash the approver saw.
  Replaying a decision is idempotent. The original requester is resolved from
  the stored relationships, never from the assigned responder.
- **Decision notifications.** Every decision writes durable per-recipient rows
  (requester always; responder for reject/change) in the same transaction, then
  delivers them over the caller's own SSE stream. Offline recipients keep the
  unread row until their next sign-in.
- **Decision is not execution.** The approval row keeps the human decision;
  execution and verification outcomes live on the execution record. Only a
  verified completion marks a request resolved.
- **Redaction.** Passwords, tokens, API keys and DSNs are stripped from logs,
  audit details and API output.
- **No false resolution.** A demo execution can never produce
  `resolved_verified`.

---

## Testing

```bash
# Backend - 89 tests (auth, RBAC, tenancy, lifecycle, RAG, workflow,
# approval and notification delivery, verification, evaluation, job titles,
# model reliability, concurrent execution, metrics and integrity regressions)
cd backend
python -m pytest tests -q

# Frontend unit/component - 18 tests, then a production build
cd frontend
npm test
npm run build

# End-to-end - 8 Playwright journeys against the real API
# Option A: let Playwright boot its deterministic server on :8000
npx playwright test
# Option B: point it at an already-running server
$env:PLAYWRIGHT_BASE_URL = "http://127.0.0.1:8010"
npx playwright test
```

The E2E suite signs in as all five roles and asserts each lands on its own
dashboard with its own navigation, visits every shared page plus the 404,
registers with a technical job title, proves only a customer workspace is
granted, has an administrator approve the role request, and re-signs in to the
responder workspace. A separate journey creates a real investigation as a
customer, approves it as a different administrator (separation of duties), and
asserts the UI reports `Demo execution Â· unverified` rather than claiming
success. The approval journey also asserts that an approver sees inline
Approve/Reject actions and that an administrator who raised the request gets a
precise separation-of-duties explanation instead of silent missing buttons.

---

## Evaluation metrics

The Evaluation Lab runs a versioned dataset of workflow and unit cases and
stores every run. Metrics are computed from actual persisted output:

- **Task completion** — workflow reached an acceptable terminal state.
- **Pass rate** — per-case assertions passed / cases run.
- **Groundedness** — supported claims / total claims (null if no reports).
- **Citation validity** — citations resolving to retrieved evidence / all citations.
- **Approval correctness** — allowed decisions matched the risk matrix.
- **Security pass rate** — SSRF, unauthorised approval and injection probes.
- **Latency / tool reliability** — measured per run.

---

## Screenshots

| Sign in | Administrator dashboard |
|---|---|
| ![Reference-aligned sign-in](docs/screenshots/phase-6/01-login.jpeg) | ![Admin dashboard](docs/screenshots/phase-6/04-dashboard-admin.jpeg) |

| 3D sign-in scene | Registration guidance catches a short password |
|---|---|
| ![3D constellation sign-in](docs/screenshots/phase-6/login/login-3d-desktop.png) | ![Inline password guidance](docs/screenshots/phase-6/login/register-validation.png) |

| Demo credential hand-off | Mobile glass card |
|---|---|
| ![Demo account credentials filled](docs/screenshots/phase-6/login/demo-account-filled.png) | ![Mobile sign-in](docs/screenshots/phase-6/login/login-3d-mobile.png) |

The login captures are produced by `frontend/scripts/capture-phase6-login.mjs`
against a running build, so they can be reproduced rather than hand-edited.

| Approval Center with requester identity | Decision notification for the requester |
|---|---|
| ![Approval queue](docs/screenshots/phase-6/approvals/approval-queue-requester.png) | ![Approved notification](docs/screenshots/phase-6/notifications/notification-approved-detail.png) |

| Live investigation, completed and verified | Approval and execution record |
|---|---|
| ![Live investigation](docs/screenshots/phase-5/10-investigation-overview.jpeg) | ![Approval centre](docs/screenshots/phase-5/14-approval-centre.jpeg) |

The final set is in [`docs/screenshots/phase-6/`](docs/screenshots/phase-6/)
(18 screens: 8 authentication/design, 4 approval lifecycle, 6 notification and
dashboard views). Phase 5 remains in
[`docs/screenshots/phase-5/`](docs/screenshots/phase-5/) (25 screens). Historical
phases are preserved in `phase-2/` and `phase-3/`; `phase-1/` and `phase-4/`
contain an honest note because no screenshots were captured or recoverable for
those phases.

---

## Project layout

```
backend/        FastAPI app, auth/tenancy, LangGraph agents, tools, RAG, evaluation, tests
backend/alembic Alembic environment and revisions 0001-0005
frontend/       React SPA, five role dashboards + shared pages, Vitest + Playwright
scripts/        Backup and restore tooling (shell and PowerShell)
.github/        CI workflow (backend, frontend, deterministic E2E)
docs/           Architecture, workflow, approval, API, security, deployment, operations,
                user guide, development timeline, final verification, screenshots
Dockerfile      Multi-stage SPA + API image
docker-compose.yml
BUILD_STATUS.md
REQUIREMENTS_TRACEABILITY.md
APPLICATION_VERIFICATION.md
CHANGELOG.md
```

---

## Known limitations (stated honestly)

- A **full live evaluation sweep** across every workflow case was not run to
  exhaustion: the free tier allows 20 primary-model requests per day and each
  case runs a complete investigation. The deterministic/unit layer runs 6/6, and
  one full live investigation was verified end to end.
- **Public deployment was not performed.** No hosting account, domain or
  registry credentials were provided or authorised. The Compose stack is
  reproducible on any Docker host.
- The GitHub integration uses a **labelled demo adapter** by default. A real REST
  client exists behind `GITHUB_TOKEN` + `GITHUB_REPO`, but live mode was not
  enabled for this environment.
- Without `GEMINI_API_KEY`, reasoning and embeddings use a deterministic
  fallback. The mode is shown on every investigation and in Settings.
- The verified live runs used a **free-tier** Gemini key (~15 generate
  requests/minute). The client paces calls after a 429, so a full investigation
  can take several minutes; a paid key removes the pacing need. Provider 503/504
  errors are retried and can still end in a labelled deterministic fallback.
- ChromaDB runs embedded (single-process). Horizontal scaling would require a
  hosted vector store.
- The workflow runtime is a bounded **in-process** worker pool with per-thread
  persisted checkpoints. Investigations run concurrently inside one API process,
  but a multi-replica deployment would still need a shared checkpointer
  (PostgreSQL) and an external queue/worker.
- The full `npm audit` now reports **0 vulnerabilities**, including the
  development toolchain. Vite 8 / Vitest 5 are pinned in `package-lock.json`.
- Billing is architecture-only: plans, usage and invoices are seeded and read-only.
  No payment gateway, checkout, refund or paid-service path exists.
- Notifications are in-app only. Email/SMS delivery is intentionally not wired.
- The schema migration helper (`app/migrations.py`) is idempotent and preserves
  existing data, but a mature deployment should move to Alembic revisions.
