# ResolveIQ

**Agentic AI for enterprise IT incident investigation and resolution.**

ResolveIQ turns a business-language complaint into a stateful, evidence-backed
investigation: it interprets the request, builds a plan, retrieves internal
runbooks, calls real diagnostic APIs, forms evidence-linked hypotheses, verifies
every factual claim, and pauses for a human before any state-changing action.
The interface never presents a recommendation as an executed or verified fix
unless the backend can prove it.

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

---

## Architecture

```
React 18 + TypeScript + Vite + Tailwind + Framer Motion + Recharts
        │  fetch + bearer auth + SSE
        ▼
FastAPI + Pydantic + SQLAlchemy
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

## The nine pages

1. **Command Center** — live operational state, pending approvals, integration health, evaluation summary.
2. **New Investigation** — business-language intake with optional services and business context.
3. **Live Investigation Workspace** — flagship three-panel view: timeline / evidence / report, with the approval gate, verification and resolution state.
4. **Knowledge Base** — upload, index, preview and search enterprise documents with citations.
5. **Approval Center** — queued decisions with risk, parameters hash, expected outcome and audit history.
6. **Incident History** — filterable archive with severity, status and measured durations.
7. **Evaluation Lab** — real dataset, per-case assertions, honest metric definitions and run history.
8. **Audit Logs** — immutable operational record with actor, outcome and redacted detail.
9. **Settings** — read-only configuration, integration checks, tool registry, RBAC and risk matrix.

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

Password for all seeded accounts: `ResolveIQ!2026`

| Role | Email | Can approve |
|---|---|---|
| admin | `admin@resolveiq.demo` | everything up to critical |
| approver | `approver@resolveiq.demo` | low/medium/high |
| responder | `responder@resolveiq.demo` | low/medium |
| requester | `requester@resolveiq.demo` | no |
| viewer | `viewer@resolveiq.demo` | no (read-only) |

Demo users are only created when `SEED_DEMO_USERS=true`. The credential listing
endpoint is disabled in production.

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
# Backend — 41 tests (auth, RBAC, RAG, workflow, approval, verification, evaluation, audit)
cd backend
python -m pytest tests -q

# Frontend unit/component — 10 tests
cd frontend
npm test

# End-to-end — 2 Playwright journeys against the real API
npm run build
# start the backend on :8000 (it serves frontend/dist)
npx playwright test
```

The E2E suite logs in, visits all nine pages, creates a real investigation, waits
for the genuine approval interrupt, approves it, and asserts the UI reports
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
backend/        FastAPI app, LangGraph agents, tools, RAG, evaluation, tests
frontend/       React SPA, nine pages, design system, Vitest + Playwright
docs/           Architecture notes
Dockerfile      Multi-stage SPA + API image
docker-compose.yml
BUILD_STATUS.md
REQUIREMENTS_TRACEABILITY.md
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
  multi-replica deployment would need an external queue/worker.
