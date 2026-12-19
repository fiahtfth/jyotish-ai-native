import { expect, test } from "@playwright/test";

test("timing review separates coverage and scored outcomes on a narrow display", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  await page.addInitScript(() => localStorage.setItem("jyotish_token", "fictional"));
  await page.route("**/api/admin/response-quality", r => r.fulfill({ json: { sample: 0, timed_sample: 0,
    turn_duration_ms: {}, attempts_by_purpose: {}, reported_tokens: {}, reasons: {}, charged_incomplete: 0 } }));
  await page.route("**/api/admin/forecast-coverage", r => r.fulfill({ json: {
    since: "2026-01-01", recorded_assessments: 14, recorded_decisions: {}, abstention_reasons: {}, outcome_counts: {},
    timing_review: { events: { marriage: { assessed: 14, issued: 6, eligible: 5, matured: 4, scored: 3, hits: 1, outside: 1 } },
      sources: { palm_and_numbers: { eligible: 3, matured: 2, scored: 0 } },
      screen_days: { days: 365, slow_sign: 150, dasha_period_angle: 4, micro: 0, incomplete: 1, independent: 0 },
      screen_assessments: { days: 1 } }
  }}));
  await page.goto("/admin/quality");
  await page.getByText("Load report").click();
  const tab = page.getByText("Timing by event and reading method");
  await tab.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText("6 windows issued in 14 registered assessments")).toBeVisible();
  await expect(page.getByText("1 within the window · 1 outside · 1 did not happen")).toBeVisible();
  await expect(page.getByText("Palmistry and numerology", { exact: true })).toBeVisible();
  await expect(page.getByText("Angle between period lords")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
});
