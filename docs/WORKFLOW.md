# Investigation workflow

This document describes exactly what happens between a submitted request and a
verified (or explicitly unverified) outcome. It matches the LangGraph graph in
`backend/app/agents/` and the states persisted in PostgreSQL.

The sequence diagram is at
[`docs/architecture/investigation-sequence.svg`](architecture/investigation-sequence.svg).

---

## 1. Entry point

`POST /api/investigations` creates an `Investigation` row with:

- a tenant-scoped incident key (`INC-YYYY-NNNN`),
- a **unique checkpoint thread** (`inv-<investigation id>`),
- `status = created`, `lifecycle_status = submitted`,
- an empty plan, knowledge set and tool-evidence list.

The API immediately returns `201` with the investigation id. A daemon thread
starts the graph; the HTTP request never waits for model calls. The SPA follows
progress by tailing `GET /api/investigations/{id}/events` (SSE).

## 2. Graph states

| State | Node responsibility | Persisted evidence |
|---|---|---|
| `interpret` | Classify incident type, severity, affected services and business objective | `interpretation`, title, severity |
| `plan` | Produce a typed, bounded plan of investigation steps | `plan`, plan events |
| `retrieve` | Search the tenant knowledge corpus (runbooks, SOPs, history) | `knowledge`, citations, retrieval events |
| `diagnose` | Execute allowlisted tools (HTTP probes, GitHub reads, knowledge search) | `tool_evidence`, `ToolInvocation` rows |
| `analyze` | Form ranked hypotheses and claim-level findings | `hypotheses`, `claims` |
| `resolve` | Recommend a remediation and, if it is state-changing, a sensitive action | `resolution`, approval draft |
| `approval` | **Interrupt** the graph; persist an `Approval` in `pending` | approval row, `workflow_end` event |
| `execute` | Run the approved tool once, with idempotency and parameter-hash checks | `ExecutionRecord`, execution events |
| `verify` | Independently interpret the result; verify claims and citations | `verification`, execution verification |
| `report` | Assemble the structured incident report | `report`, final lifecycle transition |

The graph is bounded by `MAX_WORKFLOW_STEPS` (40), `MAX_REPLANS` (2),
`LLM_MAX_CALLS_PER_INVESTIGATION` (26) and a token budget (160k). Exceeding a
bound produces a visible `degraded` or `workflow_error` event, not a silent
truncation.

## 3. Human approval interrupt

When the recommended action is state-changing, the graph calls LangGraph
`interrupt()` and stops. The checkpoint is durable, so the process can restart
without losing the case. The approval carries:

- the exact tool and parameters,
- a SHA-256 parameter hash,
- a risk level from the server-owned matrix,
- the requester and the required approver role,
- an idempotency key derived from the approval.

`POST /api/approvals/{id}/decision` resumes the graph only for an authorised,
different user. See [HUMAN_APPROVAL.md](HUMAN_APPROVAL.md).

## 4. Execution and verification

Execution is **single-attempt** for write actions. Before the tool runs, the
runtime checks the parameter hash and inserts an `ExecutionRecord` with a unique
idempotency key. A duplicate delivery therefore cannot repeat the side effect.

After execution the record is updated with:

- `status` (`succeeded`, `failed`, `demo_only`, `unknown`),
- raw (redacted) response and latency,
- a `verification` object with method and detail.

The independent verification decides the report's resolution label:

| Situation | `resolution_status` | Workflow status |
|---|---|---|
| Tool succeeded and verification passed | `resolved_verified` | `completed` |
| Tool succeeded but verification failed | `action_executed_unverified` | `partially_completed` |
| Demo adapter only (no real write) | `demo_execution_unverified` | `partially_completed` |
| Tool failed | `unresolved` | `partially_completed` |
| Approver rejected | `unresolved` | `rejected` |
| User cancelled | `cancelled` | `cancelled` |

A failure after the action started is caught and persisted as `failed`; the
record can never remain `running` (regression covered by
`test_phase5_integrity.py` and the execution node's exception handler).

## 5. Degradation

If Gemini returns a quota/transport error and deterministic fallback is allowed,
the run continues with the labelled local reasoner. Every artefact records
`mode = deterministic` and the timeline emits a `degraded` event with the
provider reason. If fallback is disabled, the investigation fails visibly.

The final live verification run completed in `live` mode with **zero degraded
events** (see [FINAL_VERIFICATION.md](FINAL_VERIFICATION.md)).

## 6. Concurrency, cancellation and resumption

- A bounded `ThreadPoolExecutor` (default 4 workers) runs graphs; the API stays
  responsive.
- Each investigation has one SQLite checkpointer connection per worker thread
  with WAL mode and a busy timeout.
- One lock per investigation serialises start/resume.
- Cancellation is a conditional database update (`persist_status`), not a
  check-then-write race: a terminal status can never be overwritten by a late
  node.
- `POST /{id}/resume` and the approval decision re-enter the graph from the
  checkpoint. Persisted state, not in-memory state, is authoritative.

## 7. Clarification loop

If the request lacks a target the agent cannot safely infer, the graph can pause
in `awaiting_clarification`. `POST /{id}/clarify` stores the answer and resumes.
The SPA renders the request inline; no data is invented on the user's behalf.

## 8. Event and audit model

Every transition writes a `WorkflowEvent` (`agent`, `type`, `title`, `detail`,
`level`, `data`). The SSE endpoint tails these rows, so a browser reconnect
replays rather than loses progress. Security-relevant actions also write an
`AuditLog` entry with actor, action, target and request metadata.

## 9. Invariants

1. No recommendation is shown as executed unless an `ExecutionRecord` says so.
2. No execution is shown as verified unless independent verification says so.
3. No state-changing tool runs without an approved, hash-matching approval.
4. No tenant can read another tenant's request, report, event stream or approval.
5. No model output bypasses claim verification before it reaches the report.
6. A late worker can never overwrite a terminal status.
