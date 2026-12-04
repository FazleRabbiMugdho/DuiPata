import { defineConfig } from "@playwright/test"

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: true,
  workers: process.env.CI ? 2 : 3, // the stack and the prod server share this machine: more workers made timings flaky
  reporter: [["list"]],
  use: { baseURL: "http://localhost:3001", trace: "retain-on-failure" },
  // The prompt asks for one desktop and one mobile project. Specs that test both themes/viewports themselves
  // simply run twice; that is cheaper than a third config surface.
  projects: [
    { name: "desktop", use: { viewport: { width: 1440, height: 900 } } },
    { name: "mobile", use: { viewport: { width: 360, height: 800 } } },
  ],
  webServer: {
    // a production build: stable timings, and the real fonts and CSS the judges will see. /design is switched on for QA only.
    command: "pnpm build && pnpm start",
    url: "http://localhost:3001",
    reuseExistingServer: !process.env.CI,
    timeout: 300_000,
    env: { NEXT_PUBLIC_DESIGN: "1" },
  },
})
