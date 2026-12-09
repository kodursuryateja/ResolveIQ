"""Seeded enterprise knowledge corpus.

⚠ ALL DOCUMENTS BELOW ARE FICTIONAL DEMONSTRATION DATA for the fictional company
"Northwind Commerce Group". They contain no real policies, credentials or
customer information. The runtime agent retrieves them dynamically by similarity
search — nothing here is wired to a specific demo scenario.
"""

from __future__ import annotations

FICTIONAL_NOTICE = (
    "FICTIONAL DEMONSTRATION DOCUMENT — Northwind Commerce Group internal knowledge, "
    "created for the ResolveIQ demonstration. Not a real policy."
)

SEED_DOCUMENTS: list[dict] = [
    {
        "title": "Payment Gateway Troubleshooting Runbook",
        "category": "runbook",
        "filename": "payment-gateway-troubleshooting.md",
        "body": f"""
# Payment Gateway Troubleshooting Runbook
_{FICTIONAL_NOTICE}_

## Scope
Payment capture, authorisation, refund and settlement flows handled by the
`payment-service` through provider **Stripe-compatible API v2** and the internal
ledger (`ledger-service`). Applies to production incidents affecting customer
checkout.

## Symptom catalogue and first checks

| Symptom | Primary hypothesis | First diagnostic |
|---|---|---|
| Capture returns HTTP 502/504 from provider | Upstream provider degradation or client timeout too low | Probe `https://httpbin.org/status/200` for connectivity; then provider status page |
| Capture returns HTTP 429 | Provider rate limiting due to retry storm | Inspect gateway retry configuration and recent deploy |
| Authorisation succeeds but capture fails | Ledger write timeout / DB pool exhaustion | Check `payment-db` connection pool saturation |
| Card declines spike with `insufficient_funds` code | Rule/limit change or currency mismatch | Compare decline codes before/after last config change |
| Orders cancelled automatically | Saga compensation triggered by capture timeout | Check `order-service` compensation logs |

## Standard investigation sequence
1. Confirm blast radius: percentage of capture attempts failing in the last 15
   minutes, split by provider, region and payment method.
2. Check deployment timeline: any release to `payment-service` or
   `payment-db` in the preceding 2 hours is a prime suspect.
3. Validate provider connectivity with an outbound HTTP probe. A 5xx from the
   provider for >2% of requests is provider-side; open a provider support case.
4. If failures correlate with a release, prefer rollback (see Deployment
   Rollback Policy) over forward-fixing during a revenue-affecting incident.
5. Confirm revenue impact in `analytics-service`: abandoned checkouts and
   cancelled orders per minute.

## Known failure modes
- **Gateway client timeout of 2s** is too aggressive under provider p99 of
  2.4s; the recommended production value is **5s with a 1s connect timeout**.
- **Retry storms**: exponential backoff with jitter is mandatory. Maximum 3
  attempts, base 200ms, cap 2s. Never retry non-idempotent capture calls unless
  an idempotency key is present.
- **Connection pool exhaustion** on `payment-db`: pool size below 40 with p99
  capture latency above 800ms indicates saturation. See the Database
  Connection Pool SOP for remediation.
- **Partial provider outage** in a single region: enable provider failover flag
  `PAYMENTS_FAILOVER_ENABLED` for the affected region only.

## Verification of mitigation
- Capture success rate returns above 99.5% for 10 consecutive minutes.
- No new `capture_timeout` or `provider_5xx` errors in the last 5 minutes.
- Order cancellation rate returns to baseline (<0.3% of orders).
- Ledger reconciliation job completes with zero imbalance.

## Escalation
Escalate to Payments Platform on-call after 20 minutes without mitigation.
Notify Finance Operations if revenue impact exceeds $25,000 or 30 minutes of
degraded capture.
""",
    },
    {
        "title": "Database Connection Pool SOP",
        "category": "sop",
        "filename": "database-connection-pool-sop.md",
        "body": f"""
# Database Connection Pool Standard Operating Procedure
_{FICTIONAL_NOTICE}_

## Purpose
Standard remediation for PostgreSQL connection saturation affecting
`payment-service`, `order-service` and `identity-service`.

## Signals of pool exhaustion
- Application error `TimeoutError: connection pool exhausted` or
  `QueuePool limit of size 20 overflow 10 reached`.
- `pg_stat_activity` active connections at or above 90% of `max_connections`.
- Capture or checkout p99 latency rising above 1,500ms with stable CPU.
- Rising 5xx on endpoints that write to the database while read-only endpoints
  remain healthy.

## Diagnostic queries (read-only)
```
SELECT count(*), state FROM pg_stat_activity GROUP BY state;
SELECT pid, now() - query_start AS duration, state, query
FROM pg_stat_activity WHERE state <> 'idle' ORDER BY duration DESC LIMIT 10;
```
Long-running queries above 30s during checkout traffic are usually lock waits,
not slow plans.

## Remediation ladder (lowest risk first)
1. **Confirm saturation is real** — compare active connections with pool size.
2. **Kill only idle-in-transaction sessions older than 10 minutes.** Never kill
   active write transactions during peak; that risks ledger inconsistency.
3. **Raise pool size** from 40 to 60 only if database CPU <60% and
   `max_connections` has headroom of at least 100. Requires change approval.
4. **Enable PgBouncer transaction pooling** for read-heavy services.
5. **Scale read replicas** for read saturation, never for write saturation.

## Guardrails
- Do not raise pool size above 80 per service instance without a capacity review;
  the database has a hard `max_connections` of 500 shared across services.
- Do not restart `ledger-service` during an active settlement window
  (00:00–00:30 UTC); settlement will replay and duplicate postings are possible.
- Rollback: revert pool size to the prior value and restart the service one
  instance at a time with health checks between restarts.

## Verification
- `pg_stat_activity` active connections below 60% of pool size for 10 minutes.
- Pool wait time metric `db_pool_wait_seconds` p95 under 50ms.
- No `pool exhausted` errors for 15 minutes.
""",
    },
    {
        "title": "API Outage Response Procedure",
        "category": "runbook",
        "filename": "api-outage-response-procedure.md",
        "body": f"""
# API Outage Response Procedure
_{FICTIONAL_NOTICE}_

## Severity triggers
- Public API error rate above 5% for 5 minutes → SEV-1 if checkout is affected.
- Latency p99 above 3s for 10 minutes with error rate below 1% → SEV-2.
- Single non-critical endpoint failing → SEV-3.

## Immediate actions (first 10 minutes)
1. Declare the incident in the incident channel with severity and affected
   services.
2. Freeze deployments to affected services.
3. Check the edge: CDN/WAF 5xx rate, origin health, TLS certificate expiry.
4. Compare error onset with deployment and configuration change timeline.
5. Establish whether the failure is total, partial (region/method) or
   intermittent, and record it in the incident log.

## Triage decision tree
- **All endpoints failing** → edge, DNS, or load balancer. Check DNS resolution
  and certificate validity before application logs.
- **One service failing** → inspect that service's recent deploy, dependency
  health and saturation metrics.
- **Intermittent 5xx with healthy CPU** → downstream dependency or connection
  pool. Follow the dependent runbook.
- **Timeouts only** → network path, provider latency or an undersized timeout.

## Graceful degradation
Serve cached or read-only responses for catalogue endpoints; never degrade
payment authorisation to a simulated success. It is always safer to fail a
payment than to accept money without capture.

## Communication cadence
SEV-1: update every 15 minutes. SEV-2: every 30 minutes. Status page updates
must state customer impact, not internal component names.

## Recovery verification
- Error rate below 0.5% for 15 consecutive minutes.
- p99 latency within 20% of the pre-incident baseline.
- Synthetic checkout transaction succeeds in all regions.
""",
    },
    {
        "title": "Deployment Rollback Policy",
        "category": "policy",
        "filename": "deployment-rollback-policy.md",
        "body": f"""
# Deployment Rollback Policy
_{FICTIONAL_NOTICE}_

## When rollback is required
Rollback is the default mitigation when a SEV-1 or SEV-2 incident starts within
**120 minutes** of a production deployment and the change is plausibly related.

## Authority
- **SEV-1**: incident commander may authorise rollback without further approval,
  but must record the decision and notify the change advisory channel.
- **SEV-2**: rollback requires approval from the service owner or an on-call
  approver.
- **SEV-3**: standard change process applies.

## Procedure
1. Identify the last known good release tag and confirm its artefact still
   exists in the registry.
2. Confirm no irreversible database migration was applied by the bad release.
   If a destructive migration ran, rollback requires a restore plan — stop and
   escalate.
3. Roll back one service at a time, canary first (5% traffic for 5 minutes).
4. Watch error rate, latency and business KPIs during and after the rollback.
5. Record rollback start/end time, release tags and verification evidence in the
   incident ticket.

## Database change caveat
Never roll back application code that depends on a newly added column unless the
column is nullable and backward compatible. Expand/contract migrations are
mandatory for zero-downtime rollback safety.

## Post-rollback
- Keep the failed release deployed nowhere; block promotion in CI.
- Open a remediation issue describing the regression, the rollback and required
  tests before re-deploying.
- Schedule a blameless review within 5 business days.
""",
    },
    {
        "title": "Authentication Troubleshooting Guide",
        "category": "runbook",
        "filename": "authentication-troubleshooting-guide.md",
        "body": f"""
# Authentication Troubleshooting Guide
_{FICTIONAL_NOTICE}_

## Scope
Employee SSO and customer login via `identity-service`, OIDC provider and
session store (`redis-session`).

## Symptom matrix
| Symptom | Likely cause | Check |
|---|---|---|
| All users unable to log in | Identity provider outage or expired signing certificate | IdP status, JWKS endpoint, certificate `notAfter` |
| Some users fail with `invalid_client` | Client secret rotation or misconfigured tenant | Compare client config across environments |
| Login loops back to sign-in | Cookie domain/SameSite mismatch after domain change | Browser cookie inspection, Set-Cookie headers |
| `token expired` immediately after login | Clock skew between IdP and identity-service | NTP sync, `iat`/`exp` drift |
| Elevated MFA failures | Push provider degradation | MFA provider status and delivery latency |
| 401 on API but login works | Audience or issuer mismatch in token validation | Decode token claims; verify `aud` and `iss` |

## Diagnostic steps
1. Fetch the JWKS document and confirm it is reachable and its keys match the
   active signing key id (`kid`) in a freshly issued token.
2. Verify certificate validity: an expired signing certificate invalidates every
   new token immediately.
3. Check `identity-service` error logs grouped by error code for the last 30
   minutes.
4. Test the authorisation code flow end-to-end with a service account in a
   staging tenant.
5. If only one tenant is affected, suspect tenant configuration rather than the
   platform.

## Remediation
- Rotate signing certificates during a maintenance window with overlapping
  validity (publish new key in JWKS before signing with it).
- For session store outages, fail closed for admin roles and allow read-only
  access for standard users.
- Never disable MFA to work around a login failure.

## Verification
- Successful login rate above 99% for 15 minutes.
- Zero `invalid_client`, `invalid_signature` and `token_expired` errors.
- Synthetic login from three regions succeeds.
""",
    },
    {
        "title": "Network Connectivity Guide",
        "category": "guide",
        "filename": "network-connectivity-guide.md",
        "body": f"""
# Network Connectivity Guide
_{FICTIONAL_NOTICE}_

## Layers to check, in order
1. **DNS** — resolution of service hostnames, TTL changes, split-horizon issues.
2. **TLS** — certificate chain, expiry, SNI, cipher negotiation.
3. **Load balancer / ingress** — target health, 502/503 from origin, connection
   draining during deploys.
4. **Service mesh** — sidecar readiness, mTLS certificate rotation, retry policy.
5. **Egress** — NAT gateway limits, firewall rule changes, allowlisted provider
   IPs.

## Common failure signatures
- `502 Bad Gateway` with healthy pods → ingress to origin path or port mismatch.
- `504 Gateway Timeout` only on write paths → backend saturation, not network.
- `connection reset by peer` during deploys → connection draining too short;
  increase preStop sleep to 15s.
- Intermittent `TLS handshake timeout` → egress NAT port exhaustion; check
  gateway connection counts.
- Total loss of one region → check provider routing and DNS failover records.

## Safe diagnostics
- `curl -I` against allowlisted endpoints only.
- `dig`/`nslookup` for resolution and TTL.
- `openssl s_client -connect host:443` to inspect certificate dates and chain.
- Never run port scans or packet captures in production without security
  approval.

## Guardrails
Outbound access from production is allowlisted per service. Adding a new egress
destination requires a security review and a change ticket.
""",
    },
    {
        "title": "Incident Severity Classification Policy",
        "category": "policy",
        "filename": "incident-severity-classification-policy.md",
        "body": f"""
# Incident Severity Classification Policy
_{FICTIONAL_NOTICE}_

## Definitions
- **SEV-1 (Critical)** — complete loss of a revenue-critical journey
  (checkout, payment capture, login for all customers) or confirmed data
  exposure. Revenue impact above $10,000/hour or regulatory exposure.
- **SEV-2 (High)** — material degradation of a critical journey (elevated error
  rate, latency causing abandoned transactions) or loss of a non-critical
  service with customer-visible impact.
- **SEV-3 (Medium)** — limited impact, workaround available, single
  non-critical component, internal users only.
- **SEV-4 (Low)** — cosmetic, documentation, or no customer impact.

## Severity inputs
Business impact, number of customers affected, revenue exposure per hour,
regulatory or contractual obligations, whether a workaround exists, and duration.

## Escalation rules
- Any incident open longer than 60 minutes escalates one level unless the
  incident commander records a justification.
- Security or personal-data involvement is automatically SEV-1 until disproven.
- Severity must be re-assessed at every status update; it can go down.

## Approval requirements by severity
| Severity | Change approval | Comms cadence | Post-incident review |
|---|---|---|---|
| SEV-1 | Incident commander + service owner | 15 min | 48 hours |
| SEV-2 | Service owner or on-call approver | 30 min | 5 business days |
| SEV-3 | Team lead | Daily | Optional |
| SEV-4 | None | None | None |

## Resolution definition
An incident is **resolved** only when the customer-impacting symptom is verified
absent by monitoring or a synthetic transaction for the required soak period,
not when a change has merely been deployed.
""",
    },
    {
        "title": "Historical Incident Reports (2025)",
        "category": "historical",
        "filename": "historical-incident-reports-2025.md",
        "body": f"""
# Historical Incident Reports — 2025
_{FICTIONAL_NOTICE}_

## INC-2025-014 — Payment capture 502s after gateway client upgrade (SEV-1)
**Duration:** 47 minutes · **Revenue impact:** ~$86,000
**Cause:** A client library upgrade reduced the payment provider timeout from 5s
to 2s. Provider p99 latency was 2.4s, producing widespread 502/504 responses,
which triggered order-saga compensation and automatic cancellations.
**Detection:** Capture success rate alert (below 97%).
**Mitigation:** Rolled back `payment-service` to the prior release; restored 5s
timeout and 1s connect timeout.
**Lessons:** Add provider p99 latency to the release gate; never reduce
outbound timeouts without load evidence.

## INC-2025-031 — Employee SSO outage from expired signing certificate (SEV-1)
**Duration:** 2 hours 10 minutes · **Impact:** all internal users locked out
**Cause:** OIDC signing certificate expired; JWKS contained only the expired key.
**Mitigation:** Published a new key pair, rotated the IdP signing key, forced
token refresh.
**Lessons:** Certificate expiry alerting at 30/14/7 days; automated JWKS
consistency check.

## INC-2025-047 — Checkout latency from connection pool exhaustion (SEV-2)
**Duration:** 35 minutes · **Impact:** p99 checkout latency 4.2s, 12% cart
abandonment increase
**Cause:** A reporting job opened 45 long-lived connections, exhausting the pool
shared with `order-service`.
**Mitigation:** Terminated idle-in-transaction sessions, moved reporting to a
read replica.
**Lessons:** Separate connection pools for batch workloads; alert on pool wait
time rather than only on errors.

## INC-2025-058 — API outage caused by bad DNS TTL change (SEV-1)
**Duration:** 22 minutes
**Cause:** TTL lowered to 30s during a migration and the old record was removed
before propagation completed.
**Mitigation:** Restored the previous record with a 300s TTL.
**Lessons:** Two-step DNS changes with a 24-hour observation window.

## INC-2025-063 — Retry storm amplified provider throttling (SEV-2)
**Duration:** 28 minutes
**Cause:** Client retries had no jitter; 429 responses were retried immediately
up to 8 times.
**Mitigation:** Deployed jittered exponential backoff, capped at 3 attempts.
**Lessons:** Retry budgets are mandatory for all outbound provider clients.
""",
    },
    {
        "title": "Enterprise Change Approval Policy",
        "category": "policy",
        "filename": "enterprise-change-approval-policy.md",
        "body": f"""
# Enterprise Change Approval Policy
_{FICTIONAL_NOTICE}_

## Principle
Humans remain accountable for consequential actions. Automated agents may
prepare, explain and recommend changes, but may not execute high-impact changes
without a recorded human decision.

## Change classes
- **Class A — read-only diagnostics.** No approval required. Includes health
  probes, log queries and repository reads.
- **Class B — reversible low-risk actions.** Single approver. Examples: creating
  a remediation ticket, re-running a health check, posting an incident note.
- **Class C — production changes.** Two approvers (service owner + change
  manager), change window required. Examples: pool size changes, feature flag
  changes affecting revenue paths.
- **Class D — destructive or irreversible.** Change advisory board approval,
  backup verification, and an explicit rollback plan. Examples: schema drops,
  data deletion, infrastructure replacement.

## Requirements for every approved action
1. Named human approver with the authority for that change class.
2. Exact parameters recorded and hashed; any change invalidates the approval.
3. Documented risk, side effects and rollback.
4. Verification evidence after execution.
5. Audit record retained for 24 months.

## Agent-specific rules
- An AI agent must never self-approve, infer approval from silence, or reuse an
  approval for a different set of parameters.
- Rejected actions must be recorded with the rejection reason and must not be
  executed.
- Retries of write actions with an unknown outcome are forbidden; reconcile
  first.
""",
    },
    {
        "title": "Service Architecture Overview",
        "category": "architecture",
        "filename": "service-architecture-overview.md",
        "body": f"""
# Service Architecture Overview
_{FICTIONAL_NOTICE}_

## Customer-facing path
`web-storefront` → `api-gateway` → `order-service` → `payment-service` →
provider API, with `ledger-service` recording postings. `identity-service`
issues and validates OIDC tokens for every hop.

## Core services
- **api-gateway** — routing, rate limiting, authn token introspection. Owns
  5xx at the edge.
- **order-service** — cart, order lifecycle, saga orchestration. Owns automatic
  cancellation of unpaid orders after 15 minutes.
- **payment-service** — authorisation, capture, refunds, provider adapters,
  idempotency keys. Holds the provider client configuration.
- **ledger-service** — double-entry postings, settlement windows, reconciliation.
- **identity-service** — OIDC login, session issuance, tenant configuration.
- **notification-service** — email/SMS, asynchronous via queue.
- **analytics-service** — revenue and abandonment metrics.

## Data stores
- `payment-db` (PostgreSQL) — payments, idempotency keys. Pool 40, max 80.
- `order-db` (PostgreSQL) — orders, sagas.
- `ledger-db` (PostgreSQL) — postings, reconciliation.
- `redis-session` — sessions and short-lived tokens.
- `search-cluster` — catalogue search.

## Critical dependencies
| Service | Depends on | Failure behaviour |
|---|---|---|
| payment-service | provider API, payment-db, ledger-service | Fails closed; no capture without ledger write |
| order-service | payment-service, order-db, queue | Auto-cancels unpaid orders after 15 min |
| identity-service | OIDC provider, redis-session, identity-db | Fails closed for admin; read-only degradation for users |

## Deployment topology
Three regions (us-east, eu-west, ap-south). Each region is independent for
payment capture; ledger settlement is centralised and runs 00:00–00:30 UTC.
Cross-region failover is manual and requires incident commander approval.

## Observability
Golden signals per service: request rate, error rate, latency p50/p95/p99,
saturation. Business KPIs: capture success rate, order cancellation rate,
checkout conversion, login success rate.
""",
    },
]
