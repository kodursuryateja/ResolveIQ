import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

const PASSWORD = "ResolveIQ!2026";

async function signIn(page: Page, email = "customer@resolveiq.demo") {
  // Retry until the fresh sign-in form renders; a stale in-memory session can
  // abort the navigation while switching accounts.
  const emailField = page.getByLabel("Work email");
  for (let attempt = 0; attempt < 6; attempt += 1) {
    await page.evaluate(() => window.localStorage.clear()).catch(() => undefined);
    try {
      await page.goto("/login", { waitUntil: "domcontentloaded" });
    } catch {
      /* retry */
    }
    if (await emailField.isVisible().catch(() => false)) break;
    await page.waitForTimeout(250);
  }
  await emailField.fill(email);
  await page.getByRole("textbox", { name: /^Password/ }).fill(PASSWORD);
  await page.evaluate(() => {
    const target = window as typeof window & { __resolveiqNotificationsReady?: boolean };
    target.__resolveiqNotificationsReady = false;
    window.addEventListener(
      "resolveiq:notifications-ready",
      () => {
        target.__resolveiqNotificationsReady = true;
      },
      { once: true },
    );
  });
  await page.getByRole("button", { name: /Sign in/i }).click();
  await expect(page).toHaveURL(/\/$/, { timeout: 20_000 });
  await expect(page.getByRole("link", { name: "Dashboard", exact: true })).toBeVisible();
  await dismissNotificationPopup(page);
}

async function dismissNotificationPopup(page: Page) {
  // This account's unread notifications pop out on sign-in; wait for the unread
  // check, then close the dialog so it never intercepts the bell or approvals.
  const dialog = page.getByRole("dialog", { name: /notifications?/i });
  await page
    .waitForFunction(
      () => (window as typeof window & { __resolveiqNotificationsReady?: boolean }).__resolveiqNotificationsReady === true,
      undefined,
      { timeout: 15_000 },
    )
    .catch(() => undefined);
  await dialog.waitFor({ state: "visible", timeout: 4_000 }).catch(() => undefined);
  if (!(await dialog.isVisible().catch(() => false))) return;
  await dialog.getByRole("button", { name: "Got it" }).click();
  await expect(dialog).toBeHidden();
}

async function apiToken(request: APIRequestContext, email: string): Promise<string> {
  const response = await request.post("/api/auth/login", {
    data: { email, password: PASSWORD },
  });
  expect(response.ok()).toBeTruthy();
  return (await response.json()).access_token as string;
}

async function raiseRequest(request: APIRequestContext, token: string): Promise<string> {
  const response = await request.post("/api/investigations", {
    headers: { Authorization: `Bearer ${token}` },
    data: {
      request:
        "Customers are experiencing payment failures and orders are being cancelled. " +
        "Investigate the cause and recommend a remediation.",
      business_context: "Failures started around 09:00 UTC after a deployment.",
      affected_services: ["payment-service"],
    },
  });
  expect(response.status()).toBe(201);
  const investigationId = (await response.json()).id as string;

  const deadline = Date.now() + 120_000;
  while (Date.now() < deadline) {
    const status = await request.get(`/api/investigations/${investigationId}`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    const body = await status.json();
    if (body.status === "awaiting_approval") return investigationId;
    if (body.status === "failed") throw new Error(body.error ?? "workflow failed");
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error("timed out waiting for the approval gate");
}

test("approval exposes the requester and the decision reaches the requester inbox", async ({
  page,
  request,
}) => {
  test.setTimeout(240_000);

  // The customer raises the request; a different user will decide it.
  const customerToken = await apiToken(request, "customer@resolveiq.demo");
  const investigationId = await raiseRequest(request, customerToken);

  const approverToken = await apiToken(request, "approver@resolveiq.demo");
  const approvals = await request.get("/api/approvals?status=pending&limit=100", {
    headers: { Authorization: `Bearer ${approverToken}` },
  });
  expect(approvals.ok()).toBeTruthy();
  const approval = (await approvals.json()).find(
    (row: any) => row.investigation_id === investigationId,
  );
  expect(approval).toBeTruthy();
  expect(approval.requester_name).toBe("Tom Whitfield");
  expect(approval.request_id).toBeTruthy();
  expect(approval.request_title).toBeTruthy();
  expect(approval.request_submitted_at).toBeTruthy();
  expect(approval.assigned_responder_name).not.toBe(approval.requester_name);

  // Approval Center shows the original requester, never the responder.
  await signIn(page, "approver@resolveiq.demo");
  await page.goto("/approvals");
  await expect(page.getByRole("heading", { name: "Approval Center" }).first()).toBeVisible();

  const row = page.locator("tr", { hasText: approval.request_id }).first();
  await expect(row).toBeVisible({ timeout: 30_000 });
  await expect(row).toContainText("Tom Whitfield");
  // A user who may decide sees the actions directly in the queue.
  await expect(row.getByRole("button", { name: "Approve", exact: true })).toBeVisible();
  await expect(row.getByRole("button", { name: "Reject", exact: true })).toBeVisible();
  await row.getByRole("button", { name: "View details" }).click();

  await expect(page.getByText("Approval Details").first()).toBeVisible();
  await expect(page.getByText("Raised by").first()).toBeVisible();

  // Decide as a user who is not the requester.
  const approve = page.getByRole("button", { name: "Approve", exact: true }).last();
  await approve.click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(page.getByRole("dialog")).toContainText("Approve action");
  await page.getByRole("button", { name: /^Confirm/ }).click();
  await expect(page.getByRole("dialog")).toBeHidden({ timeout: 20_000 });

  // The persisted notification is visible to the original requester.
  const notifications = await request.get("/api/notifications?limit=200", {
    headers: { Authorization: `Bearer ${customerToken}` },
  });
  expect(notifications.ok()).toBeTruthy();
  const decision = (await notifications.json()).find(
    (row: any) => row.approval_id === approval.id,
  );
  expect(decision).toBeTruthy();
  expect(decision.decision).toBe("approved");
  expect(decision.body).toContain(
    "Your request has been approved. The proposed remediation action will proceed.",
  );

  await page.evaluate(() => window.localStorage.clear());
  await signIn(page, "customer@resolveiq.demo");

  // Header bell exposes the unread count and the decision.
  const bell = page.getByRole("button", { name: /Notifications/ }).first();
  await expect(bell).toBeVisible();
  await expect(bell).toHaveAccessibleName(/unread/i, { timeout: 20_000 });
  await bell.click();
  await expect(page.getByRole("menu", { name: "Recent notifications" })).toBeVisible();
  await expect(page.getByText("Request approved").first()).toBeVisible();
  await expect(page.getByText(/Your request has been approved\./).first()).toBeVisible();

  await page.getByRole("link", { name: /View notification history/i }).click();
  await expect(page).toHaveURL(/\/notifications$/);
  await expect(page.getByRole("heading", { name: /Your in-app inbox/i })).toBeVisible();
  await expect(page.getByText(approval.request_id).first()).toBeVisible();

  // Another organisation cannot see that notification in the browser either.
  await page.evaluate(() => window.localStorage.clear());
  await signIn(page, "customer@contoso.demo");
  await page.goto("/notifications");
  await expect(page.getByRole("heading", { name: /Your in-app inbox/i })).toBeVisible();
  await expect(page.getByText(approval.request_id)).toHaveCount(0);
});

test("an administrator sees a precise block instead of silent missing actions", async ({
  page,
  request,
}) => {
  test.setTimeout(240_000);

  // The administrator raises the request themselves, so separation of duties
  // must block the decision — and the interface must say why.
  const adminToken = await apiToken(request, "admin@resolveiq.demo");
  const investigationId = await raiseRequest(request, adminToken);
  const approvals = await request.get("/api/approvals?status=pending&limit=100", {
    headers: { Authorization: `Bearer ${adminToken}` },
  });
  expect(approvals.ok()).toBeTruthy();
  const approval = (await approvals.json()).find(
    (row: any) => row.investigation_id === investigationId,
  );
  expect(approval).toBeTruthy();
  expect(approval.can_decide).toBe(false);
  expect(approval.decision_blocked_reason).toBe("separation_of_duties");

  await signIn(page, "admin@resolveiq.demo");
  await page.goto("/approvals");
  const row = page.locator("tr", { hasText: approval.request_id }).first();
  await expect(row).toBeVisible({ timeout: 30_000 });
  await expect(row.getByRole("button", { name: "Approve", exact: true })).toHaveCount(0);
  await row.getByRole("button", { name: "View details" }).click();
  await expect(page.getByText(/Separation of duties: you raised this request/i)).toBeVisible();
});
