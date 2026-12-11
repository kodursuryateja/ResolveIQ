# Phase 5 screenshots (final build)

Captured from the running containerised application at `http://127.0.0.1:8002`
on 2026-12-11 (release 5.0.0), signed in as the seeded demonstration accounts.
The script that produced them is `frontend/scripts/capture-phase5.mjs`; it only
reads pages and never submits a request, approval or evaluation.

| File | What it shows |
|---|---|
| `01-login.jpeg` | Minimal full-screen sign-in |
| `02-register.jpeg` | Registration with the searchable job-title catalogue |
| `03-dashboard-admin.jpeg` | Administrator control room, tenant metrics and activity |
| `04-dashboard-responder.jpeg` | Responder command centre |
| `05-dashboard-approver.jpeg` | Approval desk |
| `06-dashboard-customer.jpeg` | Customer workspace |
| `07-dashboard-vendor.jpeg` | Vendor workspace |
| `08-new-investigation.jpeg` | Business-language request form |
| `09-request-register.jpeg` | Service request register |
| `10-investigation-overview.jpeg` | **Live** investigation `INC-2026-0008`: completed, critical, API outage, 10 LLM calls, 28.5K tokens, human decision executed |
| `11-investigation-evidence.jpeg` | Evidence tab: retrieval and tool evidence |
| `12-investigation-report.jpeg` | Structured report with verification and citations |
| `13-investigation-conversation.jpeg` | Persisted, tenant-scoped conversation |
| `14-approval-centre.jpeg` | Human-in-the-loop approval queue |
| `15-knowledge-base.jpeg` | Enterprise retrieval corpus |
| `16-evaluation-lab.jpeg` | Evaluation lab and dataset |
| `17-evaluation-runs.jpeg` | Persisted evaluation runs and metrics |
| `18-audit-trail.jpeg` | Immutable audit record |
| `19-settings.jpeg` | Effective runtime configuration |
| `20-admin-console.jpeg` | Organisation console |
| `21-admin-role-requests.jpeg` | Role-request review |
| `22-billing.jpeg` | Clearly labelled read-only billing demonstration |
| `23-notifications.jpeg` | In-app notification inbox |
| `24-profile.jpeg` | Profile and session details |
| `25-not-found.jpeg` | In-app 404 (no blank screen) |

`10-investigation-overview.jpeg` is the visual record of the same investigation
reported in `docs/FINAL_VERIFICATION.md` and in the machine-readable proof file
`phase5_live_proof3.json` held outside the repository. The model was
`gemini-3.5-flash-lite` for that run because the primary model's free-tier daily
quota was exhausted; the primary model was restored afterwards.
