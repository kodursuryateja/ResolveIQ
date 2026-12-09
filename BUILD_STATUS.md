# Build status

**Last updated:** 2026-12-09
**Phase:** 1 — foundation and complete vertical slice
**Gate:** awaiting user instruction before Phase 2

---

## Summary

ResolveIQ is implemented end to end: a FastAPI + LangGraph backend, a nine-page
React frontend, real external diagnostics, enterprise RAG, a server-enforced
human approval gate, deterministic claim verification, a measured evaluation
lab, Docker packaging and CI. The full workflow was exercised against the live
application during this phase, not just in unit tests.

No feature in this build is simulated. Where an integration is intentionally
fictional (GitHub adapter) or unavailable (no Gemini key), the product labels the
state and refuses to claim a verified outcome.

---

## Verified evidence

### Automated tests

| Suite | Command | Result |
|---|---|---|
| Backend | `backend/.venv/Scripts/python.exe -m pytest tests -q` | **41 passed** |
| Frontend unit/component | `npm test` (Vitest) | **10 passed** (2 files) |
| Production build | `npm run build` | **passed**, code-split chunks |
| End-to-end | `npx playwright test` | **2 passed** — every static view, the 404, and the full investigation/approval workspace journey |

The E2E test creates a real investigation, waits for the genuine LangGraph
interrupt, approves through the UI, and asserts the final badge is
`Demo execution · unverified` — never a resolved claim.

### Live application trace

A complete investigation performed on the running build (`uvicorn`, live network
enabled, deterministic reasoning because no Gemini key is configured):

```
status=partially_completed   resolution=demo_execution_unverified
enterprise_knowledge_search  success   8 ms     demo=False
enterprise_knowledge_search  success  12 ms     demo=False
check_service_health         success  1527 ms  demo=False   ← real HTTP probe
github_recent_commits        success   0 ms     demo=True    ← labelled demo
github_search_issues         success   0 ms     demo=True
github_create_issue          success   0 ms     demo=True
events=60
verification: Groundedness 67% · 2/3 claims supported
approval_received: Approval decision recorded: approve
```

This confirms: real retrieval, real outbound HTTP, persisted 60-event timeline,
server-side approval, deterministic claim verification, and a demo execution that
is explicitly not presented as resolved.

### Docker

The image was built and the compose stack was run end to end in this phase:

- `docker compose config` validates; the app image builds through the same
  multi-stage pipeline (Node build → Python runtime) and runs as uid 10001.
- The stack (app + PostgreSQL 16) came up with both healthchecks green:
  `docker inspect` reported the app `healthy`, `GET /api/health` → 200,
  the compiled SPA served at `/` → 200, and `/api/<unknown>` → 404 (the SPA
  fallback never swallows API routes).
- A full investigation ran inside the container: real retrieval and health
  probe, a genuine pause at `create_github_issue`, approval, and a final
  `partially_completed` / `demo_execution_unverified` outcome.

One environment limitation, stated plainly: this machine's Docker VM cannot
complete TLS handshakes to the Python package CDN (the host downloads the same
wheels at ~2.8 MB/s, while the container stalls and times out). To still prove
the image, the identical Dockerfile stages were built with dependencies
installed from a host-prefetched wheelhouse of the exact pinned versions. The
committed `Dockerfile` keeps the standard `pip install -r requirements.txt`
path that CI and normal networks use; it is not modified for this workaround.

---

## Component status

| Area | State | Notes |
|---|---|---|
| Auth & RBAC | Complete | JWT bearer, PBKDF2 hashes, 5 roles, permission checks server-side. |
| Investigation API | Complete | Create/list/detail/timeline/SSE/cancel/clarify/report. |
| LangGraph workflow | Complete | 15 nodes, conditional routing, bounded replan, checkpoints, interrupt/resume. |
| Gemini integration | Complete, unconfigured | Real client with retry/timeout/budget; no key supplied, so deterministic mode is active and labelled. |
| Deterministic fallback | Complete | Structured rule-based reasoner; `mode="deterministic"` persisted and displayed. |
| RAG | Complete | Chroma primary, SQLite cosine fallback, Gemini/hash embeddings, upload/index/delete, citations. |
| External tools | Complete | 7 allowlisted tools, timeouts, retries, SSRF guard, live health probe. |
| GitHub integration | Demo adapter | Labelled; real REST client exists but live mode is not enabled. |
| Human approval | Complete | Risk matrix, params-hash integrity, idempotency, reject/request-changes, audit. |
| Verification | Complete | Citation existence, overlap, contradiction; unsupported claims removed. |
| Resolution semantics | Complete | Recommended vs executed vs verified kept distinct; demo never “resolved”. |
| Evaluation | Complete | 12-case dataset, unit + workflow cases, per-case assertions, honest nulls. |
| Frontend | Complete | 9 pages, responsive Storm Gray/Pale Sky design system, SSE workspace. |
| Observability | Complete | Request IDs, structured errors, redacted logs, audit trail. |
| Docker / Compose | Complete | Multi-stage image, PostgreSQL service, volumes, healthchecks. |
| CI | Complete | GitHub Actions: backend, frontend, Playwright E2E. |
| Documentation | Complete | README, architecture, this status, traceability. |

---

## Honest gaps and risks

1. **Gemini key not provided.** All reasoning and embeddings currently use the
   deterministic fallback. The code path for Gemini exists and is exercised by
   CI-safe skip logic, but live Gemini output has not been validated in this
   environment.
2. **GitHub live mode not enabled.** The adapter is a labelled demo. Enabling it
   requires `GITHUB_TOKEN` and `GITHUB_REPO` plus explicit user authorisation
   because it would write to an external repository.
3. **Single-process worker.** The LangGraph worker is a thread and the
   checkpointer is SQLite. Horizontal scaling needs an external queue and shared
   checkpointer/vector store.
4. **Chroma embedded.** No separate vector service; adequate for a single
   instance and the evaluation workload.
5. **Demo accounts in Compose.** `SEED_DEMO_USERS` defaults to `true` in the
   Compose demo stack for reviewer access. Production deployments must set it to
   `false` and provide real identities.

---

## Phase gate

Phase 1 is complete and committed locally (`e772212`). Per the working agreement, no Phase 2
changes will be made until the user:

1. provides a Gemini API key (or confirms deterministic-only operation), and
2. authorises the next phase / any external deployment.

---

## How to reproduce this status

```bash
# Backend tests
cd backend && .venv/Scripts/python.exe -m pytest tests -q

# Frontend tests and build
cd frontend && npm test && npm run build

# E2E (backend must be serving frontend/dist on :8000)
cd frontend && npx playwright test

# Full stack
docker compose up --build
```
