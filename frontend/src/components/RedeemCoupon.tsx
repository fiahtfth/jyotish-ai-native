"use client";

import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

export default function RedeemCoupon({ disabled, onBalance }: {
  disabled: boolean; onBalance: (total: number, carryover: number) => void;
}) {
  const { lang, t } = useI18n();
  const hi = lang === "hi";
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  async function redeem(e: React.FormEvent) {
    e.preventDefault();
    if (!code.trim() || busy || disabled) return;
    setBusy(true);
    setNotice("");
    try {
      const result = await api.redeemCoupon(code.trim());
      onBalance(result.credits_remaining, result.carryover_credits);
      setCode("");
      setNotice(result.already_redeemed
        ? (hi ? "यह कूपन आपके खाते में पहले ही जुड़ चुका है।" : "You’ve already redeemed this coupon.")
        : hi ? result.amount + " क्रेडिट आपके खाते में जुड़ गए।" : result.amount + " credits added to your account.");
    } catch (e) {
      if (e instanceof ApiError && e.status === 400)
        setNotice(hi ? "कोड गलत है या इस्तेमाल हो चुका है।" : "Invalid or already redeemed code.");
      else if (e instanceof ApiError && e.status === 429)
        setNotice(hi ? "एक मिनट बाद फिर प्रयास करें।" : "Please try again in a minute.");
      else setNotice(hi ? "पुष्टि नहीं मिली। इसी कोड से फिर प्रयास करें।" : "Couldn’t confirm. Try the same code again.");
    } finally { setBusy(false); }
  }

  return <details className="rounded-xl open:bg-bgsoft">
    <summary className="p-3 cursor-pointer">{hi ? "कूपन इस्तेमाल करें" : "Redeem coupon"}</summary>
    <form onSubmit={redeem} className="px-3 pb-3 space-y-3">
      <label className="block">{hi ? "कूपन कोड" : "Coupon code"}
        <input autoComplete="off" autoCapitalize="characters" spellCheck={false} maxLength={64}
          className="block mt-1 w-full border border-bord rounded-xl bg-card px-3 py-2 text-base"
          value={code} disabled={busy} onChange={e => { setCode(e.target.value); setNotice(""); }} />
      </label>
      <button type="submit" disabled={disabled || busy || !code.trim()}
        className="bg-[#a5551b] text-white px-4 py-2 rounded-full disabled:opacity-50">
        {busy ? t("loading") : hi ? "क्रेडिट जोड़ें" : "Redeem credits"}
      </button>
      {notice && <p role="status">{notice}</p>}
    </form>
  </details>;
}
