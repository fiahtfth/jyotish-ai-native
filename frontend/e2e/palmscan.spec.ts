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

test("camera permission error leaves the gallery available", async ({ page }) => {
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException("denied", "NotAllowedError"));
  });
  await page.goto("/chat");
  await page.getByRole("button", { name: "Palm reading" }).click();
  await page.getByRole("button", { name: "Use camera" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Allow camera access" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Choose from gallery" })).toBeEnabled();
});

test("opening readings and drafting a combined question use no credits", async ({ page }) => {
  let sends = 0;
  await page.route("**/api/chat/stream", route => { sends++; return route.abort("failed"); });
  await page.setViewportSize({ width: 320, height: 740 });
  await page.goto("/chat");
  await page.getByRole("button", { name: "Readings", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Readings" })).toBeVisible();
  await expect(page.getByRole("main").getByText("Numerology", { exact: true })).toBeVisible();
  await expect(page.getByRole("main").getByText("Forecast outcomes", { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
  await page.getByRole("button", { name: "Draft a combined question" }).click();
  await expect(page.getByPlaceholder("Ask anything…")).toHaveValue(/tell me about my career strengths/);
  expect(sends).toBe(0);
});

test("capture keeps asymmetric camera markings on the correct side and escape releases the stream", async ({ page }) => {
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = async () => {
      const canvas = document.createElement("canvas");
      canvas.width = 320;
      canvas.height = 360;
      const paint = canvas.getContext("2d")!;
      const draw = () => {
        paint.fillStyle = "red";
        paint.fillRect(0, 0, 160, 360);
        paint.fillStyle = "blue";
        paint.fillRect(160, 0, 160, 360);
      };
      draw();
      const stream = canvas.captureStream(10);
      const timer = setInterval(() => {
        if (stream.getTracks()[0].readyState === "ended") {
          document.body.dataset.cameraReleased = "true";
          clearInterval(timer);
        } else draw();
      }, 100);
      return stream;
    };
  });
  await page.goto("/chat");
  await page.getByRole("button", { name: "Palm reading" }).click();
  await page.getByRole("button", { name: "Use camera" }).click();
  const video = page.locator("video");
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.videoWidth)).toBeGreaterThan(0);
  await page.getByRole("button", { name: "Capture" }).click();
  const image = page.getByRole("img", { name: "Your palm photo" });
  await expect.poll(() => image.evaluate((i: HTMLImageElement) => i.naturalWidth)).toBeGreaterThan(0);
  const [left, right] = await image.evaluate((i: HTMLImageElement) => {
    const canvas = document.createElement("canvas");
    canvas.width = i.naturalWidth;
    canvas.height = i.naturalHeight;
    const context = canvas.getContext("2d")!;
    context.drawImage(i, 0, 0);
    return [canvas.width / 4, 3 * canvas.width / 4].map(
      x => Array.from(context.getImageData(x, canvas.height / 2, 1, 1).data));
  });
  expect(left[0]).toBeGreaterThan(left[2]);
  expect(right[2]).toBeGreaterThan(right[0]);
  await expect(page.locator("body")).toHaveAttribute("data-camera-released", "true");
  await page.evaluate(() => delete document.body.dataset.cameraReleased);
  await page.getByRole("button", { name: "Retake with camera" }).click();
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.videoWidth)).toBeGreaterThan(0);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "Palm reading" })).toHaveCount(0);
  await expect(page.locator("body")).toHaveAttribute("data-camera-released", "true");
});
