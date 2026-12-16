import { test, expect } from "@playwright/test";

test("the menu fixes the response language across reloads and mixed input", async ({ page, request }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  const auth = await request.post("/api/auth/register", { data: {
    email: `lang${Date.now()}@example.com`, password: "Language-preview-123", terms_accepted: true, age_confirmed: true,
  } });
  expect(auth.ok()).toBeTruthy();
  const token = (await auth.json()).access_token;
  const profile = await request.put("/api/profile", {
    headers: { authorization: "Bearer " + token },
    data: { display_name: "Tester", year: 1990, month: 5, day: 15, hour: 6, minute: 15,
      place_name: "Chennai", place_state: "Tamil Nadu", place_country: "India",
      latitude: 13.0827, longitude: 80.2707, birth_time_precision: "exact" },
  });
  expect(profile.ok()).toBeTruthy();
  await page.addInitScript(value => localStorage.setItem("jyotish_token", value), token);
  await page.goto("/chat");
  const settings = page.locator('button[aria-haspopup="dialog"]').first();
  const preferences = page.locator("summary").filter({ hasText: /^(Preferences|पसंद)$/ });
  const openPreferences = async () => {
    await settings.click();
    if (!(await preferences.evaluate(el => el.parentElement?.hasAttribute("open")))) {
      await preferences.click();
    }
  };
  for (const [label, lang, question, answer] of [
    ["Hinglish", "hinglish", "Show my D9 chart", "Ye rahi D9"],
    ["हिन्दी", "hi", "Show my D9 chart", "यह रही D9"],
    ["English", "en", "मेरी नवांश कुंडली दिखाओ", "D9 chart with"],
  ]) {
    const choice = page.getByRole("button", { name: label, exact: true });
    await openPreferences();
    await choice.click();
    await page.keyboard.press("Escape");
    await page.reload();
    await openPreferences();
    await expect(choice).toHaveAttribute("aria-pressed", "true");
    await page.keyboard.press("Escape");
    const input = page.locator("textarea,input[placeholder]").filter({ visible: true }).last();
    await input.fill(question);
    const sent = page.waitForRequest("**/api/chat/stream");
    await input.press("Enter");
    expect((await sent).postDataJSON().language).toBe(lang);
    await expect(page.getByText(answer).last()).toBeVisible();
  }
});
