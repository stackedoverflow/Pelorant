import { defineConfig } from "@playwright/test";

// Tests run against the production build. Each file is short enough to run on its own.
export default defineConfig({
  testDir: "tests",
  // Each test has an example server of its own, so they share nothing but the built files.
  fullyParallel: true,
  workers: 3,
  reporter: "list",
  use: { baseURL: "http://127.0.0.1:5175", viewport: { width: 1440, height: 900 }, reducedMotion: "reduce" },
  webServer: {
    // Built each time: a preview of an older build tests screens nobody is shipping.
    command: "npm run build && npx vite preview --port 5175",
    url: "http://127.0.0.1:5175",
    reuseExistingServer: false,
  },
});
