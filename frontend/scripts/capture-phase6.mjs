import { chromium } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

/**
 * Capture the Phase 6 reference-aligned interface from a running build.
 *
 * Usage:
 *   node scripts/capture-phase6.mjs
 *
 * Environment:
 *   CAPTURE_BASE_URL  default http://127.0.0.1:8011
 *   CAPTURE_OUT       default ../docs/screenshots/phase-6
 */
const here = path.dirname(fileURLToPath(import.meta.url));
const base = process.env.CAPTURE_BASE_URL ?? "http://127.0.0.1:8011";
const outDir = path.resolve(here, process.env.CAPTURE_OUT ?? "../../docs/screenshots/phase-6");
const password = "ResolveIQ!2026";

async function settle(page) {
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(700);
}

async function shot(page, name, fullPage = false) {
  const file = path.join(outDir, `${name}.jpeg`);
  await page.screenshot({ path: file, type: "jpeg", quality: 90, fullPage });
  console.log(`captured ${path.relative(process.cwd(), file)}`);
}

async function signIn(page, email) {
  await page.goto(`${base}/login`);
  await settle(page);
  await page.getByLabel("Work email").fill(email);
  await page.getByRole("textbox", { name: /^Password/ }).fill(password);
  await page.getByRole("button", { name: /^Sign in$/ }).click();
  await page.waitForURL(`${base}/`, { timeout: 30_000 });
  await page.waitForTimeout(1200);
}

const browser = await chromium.launch();
try {
  await mkdir(outDir, { recursive: true });

  const desktop = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
  const page = await desktop.newPage();

  await page.goto(`${base}/login`);
  await settle(page);
  await shot(page, "01-login");

  await page.getByRole("button", { name: /Explore demonstration accounts/i }).click();
  await page.waitForTimeout(500);
  await shot(page, "02-login-demo-accounts", true);

  await page.getByRole("tab", { name: "Register" }).click();
  await page.waitForTimeout(400);
  await shot(page, "03-register");

  await signIn(page, "admin@resolveiq.demo");
  await shot(page, "04-dashboard-admin", true);

  await page.evaluate(() => window.localStorage.clear());
  await signIn(page, "responder@resolveiq.demo");
  await shot(page, "05-dashboard-responder", true);

  await page.evaluate(() => window.localStorage.clear());
  await signIn(page, "approver@resolveiq.demo");
  await shot(page, "06-approval-desk", true);

  await desktop.close();

  const mobile = await browser.newContext({
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: 2,
    isMobile: true,
  });
  const mobilePage = await mobile.newPage();
  await mobilePage.goto(`${base}/login`);
  await settle(mobilePage);
  await shot(mobilePage, "07-login-mobile");

  await mobilePage.getByRole("tab", { name: "Register" }).click();
  await mobilePage.waitForTimeout(400);
  await shot(mobilePage, "08-register-mobile");
  await mobile.close();
} finally {
  await browser.close();
}
