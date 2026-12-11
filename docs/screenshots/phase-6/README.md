# Phase 6 screenshots — reference-aligned authentication

Captured on 2026-12-11 from the ResolveIQ 6.0.0 build by
`frontend/scripts/capture-phase6.mjs` via Playwright Chromium. No image in this
folder is synthetic, staged or edited; each is a direct viewport capture of the
running application.

The reference supplied for this phase showed a centred white card on a dark navy
network field, with five palette swatches. Those swatches are implemented as the
product tokens: Deep Storm `#1E293B`, Storm Gray `#344054`, Steel Blue
`#7EA5C7`, Pale Sky `#DCEAF7` and Cloud White `#F8FAFC`. The palette is also
recorded as [`../../reference-images/palette.svg`](../../reference-images/palette.svg).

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

## Reproduce

```powershell
# from frontend/
npm run build
# serve the build through the API (the app serves frontend/dist), then:
node scripts/capture-phase6.mjs
```

Default capture base: `http://127.0.0.1:8011`.
Output: `docs/screenshots/phase-6/`.

Phase 5 evidence remains in `../phase-5/` and is not overwritten.
