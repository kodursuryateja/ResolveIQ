// Capture the Phase 5 evidence screenshots from the running application.
//
//   cd frontend
//   node scripts/capture-phase5.mjs [baseUrl]
//
// The script only reads pages; it never submits an investigation or a decision.
import { chromium } from "playwright";
import { mkdir } from "node:fs/promises";
import { resolve } from "node:path";

const base = process.argv[2] ?? "http://127.0.0.1:8002";
const out = resolve(process.cwd(), "..", "docs", "screenshots", "phase-5");
const password = "ResolveIQ!2026";
await mkdir(out, { recursive: true });

const browser = await chromium.launch();
let context;
let page;
let count = 0;

async function newPage() {
  if (context) await context.close();
  context = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 1,
  });
  page = await context.newPage();
  page.setDefaultTimeout(30_000);
}

async function shot(name) {
  await page.waitForTimeout(900);
  await page.screenshot({ path: resolve(out, `${name}.jpeg`), fullPage: true, type: "jpeg", quality: 82 });
  count += 1;
  console.log(`captured ${name}.jpeg`);
}

async function login(email) {
  await newPage();
  await page.goto(`${base}/login`);
  await page.getByLabel("Work email").fill(email);
  await page.getByRole("textbox", { name: /^Password/ }).fill(password);
  await page.getByRole("button", { name: /Sign in/i }).click();
  await page.waitForURL(`${base}/`, { timeout: 30_000 });
  await page.getByRole("link", { name: "Dashboard", exact: true }).waitFor();
}

async function visit(path, marker) {
  await page.goto(`${base}${path}`);
  if (marker) {
    await page.getByText(marker, { exact: false }).first().waitFor({ timeout: 30_000 });
  }
  await page.waitForTimeout(500);
}

try {
  // ---- unauthenticated ----
  await newPage();
  await page.goto(`${base}/login`);
  await shot("01-login");
  await page.getByRole("tab", { name: "Register" }).click();
  await shot("02-register");

  // ---- role dashboards ----
  const roles = [
    ["admin@resolveiq.demo", "03-dashboard-admin"],
    ["responder@resolveiq.demo", "04-dashboard-responder"],
    ["approver@resolveiq.demo", "05-dashboard-approver"],
    ["customer@resolveiq.demo", "06-dashboard-customer"],
    ["vendor@resolveiq.demo", "07-dashboard-vendor"],
  ];
  for (const [email, name] of roles) {
    await login(email);
    await shot(name);
  }

  // ---- administrator walkthrough ----
  await login("admin@resolveiq.demo");
  await visit("/investigations/new", "Describe the problem in business language");
  await shot("08-new-investigation");

  await visit("/incidents", "Service request register");
  await shot("09-request-register");

  await visit("/investigations/0a01835882b8466b", "INC-2026-0008");
  await shot("10-investigation-overview");
  await page.getByRole("button", { name: /Evidence/i }).click();
  await shot("11-investigation-evidence");
  await page.getByRole("button", { name: /Report/i }).click();
  await shot("12-investigation-report");
  await page.getByRole("button", { name: /Conversation/i }).click();
  await shot("13-investigation-conversation");

  await visit("/approvals", "Human-in-the-loop decisions");
  await shot("14-approval-centre");

  await visit("/knowledge", "Enterprise retrieval corpus");
  await shot("15-knowledge-base");

  await visit("/evaluation", "Measured agent quality");
  await shot("16-evaluation-lab");
  await shot("17-evaluation-runs");

  await visit("/audit", "Immutable operational record");
  await shot("18-audit-trail");

  await visit("/settings", "System configuration");
  await shot("19-settings");

  await visit("/admin", "Organisation console");
  await shot("20-admin-console");
  const roleRequests = page.getByRole("button", { name: "Role requests" });
  if (await roleRequests.count()) {
    await roleRequests.first().click();
    await shot("21-admin-role-requests");
  }

  await visit("/billing", "Billing (demonstration)");
  await shot("22-billing");

  await visit("/notifications", "Your in-app inbox");
  await shot("23-notifications");

  await visit("/profile", "Profile details");
  await shot("24-profile");

  await page.goto(`${base}/does-not-exist`);
  await page.getByText("This view does not exist").waitFor();
  await shot("25-not-found");
} finally {
  await browser.close();
}

console.log(`\n${count} screenshots written to ${out}`);
