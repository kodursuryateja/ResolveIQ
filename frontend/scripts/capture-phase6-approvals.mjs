import { chromium } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

/**
 * Capture the Phase 6 approval lifecycle and requester notifications.
 *
 * The run must use a deterministic backend (no live Gemini quota) so the four
 * investigations reach `awaiting_approval` quickly:
 *
 *   RESOLVEIQ_DATA_DIR=<temp> SEED_DEMO_USERS=true \
 *   ALLOW_DETERMINISTIC_FALLBACK=true ENABLE_LIVE_NETWORK=false \
 *   uvicorn app.main:app --port 8011
 *
 * Usage:
 *   node scripts/capture-phase6-approvals.mjs
 *
 * Environment:
 *   CAPTURE_BASE_URL  default http://127.0.0.1:8011
 *   CAPTURE_OUT       default ../docs/screenshots/phase-6
 */
const here = path.dirname(fileURLToPath(import.meta.url));
const base = process.env.CAPTURE_BASE_URL ?? "http://127.0.0.1:8011";
const root = path.resolve(here, process.env.CAPTURE_OUT ?? "../../docs/screenshots/phase-6");
const approvalsDir = path.join(root, "approvals");
const notificationsDir = path.join(root, "notifications");
const password = "ResolveIQ!2026";

const REQUEST =
  "Customers are experiencing payment failures and orders are being cancelled. " +
  "Investigate the cause and recommend a remediation.";

async function call(pathname, { method = "GET", token, body } = {}) {
  const response = await fetch(`${base}${pathname}`, {
    method,
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(body ? { "Content-Type": "application/json" } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    throw new Error(`${method} ${pathname} -> ${response.status} ${await response.text()}`);
  }
  return response.status === 204 ? null : response.json();
}

async function login(email) {
  return (await call("/api/auth/login", { method: "POST", body: { email, password } })).access_token;
}

async function raise(token) {
  const created = await call("/api/investigations", {
    method: "POST",
    token,
    body: {
      request: REQUEST,
      business_context: "Failures started around 09:00 UTC after a deployment.",
      affected_services: ["payment-service"],
    },
  });
  const deadline = Date.now() + 120_000;
  while (Date.now() < deadline) {
    const investigation = await call(`/api/investigations/${created.id}`, { token });
    if (["awaiting_approval", "failed"].includes(investigation.status)) return investigation.id;
    await new Promise((resolve) => setTimeout(resolve, 400));
  }
  throw new Error(`investigation ${created.id} did not pause for approval`);
}

async function approvalFor(token, investigationId) {
  const rows = await call("/api/approvals?status=all&limit=200", { token });
  const row = rows.find((item) => item.investigation_id === investigationId);
  if (!row) throw new Error(`no approval for ${investigationId}`);
  return row;
}

async function decide(token, investigationId, decision, note, extra = {}) {
  const approval = await approvalFor(token, investigationId);
  await call(`/api/approvals/${approval.id}/decision`, {
    method: "POST",
    token,
    body: { decision, note, expected_params_hash: approval.params_hash, ...extra },
  });
}

async function signIn(page, email) {
  await page.goto(`${base}/login`);
  await page.getByLabel("Work email").fill(email);
  await page.getByRole("textbox", { name: /^Password/ }).fill(password);
  await page.getByRole("button", { name: /Sign in/i }).click();
  await page.waitForURL(`${base}/`, { timeout: 30_000 });
  await page.getByRole("link", { name: "Dashboard", exact: true }).waitFor();
}

async function shot(page, file, fullPage = true) {
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForTimeout(500);
  await page.screenshot({ path: file, fullPage });
  console.log(`captured ${path.relative(process.cwd(), file)}`);
}

await mkdir(approvalsDir, { recursive: true });
await mkdir(notificationsDir, { recursive: true });

const customerToken = await login("customer@resolveiq.demo");
const approverToken = await login("approver@resolveiq.demo");
const adminToken = await login("admin@resolveiq.demo");
const users = await call("/api/admin/users?limit=200", { token: adminToken });
const responder = users.find((user) => user.email === "responder@resolveiq.demo");

const pendingId = await raise(customerToken);
const approvedId = await raise(customerToken);
const rejectedId = await raise(customerToken);
const changesId = await raise(customerToken);

for (const id of [pendingId, approvedId, rejectedId, changesId]) {
  await call(`/api/investigations/${id}/assign`, {
    method: "POST",
    token: adminToken,
    body: { assigned_to: responder.id, note: "Assigned for follow-up" },
  });
}

await decide(approverToken, approvedId, "approve", "Evidence reviewed and approved.");
await decide(
  approverToken,
  rejectedId,
  "reject",
  "The rollback plan is incomplete; do not execute this change.",
);
await decide(
  approverToken,
  changesId,
  "request_changes",
  "Add a verified rollback step before this can proceed.",
  { modification_request: "Add a verified rollback step" },
);

const browser = await chromium.launch();
try {
  const context = await browser.newContext({ viewport: { width: 1500, height: 1100 }, deviceScaleFactor: 1 });
  const page = await context.newPage();

  await signIn(page, "approver@resolveiq.demo");
  await page.goto(`${base}/approvals`);
  await page.getByRole("heading", { name: "Approval Center" }).first().waitFor();
  await page.waitForTimeout(1200);
  await shot(page, path.join(approvalsDir, "approval-queue-requester.png"));

  const pending = await approvalFor(approverToken, pendingId);
  const row = page.locator("tr", { hasText: pending.request_id }).first();
  await row.getByRole("button", { name: "View details" }).click();
  await page.getByText("Approval Details").first().waitFor();
  await page.waitForTimeout(800);
  await shot(page, path.join(approvalsDir, "approval-details-before-decision.png"));

  await page.getByRole("button", { name: /Approval History/ }).click();
  await page.waitForTimeout(1200);
  await shot(page, path.join(approvalsDir, "approval-history.png"));

  await page.goto(`${base}/investigations/${approvedId}`);
  await page.waitForTimeout(3000);
  await shot(page, path.join(approvalsDir, "approval-workflow-complete.png"));

  await page.evaluate(() => window.localStorage.clear());
  await signIn(page, "customer@resolveiq.demo");
  await page.waitForTimeout(1500);
  await shot(page, path.join(notificationsDir, "requester-dashboard-updated.png"));

  const bell = page.getByRole("button", { name: /Notifications/ }).first();
  await bell.click();
  await page.getByRole("menu", { name: "Recent notifications" }).waitFor();
  await page.waitForTimeout(800);
  await shot(page, path.join(notificationsDir, "unread-count-bell.png"));

  await page.getByRole("link", { name: /View notification history/i }).click();
  await page.waitForURL(/\/notifications$/);
  await page.waitForTimeout(1200);
  await shot(page, path.join(notificationsDir, "notification-approved.png"));

  const approvedCard = page.locator("li", { hasText: "Your request has been approved." }).first();
  await approvedCard.waitFor();
  await approvedCard.screenshot({ path: path.join(notificationsDir, "notification-approved-detail.png") });
  const rejectedCard = page.locator("li", { hasText: "has been rejected" }).first();
  await rejectedCard.waitFor();
  await rejectedCard.screenshot({ path: path.join(notificationsDir, "notification-rejected.png") });
  const changesCard = page.locator("li", { hasText: "Additional information or changes are required" }).first();
  await changesCard.waitFor();
  await changesCard.screenshot({ path: path.join(notificationsDir, "notification-changes-requested.png") });

  console.log("approval and notification captures complete");
} finally {
  await browser.close();
}
