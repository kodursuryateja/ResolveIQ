# Phase 6 screenshots — reference-aligned interface, approvals and notifications

Captured on 2026-12-11 from the ResolveIQ 6.0.0 build by Playwright Chromium; the
authentication and 3D sign-in captures were regenerated on 2026-12-13 from the
6.1.0 build.
The authentication set is captured by `frontend/scripts/capture-phase6.mjs`; the
3D sign-in and registration-guidance set by
`frontend/scripts/capture-phase6-login.mjs`; the approval lifecycle and
notification set by `frontend/scripts/capture-phase6-approvals.mjs`. No image in
this folder is synthetic, staged or edited; each is a direct capture of the
running application.

The reference supplied for this phase showed a centred white card on a dark navy
network field, with five palette swatches. Those swatches are implemented as the
product tokens: Deep Storm `#1E293B`, Storm Gray `#344054`, Steel Blue
`#7EA5C7`, Pale Sky `#DCEAF7` and Cloud White `#F8FAFC`. The palette is also
recorded as [`../../reference-images/palette.svg`](../../reference-images/palette.svg).

## Authentication and design

| File | Viewport | What it shows |
|---|---|---|
| `01-login.jpeg` | 1440 × 900 | Sign-in card, "Welcome back", labelled fields, dark navy action and secure-workspace footer |
| `02-login-demo-accounts.jpeg` | 1440 × 900, full page | Expanded, labelled demonstration accounts for both tenants and the join codes |
| `03-register.jpeg` | 1440 × 900 | Business-account registration with organisation, job title and role-request guidance |
| `04-dashboard-admin.jpeg` | 1440 × 900, full page | Administrator control room under the same palette and shell |
| `05-dashboard-responder.jpeg` | 1440 × 900, full page | Responder command centre |
| `06-approval-desk.jpeg` | 1440 × 900, full page | Approver desk with the human decision surface |
| `07-login-mobile.jpeg` | 390 × 844, 2× scale | Mobile sign-in: card, inputs, action, footer and demo disclosure |
| `08-register-mobile.jpeg` | 390 × 844, 2× scale | Mobile registration form |

## 3D sign-in and registration guidance

The sign-in scene is a dependency-free canvas constellation drawn from real 3D
math: nodes on a Fibonacci sphere, perspective projection, depth shading and
pointer parallax. It renders one static frame under reduced motion. The form sits
on a frosted-glass card with a top highlight and sheen so the scene reads through
without hurting contrast.

| File | Viewport | What it shows |
|---|---|---|
| `login/login-3d-desktop.png` | 1440 × 1000 | 3D incident constellation behind the frosted-glass sign-in card, with the live `/api/health` version pill |
| `login/login-3d-mobile.png` | 390 × 844, 2× scale | Mobile sign-in with the glass card and scene kept clear of the form |
| `login/register-password-guidance.png` | 1440 × 1000 | Registration with `Surya@123`: the meter and checklist show the unmet length rule before submission |
| `login/register-validation.png` | 1440 × 1000 | Client-side rejection with an inline `Password needs at least 10 characters` message, not an opaque payload error |
| `login/demo-account-filled.png` | 1440 × 1000 | After clicking Ava Mensah: both fields filled, chooser collapsed and a v6.1.0 confirmation toast stating the credentials are in the form |

## Approval lifecycle

The queue and detail lead with the persisted requester (Tom Whitfield, Business
Requester) and the original request id/time. The assigned responder (Lena
Fischer) is shown separately and never substituted for the requester.

| File | Viewport | What it shows |
|---|---|---|
| `approvals/approval-queue-requester.png` | 1500 × 1100, full page | Approval Center → Pending Approvals with Request ID, request title, Raised by, Submitted at, Approval requested at, Priority, Risk level, Status and Actions |
| `approvals/approval-details-before-decision.png` | 1500 × 1100, full page | Approval Details before a decision: requester, organisation, responder, proposed action, evidence, exact parameters and Approve / Reject / Request Changes |
| `approvals/approval-history.png` | 1500 × 1100, full page | Approval History with immutable approved, rejected and changes-requested decisions plus the subsequent request status |
| `approvals/approval-workflow-complete.png` | 1500 × 1100, full page | The investigation after approval: Decision: Approved, demo execution labelled, lifecycle In Progress (not resolved) |

## Requester notifications and dashboard

Notifications are persisted per recipient and delivered over the caller-scoped
SSE stream. The bell, unread count, history and requester dashboard all read the
stored rows. Approval, execution and verification are shown as separate events.

| File | Viewport | What it shows |
|---|---|---|
| `notifications/requester-dashboard-updated.png` | 1500 × 1100, full page | Requester dashboard after the decisions: open requests, unread count and request status |
| `notifications/unread-count-bell.png` | 1500 × 1100, full page | Header bell with unread badge and recent decision notifications |
| `notifications/notification-approved.png` | 1500 × 1100, full page | Notification history with approved, rejected and changes-requested cards |
| `notifications/notification-approved-detail.png` | card | Approved notification: exact wording, request/approval IDs, approver, reason and request status |
| `notifications/notification-rejected.png` | card | Rejected notification: exact wording, reason and authorised request link |
| `notifications/notification-changes-requested.png` | card | Changes-requested notification: exact wording, required change and request status |

## Reproduce

```powershell
# from frontend/
npm run build
# serve the build through the API (the app serves frontend/dist), then:
node scripts/capture-phase6.mjs
```

The approval/notification set needs a deterministic backend so four
investigations pause for approval quickly (no live model quota):

```powershell
# from backend/
$env:RESOLVEIQ_DATA_DIR="$env:TEMP\resolveiq-capture"
$env:SEED_DEMO_USERS="true"
$env:ALLOW_DETERMINISTIC_FALLBACK="true"
$env:ENABLE_LIVE_NETWORK="false"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8011

# from frontend/
$env:CAPTURE_BASE_URL="http://127.0.0.1:8011"
node scripts/capture-phase6-approvals.mjs
```

Default capture base: `http://127.0.0.1:8011`. Output:
`docs/screenshots/phase-6/`.

Phase 5 evidence remains in `../phase-5/` and is not overwritten.
