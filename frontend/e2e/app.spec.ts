import { test, expect } from "@playwright/test";

const email = `e2e${Date.now()}@example.com`;
const password = "E2e-pass-12345";

test.describe.configure({ mode: "serial" });

test("register, birth details, chat, sign out/in, privacy, delete", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  const browserErrors: string[] = [];
  page.on("pageerror", error => browserErrors.push(error.message));
  // Register
  await page.goto("/login");
  await page.getByRole("button", { name: /create account/i }).first().click();
  await page.getByPlaceholder(/your name/i).fill("E2E Tester");
  await page.getByPlaceholder(/email/i).fill(email);
  await page.getByPlaceholder(/password/i).fill(password);
  await page.getByRole("checkbox", { name: /privacy policy/i }).check();
  await page.getByRole("checkbox", { name: /18 years/i }).check();
  await page.locator("form").getByRole("button", { name: /create account/i }).last().click();

  // Birth details are reviewed inside chat before anything is saved.
  await page.waitForURL(/\/chat/);
  const next = page.getByRole("button", { name: "Continue", exact: true });
  await expect(page.getByText(/your date of birth/)).toBeVisible();
  await expect(page.getByPlaceholder(/ask anything/i)).toHaveCount(0);
  await page.getByPlaceholder(/day/i).fill("15");
  await page.locator("select").first().selectOption("May");
  await page.getByPlaceholder(/year/i).fill("1990");
  await next.click();
  await page.getByLabel(/hour/i).fill("6");
  await page.getByLabel(/minute/i).fill("15");
  await page.getByRole("radio", { name: "AM" }).check();
  await next.click();
  await page.getByPlaceholder(/birth place/i).fill("Chennai");
  await page.getByRole("button", { name: /^Chennai/ }).first().click();
  await page.getByRole("button", { name: "Save and continue" }).click();

  const settings = page.getByRole("button", { name: "Account settings" });
  const privacy = page.getByText("Privacy and data", { exact: true });
  const profiles = page.getByText("Birth profiles", { exact: true });
  await page.waitForURL(/\/chat/);
  await expect(page.getByText(/Namaste, E2E Tester/)).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Main navigation" })).toHaveCount(0);
  const box = page.getByPlaceholder(/ask anything/i);
  await expect(page.getByText(/10 credits per reading/).filter({ visible: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /voice|microphone|dictate/i })).toHaveCount(0);
  await box.fill("My married life");
  await box.press("Enter");
  const answer = page.getByText(/on your mind about your married life/);
  await expect(answer).toBeVisible();
  await expect(page.getByText(/credits left/)).not.toBeVisible();
  await box.fill("Download my kundli PDF");
  await box.press("Enter");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download PDF" }).click();
  expect((await download).suggestedFilename()).toBe("kundli.pdf");
  expect(await (await download).failure()).toBeNull();
  const credits = page.getByText("Credits and coupons", { exact: true });
  await settings.click();
  await profiles.click();
  await page.getByRole("button", { name: "Edit birth details" }).click();
  const birth = page.getByRole("dialog", { name: "Edit birth details" });
  await expect(birth.getByPlaceholder("What should we call you?")).toHaveValue("E2E Tester");
  await birth.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(birth).toHaveCount(0);
  await expect(page).toHaveURL(/\/chat$/);
  await expect(answer).toBeVisible();
  await settings.click();
  await credits.click();
  await expect(page.getByText("50 credits left today")).toBeVisible();
  await page.getByText("Reading Tools", { exact: true }).click();
  const menu = page.getByRole("dialog", { name: "Account settings" });
  await menu.getByRole("button", { name: "Numerology", exact: true }).click();
  const numbers = page.getByRole("dialog", { name: "Numerology", exact: true });
  await expect(menu).toHaveCount(0);
  await numbers.getByLabel("Name in Roman letters").fill("Arjun");
  await numbers.getByText("Date, mobile, business & compatibility").click();
  await numbers.getByLabel("Mobile number").fill("9876543210");
  await numbers.getByLabel("Business name").fill("Jyotish AI");
  const request = page.waitForRequest("**/api/numerology");
  await numbers.getByRole("button", { name: "Calculate numbers" }).click();
  expect((await request).postData()).not.toContain("9876543210");
  await expect(numbers.getByText("45 → 9", { exact: true })).toBeVisible();
  await expect(numbers.getByText("Lo Shu", { exact: true })).toBeVisible();
  await page.keyboard.press("Escape");
  await settings.click();
  await credits.click();
  await expect(page.getByText("50 credits left today")).toBeVisible();
  await profiles.click();
  await page.getByRole("button", { name: "Add a profile" }).click();
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(answer).toBeVisible();
  await box.fill("Add a family member");
  await box.press("Enter");
  await page.getByRole("button", { name: "Add a profile" }).click();
  await page.locator("select").first().selectOption("spouse");
  await page.getByRole("checkbox").first().check();
  await next.click();
  await page.getByPlaceholder(/what name should i use/i).fill("Asha");
  await next.click();
  await page.getByPlaceholder(/day/i).fill("15");
  await page.locator("select").first().selectOption("May");
  await page.getByPlaceholder(/year/i).fill("1985");
  await next.click();
  await page.getByLabel(/hour/i).fill("6");
  await page.getByLabel(/minute/i).fill("15");
  await page.getByRole("radio", { name: "AM" }).check();
  await next.click();
  await page.getByPlaceholder(/birth place/i).fill("Chennai");
  await page.getByRole("button", { name: /^Chennai/ }).first().click();
  await page.getByRole("button", { name: "Save and continue" }).click();


  await expect(page.getByText("for Asha · spouse")).toBeVisible();
  await expect(page.getByText(/know about Asha/)).toBeVisible();
  await expect(answer).toHaveCount(0);
  await box.fill("Switch back to my profile");
  await box.press("Enter");
  await page.getByRole("button", { name: /Self/ }).click();
  await expect(answer).toBeVisible();
  await box.fill("Show my annual chart for 2027");
  await box.press("Enter");
  await expect(page.getByRole("group", { name: /^Varsha / })).toBeVisible();
  await box.fill("Match my kundli with Asha");
  await box.press("Enter");
  await expect(page.getByText(/bride or groom/)).toBeVisible();
  await box.fill("groom");
  await box.press("Enter");
  await expect(page.getByText(/traditional Ashtakoota score/)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
  await settings.click();
  await privacy.click();
  page.once("dialog", d => d.dismiss());
  await page.getByRole("button", { name: "Delete conversation" }).click();
  await page.keyboard.press("Escape");
  await expect(answer).toBeVisible();

  await settings.click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.waitForURL(/\/login/);
  await page.getByPlaceholder(/email/i).fill(email);
  await page.getByPlaceholder(/password/i).fill(password);
  await page.locator("form").getByRole("button", { name: /sign in/i }).last().click();
  await expect(answer).toBeVisible();
  for (const path of ["dashboard", "matching", "muhurta", "coverage", "prashna", "varshaphala", "predictions"]) {
    await page.goto("/" + path);
    await expect(page).toHaveURL(/\/chat$/);
    await expect(answer).toBeVisible();
  }
  await settings.click();
  await privacy.click();
  page.once("dialog", d => d.accept());
  await page.getByRole("button", { name: "Delete conversation" }).click();
  await expect(page.getByText(/Namaste, E2E Tester/)).toBeVisible();
  await page.reload();
  await expect(page.getByText(/Namaste, E2E Tester/)).toBeVisible();
  await expect(answer).toHaveCount(0);

  // Privacy page reachable
  const res = await page.goto("/privacy");
  expect(res?.ok()).toBeTruthy();
  await expect(page.getByRole("heading").first()).toBeVisible();

  // Delete account via menu (confirm dialog)
  await page.goto("/chat");
  page.once("dialog", d => d.accept());
  await settings.click();
  await privacy.click();
  await page.getByRole("button", { name: /delete account/i }).click();
  await page.waitForURL(/\/login/);
  expect(browserErrors).toEqual([]);
});
