"use client";
import { Suspense, useState } from "react";
import Link from "next/link";
import NewPasswordFields from "@/components/NewPasswordFields";
import useEmailToken from "@/lib/useEmailToken";
import { api, ApiError, clearToken } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

function ResetForm() {
  const { t } = useI18n();
  const token = useEmailToken();
  const [err, setErr] = useState("");
  const [ok, setOk] = useState(false);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const data = new FormData(e.currentTarget);
    const pw = String(data.get("newPassword"));
    const pw2 = data.get("confirmPassword");
    setErr("");
    if (!token) { setErr(t("missingToken")); return; }
    if (pw !== pw2) { setErr(t("passwordsMismatch")); return; }
    setBusy(true);
    try { await api.reset(token, pw); clearToken(); setOk(true); }
    catch (x) { setErr(x instanceof ApiError && x.status === 400 ? t("invalidLink") : t("recoveryTryAgain")); }
    finally { setBusy(false); }
  }

  return (
    <form method="post" onSubmit={submit} className="w-full max-w-sm bg-card border border-bord rounded-2xl p-6 shadow-sm space-y-4">
      <h1 className="font-serif-astro text-2xl">{t("resetTitle")}</h1>
      {ok ? (
        <p className="text-sm" role="status">{t("resetDone")}</p>
      ) : !token ? (
        <p role="alert" className="text-sm">{t("missingToken")}</p>
      ) : (
        <>
          <NewPasswordFields />
          {err && <div className="text-red-500 text-sm" role="alert">{err}</div>}
          <button disabled={busy} className="w-full bg-accent text-white rounded-lg py-2.5 font-medium disabled:opacity-50">
            {busy ? "…" : t("setPassword")}
          </button>
        </>
      )}
      {(!token || err) && <Link href="/forgot" className="text-sm underline">{t("forgotLink")}</Link>}
      <div className="text-center text-sm"><Link href="/login" className="underline text-muted">{t("backToSignIn")}</Link></div>
    </form>
  );
}

export default function Reset() {
  return (
    <main className="min-h-screen flex items-center justify-center p-6">
      <Suspense fallback={null}><ResetForm /></Suspense>
    </main>
  );
}
