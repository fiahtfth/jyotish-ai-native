import { expect, test } from "@playwright/test";

const costs = {question:10,palm:20,numerology:20,combined:30,compatibility:30};
const pack = {sku:"jyotish_100",name:"Starter",credits:100,bonus:0,active:true};
const empty = {gross:0,refunds:0,buyers:0,sales:0,reads:0,inputs:0,outputs:0,active:0,paying:0,unmetered:0,free_inputs:0,free_outputs:0};

test.beforeEach(async ({page})=>{
  await page.setViewportSize({width:360,height:780});
  await page.addInitScript(()=>localStorage.setItem("jyotish_token","dummy"));
  await page.route("**/api/auth/me",r=>r.fulfill({json:{
    id:4,email:"fiction@example.com",display_name:"Asha",has_profile:true,active_profile_id:12,profiles:[],
    email_verified:true,credits_remaining:50,question_cost:10,reading_costs:costs,pricing_version:1,
    llm_consent:true,ai_terms_required:false
  }}));
  await page.route("**/api/chat/history**",r=>r.fulfill({json:[]}));
});

for (const scenario of ["web","ok","wrong-price","cancel"]) {
  test("mobile credit sheet · "+scenario,async ({page})=>{
    let verified = 0;
    let cancelled = 0;
    if (scenario !== "web") await page.addInitScript(scenario=>{
      Object.assign(window,{Capacitor:{
        isNativePlatform:()=>true,
        isPluginAvailable:(name:string)=>name==="PlayCredits",
        nativePromise:async (_plugin:string,method:string,options:{intent:string})=>{
          if (method==="restore") return {purchases:[]};
          if (method==="products") return {products:[{sku:"jyotish_100",micros:scenario==="wrong-price"?49000000:50000000,price:"₹50"}]};
          return scenario==="cancel"?{cancelled:true}:{purchases:[{intent:options.intent,token:"mock-order"}]};
        }
      }});
    },scenario);
    await page.route("**/api/billing/wallet",r=>r.fulfill({json:{
      version:1,account:"fake",daily:50,mode:"live",costs,history:[],orders:[],
      balance:{total:50+verified*100,purchased:verified*100,free:50,promo:0,test:0,paused:false},
      packs:[{...pack,paise:5000}]
    }}));
    await page.route("**/api/billing/intent",r=>{
      expect(r.request().postDataJSON()).toEqual({sku:pack.sku,version:1});
      return r.fulfill({json:{sku:pack.sku,account:"fake",intent:"abc",paise:5000,mode:"live"}});
    });
    await page.route("**/api/billing/verify",r=>{
      expect(r.request().postDataJSON()).toEqual({intent:"abc",token:"mock-order"});
      verified++;
      return r.fulfill({json:{status:"completed",granted:"2026-12-15T12:00:00"}});
    });
    await page.route("**/api/billing/abandon",r=>{cancelled++; return r.fulfill({json:{ok:true}});});
    await page.goto("/chat");
    await page.getByRole("button",{name:"Account settings"}).click();
    await page.getByText("Credits and coupons",{exact:true}).click();
    await page.getByRole("button",{name:"View credits and activity"}).click();
    const wallet=page.getByRole("dialog",{name:"Your credits"});
    await expect(wallet.getByText("5 standard readings available")).toBeVisible();
    await wallet.getByText("Reading prices").click();
    await expect(wallet.getByText("Palm rescan")).toBeVisible();
    expect(await wallet.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);
    const buy=wallet.getByRole("button",{name:/Starter/});
    if (scenario==="wrong-price" || scenario==="web") {
      await expect(buy).toHaveCount(0);
    } else {
      if (process.env.BILLING_PREVIEW && scenario==="ok") {
        await wallet.getByText("Reading prices").click();
        await page.screenshot({path:process.env.BILLING_PREVIEW+"/wallet.png"});
      }
      await buy.click();
      if(scenario==="ok") await expect(wallet.getByText("15 standard readings available")).toBeVisible();
      else await expect(wallet.getByText("Purchase cancelled.")).toBeVisible();
    }
    expect(cancelled).toBe(scenario==="cancel"?1:0);
    expect(verified).toBe(scenario==="ok"?1:0);
  });
}

for (const scenario of ["test", "changed-to-live", "cancel-warning", "ineligible"]) {
  test("Alpha checkout · " + scenario, async ({page})=>{
    let buys = 0, intents = 0, verified = 0;
    await page.exposeFunction("recordTestPurchase", () => { buys++; });
    await page.addInitScript(() => Object.assign(window, {Capacitor:{
      isNativePlatform:()=>true,
      isPluginAvailable:(name:string)=>name==="PlayCredits",
      nativePromise:async (_:string, method:string)=>{
        if (method === "restore") return {purchases:[]};
        if (method === "products") return {products:[{sku:"jyotish_100",micros:50000000,price:"₹50"}]};
        await (window as unknown as {recordTestPurchase:()=>Promise<void>}).recordTestPurchase();
        return {purchases:[{intent:"test-intent",token:"dummy-google-token"}]};
      }
    }}));
    await page.route("**/api/billing/wallet",r=>r.fulfill({json:{
      version:1,account:"fake",daily:50,mode:scenario==="ineligible"?"off":"test",costs,history:[],orders:[],
      balance:{total:50+verified*100,purchased:0,free:50,promo:0,test:verified*100,paused:false},
      packs:scenario==="ineligible"?[]:[{...pack,paise:5000}]
    }}));
    await page.route("**/api/billing/intent",r=>{
      intents++;
      return r.fulfill({json:{sku:pack.sku,account:"fake",intent:"test-intent",paise:5000,
        mode:scenario==="changed-to-live"?"live":"test"}});
    });
    await page.route("**/api/billing/verify",r=>{
      verified++;
      return r.fulfill({json:{mode:"test",status:"completed",granted:"2026-12-17T12:00:00"}});
    });
    await page.route("**/api/billing/abandon",r=>r.fulfill({json:{ok:true}}));
    await page.goto("/chat");
    await page.getByRole("button",{name:"Account settings"}).click();
    await page.getByText("Credits and coupons",{exact:true}).click();
    await page.getByRole("button",{name:"View credits and activity"}).click();
    const wallet=page.getByRole("dialog",{name:"Your credits"});
    await expect(wallet.getByText("5 standard readings available")).toBeVisible();
    const button=wallet.getByRole("button",{name:/Starter/});
    if(scenario==="ineligible"){
      await expect(button).toHaveCount(0);
      await expect(wallet.getByRole("checkbox")).toHaveCount(0);
      return;
    }
    await expect(button).toBeDisabled();
    const check=wallet.getByRole("checkbox",{name:/fiction@example.com/});
    await check.check();
    page.once("dialog",async d=>{
      expect(d.message()).toContain("test card");
      expect(d.message()).toContain("fiction@example.com");
      if(scenario==="cancel-warning") await d.dismiss();
      else await d.accept();
    });
    await button.click();
    if (scenario==="test") {
      await expect(wallet.getByText("Test credits added. No money charged.")).toBeVisible();
      await expect(wallet.getByText("15 standard readings available")).toBeVisible();
      await expect(check).not.toBeChecked();
    } else if (scenario==="changed-to-live") {
      await expect(wallet.getByRole("status")).toContainText("Couldn’t confirm");
    }
    expect(intents).toBe(scenario==="cancel-warning"?0:1);
    expect(buys).toBe(scenario==="test"?1:0);
    expect(verified).toBe(buys);
  });
}

test("billing owner unlock, review credits and publish with checkout off",async({page})=>{
  let version=0;
  let config={unit_paise:50,daily:50,welcome:0,mode:"off",costs,packs:[pack],fee_percent:15,
    input_inr_million:0,output_inr_million:0,hosting_inr:0};
  await page.route("**/api/billing/admin/**",r=>{
    const path=r.request().url().split("/").pop();
    if (path==="unlock") return r.fulfill({json:{session:"mock-auth",expires:Math.ceil(Date.now()/1000)+600}});
    expect(r.request().headers()["x-billing-session"]).toBe("mock-auth");
    if (path==="publish") {
      config=r.request().postDataJSON().config;
      version++;
      return r.fulfill({json:{version}});
    }
    if (path==="account") return r.fulfill({json:{email:"fiction@example.com",id:4,balance:{total:50,free:50,promo:0,purchased:0,test:0,paused:false},orders:[],history:[]}});
    return r.fulfill({json:{config,version,server:"off",connected:false,suggested:costs,
      accounts:10,outstanding:0,today:empty,month:empty,previous:empty,lifetime:empty,orders:[],issues:[],versions:[],audit:[],coupons:[]}});
  });
  await page.goto("/admin/billing");
  await page.getByLabel("Authenticator code").fill("123456");
  await page.getByRole("button",{name:"Unlock dashboard"}).click();
  await page.getByRole("button",{name:"Pricing"}).click();
  await expect(page.getByText("Paise per credit")).toBeVisible();
  await page.getByLabel("Paise per credit").fill("65");
  await expect(page.getByText(/1 credit = ₹0.65/)).toBeVisible();
  expect(await page.evaluate(()=>document.body.scrollWidth<=innerWidth+1)).toBe(true);
  if(process.env.BILLING_PREVIEW) {
    await page.setViewportSize({width:1220,height:940});
    await page.screenshot({path:process.env.BILLING_PREVIEW+"/dashboard.png"});
  }
  await page.getByLabel("Reason for the audit log").fill("Verify paise adjustment");
  await page.getByLabel("Type APPLY").fill("APPLY");
  page.once("dialog",d=>d.accept());
  await page.getByRole("button",{name:"Apply version 1"}).click();
  await expect(page.getByText("Pricing saved.")).toBeVisible();
  expect(config.unit_paise).toBe(65);
  expect(config.mode).toBe("off");
  await page.getByRole("button",{name:"Accounts"}).click();
  await page.getByLabel("Registered email").fill("fiction@example.com");
  await page.getByRole("button",{name:"Find account"}).click();
  await expect(page.getByText("fiction@example.com · #4")).toBeVisible();
  await page.getByRole("button",{name:"Lock",exact:true}).click();
  await expect(page.getByLabel("Authenticator code")).toBeVisible();
  expect(await page.evaluate(()=>JSON.stringify(localStorage))).not.toContain("mock-auth");
});
