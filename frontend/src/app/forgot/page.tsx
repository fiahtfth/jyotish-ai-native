"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import NewPasswordFields from "@/components/NewPasswordFields";
import { api, ApiError, clearToken } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

export default function Forgot() {
  const { t } = useI18n();
  const [email, setEmail] = useState("");
  const [available, setAvailable] = useState<boolean | null>(null);
  const [useCode, setUseCode] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const byCode = useCode || available === false;

  useEffect(() => {
    api.health().then(h => setAvailable(h.features?.email === true)).catch(() => setAvailable(false));
  }, []);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || done) return;
    const data = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      if (byCode) {
        const password = String(data.get("newPassword"));
        if (password !== data.get("confirmPassword")) { setError(t("passwordsMismatch")); return; }
        await api.recover(email.trim(), String(data.get("code")).trim(), password);
        clearToken();
      } else {
        await api.forgot(email.trim());
      }
      setDone(true);
    } catch (e) {
      if (!byCode && e instanceof ApiError && e.status === 503) {
        setAvailable(false);
      } else {
        setError(e instanceof ApiError && e.status === 429 ? t("recoveryLimit")
          : byCode && e instanceof ApiError && e.status === 400 ? t("invalidCode") : t("recoveryTryAgain"));
      }
    } finally { setBusy(false); }
  }

  const inputStyle = "w-full border border-bord rounded-lg px-3 py-2.5 bg-transparent";
  return (
    <main className="sign-in min-h-dvh flex items-center justify-center px-4 py-10">
      <form method="post" onSubmit={submit} className="w-full max-w-sm bg-card border border-bord rounded-2xl p-6 shadow-sm space-y-4">
        <h1 className="font-serif-astro text-3xl">{t("forgotTitle")}</h1>
        {done ? (
          <p className="text-sm" role="status">{byCode ? t("resetDone") : t("forgotDone")}</p>
        ) : (
          <>
            <p className="text-sm text-muted">{byCode ? t("codeIntro") : t("forgotIntro")}</p>
            <input value={email} onChange={e => setEmail(e.target.value)} type="email" required name="email"
              aria-label={t("email")} autoComplete="email" placeholder={t("email")} className={inputStyle} />
            {byCode && <>
              <input name="code" required maxLength={64} dir="ltr" autoComplete="off" spellCheck={false}
                aria-label={t("savedCode")} placeholder={t("savedCode")} className={inputStyle} />
              <NewPasswordFields />
            </>}
            {error && <p role="alert" className="text-sm">{error}</p>}
            <button disabled={busy || (available === null && !useCode)}
              className="w-full bg-accent text-white rounded-lg py-3 font-medium disabled:opacity-50">
              {busy || (available === null && !useCode) ? "…" : t(byCode ? "setPassword" : "sendLink")}
            </button>
          </>
        )}
        {available === false && !done && (
          <div className="space-y-2 text-sm text-muted">
            <p role="status">{t("recoveryUnavailable")}</p>
            <a className="underline" href="https://play.google.com/store/apps/details?id=com.jyotishai.chat">{t("supportPlay")}</a>
          </div>
        )}
        {available !== false && !(done && byCode) && <button type="button" disabled={busy}
          className="w-full py-1 text-sm underline underline-offset-4" onClick={() => {
            setUseCode(!byCode); setDone(false); setError("");
          }}>{t(byCode ? "useEmail" : "useCode")}</button>}
        <div className="text-center text-sm"><Link href="/login" className="underline text-muted">{t("backToSignIn")}</Link></div>
      </form>
    </main>
  );
}
