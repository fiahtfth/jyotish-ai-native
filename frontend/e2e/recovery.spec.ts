import { test, expect } from "@playwright/test";

test("recovery explains disabled email on the direct route", async ({ page }) => {
  await page.route("**/api/health", route => route.fulfill({ json: { features: { email: false } } }));
  await page.goto("/forgot");
  await expect(page.getByRole("status")).toContainText("currently unavailable");
  await expect(page.locator('input[type="email"]')).toHaveCount(0);
});
