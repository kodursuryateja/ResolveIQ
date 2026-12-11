# ResolveIQ architecture

This document describes how a request travels from the browser to a verified
report, and where each guarantee is enforced.

## 1. Runtime topology

```
┌──────────────────────────────────────────────────────────────┐
│ Browser                                                      │
│  React 18 · TypeScript · Vite · Tailwind · Framer Motion     │
│  fetch + Authorization: Bearer · EventSource-compatible SSE  │
└───────────────┬──────────────────────────────────────────────┘
                │ HTTPS / JSON / text-event-stream
┌───────────────▼──────────────────────────────────────────────┐
│ FastAPI                                                      │
│  routers → services → SQLAlchemy models                      │
│  bearer auth · RBAC · rate limit · request IDs · redaction   │
└───────┬───────────────────────────────┬──────────────────────┘
        │                               │
┌───────▼──────────────┐      ┌─────────▼──────────────────────┐
│ LangGraph worker     │      │ Persistence                    │
│  in-process thread   │      │  SQLite (dev) / PostgreSQL     │
│  SqliteSaver         │      │  WorkflowEvent, ToolInvocation │
│  interrupt() gate    │      │  Approval, ExecutionRecord     │
└───────┬──────────────┘      │  AuditLog, EvaluationRun       │
        │                     └────────────────────────────────┘
        │ tools
┌───────▼──────────────────────────────────────────────────────┐
│ Allowlisted tool registry                                    │
│  check_service_health · enterprise_knowledge_search          │
│  github_repository_info · github_search_issues               │
│  github_recent_commits · github_workflow_runs                │
│  github_create_issue (approval required, idempotent)         │
└──────────────────────────────────────────────────────────────┘
```

The API process stays responsive because graph execution happens in a daemon
thread. Progress is never pushed from the worker directly: every node writes a
`WorkflowEvent` row, and the SSE endpoint tails those rows. A browser reconnect
therefore replays exactly what was persisted — nothing is fabricated.

## 2. LangGraph state machine

```
START → interpret →[clarify?]→ plan → knowledge → diagnose → analyze
                                                    │
                          ┌─────────────────────────┘
                          ├─ needs more evidence & replans < max → replan → plan
                          └─ resolve → claims → verify
                                                   │
                                             propose_action
                                                   │
                         ┌─────────────────────────┴──────────────┐
                         │ no approval needed                     │ required
                         ▼                                        ▼
                       report                              await_approval
                                                                  │
                                          ┌───────────────┬───────┴────────┐
                                          ▼               ▼                ▼
                                       execute        rejected      request_changes
                                          │               │                │
                                          ▼               ▼                └→ resolve (max 1 round)
                                        report          report
```

- **State** is a typed `AgentState` containing the request, interpretation, plan,
  retrieval results, tool outputs, hypotheses, claims, verification, approval,
  execution and report.
- **Checkpointing** uses `SqliteSaver`; the approval node calls `interrupt()`.
  Approving resumes the same thread with `Command(resume=decision)`.
- **Bounded loops**: `MAX_WORKFLOW_STEPS`, `MAX_REPLANS`, per-investigation LLM
  call and token budgets.
- **Clarification** is a real terminal pause; resuming with new context continues
  the graph rather than restarting it.

## 3. Agent responsibilities

| Node | Responsibility | LLM use |
|---|---|---|
| `interpret` | Classify severity, affected services, scope; detect ambiguity and unsafe requests. | yes (or deterministic) |
| `plan` | Build a dynamic, ordered investigation plan from the interpretation and replan feedback. | yes |
| `knowledge` | Retrieve runbooks/architecture docs via RAG with citations. | embeddings |
| `diagnose` | Execute the planned diagnostic tools through the registry. | plan-driven |
| `analyze` | Rank evidence-linked hypotheses; flag contradictions and evidence gaps. | yes |
| `resolve` | Recommend remediation and classify the required action/risk. | yes |
| `claims` | Extract atomic factual claims with evidence IDs. | yes |
| `verify` | Deterministically check citations, overlap and contradictions; strike unsupported claims. | no (rule engine) |
| `propose_action` | Create the approval request with a canonical parameter hash. | server-derived |
| `await_approval` | Persist the interrupt; wait for an authorised decision. | no |
| `execute` | Run the approved tool once, idempotently, and record verification. | no |
| `report` | Assemble the final report from verified state only. | yes (summary) |

### Model fallback

`agents/llm.py` uses `google-genai` with retries, timeouts and per-investigation
budgets. If no key is configured and `ALLOW_DETERMINISTIC_FALLBACK=true`, a
rule-based reasoner produces structured output. Every investigation row carries
`mode = "gemini" | "deterministic"`, shown in the UI and stored for evaluation.
There is no path where a deterministic result is presented as a model result.

## 4. Knowledge (RAG)

- Documents are parsed (`.md`, `.txt`, `.pdf`, `.docx`), chunked with overlap and
  embedded.
- `ChromaDB` is the primary store; if it fails to initialise, SQLite cosine
  similarity is used. The active backend is exposed in `/api/health`, `/api/settings`
  and the Knowledge Base page.
- Embeddings use Gemini when available; otherwise a deterministic hashing
  vectoriser. The backend reports which one is active.
- Search returns chunk text, document metadata, a stable citation and a score.
  Citations are the only IDs the verification step will accept.

## 5. Tool safety

Every tool is declared with:

```
name, description, permission, risk, requires_approval,
timeout_seconds, max_retries, side_effects, input_schema, tags
```

The executor enforces permission, timeout, retry and idempotency, records a
`ToolInvocation` for each attempt, and redacts arguments before persistence.

`check_service_health` additionally enforces:

- scheme allowlist (`http`/`https`);
- host allowlist (`ALLOWLISTED_HOSTS`);
- rejection of private, loopback, link-local and metadata address resolutions;
- redirect targets re-validated against the same rules;
- response-size and timeout limits.

The only state-changing tool is `github_create_issue`. In demo mode it returns a
synthetic result flagged `demo=true`; execution verification then returns
`verified=false` and the resolution becomes `demo_execution_unverified`.

## 6. Human-in-the-loop approval

1. `propose_action` derives the action, risk and canonical params, then computes
   `params_hash = sha256(canonical_json(params))`.
2. The approval is persisted as `pending`; the graph interrupts.
3. `POST /api/approvals/{id}/decision` enforces, in order:
   - `approval:decide` permission;
   - `can_approve(role, risk)` matrix;
   - investigation not already terminal;
   - `expected_params_hash` matches the stored hash;
   - idempotency (a repeated decision does not re-execute).
4. Approve resumes with `execute`; reject resumes with `rejected` and guarantees
   no execution; request-changes resumes `resolve` once with the approver's note.
5. Every transition writes an `AuditLog` entry.

## 7. Verification and resolution semantics

Claims are extracted as `{id, text, claim_type, evidence_ids}`. The verifier:

- rejects citations that do not exist in the evidence set;
- computes token overlap between claim and evidence (supported / weak);
- detects numeric/status contradictions against tool output (e.g. claiming
  “healthy 200” when the probe returned 503);
- removes unsupported/contradicted claims from the report and recomputes metrics.

`resolution_status` is one of:

| Status | Meaning |
|---|---|
| `awaiting_action` | A fix is recommended but not executed. |
| `demo_execution_unverified` | Demo adapter “ran”, nothing real changed. |
| `action_executed_unverified` | A real action ran but verification failed/absent. |
| `resolved_verified` | Real action executed and verified. |
| `unresolved` | No safe resolution / rejected. |
| `verification_pending` | Verification still in progress. |
| `cancelled` | Operator cancelled. |

The UI uses distinct badges and copy for each; it never collapses them into
“resolved”.

## 8. Data model

| Table | Purpose |
|---|---|
| `users` | Identity, role, PBKDF2 password hash. |
| `investigations` | Request, interpretation, plan, hypotheses, verification, report, resolution. |
| `workflow_events` | Append-only timeline (the SSE source of truth). |
| `tool_invocations` | Every tool attempt with redacted args, latency, outcome. |
| `knowledge_documents` / `knowledge_chunks` | Corpus and embeddings. |
| `approvals` | Action, risk, params, hash, decision, decider. |
| `execution_records` | What actually ran, demo flag, verification. |
| `audit_logs` | Actor, action, outcome, redacted detail immutable by convention. |
| `evaluation_runs` / `evaluation_case_results` | Measured evaluation history. |
| `integration_checks` | Latest connectivity results. |

## 9. Frontend data flow

- `lib/api.ts` wraps fetch, attaches the bearer token, normalises structured
  errors and never puts tokens in URLs.
- `lib/auth.tsx` stores the session, restores it on load and exposes `has(permission)`.
- `lib/stream.ts` implements SSE over `fetch` (so the `Authorization` header can
  be sent) with reconnect via `since=<last_event_id>`.
- The workspace merges streamed events into the timeline, then re-fetches the
  canonical detail on terminal states. Optimistic UI never invents a state the
  backend has not persisted.
- All pages treat `null` metrics as “Unavailable”, not zero.

## 10. Evaluation

`evaluation/dataset.py` defines a versioned dataset of workflow and unit cases.
`evaluation/runner.py` executes them against the real services (or against the
verification/approval functions for unit cases) and stores per-case assertions.

Metrics are computed only from returned values; when a denominator is zero the
metric is `null`. This is asserted by tests so the UI cannot silently display a
fabricated score.

## 11. Deployment and operations

- `Dockerfile` is multi-stage: Node builds the SPA, Python serves both the API and
  the static bundle.
- `docker-compose.yml` adds PostgreSQL with a healthcheck; the app waits for it.
- `/api/health` is a liveness check; `/api/ready` verifies DB, knowledge and
  configuration readiness.
- Structured error handlers return `{error: {code, message, detail?}, request_id}`.
- Rate limiting is in-process (per client) for both auth and general API traffic.
- Logs are structured and redacted; `X-Request-ID` is returned to the client.

## 12. Deliberate limitations

- In-process worker + SQLite checkpointer: single process, not horizontally
  scalable as-is.
- Chroma embedded mode: no shared vector service.
- GitHub demo adapter: labelled, with a real client available behind credentials.
- Deterministic fallback: labelled, intended for offline evaluation and CI.

## 13. Phase 5 schema and integrity

- **Alembic is authoritative.** `0001_baseline` builds a fresh schema (22 tables);
  `0002_legacy_reconcile` closes the drift left by the pre-Alembic
  `create_all` helper (indexes, foreign keys, nullability, defaults and the
  `allowed_roles` JSON type); `0003_resolution_status_width` widens the outcome
  label to 64 characters.
- Startup detects a legacy database, normalises it, stamps `0001_baseline` and
  upgrades to head. The legacy idempotent helper remains as a bridge for objects
  not covered by an early revision.
- **Checkpoint ownership** is one thread per investigation. A startup repair
  rewrites legacy `inv-None` rows; non-terminal rows whose state cannot be
  trusted are failed and their pending approvals invalidated.
- **Execution records are the source of truth.** The finaliser reads the
  persisted `ExecutionRecord`, not graph state, so a failed run cannot borrow a
  stale verification.
- Diagrams: [`architecture/system-architecture.svg`](architecture/system-architecture.svg)
  and [`architecture/investigation-sequence.svg`](architecture/investigation-sequence.svg).

## 14. Interface system (Phase 6)

- **Palette tokens.** The reference swatches are the canonical Tailwind tokens:
  `storm.deep` `#1E293B`, `storm.DEFAULT` `#344054`, `steel.DEFAULT` `#7EA5C7`,
  `sky.pale` `#DCEAF7` and `cloud` `#F8FAFC`. Semantic danger/warning/success
  colours sit alongside them and are never used as decoration.
- **Authentication surface.** `frontend/src/pages/Login.tsx` renders a single
  centred card over `frontend/public/assets/login-background.svg`. The artwork
  is local, decorative and `aria-hidden`; it is not a third-party background and
  carries no data. The card keeps real form controls: labelled email/password,
  a `role="tab"` sign-in/register switch, demo-account disclosure and the API
  error/notice regions.
- **Shell.** Authenticated views keep the Deep Storm left navigation and Cloud
  White content surfaces, so the reference language continues across dashboards,
  tables, approvals and reports rather than stopping at the login page.
- **Accessibility.** Focus-visible rings use Steel Blue; the password visibility
  control has an `aria-label` and `aria-pressed`; tabs expose
  `aria-selected`; all text meets contrast against its surface.
- **Evidence.** The Phase 6 capture script and images are documented in
  [`screenshots/phase-6/`](screenshots/phase-6/).
