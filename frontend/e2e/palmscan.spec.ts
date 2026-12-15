import { test, expect } from "@playwright/test";

// Palm scan capture flow. Regression tests for two shipped bugs:
//  1. the live viewfinder stayed black — the stream was attached before the
//     video element existed, so srcObject was never set
//  2. after a capture there was no working way to recapture
// Chromium's fake media device makes getUserMedia produce a real stream.

const me = {
  id: 1, email: "test@example.com", display_name: "Tester", has_profile: true,
  llm_consent: true, email_verified: true, active_profile_id: 7,
  ai_processing_enabled: true, ai_terms_required: false,
  profiles: [{ id: 7, display_name: "Tester", relation: "self", has_palm: false }],
};

test.beforeEach(async ({ page, context }) => {
  await context.grantPermissions(["camera"], { origin: `http://127.0.0.1:${process.env.E2E_PORT || 8001}` });
  await page.addInitScript(() => localStorage.setItem("jyotish_token", "test-token"));
  await page.route("**/api/auth/me", route => route.fulfill({ json: me }));
  await page.route("**/api/chat/history**", route => route.fulfill({ json: [
    { id: 1, role: "assistant", content: "Welcome", kind: "text", meta: {}, created_at: "2026-12-16T12:00:00" },
  ] }));
});

test("live camera attaches, capture shows preview, recapture works", async ({ page }) => {
  await page.goto("/chat");
  await expect(page.getByText("Welcome", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Palm reading" }).click();
  await page.getByRole("button", { name: "Use camera" }).click();

  // the video element mounts only in live mode; a nonzero videoWidth proves
  // the stream actually reached it (the black-viewfinder regression)
  const video = page.locator("video");
  await expect(video).toBeVisible();
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.videoWidth)).toBeGreaterThan(0);

  await page.getByRole("button", { name: "Capture" }).click();
  await expect(page.locator("img[alt]")).toBeVisible();

  // both recapture paths must be offered
  await expect(page.getByRole("button", { name: "Retake with camera" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Choose a different photo" })).toBeVisible();

  // retaking returns to a live, streaming viewfinder
  await page.getByRole("button", { name: "Retake with camera" }).click();
  await expect(video).toBeVisible();
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.videoWidth)).toBeGreaterThan(0);
});
