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
**Contoso Health**. Password for all seeded accounts: `ResolveIQ!2026`.

| Role | Email | Organisation | Can approve |
|---|---|---|---|
| admin | `admin@resolveiq.demo` | Northwind Retail | everything up to critical |
| approver | `approver@resolveiq.demo` | Northwind Retail | low/medium/high |
| responder | `responder@resolveiq.demo` | Northwind Retail | low/medium |
| customer | `customer@resolveiq.demo` | Northwind Retail | no |
| vendor | `vendor@resolveiq.demo` | Acme Cloud Services (Northwind) | no |
| admin | `admin@contoso.demo` | Contoso Health | everything in Contoso only |
| customer | `customer@contoso.demo` | Contoso Health | no |

Registration join codes: `RESOLVEIQ-NORTHWIND` and `RESOLVEIQ-CONTOSO`.

Demo users and the labelled credential chooser only exist when
`SEED_DEMO_USERS=true` (as shipped for the review stack). Set it to `false` —
mandatory before handling real data — and the account-listing endpoint returns
nothing. The login form never pre-fills credentials; choosing a demo account is
an explicit click.

---

## Docker

```bash
cp .env.example .env                   # set SECRET_KEY and (optionally) GEMINI_API_KEY
docker compose up --build
open http://localhost:8000
```

Compose runs two services:

- `app` — multi-stage image: Node builds the SPA, Python serves it and the API from one origin.
- `db` — PostgreSQL 16 with a healthcheck; the app waits for it before starting.

State is kept in named volumes (`resolveiq-data`, `resolveiq-db`). The container
runs as a non-root user and exposes a `/api/health` healthcheck.

To use SQLite instead, omit Compose and run the app directly; the schema is
portable because the models avoid SQLite-only types.

---

## Configuration

All configuration is environment-driven — see [`backend/.env.example`](backend/.env.example).

Key values:

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | JWT signing key (must be changed for deployment). |
| `GEMINI_API_KEY` | Enables Gemini reasoning and embeddings. Empty → labelled deterministic mode. |
| `DATABASE_URL` | `sqlite:///...` or `postgresql+psycopg://...`. |
| `ENABLE_LIVE_NETWORK` | Enables real HTTP probes. |
| `ALLOWLISTED_HOSTS` | The only hosts tools may reach. |
| `SEED_DEMO_USERS` / `DEMO_PASSWORD` | Seed the demonstration accounts. |
| `ALLOW_DETERMINISTIC_FALLBACK` | Offline development fallback; never hidden in the UI. |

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
  Replaying a decision is idempotent.
- **Redaction.** Passwords, tokens, API keys and DSNs are stripped from logs,
  audit details and API output.
- **No false resolution.** A demo execution can never produce
  `resolved_verified`.

---

## Testing

```bash
# Backend — 52 tests (auth, RBAC, tenancy, lifecycle, RAG, workflow,
# approval, verification, evaluation, audit)
cd backend
python -m pytest tests -q

# Frontend unit/component — 12 tests
cd frontend
npm test

# End-to-end — 3 Playwright journeys against the real API
npm run build
# start the backend on :8000 (it serves frontend/dist)
npx playwright test
```

The E2E suite signs in as all five roles and asserts each lands on its own
dashboard with its own navigation, visits every shared page plus the 404, then
creates a real investigation as a customer, approves it as a different
administrator (separation of duties), and asserts the UI reports
`Demo execution · unverified` rather than claiming success.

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

## Project layout

```
backend/        FastAPI app, auth/tenancy, LangGraph agents, tools, RAG, evaluation, tests
frontend/       React SPA, five role dashboards + shared pages, Vitest + Playwright
docs/           Architecture, verification notes, screenshots, reference images
Dockerfile      Multi-stage SPA + API image
docker-compose.yml
BUILD_STATUS.md
REQUIREMENTS_TRACEABILITY.md
APPLICATION_VERIFICATION.md
CHANGELOG.md
```

---

## Known limitations (stated honestly)

- The GitHub integration uses a **labelled demo adapter** by default. A real REST
  client exists behind `GITHUB_TOKEN` + `GITHUB_REPO`, but live mode was not
  enabled for this environment.
- Without `GEMINI_API_KEY`, reasoning and embeddings use a deterministic
  fallback. The mode is shown on every investigation and in Settings.
- ChromaDB runs embedded (single-process). Horizontal scaling would require a
  hosted vector store and a shared checkpointer.
- The workflow worker is an in-process thread with persisted checkpoints; a
  multi-replica deployment would need an external queue/worker. Graph execution
  is serialised because LangGraph's SQLite checkpointer shares one connection.
- Billing is architecture-only: plans, usage and invoices are seeded and read-only.
  No payment gateway, checkout, refund or paid-service path exists.
- Notifications are in-app only. Email/SMS delivery is intentionally not wired.
- The schema migration helper (`app/migrations.py`) is idempotent and preserves
  existing data, but a mature deployment should move to Alembic revisions.
