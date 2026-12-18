import { test, expect } from "@playwright/test";

test.beforeEach(async ({page}) => {
  await page.setViewportSize({width: 360, height: 760});
});

test("password recovery works end to end without a mail provider", async ({page, request}) => {
  const email = "backup" + Date.now() + "@example.com";
  const password = "Fictional-original";
  const next = "Fictional-new-pass";
  const auth = await request.post("/api/auth/register", {data: {
    email, password, display_name: "Fiction", terms_accepted:true, age_confirmed:true
  }});
  expect(auth.ok()).toBeTruthy();
  const old = (await auth.json()).access_token;
  await page.goto("/login");
  await page.evaluate(token => localStorage.setItem("jyotish_token", token), old);
  await page.goto("/chat");
  await page.getByRole("button",{name: "Account settings"}).click();
  await page.getByText("Privacy and data", {exact:true}).click();
  await page.getByRole("button",{name:"Password recovery code"}).click();
  const dialog = page.getByRole("dialog",{name:"Password recovery code"});
  await dialog.getByLabel("Current password").fill("Incorrect");
  await dialog.getByRole("button",{name:"Create recovery code"}).click();
  await expect(dialog.getByRole("alert")).toContainText("Check your current password");
  await dialog.getByLabel("Current password").fill(password);
  await dialog.getByRole("button",{name:"Create recovery code"}).click();
  const saved = await dialog.locator("code").innerText();
  expect(saved).toMatch(/^[A-F0-9]{4}(-[A-F0-9]{4}){7}$/);
  expect(await dialog.evaluate(el => el.scrollWidth<=el.clientWidth+1)).toBe(true);
  expect(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))).not.toContain(saved);
  await dialog.getByRole("button",{name:"Close"}).click();
  await expect(page.locator("dialog code")).toHaveCount(0);
  await page.getByRole("button",{name:"Sign out"}).click();
  await page.getByRole("link",{name:"Forgot password?"}).click();
  await expect(page.getByRole("status")).toContainText("Email reset is unavailable");
  await page.getByLabel("Email",{exact:true}).fill(email);
  await page.getByLabel("Saved recovery code").fill("incorrect");
  await page.getByLabel("New password").fill(next);
  await page.getByLabel("Confirm password").fill(password);
  await page.getByRole("button",{name:"Set password"}).click();
  await expect(page.locator("form").getByRole("alert")).toContainText("do not match");
  await page.getByLabel("Confirm password").fill(next);
  await page.getByRole("button",{name:"Set password"}).click();
  await expect(page.locator("form").getByRole("alert")).toContainText("Check your email");
  await page.getByLabel("Saved recovery code").fill(saved);
  await page.getByRole("button",{name:"Set password"}).click();
  await expect(page.getByRole("status")).toContainText("password has been updated");
  expect((await request.get("/api/auth/me", {headers:{authorization: "Bearer " + old}})).status()).toBe(401);
  await page.getByRole("link",{name:"Back to sign in"}).click();
  await page.getByLabel("Email",{exact:true}).fill(email);
  await page.getByLabel("Password",{exact:true}).fill(next);
  await page.getByRole("button",{name:"Sign in"}).last().click();
  await page.waitForURL("**/chat");
});

test("email link request, fragment reset and signed-in session removal", async ({page}) => {
  const email = "fiction@example.com";
  await page.route("**/api/health", r => r.fulfill({json:{features:{email:true}}}));
  await page.route("**/api/auth/forgot", r => {
    expect(r.request().postDataJSON()).toEqual({email});
    return r.fulfill({json:{ok:true}});
  });
  await page.goto("/login");
  await page.getByRole("link",{name:"Forgot password?"}).click();
  await expect(page.getByRole("heading",{name:"Reset your password"})).toBeVisible();
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button",{name:"Send reset link"}).click();
  await expect(page.getByRole("status")).toContainText("one hour");
  await page.getByRole("button",{name:"Use a saved recovery code"}).click();
  await expect(page.getByLabel("Saved recovery code")).toBeVisible();
  await page.getByRole("button",{name:"Get a link by email"}).click();
  await expect(page.getByLabel("Email")).toHaveValue(email);
  await page.evaluate(()=>localStorage.setItem("jyotish_token","old"));
  await page.route("**/api/auth/reset", r => {
    expect(r.request().postDataJSON()).toEqual({token:"fake-test-token",password:"test-new-pass"});
    return r.fulfill({json:{ok:true}});
  });
  await page.goto("/reset#token=fake-test-token");
  await expect(page).toHaveURL(/\/reset$/);
  await page.getByLabel("New password").fill("test-new-pass");
  await page.getByLabel("Confirm password").fill("test-new-pass");
  await page.getByRole("button",{name:"Set password"}).click();
  await expect(page.getByRole("status")).toContainText("password has been updated");
  expect(await page.evaluate(()=>localStorage.getItem("jyotish_token"))).toBeNull();
});

test("verification opens fragment and legacy query links once each",async ({page})=>{
  const tokens: string[] = [];
  await page.route("**/api/auth/verify", r => {
    tokens.push(r.request().postDataJSON().token);
    return r.fulfill({json:{ok:true}});
  });
  for (const url of ["/verify#token=test-1","/verify?token=test-2"]) {
    await page.goto(url);
    await expect(page.getByRole("status")).toContainText("Your email is verified");
    await expect(page).toHaveURL(/\/verify$/);
  }
  expect(tokens).toEqual(["test-1","test-2"]);
});
