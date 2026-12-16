import { test, expect } from "@playwright/test";

test("ratings, historical checks and outcomes stay separate on mobile", async ({ page, request }) => {
  const auth = await request.post("/api/auth/register", { data: {
    email: `checks-${Date.now()}@example.com`, password: "Test-123456789",
    terms_accepted: true, age_confirmed: true,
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
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto("/chat");
  const settings = page.getByRole("button", { name: "Account settings" });
  await settings.click();
  await page.getByText("Ask Jyotish", { exact: true }).click();
  await page.getByRole("button", { name: "Check past events" }).click();
  await page.getByRole("button", { name: "Send", exact: true }).click();
  const submit = page.getByRole("button", { name: "Save final responses" });
  await expect(submit).toBeVisible();
  for (const select of await page.getByRole("combobox").all()) await select.selectOption("miss");
  await submit.click();
  await expect(page.getByText("Responses saved")).toBeVisible();
  await page.getByRole("button", { name: "Needs work" }).last().click();
  await page.getByRole("button", { name: "Too generic" }).click();
  await expect(page.getByRole("button", { name: "Undo" })).toBeVisible();
  await page.reload();
  await expect(page.getByText("Responses saved")).toBeVisible();
  await expect(page.getByRole("button", { name: "Needs work", pressed: true })).toBeVisible();
  await settings.click();
  await page.getByText("Reading tools and history", { exact: true }).click();
  await page.getByText("Forecast outcomes").click();
  await expect(page.getByText(/0 hits.*0 misses/)).toBeVisible();
});
