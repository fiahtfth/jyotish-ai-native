"use client";
import { useEffect, useEffectEvent, useImperativeHandle, useRef, useState, type Ref } from "react";
import { useI18n } from "@/lib/i18n";
import { bill, inr, when, type Order, type Wallet } from "@/lib/billing";
import { playAvailable, playCall } from "@/lib/native";
import { errMsg } from "@/lib/api";
import "./credits.css";

type Proof = { token: string; intent: string };
type Purchase = { cancelled?: boolean; purchases?: Proof[] };
type Product = { sku: string; micros: number; price: string };
type Intent = { account: string; intent: string; sku: string; paise: number; mode: string };
export type WalletControl = { open: () => void };

export default function CreditWallet({ ref, email, onChange }: {
  ref: Ref<WalletControl>; email: string; onChange: (wallet: Wallet) => void;
}) {
  const { lang } = useI18n();
  const say = (en: string, hi: string, mixed = en) => lang === "hi" ? hi : lang === "hinglish" ? mixed : en;
  const dialog = useRef<HTMLDialogElement>(null);
  const [data, setData] = useState<Wallet>();
  const [products, setProducts] = useState<Product[]>([]);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const processing = useRef(false);
  const recovery = useRef(false);
  const [refresh, setRefresh] = useState(false);
  const [testAccount, setTestAccount] = useState(false);

  async function update() {
    const wallet = await bill<Wallet>("wallet");
    setData(wallet);
    onChange(wallet);
    return wallet;
  }

  async function confirmProofs(result: Purchase) {
    let status = "";
    for (const proof of result.purchases ?? []) {
      const order = await bill<Order>("verify", proof);
      if (order.status === "pending") status = say("Payment pending. Google Play will confirm it.", "भुगतान की पुष्टि बाकी है।");
      else if (order.status === "review") status = say("Payment needs review. Keep your Play receipt and contact support before retrying.", "जाँच ज़रूरी है। रसीद रखें और दोबारा भुगतान से पहले सहायता लें।");
      else if (order.granted && !order.refunded) status = order.mode === "test"
        ? say("Test credits added. No money charged.", "टेस्ट क्रेडिट जुड़ गए हैं। कोई पैसा नहीं कटा।", "Test credits mil gaye. Koi paise nahi kate.")
        : say("Payment confirmed. Your balance is updated.", "भुगतान सफल है। क्रेडिट जुड़ गए हैं।", "Payment confirm ho gaya. Credits jud gaye hain.");
    }
    if (result.purchases?.length) await update();
    if (status) setNotice(status);
  }

  async function recover() {
    if (processing.current || recovery.current || !playAvailable()) return;
    recovery.current = true;
    try {
      const wallet = await update();
      const result = await playCall<Purchase>("restore", { account: wallet.account });
      await confirmProofs(result);
    } catch {
      // Browsers and installations from other stores have no Play checkout.
      if (dialog.current?.open) setRefresh(true);
    } finally { recovery.current = false; }
  }
  const resume = useEffectEvent(() => { if (!document.hidden) void recover(); });
  useEffect(() => {
    const sync = () => resume();
    sync();
    document.addEventListener("visibilitychange", sync);
    window.addEventListener("jyotishPlayUpdate", sync);
    return () => {
      document.removeEventListener("visibilitychange", sync);
      window.removeEventListener("jyotishPlayUpdate", sync);
    };
  }, []);

  async function open() {
    if (!dialog.current?.open) dialog.current?.showModal();
    if (processing.current) return;
    setBusy(true);
    setProducts([]);
    setTestAccount(false);
    setNotice("");
    setRefresh(false);
    try {
      const wallet = await update();
      if (playAvailable() && wallet.packs.length) {
        const result = await playCall<{products: Product[]}>("products", {skus: wallet.packs.map(p => p.sku)});
        setProducts(result.products);
        setRefresh(!result.products.some(p => wallet.packs.some(o => o.sku === p.sku && o.paise * 10000 === p.micros)));
      }
    } catch (error) {
      setRefresh(true);
      setNotice(errMsg(error));
    } finally { setBusy(false); }
  }
  useImperativeHandle(ref, () => ({open}));

  async function buy(sku: string) {
    if (!data || processing.current || busy || data.mode === "off") return;
    if (data.mode === "test" && (!testAccount || !confirm(say(
      "Continue only if Google Play shows a test purchase for " + email + ". Use a test card only. Cancel if a real card, UPI or another account appears.",
      "Google Play पर " + email + " के लिए टेस्ट खरीद दिखे तभी आगे बढ़ें। सिर्फ़ टेस्ट कार्ड चुनें। असली कार्ड, UPI या कोई दूसरा खाता दिखे तो रद्द करें।",
      email + " se sirf Google Play test card use karein. Real card, UPI ya doosra account dikhe toh cancel karein.")))) return;
    setTestAccount(false);
    processing.current = true;
    setNotice("");
    setBusy(true);
    let order: Intent | undefined;
    let received = false;
    try {
      order = await bill<Intent>("intent", { sku, version: data.version });
      if (order.mode !== data.mode || order.account !== data.account || order.sku !== sku ||
          order.paise !== data.packs.find(pack => pack.sku === sku)?.paise) throw new Error("Checkout changed");
      const result = await playCall<Purchase>("buy", { ...order });
      if (result.cancelled) {
        await bill("abandon", {intent: order.intent, status: "cancelled"});
        setNotice(say("Purchase cancelled.", "खरीद रद्द हुई।"));
      } else {
        received = true;
        if (!result.purchases?.length) throw new Error("Pending");
        await confirmProofs(result);
      }
    } catch (error) {
      if (order && !received) void bill("abandon", {intent: order.intent, status: "failed"}).catch(() => {});
      setNotice(order ? say("Couldn’t confirm this purchase yet. Check purchases before trying again.",
        "खरीद की पुष्टि नहीं हुई। दोबारा भुगतान करने से पहले जाँचें।") : errMsg(error));
      setRefresh(true);
    } finally {
      setBusy(false);
      processing.current = false;
    }
  }

  const b = data?.balance;
  const labels: Record<string, string> = {
    free: say("Daily", "दैनिक"), promo: say("Gifts", "उपहार"), purchased: say("Purchased", "खरीदे हुए"),
    test: say("Test", "टेस्ट"), question: say("Chat reading", "चैट रीडिंग"), palm: say("Palm rescan", "दोबारा हस्तरेखा"),
    numerology: say("Detailed numerology report", "विस्तृत अंक ज्योतिष रिपोर्ट"),
    combined: say("Combined reading", "संयुक्त रीडिंग"), compatibility: say("Palm compatibility", "हस्तरेखा मिलान"),
    gift: say("Coupon or gift", "कूपन या उपहार"), free_expire: say("Daily reset", "दैनिक रीसेट"),
    purchase: say("Purchase", "खरीद"), question_charge: say("Reading", "रीडिंग"),
    daily_grant: say("Daily credits", "दैनिक क्रेडिट"), welcome: say("Welcome", "स्वागत"),
    adjustment: say("Adjustment", "बदलाव"), refund: say("Refund", "रिफ़ंड")
  };
  return <dialog ref={dialog} className="credit-wallet" aria-labelledby="wallet-heading">
    <header><h2 id="wallet-heading">{say("Your credits", "आपके क्रेडिट", "Aapke credits")}</h2>
      <button type="button" onClick={() => dialog.current?.close()} aria-label={say("Close credits", "बंद करें")}>×</button></header>
    <div className="wallet-body" aria-busy={busy}>
      {data && b && <>
        <div className="wallet-total"><strong>{b.total}</strong> {say("credits", "क्रेडिट")}
          <p>{Math.floor(b.total / data.costs.question)} {say("standard readings available", "सामान्य रीडिंग उपलब्ध")}</p>
          <div>{(["free", "promo", "purchased", "test"] as const).map(key =>
            (key !== "test" || b.test > 0) && <span key={key}>{labels[key]} <b>{b[key]}</b></span>)}</div>
        </div>
        <p>{say("Daily credits are used first and reset at 5:30 am IST. Gifts and purchased credits never expire.",
          "दैनिक क्रेडिट पहले खर्च होते हैं और भारतीय समय के अनुसार सुबह 5:30 बजे फिर मिलते हैं। उपहार और खरीदे हुए क्रेडिट की अवधि समाप्त नहीं होती।",
          "Daily credits pehle use honge aur subah 5:30 IST par reset honge. Gifts aur purchased credits expire nahi hote.")}</p>
        <details><summary>{say("Reading prices", "रीडिंग की दरें")}</summary>
          {Object.entries(data.costs).map(([key, value]) =>
            (key !== "numerology" || data.version > 0) && <div className="wallet-line" key={key}><span>{labels[key]}</span><b>{value}</b></div>)}
          <p>{say("The first palm scan for each profile and basic number calculations are free.",
            "हर प्रोफ़ाइल का पहला हस्तरेखा स्कैन और सामान्य अंक गणना मुफ़्त है।")}</p>
        </details>
        {b.paused && <p>{say("Purchases paused. Please contact support.", "खरीद रुकी है। सहायता लें।")}</p>}
        {!!products.length && <>
          <h3>{data.mode === "test" ? say("Test packs · licence testers only", "टेस्ट पैक · सिर्फ़ टेस्टर के लिए") :
            say("Buy credits", "क्रेडिट खरीदें", "Credits kharidein")}</h3>
          {data.mode === "test" ?
            <div className="rounded-xl bg-bgsoft p-3 text-sm space-y-3">
              <p>{say("Use a Google Play test card only. Cancel if you see a real payment method or no test notice.",
                "सिर्फ़ Google Play टेस्ट कार्ड चुनें। असली भुगतान दिखे या टेस्ट का संदेश न हो तो रद्द करें।",
                "Sirf Google Play test card use karein. Real payment dikhe ya test ka message na ho toh cancel karein.")}</p>
              <label className="flex gap-2 items-start">
                <input className="mt-1 shrink-0" type="checkbox" checked={testAccount} disabled={busy}
                  onChange={event => setTestAccount(event.target.checked)} />
                <span className="min-w-0 break-words">{say("I installed this app from Google Play using ",
                  "मैंने इस Google Play खाते से ऐप इंस्टॉल किया है ", "Maine is Google Play account se app install kiya hai ")}
                  <b dir="ltr">{email}</b></span>
              </label>
            </div>
            : <p>{say("One-time purchase through Google Play. No subscription.", "Google Play से एक बार की खरीद। कोई सदस्यता नहीं।")}</p>}
          {data.packs.map(pack => {
            const product = products.find(p => p.sku === pack.sku && p.micros === pack.paise * 10000);
            return product && <button className="wallet-pack" key={pack.sku} disabled={busy || (data.mode === "test" && !testAccount)} onClick={() => buy(pack.sku)}>
              <span><b>{pack.name} · {pack.credits + pack.bonus} {say("credits", "क्रेडिट")}</b>
                <small>{pack.bonus > 0 && (pack.credits + " + " + pack.bonus + say(" bonus · ", " बोनस · "))}
                  {Math.floor((pack.credits + pack.bonus) / data.costs.question)} {say("chat readings", "रीडिंग")}</small></span>
              <strong>{product.price}</strong></button>;
          })}
        </>}
      </>}
      <div role="status">{busy ? say("Checking credits…", "जाँच हो रही है…") : notice}</div>
      {(refresh || (data && playAvailable() && (data.orders.length > 0 || data.packs.length > 0))) &&
        <button className="wallet-sync" disabled={busy} onClick={async () => { await open(); await recover(); }}>
          {say("Check purchases", "खरीद जाँचें", "Purchases check karein")}</button>}
      {!!data?.orders.length && <details><summary>{say("Purchase history", "खरीद इतिहास")}</summary>
        {data.orders.map(o => <div className="wallet-line" key={o.ref}><span>{o.credits} {say("credits", "क्रेडिट")} · {o.status}
          <small>{when(o.at)} · {o.order}</small></span><b>{o.mode === "test" ? labels.test : inr(o.paid ?? o.paise)}</b></div>)}
      </details>}
      {!!data?.history.length && <details><summary>{say("Recent activity", "हाल की गतिविधि")}</summary>
        {data.history.map(t => <div key={t.id} className="wallet-line">
          <span>{labels[t.kind] || t.kind} · {labels[t.bucket]}<small>{when(t.at)}</small></span>
          <b>{t.amount > 0 ? "+" : ""}{t.amount}</b></div>)}
      </details>}
    </div>
  </dialog>;
}
