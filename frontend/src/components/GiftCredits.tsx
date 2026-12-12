"use client";

import { useRef, useState } from "react";
import { api, ApiError, errMsg, type GiftPreview, type GiftReceipt } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

export default function GiftCredits({ price }: { price?: number }) {
  const { lang, t } = useI18n();
  const hi = lang === "hi";
  const [email, setEmail] = useState("");
  const [amount, setAmount] = useState("");
  const [preview, setPreview] = useState<GiftPreview | null>(null);
  const [receipt, setReceipt] = useState<GiftReceipt | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [uncertain, setUncertain] = useState(false);
  const requestId = useRef("");
  const submitting = useRef(false);
  const field = "block mt-1 w-full border border-bord bg-card rounded-xl px-3 py-2 text-base";
  const primary = "rounded-full bg-[#a5551b] text-white px-4 py-2.5 font-medium disabled:opacity-50";

  async function run(confirm: boolean) {
    if (submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError("");
    try {
      if (confirm && preview) {
        setReceipt(await api.giftCredits(preview, requestId.current));
        setUncertain(false);
      } else {
        const result = await api.previewGift(email.trim(), Number(amount));
        requestId.current = crypto.randomUUID();
        setPreview(result);
      }
    } catch (e) {
      if (confirm && (!(e instanceof ApiError) || e.status >= 500 || uncertain)) {
        // A retry must reuse the reviewed request, even if the first reply was lost.
        setUncertain(true);
        setError(hi ? "पुष्टि नहीं मिली। इसी उपहार की दोबारा जाँच करें।" : "No confirmation yet. Retry this same gift to check it safely.");
      } else if (e instanceof ApiError && e.status === 404) {
        setError(hi ? "इस ईमेल से कोई खाता नहीं मिला।" : "No account found. Check the registered email.");
      } else setError(errMsg(e));
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  return <details className="rounded-xl open:bg-bgsoft">
    <summary className="p-3 cursor-pointer text-accent font-medium">{hi ? "क्रेडिट उपहार में दें" : "Gift credits"}</summary>
    <div className="px-3 pb-4 space-y-3">
      {receipt ? <div role="status" className="space-y-3">
        <p className="break-words">{hi ? receipt.email + " को " + receipt.amount + " क्रेडिट मिल गए।" :
          "Added " + receipt.amount + " credits to " + receipt.email + "."}</p>
        <p className="text-xs text-muted">{hi ? "रसीद" : "Receipt"} #{receipt.receipt}</p>
        <button type="button" className="text-accent underline" onClick={() => {
          setReceipt(null); setPreview(null); setAmount(""); setEmail("");
        }}>{hi ? "एक और उपहार दें" : "Send another gift"}</button>
      </div> : preview ? <div className="space-y-3">
        <div className="bg-card rounded-xl p-3 break-words">
          <p className="font-semibold">{preview.amount} {hi ? "क्रेडिट" : "credits"}</p>
          {preview.display_name && <p>{preview.display_name}</p>}
          <p>{preview.email}</p>
        </div>
        <p>{hi ? "पुष्टि करते ही क्रेडिट जुड़ जाएँगे। इसे वापस नहीं लिया जा सकता।" :
          "Credits will be added immediately. This cannot be undone here."}</p>
        <div className="flex gap-3 justify-between">
          {!uncertain && <button type="button" disabled={busy} onClick={() => { setPreview(null); setError(""); }}>{t("back")}</button>}
          <button type="button" className={primary} disabled={busy} onClick={() => run(true)}>
            {busy ? t("loading") : uncertain ? (hi ? "फिर जाँचें" : "Retry same gift") : (hi ? "उपहार की पुष्टि करें" : "Confirm gift")}
          </button>
        </div>
      </div> : <form className="space-y-3" onSubmit={e => { e.preventDefault(); void run(false); }}>
        <p className="text-muted">{hi ? "ये अतिरिक्त क्रेडिट कभी समाप्त नहीं होंगे। आपका बैलेंस वही रहेगा।" :
          "Give someone extra credits that never expire. Your own balance stays the same."}</p>
        <label className="block">{hi ? "प्राप्तकर्ता का पंजीकृत ईमेल" : "Recipient’s registered email"}
          <input type="email" autoComplete="off" autoCapitalize="none" required className={field} disabled={busy}
            value={email} onChange={e => setEmail(e.target.value)} />
        </label>
        <label className="block">{hi ? "क्रेडिट की संख्या (1–10,000)" : "Credits to gift (1–10,000)"}
          <input type="number" inputMode="numeric" min={1} max={10000} step={1} required className={field} disabled={busy}
            value={amount} onChange={e => setAmount(e.target.value)} />
        </label>
        {price && <p className="text-xs text-muted">{t("creditPrice", { count: String(price) })}</p>}
        <button className={primary} disabled={busy}>{busy ? t("loading") : hi ? "विवरण जाँचें" : "Review gift"}</button>
      </form>}
      {error && <p role="alert" className="text-red-600 dark:text-red-300">{error}</p>}
    </div>
  </details>;
}
