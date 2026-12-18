import { test, expect } from "@playwright/test";

const message = (id: number, role: string, content: string) => ({
  id, role, content, kind: "text", meta: {}, created_at: "2026-11-17T12:00:00",
});

test.beforeEach(async ({ page }, testInfo) => {
  if (!testInfo.title.startsWith("signup")) {
    await page.addInitScript(() => localStorage.setItem("jyotish_token", "test-token"));
  }
  await page.route("**/api/auth/me", route => route.fulfill({ json: {
    id: 1, email: "test@example.com", display_name: "Tester", has_profile: true,
    llm_consent: false, email_verified: true,
  } }));
});

test("the documented Android deletion steps reach confirmation and cancel safely", async ({ page }) => {
  const methods: string[] = [];
  // Never forward requests to a real account. Cancel before the API call.
  await page.route("**/api/auth/me", route => {
    methods.push(route.request().method());
    return route.request().method() === "GET" ? route.fallback() : route.abort();
  });
  await page.route("**/api/chat/history", route => route.fulfill({json:[]}));
  await page.goto("/chat");
  const settings = page.getByRole("button",{name:"Account settings"});
  await expect(settings).toHaveText("T");
  await settings.click();
  await page.getByText("Privacy and data",{exact:true}).click();
  const confirmation = page.waitForEvent("dialog");
  const click = page.getByRole("button",{name:"Delete account",exact:true}).click();
  const dialog = await confirmation;
  await dialog.dismiss();
  await click;
  expect(dialog.type()).toBe("confirm");
  expect(dialog.message()).toContain("Permanently delete your account");
  await expect(page).toHaveURL(/\/chat$/);
  expect(methods).toEqual(["GET"]);
});

test("shows a history failure and offers recovery", async ({ page }) => {
  await page.route("**/api/chat/history", route => route.fulfill({ status: 503, json: { detail: "Chat temporarily unavailable" } }));
  await page.goto("/chat");
  await expect(page.getByRole("alert").filter({ hasText: "Chat temporarily unavailable" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Reload conversation" })).toBeVisible();
  await expect(page.getByPlaceholder(/ask anything/i)).toBeDisabled();
});

test("a broken stream retries only on request with the same turn ID", async ({ page }) => {
  await page.route("**/api/chat/history", route => route.fulfill({ json: [message(1, "assistant", "Welcome")] }));
  const turnIds: string[] = [];
  let sendCalls = 0;
  await page.route("**/api/chat/stream", route => {
    turnIds.push(route.request().postDataJSON().turn_id);
    if (turnIds.length === 1) return route.abort("failed");
    return route.fulfill({ contentType: "text/event-stream", body:
      `data: ${JSON.stringify({ type: "done", messages: [message(2, "user", "Tell me about my Moon"), message(3, "assistant", "Saved reply")] })}

`,
    });
  });
  await page.route("**/api/chat/send", route => { sendCalls++; return route.fulfill({ json: [] }); });
  await page.goto("/chat");
  await expect(page.getByText("Welcome", { exact: true })).toBeVisible();
  await page.getByPlaceholder(/ask anything/i).fill("Tell me about my Moon");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  const retry = page.getByRole("button", { name: "Retry this question" });
  await expect(retry).toBeVisible();
  expect(turnIds).toHaveLength(1);
  expect(sendCalls).toBe(0);
  await retry.click();
  await expect(page.getByText("Saved reply", { exact: true })).toBeVisible();
  expect(turnIds).toHaveLength(2);
  expect(turnIds[0]).toBeTruthy();
  expect(turnIds[1]).toBe(turnIds[0]);
  await expect(page.getByText("Tell me about my Moon", { exact: true })).toHaveCount(1);
});

test("focus does not replace an active turn and final messages appear once", async ({ page }) => {
  let histories = 0;
  await page.route("**/api/chat/history", route => { histories++; return route.fulfill({ json: [message(1, "assistant", "Welcome")] }); });
  let release!: () => void;
  const ready = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/api/chat/stream", async route => {
    await ready;
    await route.fulfill({ contentType: "text/event-stream", body:
      `data: ${JSON.stringify({ type: "delta", text: "Your Moon" })}\n\n` +
      `data: ${JSON.stringify({ type: "done", messages: [message(2, "user", "My Moon?"), message(3, "assistant", "Your Moon is in Sagittarius.")] })}\n\n`,
    });
  });
  await page.goto("/chat");
  await expect(page.getByText("Welcome", { exact: true })).toBeVisible();
  await page.getByPlaceholder(/ask anything/i).fill("My Moon?");
  await page.keyboard.press("Enter");
  await expect(page.getByText("My Moon?", { exact: true })).toHaveCount(1);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  expect(histories).toBe(1);
  release();
  await expect(page.getByText("Your Moon is in Sagittarius.", { exact: true })).toBeVisible();
  await expect(page.getByText("My Moon?", { exact: true })).toHaveCount(1);
});

test("existing accounts accept service terms once, without an AI toggle", async ({ page }) => {
  await page.route("**/api/auth/me", route => route.fulfill({ json: {
    id: 1, email: "test@example.com", display_name: "Tester", has_profile: true,
    llm_consent: false, email_verified: true, ai_terms_required: true, terms_version: null,
  } }));
  await page.route("**/api/chat/history", route => route.fulfill({ json: [message(1, "assistant", "Welcome")] }));
  let accepted = false;
  await page.route("**/api/auth/terms", route => {
    accepted = route.request().postDataJSON().terms_accepted === true;
    return route.fulfill({ json: { llm_consent: true, ai_terms_required: false, terms_version: "2026-11-17" } });
  });
  await page.goto("/chat");
  const panel = page.getByRole("region", { name: "Updated service terms" });
  await expect(panel).toBeVisible();
  await expect(page.getByPlaceholder(/ask anything/i)).toBeDisabled();
  await expect(panel.getByRole("button", { name: "Accept and continue" })).toBeDisabled();
  await panel.getByRole("checkbox", { name: /terms and conditions/i }).check();
  await panel.getByRole("button", { name: "Accept and continue" }).click();
  await expect(panel).toHaveCount(0);
  expect(accepted).toBe(true);
  await expect(page.getByPlaceholder(/ask anything/i)).toBeEnabled();
  await page.getByRole("button", { name: "Account settings" }).click();
  await page.getByText("Privacy and data", { exact: true }).click();
  await expect(page.getByRole("button", { name: /external AI/i })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "terms and conditions", exact: true })).toBeVisible();
});

test("signup includes AI processing in one required terms agreement", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "Create account", exact: true }).first().click();
  await expect(page.getByRole("checkbox")).toHaveCount(2);
  await expect(page.getByText(/recent messages and relevant details remembered/i)).toBeVisible();
  await expect(page.getByRole("checkbox", { name: /18 years/i })).toBeVisible();
  await expect(page.getByRole("link", { name: "terms and conditions" })).toHaveAttribute("href", "/terms");
  await expect(page.locator("form").getByRole("button", { name: "Create account", exact: true }).last()).toBeDisabled();
});

test("chat keeps forecast cards and action buttons out of the consultation", async ({ page }) => {
  await page.route("**/api/chat/history", route => route.fulfill({ json: [{
    ...message(1, "assistant", "We can talk about work."),
    meta: { card: { topic: "Career", verdict: "mixed", confidence: "low", why: [] },
      followup: { options: ["It happened"] } },
  }] }));
  await page.goto("/chat");
  await expect(page.getByText("We can talk about work.")).toBeVisible();
  await expect(page.getByText(/Reading details|Second opinion|It happened|Low confidence/)).toHaveCount(0);
  await expect(page.getByText(/Namaste/)).toHaveCount(0);
});

test("chat hides rule-agreement footers while preserving the reading", async ({ page }) => {
  await page.route("**/api/chat/history", route => route.fulfill({ json: [{
    ...message(1, "assistant", "Your chart highlights professional responsibilities."),
    meta: { analysis: { convergence: "2/4 Mixed or limited rule agreement" } },
  }] }));
  await page.goto("/chat");
  await expect(page.getByText("Your chart highlights professional responsibilities.", { exact: true })).toBeVisible();
  await expect(page.getByText("2/4 Mixed or limited rule agreement", { exact: true })).toHaveCount(0);
});


for (const width of [320, 390, 1024]) {
  test(`long chat replies wrap without horizontal overflow at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    const paragraph = "Donate half a kilogram of black lentils to a senior citizen home or to the poor on Saturday whenever possible.";
    const text = "1. Saturn\n" + paragraph.replaceAll(" ", "\u00a0") + "\n\n2. Rahu\n" + "OmRaamRaaHumHreemShreemNamah".repeat(12) + "\n" + paragraph;
    await page.route("**/api/chat/history", route => route.fulfill({ json: [
      message(1, "assistant", text), message(2, "user", "https://example.com/" + "long-path".repeat(40)),
      { ...message(3, "assistant", text), kind: "options", meta: { options: ["Yes", "No"] } },
    ] }));
    await page.goto("/chat");
    const bubbles = page.locator(".chat-message");
    await expect(bubbles).toHaveCount(3);
    for (const bubble of await bubbles.all()) {
      const size = await bubble.evaluate(node => {
        const box = node.getBoundingClientRect();
        return { client: node.clientWidth, scroll: node.scrollWidth, left: box.left, right: box.right };
      });
      expect(size.scroll).toBeLessThanOrEqual(size.client + 1);
      expect(size.left).toBeGreaterThanOrEqual(0);
      expect(size.right).toBeLessThanOrEqual(width);
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await expect(bubbles.first()).toHaveText(text);
  });
}

test("forecast evidence tables fit a mobile chat bubble", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  const columns = ["Point", "D1", "D2", "D6", "D7", "D9", "D10", "D12", "D24", "D60"];
  const tables = [{ title: "Lahiri positions", columns, rows: [columns.map(() => "Sagittarius 20.0010°")] }];
  const analysis = { decision: { event: { event_type: "promotion" } }, classical: { tables, note: "Sampled on one date." } };
  // calculations stay internal: evidence only renders when the backend marked
  // the turn as an explicit detail request (meta.expanded)
  const expanded = { ...message(5, "assistant", "Career reading"), meta: { analysis, expanded: true } };
  const plain = { ...message(6, "assistant", "Career reading"), meta: { analysis } };
  await page.route("**/api/chat/history", route => route.fulfill({ json: [expanded, plain] }));
  await page.goto("/chat");
  await expect(page.getByRole("table", { name: "Lahiri positions" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
  await expect(page.getByRole("table")).toHaveCount(1);
});


test("career evidence is available only for an explicit detail request", async ({ page }) => {
  await page.route("**/api/chat/history", route => route.fulfill({
    json: [{
      ...message(1, "assistant", "BI analyst is the strongest fit from your shortlist."),
      meta: {
        expanded: true,
        career_result: {
          leader: "BI analyst",
          roles: [{ title: "BI analyst", code: "15-2051.01", matched: ["SQL"], preferred: [],
            blockers: [], unknown: [] }],
        },
        career_sources: { attribution: "Adapted from the O*NET® database", database: "https://www.onetcenter.org/database.html" },
      },
    }],
  }));
  await page.goto("/chat");
  await expect(page.getByText("BI analyst is the strongest fit from your shortlist.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Occupation profile" })).toBeHidden();
  await page.getByText("Career comparison evidence").click();
  await expect(page.getByText("Experience mentioned · SQL")).toBeVisible();
  await expect(page.getByRole("link", { name: "Occupation profile" })).toHaveAttribute("href", /15-2051\.01$/);
});

test("birth setup checks dates and supports an unknown time before saving", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 670 });
  let saved: Record<string, unknown> | undefined;
  await page.route("**/api/auth/me", route => route.fulfill({ json: {
    id: 1, email: "test@example.com", display_name: "Tester", has_profile: !!saved, email_verified: true,
  } }));
  await page.route("**/api/geo/search?*", route => route.fulfill({ json: [
    { name: "Pune", state: "Maharashtra", country: "India", latitude: 18.52, longitude: 73.85 },
  ] }));
  await page.route("**/api/profiles", route => {
    saved = route.request().postDataJSON();
    return route.fulfill({ json: { ...saved, offset_source: "tzdb" } });
  });
  await page.route("**/api/chat/history", route => route.fulfill({ json: [] }));
  await page.goto("/chat");
  const next = page.getByRole("button", { name: "Continue", exact: true });
  await page.getByPlaceholder(/day/i).fill("31");
  await page.locator("select").selectOption("2");
  await page.getByPlaceholder(/year/i).fill("1990");
  await next.click();
  await expect(page.getByRole("alert").filter({ hasText: /check the birth date/i })).toBeVisible();
  await page.getByPlaceholder(/day/i).fill("12");
  await next.click();
  await page.locator("select").selectOption("unknown");
  await expect(page.getByLabel(/hour/i)).toHaveCount(0);
  await next.click();
  await page.getByPlaceholder(/birth place/i).fill("Pune");
  await page.getByRole("button", { name: /^Pune/ }).click();
  await page.getByRole("button", { name: "Edit Time is unknown" }).click();
  await next.click();
  await next.click();
  expect(saved).toBeUndefined();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await page.getByRole("button", { name: "Save and continue" }).click();
  await expect(page.getByPlaceholder(/ask anything/i)).toBeVisible();
  expect(saved).toMatchObject({ birth_time_precision: "unknown", day: 12, month: 2, place_name: "Pune" });
});

test("admin reviews a credit gift and can retry a lost receipt without a second grant", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  await page.route("**/api/chat/history", route => route.fulfill({ json: [] }));
  await page.goto("/chat");
  const settings = page.getByRole("button", { name: "Account settings" });
  await settings.click();
  await expect(page.getByText("Gift credits", { exact: true })).toHaveCount(0);
  await page.route("**/api/auth/me", route => route.fulfill({ json: {
    id: 1, email: "test@example.com", display_name: "Tester", has_profile: true,
    email_verified: true, is_admin: true, credits_remaining: 30, question_cost: 10,
  } }));
  const recipient = { email: "recipient@example.com", recipient_id: 2, display_name: "Asha", amount: 50 };
  await page.route("**/api/admin/credits/preview", route => route.fulfill({ json: recipient }));
  const sends: string[] = [];
  await page.route("**/api/admin/credits/gift", route => {
    sends.push(route.request().postDataJSON().request_id);
    if (sends.length === 1) return route.abort("failed");
    return route.fulfill({ json: { ...recipient, receipt: 42 } });
  });
  await page.reload();
  await settings.click();
  await page.getByText("Credits and coupons", { exact: true }).click();
  await page.getByText("Gift credits", { exact: true }).click();
  await page.getByLabel(/registered email/).fill(recipient.email);
  await page.getByLabel(/Credits to gift/).fill("50");
  await page.getByRole("button", { name: "Review gift" }).click();
  await expect(page.getByText("Asha")).toBeVisible();
  await expect(page.getByText(recipient.email, { exact: true })).toBeVisible();
  expect(sends).toHaveLength(0);
  await page.getByRole("button", { name: "Confirm gift" }).click();
  await page.getByRole("button", { name: "Retry same gift" }).click();
  await expect(page.getByText("Receipt #42")).toBeVisible();
  expect(sends[0]).toBeTruthy();
  expect(sends[1]).toEqual(sends[0]);
  await expect(page.getByText("30 credits left today")).toBeVisible();
});

test("a non-admin can apply a gift coupon from settings", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 700 });
  await page.route("**/api/chat/history", route => route.fulfill({ json: [] }));
  await page.route("**/api/credits/redeem", route => {
    expect(route.request().postDataJSON()).toEqual({ code: "TEST-ONLY" });
    return route.fulfill({ json: { amount: 100, credits_remaining: 130, carryover_credits: 100, already_redeemed: false } });
  });
  await page.goto("/chat");
  await page.getByRole("button", { name: "Account settings" }).click();
  await page.getByText("Credits and coupons", { exact: true }).click();
  await page.getByText("Redeem coupon", { exact: true }).click();
  await page.getByLabel("Coupon code").fill("TEST-ONLY");
  await page.getByRole("button", { name: "Redeem credits" }).click();
  await expect(page.getByText("100 credits added to your account.")).toBeVisible();
  await expect(page.getByText("130 credits left today")).toBeVisible();
  await expect(page.getByLabel("Coupon code")).toHaveValue("");
});

test("choosing a reading prompt creates an editable draft only", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 });
  await page.route("**/api/chat/history", route => route.fulfill({ json: [] }));
  const submissions: string[] = [];
  await page.route(/\/api\/chat\/(stream|send)/, route => {
    submissions.push(route.request().url());
    return route.abort();
  });
  await page.goto("/chat");
  const question = "What are my career strengths?";
  await page.getByRole("button", { name: question }).click();
  const box = page.getByPlaceholder(/ask anything/i);
  await expect(box).toBeFocused();
  await expect(box).toHaveValue(question);
  await box.fill("How can I use my strengths?");
  await expect(page.getByRole("button", { name: question })).toHaveCount(0);
  expect(submissions).toEqual([]);
});

test("adult can opt into the private study and check in from chat for free", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await page.route("**/api/auth/me", route => route.fulfill({ json: {
    id: 1, email: "test@example.com", display_name: "Tester", has_profile: true, active_profile_id: 7,
    profiles: [{ id: 7, relation: "self", display_name: "Tester" }], llm_consent: true, email_verified: true,
  } }));
  await page.route("**/api/chat/history**", route => route.fulfill({ json: [message(1, "assistant", "Welcome")] }));
  let joined = false, completed = false, turns = 0;
  await page.route("**/api/chat/stream", route => { turns++; return route.abort(); });
  await page.route("**/api/offer-study/7", route => {
    const req = route.request();
    if (req.method() === "POST") {
      expect(req.postDataJSON()).toEqual({ consent: true, stage: "applying" });
      joined = true;
    }
    if (req.method() === "PUT") {
      expect(req.postDataJSON()).toEqual({ outcome: "happened", event_date: "2027-02-02" });
      completed = true;
    }
    return route.fulfill({ json: { eligible: true, enrolled: joined, due: joined && !completed,
      start: "2027-01-01", end: "2027-03-31", completed, followups: false } });
  });
  await page.goto("/chat");
  await page.getByRole("button", { name: "Account settings" }).click();
  await page.getByText("Preferences", { exact: true }).click();
  await page.getByText("Job offer study · Optional").click();
  const join = page.getByRole("button", { name: "Join for free" });
  await expect(join).toBeDisabled();
  await page.getByLabel("Current stage").selectOption("applying");
  await page.getByLabel(/18 or older/).check();
  await join.click();
  await expect(page.getByText("Withdraw and delete study data")).toBeVisible();
  await page.reload();
  await page.getByLabel("First offer date if yes").fill("2027-02-02");
  await page.getByRole("button", { name: "Save date" }).click();
  await expect(page.getByText(/Free check-in/)).toHaveCount(0);
  expect(completed).toBeTruthy();
  expect(turns).toBe(0);
});

test("study retry and return from background refresh one due prompt without reloading chat", async ({ page }) => {
  await page.route("**/api/auth/me", route => route.fulfill({ json: {
    id: 1, email: "test@example.com", display_name: "Tester", has_profile: true, active_profile_id: 7,
    profiles: [{ id: 7, relation: "self", display_name: "Tester" }], llm_consent: true, email_verified: true,
  } }));
  await page.route("**/api/chat/history**", route => route.fulfill({ json: [message(1, "assistant", "Welcome")] }));
  let offline = true, due = false;
  await page.route("**/api/offer-study/7", route => offline ? route.abort() : route.fulfill({ json: {
    eligible: true, enrolled: true, due, completed: false, followups: false, start: "2027-01-01", end: "2027-03-31",
  } }));
  await page.goto("/chat");
  await page.getByRole("button", { name: "Account settings" }).click();
  await page.getByText("Preferences", { exact: true }).click();
  await expect(page.getByText(/Couldn’t load follow-ups/)).toBeVisible();
  offline = false;
  await page.getByRole("button", { name: "Retry", exact: true }).click();
  await expect(page.getByText("Job offer study · Optional")).toBeVisible();
  await page.keyboard.press("Escape");
  const box = page.getByPlaceholder(/ask anything/i);
  await box.fill("My unsent draft");
  await expect(page.getByText(/Free check-in/)).toHaveCount(0);
  due = true;
  await page.evaluate(() => {
    window.dispatchEvent(new Event("online"));
    window.dispatchEvent(new Event("focus"));
    window.dispatchEvent(new Event("pageshow"));
  });
  await expect(page.getByText(/Free check-in/)).toHaveCount(1);
  await expect(box).toHaveValue("My unsent draft");
});
