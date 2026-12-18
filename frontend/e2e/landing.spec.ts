import {test, expect, type Page} from "@playwright/test";
import path from "node:path";

const play = "https://play.google.com/store/apps/details?id=com.jyotishai.chat";
const host = "jyotish.kalkiera.in";

// Only talk to the local test server. Send the custom Host header on document
// requests without requiring public DNS or intercepting app API responses.
async function publicSite(page: Page) {
  await page.route("**/*", async route => {
    const request = route.request();
    if (new URL(request.url()).hostname !== "127.0.0.1" || request.method() === "DELETE")
      return route.abort();
    if (!request.isNavigationRequest()) return route.continue();
    const response = await page.request.get(request.url(), {headers:{host}, maxRedirects:0});
    await route.fulfill({response});
  });
}

async function expectAccessible(page: Page) {
  await page.addScriptTag({path:path.resolve("node_modules/axe-core/axe.min.js")});
  const issues = await page.evaluate(async () => {
    const axe = (window as unknown as {axe:typeof import("axe-core")}).axe;
    return (await axe.run()).violations.map(v=>v.id);
  });
  expect(issues).toEqual([]);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth)).toBe(true);
}

for (const width of [320, 390, 768, 1440]) {
  test("Play landing page, keyboard and accessibility at " + width, async ({page}) => {
    await publicSite(page);
    await page.setViewportSize({width, height:800});
    const requests: string[] = [];
    page.on("request", r => requests.push(r.url()));
    await page.goto("/");
    await expect.poll(()=>page.locator(".brand img").evaluate(image=>(image as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
    await expect(page.getByRole("heading",{level:1})).toContainText("Your personal Vedic astrologer.");
    const download = page.getByRole("link", {name:"Download on Google Play"});
    await expect(download).toHaveAttribute("href",play);
    await expect(download).toHaveAccessibleDescription(/Closed testing.*invited testers/);
    await expect(page.locator("form, button, a[href*='login'], a[href*='register'], a[href^='/chat']")).toHaveCount(0);
    await expect(page.locator("body")).not.toContainText(/sign in|log in|login|register|create account/i);
    await page.keyboard.press("Tab");
    if(width>704) await page.keyboard.press("Tab");
    await page.keyboard.press("Enter");
    await expect(download).toBeFocused();
    expect(requests.every(s => s.startsWith("http://127.0.0.1:") && !s.includes("/api/"))).toBe(true);
    await expectAccessible(page);
  });
}

test("only the custom homepage serves the public document", async ({request})=>{
  for (const url of ["/","/?from=store","/index.html","/index/"]) {
    const response = await request.get(url,{headers:{host:"JYOTISH.KALKIERA.IN:443"},maxRedirects:0});
    expect(response.status()).toBe(200);
    expect(await response.text()).toContain(play);
    expect(response.headers()["cache-control"]).toBe("no-store");
  }
  for (const origin of ["jyotish-ai-kr02.onrender.com", "jyotish.kalkiera.in.example.com"]) {
    const response = await request.get("/",{headers:{host:origin,"x-forwarded-host":host}});
    expect(await response.text()).not.toContain(play);
  }
  for (const url of ["/login","/login.html","/chat","/birth","/privacy","/delete-account","/terms","/forgot","/reset","/verify"]) {
    const custom = await request.get(url,{headers:{host},maxRedirects:0});
    expect(custom.status()).toBe(200);
    expect(await custom.text()).toBe(await (await request.get(url)).text());
  }
  for (const url of ["/api/auth/login","/api/auth/register","/api/auth/recover","/api/auth/verify","/api/auth/reset"]) {
    expect((await request.post(url,{headers:{host},data:{}})).status()).toBe(422);
  }
  expect((await request.get("/api/chat/history",{headers:{host}})).status()).toBe(401);
});

for (const javaScriptEnabled of [true, false]) {
  test("privacy and deletion stay public with JavaScript " + (javaScriptEnabled ? "on" : "off"), async ({browser,baseURL})=>{
    const page = await browser.newPage({baseURL,javaScriptEnabled,viewport:{width:320,height:760}});
    await publicSite(page);
    await page.addInitScript(()=>localStorage.setItem("jyotish_token","expired-test-token"));
    await page.goto("/");
    await page.getByRole("link",{name:"Privacy policy"}).click();
    for (const url of ["/privacy","/delete-account"]) {
      await expect(page).toHaveURL(new RegExp(url+"$"));
      await expect(page.locator("form, button, input, a[href='/login'], a[href='/register']")).toHaveCount(0);
      await expect(page.getByRole("heading",{level:1})).toBeVisible();
      if (javaScriptEnabled) await expectAccessible(page);
      if (url==="/privacy") await page.getByRole("link",{name:"Delete your account"}).click();
    }
    await expect(page.getByRole("link",{name:"cotkaks@gmail.com"})).toHaveAttribute("href",
      "mailto:cotkaks@gmail.com?subject=Delete%20my%20account");
    await expect(page.getByText(/From the email address you used to register/)).toBeVisible();
    await expect(page.getByRole("heading",{name:"Delete in the Android app"})).toBeVisible();
    await expect(page.locator("ol")).toContainText(/Account settings.*Privacy and data.*Delete account.*Confirm/);
    await expect(page.getByRole("link",{name:"Forgot password?"})).toHaveAttribute("href","/forgot");
    await page.getByRole("link",{name:"privacy policy"}).click();
    await expect(page).toHaveURL(/\/privacy$/);
    await page.getByRole("link",{name:"Back"}).click();
    await expect(page.getByRole("link",{name:"Download on Google Play"})).toHaveAttribute("href",play);
    await page.close();
  });
}

test("direct web access still supports registration, a saved session and sign-in", async ({page})=>{
  await publicSite(page);
  const email = "web"+Date.now()+"@example.com", password = "Fictional-web-login";
  await page.goto("/login");
  await page.getByRole("button",{name:"Create account"}).first().click();
  await page.getByLabel("Your name").fill("Fiction");
  await page.getByLabel("Email",{exact:true}).fill(email);
  await page.getByLabel("Password",{exact:true}).fill(password);
  await page.getByRole("checkbox",{name:/privacy policy/i}).check();
  await page.getByRole("checkbox",{name:/18 years/i}).check();
  await page.getByRole("button",{name:"Create account"}).last().click();
  await expect(page).toHaveURL(/\/chat$/);
  await page.goto("/");
  await expect(page.getByRole("link",{name:"Download on Google Play"})).toBeVisible();
  await page.goto("/chat");
  await expect(page.getByRole("button",{name:"Account settings"})).toBeVisible();
  await page.goto("/privacy");
  await expect(page.getByRole("button",{name:"Withdraw AI consent"})).toBeVisible();
  await page.goto("/delete-account");
  await expect(page.getByRole("button",{name:"Permanently delete my account"})).toBeVisible();
  await page.goto("/chat");
  await page.getByRole("button",{name:"Account settings"}).click();
  await page.getByRole("button",{name:"Sign out"}).click();
  await page.getByLabel("Email",{exact:true}).fill(email);
  await page.getByLabel("Password",{exact:true}).fill(password);
  await page.getByRole("button",{name:"Sign in"}).last().click();
  await expect(page).toHaveURL(/\/chat$/);
});

test("the Android WebView entry still opens the existing app", async ({page})=>{
  await page.addInitScript(()=>Object.assign(window,{Capacitor:{isNativePlatform:()=>true}}));
  await page.goto("/");
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole("link",{name:"Forgot password?"})).toBeVisible();
  await expect(page.getByRole("button",{name:"Create account"})).toBeVisible();
});
