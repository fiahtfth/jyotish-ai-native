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

test("a palm photo request offers the camera and gallery directly in chat", async ({ page }) => {
  const text = "i want to show you my palm";
  let uploads = 0;
  await page.route("**/api/palmistry", route => { uploads++; return route.abort("failed"); });
  await page.route("**/api/chat/stream", route => {
    expect(route.request().postDataJSON().text).toBe(text);
    const messages = [
      { id: 2, role: "user", content: text, kind: "text", meta: {}, created_at: "" },
      { id: 3, role: "assistant", content: "You can show me your palm here.", kind: "text",
        meta: { service_free: true, palm_capture_profile_id: 7 }, created_at: "" },
    ];
    return route.fulfill({ contentType: "text/event-stream",
      body: `data: ${JSON.stringify({ type: "done", messages, credits_remaining: 50 })}\n\n` });
  });
  await page.goto("/chat");
  const input = page.getByPlaceholder("Ask anything…");
  await input.fill(text);
  await input.press("Enter");
  await page.getByRole("main").getByRole("button", { name: "Share palm photo" }).click();
  const dialog = page.getByRole("dialog", { name: "Palm reading" });
  await expect(dialog.getByRole("button", { name: "Use camera" })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Choose from gallery" })).toBeVisible();
  expect(uploads).toBe(0);
  await expect(page).toHaveURL(/\/chat$/);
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

test("Reading Tools keeps palm capture and numerology in the same chat", async ({ page }) => {
  let submissions = 0;
  await page.route("**/api/chat/stream", route => { submissions++; return route.abort(); });
  await page.setViewportSize({ width: 320, height: 740 });
  await page.goto("/chat");
  const chat = page.getByRole("main");
  await expect(chat.getByText("Welcome", { exact: true })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Main navigation" })).toHaveCount(0);
  await page.getByRole("button", { name: "Account settings" }).click();
  const menu = page.getByRole("dialog", { name: "Account settings" });
  await expect(menu.getByText("Ask Jyotish", { exact: true })).toHaveCount(0);
  await menu.getByText("Reading Tools", { exact: true }).click();
  await expect(menu.getByText("Numerology", { exact: true })).toBeVisible();
  await expect(menu.getByText("Forecast outcomes", { exact: true })).toHaveCount(0);
  await menu.getByText("Palmistry", { exact: true }).click();
  await expect(menu.getByRole("button", { name: "Replace palm reading" })).toHaveCount(0);
  await menu.getByRole("button", { name: "Share palm photo" }).click();
  await expect(menu).toHaveCount(0);
  const capture = page.getByRole("dialog", { name: "Palm reading" });
  await expect(capture.getByRole("button", { name: "Choose from gallery" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(capture).toHaveCount(0);
  const input = page.getByPlaceholder("Ask anything…");
  await input.fill("What does next year look like?");
  const palm = page.getByRole("button", { name: "Palm reading", exact: true });
  const numerology = page.getByRole("button", { name: "Numerology", exact: true });
  await expect(palm).toBeVisible();
  await numerology.click();
  const numbers = page.getByRole("dialog", { name: "Numerology", exact: true });
  await expect(numbers.getByLabel("Name in Roman letters")).toBeVisible();
  await numbers.getByText("Date, mobile, business & compatibility").click();
  await expect(numbers.getByLabel("Mobile number")).toBeVisible();
  await numbers.getByLabel("Name in Roman letters").fill("Arjun");
  await page.keyboard.press("Escape");
  await expect(numbers).toHaveCount(0);
  await expect(input).toHaveValue("What does next year look like?");
  expect(submissions).toBe(0);
  await numerology.click();
  await expect(numbers.getByLabel("Name in Roman letters")).toHaveValue("");
  await page.keyboard.press("Escape");
  await expect(chat.getByText("Welcome", { exact: true })).toBeVisible();
  await expect(page).toHaveURL(/\/chat$/);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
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
