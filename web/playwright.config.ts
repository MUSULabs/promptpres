import { defineConfig } from "@playwright/test";

// PROMPTPRES_TEST_PORT moves both test APIs (default 18370/18371), so two worktrees can run tests at once.
const PORT = Number(process.env.PROMPTPRES_TEST_PORT) || 18370;
const LOGIN_ORIGIN = `http://127.0.0.1:${PORT + 1}`;

export default defineConfig({
  testDir: "./tests",
  globalSetup: "./tests/startBrowserApi.ts",
  expect: { timeout: 8_000 },
  reporter: "list",
  // Both test APIs are single processes on SQLite and share one credit guard (2 waiting rounds per account
  // in dev mode). Workers follow spec files, and more than 3 parallel browsers (with fake-camera video
  // encoding) made unrelated tests time out on DB waits, so the suite runs on the 3 workers it was built for.
  workers: 3,
  // On CI the three workers still wait on that one test API now and then (a register or a page load past the
  // 8 s expect timeout, a different test each run, 3-4 Dec 2026). One retry there; a test that passes on it is
  // reported as "flaky", so a real failure still fails twice and turns the run red. Locally: no retries.
  retries: process.env.CI ? 1 : 0,
  use: {
    browserName: "chromium",
    baseURL: `http://127.0.0.1:${PORT}`,
    channel: process.env.PROMPTPRES_TEST_BROWSER_CHANNEL || undefined,
    launchOptions: { args: ["--no-proxy-server", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"] },
    reducedMotion: "reduce",
    permissions: ["camera", "microphone"],
  },
  projects: [
    { name: "dev", testIgnore: /auth-required/ },
    // Cloud mode (login required). Non-GET calls from the test's request client must carry the public Origin.
    { name: "login-required", testMatch: /auth-required/, use: { baseURL: LOGIN_ORIGIN, extraHTTPHeaders: { Origin: LOGIN_ORIGIN } } },
  ],
});
