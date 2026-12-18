import { defineConfig, devices } from "@playwright/test";
import path from "path";
import { tmpdir } from "os";
import { randomUUID } from "crypto";

const root = path.resolve(__dirname, "..");
const port = Number(process.env.E2E_PORT || 8001);
const database = path.join(tmpdir(), "jyotish_e2e_" + randomUUID() + ".db");
const py = process.env.E2E_PYTHON || path.join(root, "backend/.venv/bin/python");

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  expect: { timeout: 15_000 },
  workers: 1,
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: `http://127.0.0.1:${port}`, trace: "retain-on-failure",
    // fake camera so palm-scan tests can exercise the real getUserMedia path
    launchOptions: { args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"] },
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    // Fresh DB on every run; serves the already-built frontend/out.
    command: `trap 'rm -f "${database}"' EXIT; ${py} -m uvicorn app.main:app --host 127.0.0.1 --port ${port}`,
    gracefulShutdown: { signal: "SIGTERM", timeout: 5000 },
    cwd: path.join(root, "backend"),
    url: `http://127.0.0.1:${port}/api/health`,
    reuseExistingServer: false,
    timeout: 60_000,
    env: {
      JYOTISH_FRONTEND_DIR: path.join(root, "frontend/out"),
      JYOTISH_DATABASE_URL: "sqlite:///" + database,
      JYOTISH_LLM_PROVIDER: "offline",
      JYOTISH_RESEND_API_KEY: "", JYOTISH_RESEND_FROM: "", JYOTISH_SMTP_HOST: "",
      JYOTISH_KP_ENABLED: "true",
      JYOTISH_JWT_SECRET: "e2e-test-secret-0123456789-abcdefghijkl",
    },
  },
});
