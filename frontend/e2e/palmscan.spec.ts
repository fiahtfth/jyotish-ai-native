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
  await page.route("**/api/offer-study/7", route => route.fulfill({ json: {
    eligible: true, enrolled: false, followups: false, due: false,
  } }));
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
  await expect(page.getByRole("img", { name: "Your palm photo" })).toBeVisible();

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

test("gallery views can be reviewed, removed, replaced and submitted together", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 });
  const requests: string[] = [];
  await page.route("**/api/palmistry", route => {
    requests.push(route.request().postDataBuffer()!.toString("latin1"));
    if (requests.length === 1) return route.fulfill({ status: 422, json: { detail: "Use clear photos of the same hand." } });
    return route.fulfill({ json: {
      messages: [{ id: 3, role: "assistant", kind: "palm", content: "Here is your reading.",
        meta: { palm: { sections: { minor_lines: "A short Sun line." } } }, created_at: "" }],
      credits_remaining: 50,
    } });
  });
  await page.goto("/chat");
  await page.getByRole("button", { name: "Palm reading" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByText("Photo & upload tips").click();
  await expect(dialog.getByText(/Avoid flash and shadows/)).toBeVisible();
  await dialog.getByText("Photo & upload tips").click();
  expect(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth)).toBeTruthy();
  const images = await page.evaluate(() => ["red", "green", "blue", "orange"].map(colour => {
    const canvas = document.createElement("canvas");
    canvas.width = 100;
    canvas.height = 150;
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = colour;
    ctx.fillRect(0, 0, 100, 150);
    return canvas.toDataURL().split(",")[1];
  }));
  const files = images.map((data, i) => ({
    name: i + ".png", mimeType: "image/png", buffer: Buffer.from(data, "base64"),
  }));
  const upload = dialog.locator('input[type=file]:not([capture])');
  const read = dialog.getByRole("button", { name: "Read my palm" });
  await upload.setInputFiles(files);
  await expect(dialog.getByRole("alert")).toContainText("up to 3");
  await expect(read).toBeDisabled();
  await upload.setInputFiles(files.slice(0, 3));
  await expect(dialog.getByText("✓ Added")).toHaveCount(3);
  await dialog.getByRole("button", { name: /Outer edge/ }).click();
  await expect(dialog.getByText(/Tilt your hand/)).toBeVisible();
  await dialog.getByRole("button", { name: "Remove photo" }).click();
  await expect(dialog.getByText("✓ Added")).toHaveCount(2);
  await expect(read).toBeEnabled();
  await upload.setInputFiles(files[3]);
  await expect(dialog.getByText("✓ Added")).toHaveCount(3);
  expect(requests).toHaveLength(0);
  await read.click();
  await expect(dialog.getByRole("alert")).toContainText("same hand");
  await expect(dialog.getByText("✓ Added")).toHaveCount(3);
  await dialog.getByRole("button", { name: /Full hand/ }).click();
  await dialog.getByRole("button", { name: "Remove photo" }).click();
  await expect(read).toBeDisabled();
  await upload.setInputFiles(files[0]);
  await read.click();
  await expect(dialog).toHaveCount(0);
  expect(requests).toHaveLength(2);
  for (const body of requests) {
    expect(body.match(/name="image"/g)).toHaveLength(3);
    expect([...body.matchAll(/name="views"\r\n\r\n(\w+)/g)].map(m => m[1])).toEqual(["full", "centre", "edge"]);
  }
  await page.getByText("Minor lines").click();
  await expect(page.getByText("A short Sun line.")).toBeVisible();
});

test("camera adds an optional close-up and clears previews on close", async ({ page }) => {
  await page.goto("/chat");
  const open = page.getByRole("button", { name: "Palm reading" });
  await open.click();
  const dialog = page.getByRole("dialog");
  for (const count of [1, 2]) {
    await dialog.getByRole("button", { name: "Use camera" }).click();
    await expect.poll(() => page.locator("video").evaluate((v: HTMLVideoElement) => v.videoWidth)).toBeGreaterThan(0);
    await dialog.getByRole("button", { name: "Capture" }).click();
    await expect(dialog.getByText("✓ Added")).toHaveCount(count);
    if (count === 1) await dialog.getByText("Add a close-up", { exact: false }).click();
  }
  await page.keyboard.press("Escape");
  await open.click();
  await expect(dialog.getByText("✓ Added")).toHaveCount(0);
  await expect(dialog.getByText("Read my palm")).toBeDisabled();
});
