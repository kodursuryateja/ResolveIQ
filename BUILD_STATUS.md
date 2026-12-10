# Build status

**Last updated:** 2026-12-10
**Phase:** 3 — job titles, secure role assignment and production hardening
**Version:** 3.0.0
**Gate:** Phase 3 implemented and verified; awaiting explicit approval for Phase 4

---

## Summary

ResolveIQ separates **what a person does** (job title) from **what they may do**
(system role). Job titles come from a server-owned, grouped catalogue and are
selected through a searchable combobox with keyboard navigation, previews and a
custom “Other” option. A title can only *request* a privileged role; it never
grants one. Self-registration always creates a `customer`; only an administrator
of the same tenant can approve a request, and approval revokes existing sessions
and writes an audit record.

Phase 3 also hardens the production surface (CSP/COOP/Permissions-Policy,
validated input, rate limits, tenant isolation) and makes the Gemini path
operational: the retired `gemini-2.5-flash` was replaced by `gemini-3.5-flash`
with `gemini-3.5-flash-lite` fallback, bounded retries, explicit timeouts,
provider-aware backoff and adaptive free-tier pacing. A verified live
investigation completed end-to-end; the deterministic fallback remains clearly
labelled and is never presented as model output.

Phase 1/2 code, database records, workflow and Git history were preserved. The
schema was upgraded in place; no volume or table was dropped.

---

## Verified evidence

### Automated tests

| Suite | Command | Result |
|---|---|---|
| Backend | `backend/.venv/Scripts/python.exe -m pytest tests -q` | **63 passed** (36.76 s) |
| Frontend unit/component | `npm run test -- --run` | **13 passed** (3 files) |
| Type check | `npx tsc --noEmit` | **clean** |
| Production build | `npm run build` | **passed**, code-split chunks |
| End-to-end | `npx playwright test` | **4 passed** (21.2 s) |

The E2E suite proves the five-role split, every shared view, the in-app 404, the
new job-title request → administrator approval → responder workspace journey, and
a real investigation raised by a customer and approved by a **different**
administrator. The final badge is `Demo execution · unverified` — never a
resolved claim.

### Live Gemini execution (real provider)

A complete investigation was executed against Google Gemini with a free-tier key:

| Measure | Value |
|---|---|
| Mode | `live` |
| Model calls | 11 |
| Tokens | 27,623 |
| Final state | `completed` |
| Resolution | `resolved_verified` |
| Duration | 273,485 ms |
| Degraded events | 0 |

The run survived a provider `504 DEADLINE_EXCEEDED` and a read timeout through
bounded retries. Verification groundedness was **0.60**, citation validity
**1.00**, with 10 claims (6 supported, 4 insufficient). Free-tier pacing
(~15 generate requests/minute) is the reason for the long wall-clock time.

The unit evaluation runner (workflow disabled) completed **6/6** cases with
`pass_rate=1.0` against the live provider.

### Docker and service state

- `defaultproject-app-1` and `defaultproject-db-1` are **healthy** on host port
  **8002**; `GET /api/health` returns
  `{"status":"ok","version":"3.0.0","database":"ok","llm_configured":true}`.
- Container environment: `LLM_MODEL=gemini-3.5-flash`,
  `LLM_FALLBACK_MODEL=gemini-3.5-flash-lite`, PostgreSQL 16, demo seeding on.
- The Phase 3 schema migration ran on the existing PostgreSQL volume without
  deleting data. A PostgreSQL parameter-type ambiguity in the organisation
  backfill was found, fixed with explicit casts, and re-verified: **9 users, 0
  null `requested_role`, all `approved`**.
- Knowledge was reindexed from 512 to 3072 dimensions (10 documents).
- Other projects (`devmind-*`, `changeguard-ai-*`) were left running on their
  own ports.

### Visual review

Captured from the running application and stored in `docs/screenshots/`:

| Screenshot | What it verifies |
|---|---|
| `job-title-dropdown.jpeg` | Grouped, searchable job-title combobox with visible role badges and keyboard focus. |
| `admin-role-requests.jpeg` | Pending request for a Software Engineer requesting IT Responder; assigned role still Business user; approve/reject actions. |
| `profile-role-pending.jpeg` | Member-facing pending banner, role preview and verification requirement; current permissions unchanged. |

---

## Component status

| Area | State | Notes |
|---|---|---|
| Authentication | Complete | PBKDF2 hashes, JWT bearer, revocable sessions, last login, logout. |
| Roles & RBAC | Complete | Five canonical roles, explicit permission map, risk ceilings, server-side `require`. |
| Job titles | Complete | Server-owned catalogue, six groups, custom “Other”, API validation, no free-text escalation. |
| Role requests | Complete | Registration/profile write `pending`; admin-only decision; token revocation; audit. |
| Multi-tenancy | Complete | Org scoping on lists/details/SSE/reports/approvals/RAG/notifications/billing; cross-tenant 404. |
| Registration | Complete | Public sign-up creates `customer` only via tenant join code. |
| Service-request lifecycle | Complete | Persisted, actor-attributed transitions; success ≠ verified resolution. |
| Assignment & conversation | Complete | Responder/vendor assignment, priority, tenant-scoped messages, notifications. |
| Notifications | Complete | In-app inbox, unread count, read/read-all. No email/SMS. |
| Billing | Architecture only | Seeded, read-only; `payment_processing=false`; no gateway. |
| Role dashboards | Complete | Five distinct dashboards with role-aware navigation. |
| Admin console | Complete | Members, role assignment, **role requests**, vendors, organisation. |
| Investigation API | Complete | Scoped create/list/detail/timeline/SSE/cancel/clarify/report/assign/messages. |
| LangGraph workflow | Complete | Conditional routing, bounded replan, checkpoints, interrupt/resume. |
| Gemini integration | Complete, live | `gemini-3.5-flash` + lite fallback; timeout, retries, 429 pacing, budget. |
| Deterministic fallback | Complete | Rule-based reasoner; `mode="deterministic"`, persisted and displayed. |
| RAG | Complete | Chroma + SQLite cosine fallback; dimension self-heal; ACL; citations. |
| External tools | Complete | Allowlisted, typed, timed out, retried, SSRF-guarded. |
| GitHub integration | Demo adapter | Labelled; real client exists but live writes are not enabled. |
| Human approval | Complete | Risk matrix, parameter hash, idempotency, separation of duties, audit. |
| Verification | Complete | Citation existence, overlap, contradiction; unsupported claims removed. |
| Evaluation | Complete | Versioned dataset, per-case assertions, honest nulls. |
| Frontend | Complete | Responsive, accessible, Storm Gray/Pale Sky; new combobox and role states. |
| Observability | Complete | Request IDs, structured errors, redacted logs, audit trail. |
| Docker / Compose | Complete (local image path) | Healthy stack on 8002; see build limitation below. |
| CI | Complete (local) | Workflow definition retained; commands run locally in this phase. |
| Documentation | Complete | README, status, traceability, verification, changelog. |

---

## Notable fixes in this phase

- **Retired model:** `gemini-2.5-flash` returned 404. The default is now
  `gemini-3.5-flash`; the container was recreated so its environment matches.
- **Provider failures:** 503/504 and read timeouts are retried with backoff;
  a 504 was recovered during the verified live run.
- **Free-tier quota:** a 429 now pauses for the provider delay (or a bounded
  default) instead of burning retries.
- **Embedding mismatch:** a 512-dimension index was detected on startup and
  rebuilt for the 3072-dimension embedding model.
- **PostgreSQL backfill:** the organisation INSERT reused one bound parameter in
  contexts PostgreSQL typed differently (`text` vs `varchar`); explicit casts
  fixed the migration and the backfill was verified on the existing volume.
- **E2E robustness:** link assertions now accept unread/pending badges, and the
  role-request journey signs in with the registered password rather than the demo
  password.

---

## Honest gaps and risks

1. **Standard Docker image build was unstable in this environment.** BuildKit
   failed with `frontend grpc server closed unexpectedly`; the classic builder
   stalled at `npm ci`. The running image was produced by committing the verified
   Phase 3 runtime (application code and production `frontend/dist`) onto the last
   known-good local image. The committed multi-stage `Dockerfile` is unchanged and
   still describes the reproducible build; it should be rebuilt on a machine with
   a stable BuildKit/network path before release.
2. **`npm audit`:** 2 advisories (1 high) in the React Router dependency chain.
   The proposed fix is a breaking major upgrade; it was not applied without
   approval.
3. **Free-tier Gemini pacing** makes full investigations slow (minutes). A paid
   key removes the pacing need.
4. **Graph execution is serialised in-process** because the SQLite checkpointer
   shares one connection; horizontal scale needs a Postgres checkpointer and an
   external worker.
5. **Chroma is embedded**; no separate vector service.
6. **Billing has no payments.** Intentionally, pending an explicit product and
   provider decision.
7. **No email/SMS notifications.** Intentionally in-app only.
8. **GitHub live writes are not enabled.** The adapter is a labelled demo.
9. **Migration helper, not Alembic.** Idempotent and data-preserving, but a
   mature deployment should move to versioned migrations.
10. **No external deployment or registry push** was performed.

---

## Phase gate

Phase 3 is complete locally: tests green, production frontend build green, the
Docker stack healthy on 8002, live Gemini execution verified, visual review
captured, and documentation updated. Per the working agreement, Phase 4 does not
start until the user reviews this phase and explicitly authorises it.

---

## How to reproduce this status

```bash
# Backend
cd backend && .venv/Scripts/python.exe -m pytest tests -q

# Frontend
cd frontend && npx tsc --noEmit && npm run test -- --run && npm run build

# Docker stack on host port 8002 (other projects keep 8000/5000/etc.)
docker compose --env-file backend/.env up -d --no-build
# health: http://127.0.0.1:8002/api/health

# E2E (deterministic; no paid calls)
cd frontend && npx playwright test
```

The committed `playwright.config.ts` targets port 8000 for CI. A local,
gitignored `playwright.local.ts` targets 8002 for manual runs.
