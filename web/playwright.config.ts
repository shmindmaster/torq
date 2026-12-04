import { defineConfig, devices } from "@playwright/test"

// The console (:8765) and the Next server (:3000) are started outside Playwright, by e2e/run-e2b.sh,
// so there is deliberately no webServer block here.
export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  retries: 0,
  workers: 1,
  fullyParallel: false,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:3000",
    viewport: { width: 1920, height: 1080 },
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"], viewport: { width: 1920, height: 1080 } },
    },
  ],
})
