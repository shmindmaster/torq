import { defineConfig, devices } from "@playwright/test"

// Screen-recording run, separate from the screen checks in playwright.config.ts.
// The console (:8765) and the Next server (:3000) are started by scripts/record_episodes.sh; there is deliberately no webServer block.
// One worker, one page, full HD, video always on: the recording is the product here, so timeouts are generous.
const size = { width: 1920, height: 1080 }

export default defineConfig({
  testDir: "./e2e/record",
  testMatch: /.*\.record\.ts$/,
  timeout: 20 * 60_000,
  expect: { timeout: 30_000 },
  retries: 0,
  workers: 1,
  fullyParallel: false,
  reporter: "list",
  outputDir: process.env.RECORD_RAW_DIR ?? "./e2e/record/.raw",
  use: {
    baseURL: process.env.WEB_URL ?? "http://127.0.0.1:3000",
    viewport: size,
    deviceScaleFactor: 1,
    colorScheme: "light",
    video: { mode: "on", size },
    actionTimeout: 45_000,
    navigationTimeout: 90_000,
    launchOptions: { args: ["--force-device-scale-factor=1", "--hide-scrollbars"] },
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"], viewport: size, deviceScaleFactor: 1 },
    },
  ],
})
