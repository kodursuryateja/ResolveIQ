import { defineConfig, devices } from "@playwright/test";

/**
 * E2E runs against the real FastAPI + React application on one origin.
 *
 * Locally: build the frontend, start the backend (it serves `frontend/dist`),
 * then run `npm run e2e`. In CI the webServer block boots the backend itself.
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  expect: { timeout: 20_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL ?? "http://127.0.0.1:8000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    video: "off",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  // When PLAYWRIGHT_BASE_URL points at an already-running stack, do not boot a
  // second backend. This lets the suite run against the containerised app or a
  // pre-seeded deterministic server without fighting for port 8000.
  webServer: process.env.PLAYWRIGHT_BASE_URL
    ? undefined
    : {
        command: "python -m uvicorn app.main:app --host 127.0.0.1 --port 8000",
        cwd: "../backend",
        url: "http://127.0.0.1:8000/api/health",
        reuseExistingServer: true,
        timeout: 120_000,
        env: {
          SEED_DEMO_USERS: "true",
          ALLOW_DETERMINISTIC_FALLBACK: "true",
          ENABLE_LIVE_NETWORK: "false",
          RATE_LIMIT_PER_MINUTE: "10000",
          LOG_LEVEL: "WARNING",
        },
      },
});
