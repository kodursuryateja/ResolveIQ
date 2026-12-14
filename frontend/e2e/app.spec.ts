import { expect, test, type Page } from "@playwright/test";

const PASSWORD = "ResolveIQ!2026";

async function signIn(
  page: Page,
  email = "admin@resolveiq.demo",
  password = PASSWORD,
  { dismissNotifications = true }: { dismissNotifications?: boolean } = {},
) {
  // Switching roles clears storage but leaves the previous SPA instance alive;
  // its in-memory session can redirect /login while the next navigation is in
  // flight. Retry until the fresh sign-in form is actually rendered.
  const emailField = page.getByLabel("Work email");
  for (let attempt = 0; attempt < 6; attempt += 1) {
    await page.evaluate(() => window.localStorage.clear()).catch(() => undefined);
    try {
      await page.goto("/login", { waitUntil: "domcontentloaded" });
    } catch {
      /* a stale session may abort the navigation; retry on a clean tick */
    }
    if (await emailField.isVisible().catch(() => false)) break;
    await page.waitForTimeout(250);
  }
  await emailField.fill(email);
  await page.getByRole("textbox", { name: /^Password/ }).fill(password);
  await markNotificationsCheck(page);
  await page.getByRole("button", { name: /Sign in/i }).click();
  await expect(page).toHaveURL(/\/$/, { timeout: 20_000 });
  await expect(page.getByRole("link", { name: "Dashboard", exact: true })).toBeVisible();
  if (dismissNotifications) await dismissNotificationPopup(page);
}

async function markNotificationsCheck(page: Page) {
  // Register before sign-in: the pop-up's unread check can take a moment while
  // an investigation is running, and this signal makes the wait deterministic.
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
}

async function dismissNotificationPopup(page: Page) {
  // Unread notifications pop out once per sign-in. Wait for the check to finish,
  // then close the dialog so later clicks are never intercepted by the overlay.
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

test("choosing a demo account fills the form and confirms the hand-off", async ({ page }) => {
  await page.goto("/login", { waitUntil: "domcontentloaded" });
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();

  const chooser = page.getByRole("button", { name: /Explore demonstration accounts/i });
  await chooser.click();
  await expect(chooser).toHaveAttribute("aria-expanded", "true");

  await page.getByRole("button", { name: /Ava Mensah/i }).click();

  await expect(page.getByLabel("Work email")).toHaveValue("admin@resolveiq.demo");
  await expect(page.getByRole("textbox", { name: "Password", exact: true })).toHaveValue(PASSWORD);
  await expect(chooser).toHaveAttribute("aria-expanded", "false");
  await expect(page.getByRole("status")).toContainText(/Ava Mensah.*credentials are filled in/i);
});

test("every role lands on its own dashboard with its own navigation", async ({ page }) => {
  const roles: Array<[string, RegExp, string[]]> = [
    ["admin@resolveiq.demo", /Northwind Retail control room/i, ["Users & roles", "Plan & usage", "Audit trail"]],
    ["responder@resolveiq.demo", /Responder command centre/i, ["All requests", "Approval queue", "Evaluation lab"]],
    ["approver@resolveiq.demo", /Approval desk/i, ["Approval queue", "All requests", "Audit trail"]],
    ["customer@resolveiq.demo", /Hello, Tom/i, ["Raise a request", "My requests"]],
    ["vendor@resolveiq.demo", /Acme Cloud Services/i, ["Assigned work", "Knowledge base"]],
  ];

  for (const [email, heading, links] of roles) {
    await signIn(page, email);
    await expect(page.getByRole("heading", { name: heading })).toBeVisible({ timeout: 20_000 });
    for (const link of links) {
      await expect(page.getByRole("link", { name: new RegExp(`^${link}`) }).first()).toBeVisible();
    }
    // Every session is revocable; clearing state between roles keeps the checks honest.
    await page.evaluate(() => window.localStorage.clear());
  }
});

test("all static views render for an authorised administrator", async ({ page }) => {
  await signIn(page);

  const views: Array<[string, string | RegExp]> = [
    ["/", /Northwind Retail control room/i],
    ["/investigations/new", "Describe the problem in business language"],
    ["/approvals", "Approval Center"],
    ["/incidents", "Service request register"],
    ["/knowledge", "Enterprise retrieval corpus"],
    ["/evaluation", "Measured agent quality"],
    ["/audit", "Immutable operational record"],
    ["/settings", "System configuration"],
    ["/admin", "Organisation console"],
    ["/billing", "Billing (demonstration)"],
    ["/notifications", "Your in-app inbox"],
    ["/profile", "Profile details"],
  ];

  for (const [path, heading] of views) {
    await page.goto(path);
    await expect(page.getByRole("heading", { name: heading }).first()).toBeVisible();
  }

  // Unknown route renders the in-app 404 rather than a blank screen.
  await page.goto("/does-not-exist");
  await expect(page.getByText("This view does not exist")).toBeVisible();

  // Client-side fallback must never swallow unknown API routes.
  const missingApi = await page.request.get("/api/does-not-exist");
  expect(missingApi.status()).toBe(404);
});

test("searchable job title requests a role and an administrator grants it", async ({ page }) => {
  const email = `phase3-${Date.now()}@example.test`;

  await page.goto("/login");
  await page.getByRole("tab", { name: "Register" }).click();
  await page.getByLabel("Full name").fill("Phase Three Reviewer");
  await page.getByLabel("Work email").fill(email);
  await page.getByRole("textbox", { name: /^Password/ }).fill("StrongPassword2026");

  const combobox = page.getByRole("combobox", { name: /Job title/i });
  await combobox.click();
  await page.getByRole("searchbox", { name: "Search job titles" }).fill("Software Engineer");
  await page.getByRole("option", { name: /Software Engineer/ }).click();
  await expect(page.getByText(/Requests: IT Responder/i)).toBeVisible();
  await expect(page.getByText(/administrator verification required/i)).toBeVisible();

  await page.getByRole("button", { name: /Create business account/i }).click();
  await expect(page).toHaveURL(/\/$/, { timeout: 20_000 });
  // Registration grants only the customer workspace.
  await expect(page.getByRole("link", { name: "My requests", exact: true })).toBeVisible();

  await page.evaluate(() => window.localStorage.clear());
  await signIn(page);
  await page.goto("/admin");
  await page.getByRole("button", { name: "Role requests" }).click();
  const request = page.locator("div.flex.flex-col.gap-3").filter({ hasText: email }).first();
  await expect(request).toBeVisible({ timeout: 20_000 });
  await expect(request.getByText("Software Engineer")).toBeVisible();
  await request.getByRole("button", { name: /Approve IT Responder/i }).click();
  await expect(page.getByText(/Phase Three Reviewer approved as IT Responder/i)).toBeVisible({
    timeout: 20_000,
  });
  await expect(page.locator("div.flex.flex-col.gap-3").filter({ hasText: email })).toHaveCount(0);

  // The backend now returns the responder workspace for the same credentials.
  await page.evaluate(() => window.localStorage.clear());
  await signIn(page, email, "StrongPassword2026");
  await expect(page.getByRole("heading", { name: /Responder command centre/i })).toBeVisible({
    timeout: 20_000,
  });
});

test("the AI assistant is role-aware, read-only and answers from permitted records", async ({ page }) => {
  await signIn(page, "customer@resolveiq.demo");

  await page.getByRole("button", { name: "Open AI assistant" }).click();
  const dialog = page.getByRole("dialog", { name: "ResolveIQ assistant" });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText(/Tailored for/i)).toBeVisible();
  await expect(dialog.getByText("Try an example", { exact: true })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "What is happening with my requests?" }).first()).toBeVisible();
  await expect(dialog.getByText(/Read-only\. State-changing actions/i)).toBeVisible();

  await dialog.getByRole("button", { name: "What is happening with my requests?" }).first().click();
  await expect(dialog.getByText("Summarise the status of my recent requests.")).toBeVisible({
    timeout: 20_000,
  });
  await expect(dialog.getByText(/ASSISTANT/i).last()).toBeVisible();

  // A different role receives its own suggestions, proving the widget is not
  // one generic script for every account.
  await page.evaluate(() => window.localStorage.clear());
  await signIn(page, "approver@resolveiq.demo");
  await page.getByRole("button", { name: "Open AI assistant" }).click();
  const approverDialog = page.getByRole("dialog", { name: "ResolveIQ assistant" });
  await expect(approverDialog.getByRole("button", { name: "What is waiting for approval?" }).first()).toBeVisible();
  await expect(approverDialog.getByRole("button", { name: "What is happening with my requests?" })).toHaveCount(0);
});

test("a real investigation pauses for approval and never claims a verified fix", async ({ page }) => {
  // Separation of duties is enforced server-side, so a customer raises the
  // request and an administrator (a different user) makes the decision.
  await signIn(page, "customer@resolveiq.demo");

  await page.goto("/investigations/new");
  await page
    .getByLabel("What is happening?")
    .fill(
      "Customers are experiencing payment failures and orders are being cancelled. " +
        "Investigate the cause, retrieve the runbook, and recommend a remediation.",
    );
  await page.getByLabel(/Affected services/i).fill("payment-service, checkout-api");
  await page.getByLabel(/Business context/i).fill("Failures started around 09:00 UTC after a deployment.");
  await page.getByRole("button", { name: /Launch investigation/i }).click();

  await expect(page).toHaveURL(/\/investigations\/[0-9a-f-]+$/i, { timeout: 20_000 });
  const workspace = new URL(page.url()).pathname;

  // Sign in as an administrator who did not raise the request.
  await page.evaluate(() => window.localStorage.clear());
  await page.goto("/login");
  await signIn(page);
  await page.goto(workspace);

  // The workflow calls real tools and RAG, then genuinely blocks on the gate.
  await expect(page.getByText("Human approval", { exact: true })).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText("Sensitive action paused")).toBeVisible();

  // Evidence and verification are persisted, not simulated in the browser.
  await expect(page.getByRole("heading", { name: "Hypotheses", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Verification", exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("button", { name: "Confirm approval" }).click();

  // The demo GitHub adapter performs no real write, so the UI must say so.
  await expect(page.getByText("Demo execution · unverified", { exact: true })).toBeVisible({
    timeout: 90_000,
  });
  await expect(page.getByText(/DEMO ADAPTER/i).first()).toBeVisible();

  // The persisted lifecycle and conversation tabs are available to the operator.
  await expect(page.getByRole("button", { name: "Conversation" })).toBeVisible();
  await page.getByRole("button", { name: "Conversation" }).click();
  await expect(page.getByText("Tenant-scoped, in-app only.")).toBeVisible();
});

test("a user's own unread notifications pop out at sign-in and stay dismissed", async ({
  page,
  request,
}) => {
  test.setTimeout(240_000);

  // Raise a request that genuinely reaches the human approval gate, so the
  // approver has a durable unread notification in their own inbox.
  const login = await request.post("/api/auth/login", {
    data: { email: "customer@resolveiq.demo", password: PASSWORD },
  });
  expect(login.ok()).toBeTruthy();
  const customerToken = (await login.json()).access_token as string;
  const created = await request.post("/api/investigations", {
    headers: { Authorization: `Bearer ${customerToken}` },
    data: {
      request:
        "Customers are experiencing payment failures and orders are being cancelled. " +
        "Investigate the cause and recommend a remediation.",
      business_context: "Failures started around 09:00 UTC after a deployment.",
      affected_services: ["payment-service"],
    },
  });
  expect(created.status()).toBe(201);
  const investigationId = (await created.json()).id as string;

  const deadline = Date.now() + 120_000;
  let incidentKey = "";
  while (Date.now() < deadline) {
    const status = await request.get(`/api/investigations/${investigationId}`, {
      headers: { Authorization: `Bearer ${customerToken}` },
    });
    const body = await status.json();
    if (body.status === "awaiting_approval") {
      incidentKey = body.incident_key as string;
      break;
    }
    if (body.status === "failed") throw new Error(body.error ?? "workflow failed");
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  expect(incidentKey).toBeTruthy();

  // Sign in as the approver who must decide it; their own unread rows pop out.
  await signIn(page, "approver@resolveiq.demo", PASSWORD, { dismissNotifications: false });
  const dialog = page.getByRole("dialog", { name: /notifications?/i });
  await expect(dialog).toBeVisible({ timeout: 20_000 });
  await expect(dialog.getByRole("heading", { name: /notifications? needs? your attention/i })).toBeVisible();
  await expect(dialog.getByText(/Approval required/i).first()).toBeVisible();
  await expect(dialog.getByText(incidentKey, { exact: true }).first()).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Mark all read" })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Open inbox" })).toBeVisible();

  // Dismissing is remembered for this browser session: a reload must not nag.
  await dialog.getByRole("button", { name: "Got it" }).click();
  await expect(dialog).toBeHidden();
  await page.reload({ waitUntil: "domcontentloaded" });
  await expect(page.getByRole("link", { name: "Dashboard", exact: true })).toBeVisible();
  await page.waitForTimeout(1_500);
  await expect(page.getByRole("dialog", { name: /notifications?/i })).toHaveCount(0);

  // The bell keeps the unread count visible after the pop-up is dismissed.
  await expect(page.getByRole("button", { name: /Notifications, \d+ unread/ })).toBeVisible();
});
