import { expect, test, type Page } from "@playwright/test";

const EMAIL = "admin@resolveiq.demo";
const PASSWORD = "ResolveIQ!2026";

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Work email").fill(EMAIL);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: /Sign in/i }).click();
  await expect(page).toHaveURL(/\/$/, { timeout: 20_000 });
  await expect(page.getByRole("link", { name: "Command Center" })).toBeVisible();
}

test("all static views render for an authorised operator", async ({ page }) => {
  await signIn(page);

  const views: Array<[string, string]> = [
    ["/", /Good (morning|afternoon|evening)/i],
    ["/investigations/new", "Describe the problem in business language"],
    ["/approvals", "Human-in-the-loop decisions"],
    ["/incidents", "Investigation archive"],
    ["/knowledge", "Enterprise retrieval corpus"],
    ["/evaluation", "Measured agent quality"],
    ["/audit", "Immutable operational record"],
    ["/settings", "System configuration"],
  ];

  for (const [path, heading] of views) {
    await page.goto(path);
    await expect(page.getByRole("heading", { name: heading })).toBeVisible();
  }

  // Unknown route renders the in-app 404 rather than a blank screen.
  await page.goto("/does-not-exist");
  await expect(page.getByText("This view does not exist")).toBeVisible();

  // Client-side fallback must never swallow unknown API routes.
  const missingApi = await page.request.get("/api/does-not-exist");
  expect(missingApi.status()).toBe(404);
});

test("a real investigation pauses for approval and never claims a verified fix", async ({ page }) => {
  await signIn(page);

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
});
