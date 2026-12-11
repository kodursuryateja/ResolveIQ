# User guide

ResolveIQ is an incident investigation workspace. You describe a problem in
business language; the agent gathers evidence, recommends a fix and - for any
state-changing action - waits for a human decision. This guide is written for
the five product roles.

**Application:** <http://127.0.0.1:8002>

---

## 1. Sign in

1. Open the URL above. The sign-in screen is a centred Cloud White card over a
   Deep Storm network field, with the product palette in the fields, focus rings
   and primary action.
2. Enter a work email and password. Use the eye control to reveal the password
   if needed.
3. The app routes you to the dashboard for your role.

To browse the seeded users, expand **Explore demonstration accounts** below the
card. Selecting a row fills that user's credentials; it never signs you in
automatically.

New organisations can register a **business account** with a join code. Public
registration always creates a customer account; it cannot grant an
administrator, approver, responder or vendor role.

### Demonstration accounts

All demo accounts use the password `ResolveIQ!2026`.

| Email | Role | Lands on |
|---|---|---|
| `admin@resolveiq.demo` | Administrator | Northwind Retail control room |
| `responder@resolveiq.demo` | IT responder | Responder command centre |
| `approver@resolveiq.demo` | Approver | Approval desk |
| `customer@resolveiq.demo` | Customer | Customer workspace |
| `vendor@resolveiq.demo` | Vendor | Vendor workspace |
| `admin@contoso.demo` | Administrator (second tenant) | Contoso control room |
| `customer@contoso.demo` | Customer (second tenant) | Contoso workspace |

Join codes: `RESOLVEIQ-NORTHWIND` and `RESOLVEIQ-CONTOSO`.

The demo tenant, knowledge base and GitHub integration are fictional and labelled
as demonstration data in the UI.

## 2. Raise a request (customer or any permitted role)

1. Choose **Raise a request**.
2. Describe what is happening in plain language. Include when it started and who
   is affected.
3. Optionally add affected services and business context.
4. Choose **Launch investigation**.

You are taken to the live workspace. The timeline updates as the agent works.
You can close the page and return later; the investigation is persisted.

## 3. Read the workspace

| Area | What it tells you |
|---|---|
| Status chips | Lifecycle status, severity, incident type, priority |
| Timeline | Every agent step, retrieval, tool call and error, with structured detail |
| Evidence | Knowledge chunks, tool invocations and their outputs |
| Report | Executive summary, hypotheses, recommended remediation, remaining risks, citations |
| Conversation | Tenant-scoped notes between the people handling the request |
| Human approval | The exact action, risk, parameters, decision and verifier result |

Download the report as **Markdown** or **JSON** from the workspace.

### Status meanings

- `investigating`, `planning`, `analyzing`, `resolving` - the agent is working.
- `awaiting_approval` - a sensitive action needs a human.
- `completed` - finished; check the resolution label.
- `partially_completed` - finished, but the outcome is not fully verified.
- `failed` - an error stopped the run; the reason is in the timeline.
- `rejected` - the approver declined the action.
- `cancelled` - a user cancelled the request.

### Resolution labels

- **Resolved verified** - the action ran and an independent check passed.
- **Action executed, unverified** - it ran but could not be proven.
- **Demo execution, unverified** - only the labelled demo adapter ran.
- **Unresolved** - no verified fix.

The label is not cosmetic: it is produced by the backend verifier.

## 4. Approve or reject (approver or admin)

1. Open **Approval queue**.
2. Select a request. Review the action, target, exact parameters, expected
   outcome, side effects, rollback and risk.
3. Choose **Approve**, **Reject** or **Request changes**. Add a note.
4. Confirm.

Rules:

- You cannot approve your own request; the server enforces separation of duties.
- Critical risk requires an administrator.
- If the parameters changed since the request was shown, the decision is
  rejected with a conflict. Reload and review again.
- Rejecting or requesting changes never executes the action.

After approval the workspace shows the execution result and whether it was
independently verified. A demo execution is clearly marked and never described
as a real fix.

## 5. Responder tasks

Responders can raise and investigate requests, assign owners/vendors, manage the
knowledge base, run evaluations, view the audit trail and resume paused work.
Use **All requests** to filter by status, severity or text.

## 6. Vendor tasks

Vendors see only work assigned to their vendor organisation and permitted
knowledge. They can comment and read evidence, but cannot assign work, change
roles or decide approvals.

## 7. Administrators

The **Organisation console** provides:

- **Users & roles** - create privileged users, change roles/status, deactivate.
  Changes revoke the user's sessions immediately.
- **Role requests** - approve or reject a job title's requested role. Approval
  changes access; rejection leaves the account unchanged.
- **Organisation settings**, **Plan & usage**, **Audit trail**.

Job titles are not roles. A title requested at registration is a request, never
an automatic escalation.

## 8. Knowledge base

Search the enterprise corpus, open a document, create/edit documents (where
permitted) and reindex. Retrieval is tenant-scoped: the agent and the search page
only see documents the caller may read.

## 9. Evaluation lab

- Inspect the dataset and the definition of every metric.
- Start a run. Leaving **include workflow** off runs the fast deterministic case
  layer; enabling it runs full investigations and consumes model quota.
- Metrics show "Unavailable" when the denominator is zero. This is intentional;
  the app does not invent scores.
- Past runs are persisted with their mode, dataset version and results.

## 10. Audit trail

Every security-relevant action is recorded: sign-in, role change, approval
decision, execution, knowledge change and more. Filter by actor/action and export
CSV.

## 11. Notifications and profile

The bell shows unread in-app notifications. **Profile** shows your role, job
title, organisation and active sessions; you can revoke a session or change your
password. Changing your password revokes other sessions.

## 12. Keyboard and accessibility

- All controls are reachable by keyboard; dialogs trap focus and close with
  `Escape`.
- Form fields have labels; status is conveyed with text as well as colour.
- The layout is responsive down to tablet width.
- Reduced-motion preferences are respected by the animation layer.

## 13. Troubleshooting

| Symptom | Meaning / action |
|---|---|
| "Deterministic fallback" badge | No usable model key or provider error; results are labelled, not fake |
| Investigation paused at approval | Expected; an authorised, different user must decide |
| "Demo execution, unverified" | The demo adapter did not perform a real write |
| Approval button disabled | You raised the request, lack the role, or the risk needs a higher role |
| 404 on a request | It belongs to another tenant or does not exist |
| 429 | Rate limit; wait a minute |
| Evaluation metric "Unavailable" | No cases of that kind in the run |

## 14. Where to learn more

- [WORKFLOW.md](WORKFLOW.md) - what the agent does
- [HUMAN_APPROVAL.md](HUMAN_APPROVAL.md) - approval rules
- [API_REFERENCE.md](API_REFERENCE.md) - endpoints
- [SECURITY.md](SECURITY.md) - controls and limits
- [FINAL_VERIFICATION.md](FINAL_VERIFICATION.md) - what was proven
