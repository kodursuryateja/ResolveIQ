import { chromium } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

/**
 * Capture the 3D sign-in scene and the registration guidance states.
 *
 * Usage:
 *   node scripts/capture-phase6-login.mjs
 *
 * Environment:
 *   CAPTURE_BASE_URL  default http://127.0.0.1:8011
 *   CAPTURE_OUT       default ../docs/screenshots/phase-6/login
 */
const here = path.dirname(fileURLToPath(import.meta.url));
const base = process.env.CAPTURE_BASE_URL ?? "http://127.0.0.1:8011";
const outDir = path.resolve(here, process.env.CAPTURE_OUT ?? "../../docs/screenshots/phase-6/login");

async function settle(page) {
  await page.waitForLoadState("networkidle");
  // Let the constellation finish its intro rotation before the capture.
  await page.waitForTimeout(1100);
}

async function shot(page, name) {
  const file = path.join(outDir, `${name}.png`);
  await page.screenshot({ path: file, type: "png", fullPage: false });
  console.log(`captured ${path.relative(process.cwd(), file)}`);
}

const browser = await chromium.launch();
try {
  await mkdir(outDir, { recursive: true });

  const desktop = await browser.newContext({
    viewport: { width: 1440, height: 1000 },
    deviceScaleFactor: 1,
  });
  const page = await desktop.newPage();

  await page.goto(`${base}/login`);
  await settle(page);
  await shot(page, "login-3d-desktop");

  await page.getByRole("tab", { name: "Register" }).click();
  await page.getByLabel("Full name").fill("Surya Teja");
  await page.getByLabel("Work email").fill("surya@gmail.com");
  await page.locator("input#password").fill("Surya@123");
  await page.waitForTimeout(500);
  await shot(page, "register-password-guidance");

  // The 9-character password is blocked client-side, so the explanation is
  // rendered inline instead of an opaque server payload error.
  await page.getByRole("button", { name: /Create business account/i }).click();
  await page.waitForTimeout(500);
  await shot(page, "register-validation");

  // Choosing a demonstration account visibly transfers its credentials into
  // the sign-in form: the card glows, the fields flash and a confirmation
  // names the account whose credentials are now filled in.
  await page.goto(`${base}/login`);
  await settle(page);
  await page.getByRole("button", { name: /Explore demonstration accounts/i }).click();
  await page.waitForTimeout(350);
  await page.getByRole("button", { name: /Ava Mensah/i }).click();
  await page.waitForTimeout(300);
  await shot(page, "demo-account-filled");
  await desktop.close();

  const mobile = await browser.newContext({
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: 2,
    isMobile: true,
  });
  const mobilePage = await mobile.newPage();
  await mobilePage.goto(`${base}/login`);
  await settle(mobilePage);
  await shot(mobilePage, "login-3d-mobile");
  await mobile.close();
} finally {
  await browser.close();
}
