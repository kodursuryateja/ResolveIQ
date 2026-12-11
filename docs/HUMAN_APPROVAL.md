# Human-in-the-loop approval

ResolveIQ never lets an agent perform a state-changing action on its own. The
approval gate is enforced in the backend, not in the browser, and a rejected or
unavailable approval can never be bypassed by calling the API directly.

---

## 1. When approval is required

The resolver classifies each recommended remediation. Read-only diagnostics
(HTTP health probes, knowledge search, GitHub reads) may run during diagnosis.
Any action that could change external state - creating an issue, restarting a
service, deploying, closing a ticket - becomes a pending `Approval` and the graph
interrupts.

## 2. Who may approve

The risk matrix is server-owned and returned by `GET /api/settings`:

| Risk | Roles that may decide |
|---|---|
| low | admin, approver, responder |
| medium | admin, approver, responder |
| high | admin, approver |
| critical | admin |

Additional rules:

- The decision must come from a user with `approval:decide` (and
  `approval:decide_high_risk` for high/critical).
- **Separation of duties:** the approver must not be the user who raised the
  request. This is checked against the investigation owner, not a UI flag.
- The approver must belong to the same organisation as the investigation.
- A user whose role or status changed has their sessions revoked
  (`token_version`), so a stale token cannot decide.

## 3. Integrity controls

### Parameter hash

The approval stores a SHA-256 hash of the exact tool parameters. The decision
request must include `expected_params_hash`. If the parameters changed between
display and decision, the server rejects the decision with `409` rather than
executing something the approver did not see.

### Idempotency

An idempotency key is derived from the approval. The `ExecutionRecord` has a
unique constraint on it. A retried decision or duplicated worker delivery
returns the existing record instead of repeating the side effect.

### Single attempt

Write tools are executed with `max_attempts=1`. A timeout is reported as a
failure, never blindly retried, because the first attempt may have succeeded.

## 4. Decision lifecycle

```
pending ──approve──> approved ──execute──> executed
   │                    │
   │                    └──failure──> failed
   ├──reject──────────> rejected        (no execution)
   ├──request_changes─> changes_requested (no execution)
   └──invalidated─────> invalidated     (checkpoint repair / cancellation)
```

Only `approve` resumes the graph. `reject` and `request_changes` return a
terminal or paused outcome with a reason and never call the tool. Cancelling the
investigation invalidates any pending approval.

## 5. What the approver sees

The approval card shows:

- the action name and target,
- the exact parameters (JSON),
- expected outcome, side effects and rollback,
- the risk level and why it was assigned,
- who requested it and when,
- the parameter hash.

The approver can add a decision note. The note is stored with the decision and
shown in the timeline and audit trail.

## 6. Execution verification

Approval is not the same as success. After execution the runtime verifies the
result independently:

- `github_create_issue`: read the issue back and compare; the demo adapter
  returns `verified: false` and `is_demo: true`.
- `check_service_health`: interpret the probe result and status code.

The report exposes `resolution_status`:

- `resolved_verified` only when the action succeeded **and** verification passed,
- `action_executed_unverified` when it ran but could not be proven,
- `demo_execution_unverified` when only the labelled demo adapter ran,
- `unresolved` when the action failed or was rejected.

The UI renders these labels verbatim. It never upgrades an unverified execution
to "resolved".

## 7. Audit trail

Every approval transition writes an `AuditLog` row and a `WorkflowEvent`:
created, viewed (where relevant), decided, executed, failed, invalidated. The
audit export is available as CSV from the Audit trail page; report export is
available as JSON and Markdown.

## 8. Verified example

The final Phase 5 live run (`INC-2026-0008`, 2026-12-10):

| Field | Value |
|---|---|
| Requested by | customer account (Tom Whitfield) |
| Action | `recheck_service_health` |
| Target | `https://httpbin.org/status/200` |
| Risk | low |
| Parameter hash | `8c2abda9870a...` |
| Decided by | Ravi Deshmukh (`approver@resolveiq.demo`) |
| Decision | approved, with note |
| Execution | `succeeded`, `is_demo = false` |
| Verification | probe result interpreted independently |
| Resolution | `resolved_verified` |
| Workflow | `completed`, mode `live` |

This is the same run shown in
`docs/screenshots/phase-5/10-investigation-overview.jpeg`.

## 9. Failure handling

- Expired/invalid approval id: `404`.
- Wrong role or self-approval: `403` with a specific reason.
- Hash mismatch: `409`.
- Already decided: `409` and the existing decision is returned.
- Execution failure: persisted as `failed`, timeline emits `execution_result`
  at error level, report says unresolved. The record is never left `running`.

## 10. API summary

```http
GET  /api/approvals?status=pending
GET  /api/approvals/{approval_id}
GET  /api/approvals/{approval_id}/history
POST /api/approvals/{approval_id}/decision
```

Decision body:

```json
{
  "decision": "approve",
  "note": "Evidence reviewed; rollback path documented.",
  "expected_params_hash": "8c2abda9870a..."
}
```

`decision` is one of `approve`, `reject`, `request_changes`.
