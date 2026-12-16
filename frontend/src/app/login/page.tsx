"use client";
import LanguagePicker from "@/components/LanguagePicker";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import Image from "next/image";
import ServiceAgreement from "@/components/ServiceAgreement";
import { api, errMsg, setToken, token } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

export default function Login() {
  const router = useRouter();
  const { t } = useI18n();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [adult, setAdult] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const [canReset, setCanReset] = useState<boolean | null>(null);

  useEffect(() => { if (token()) router.replace("/chat"); }, [router]);
  useEffect(() => { api.health().then(h => setCanReset(h.features?.email !== false)).catch(() => {}); }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setErr(""); setBusy(true);
    try {
      const r = mode === "login"
        ? await api.login(email, password)
        : await api.register(email, password, name, agreed, adult);
      setToken(r.access_token);
      router.replace("/chat");
    } catch (x) { setErr(errMsg(x)); } finally { setBusy(false); }
  }

  return (
    <main className="sign-in min-h-dvh flex items-center justify-center px-4 py-16">
      <div className="absolute top-4 right-4"><LanguagePicker compact /></div>
      <div className="w-full max-w-sm">
        <div className="text-center">
          <div className="dawn" aria-hidden="true" />
          <Image src="/jyotish-mark.webp" alt="" width={60} height={60} unoptimized className="sign-in-mark" />
          <h1 className="text-5xl font-serif-astro mb-2">{t("appName")}</h1>
          <div className="text-muted text-sm">{t("tagline1")}<br/>{t("tagline2")}</div>
        </div>
        <form onSubmit={submit} className="p-6 space-y-4">
          <div className="flex rounded-lg overflow-hidden border border-bord text-sm">
            {(["login", "register"] as const).map(m => (
              <button key={m} type="button" aria-pressed={mode === m} onClick={() => setMode(m)}
                className={`flex-1 py-2 capitalize ${mode === m ? "bg-accent text-white" : "text-muted"}`}>
                {m === "login" ? t("signIn") : t("createAccount")}
              </button>
            ))}
          </div>
          {mode === "register" && (
            <input value={name} onChange={e => setName(e.target.value)} aria-label={t("yourName")} placeholder={t("yourName")} required
              className="w-full border border-bord rounded-lg px-3 py-2 bg-transparent" />
          )}
          <input value={email} onChange={e => setEmail(e.target.value)} type="email" autoComplete="email" aria-label={t("email")} placeholder={t("email")} required
            className="w-full border border-bord rounded-lg px-3 py-2 bg-transparent" />
          <input value={password} onChange={e => setPassword(e.target.value)} type="password" autoComplete={mode === "login" ? "current-password" : "new-password"} aria-label={t("password")} placeholder={t("password")} required
            className="w-full border border-bord rounded-lg px-3 py-2 bg-transparent" />
          {mode === "register" && (
            <ServiceAgreement checked={agreed} onChange={setAgreed} />
          )}
          {mode === "register" && (
            <label className="flex gap-2 items-start text-sm text-muted">
              <input type="checkbox" checked={adult} onChange={e => setAdult(e.target.checked)} required className="mt-1" />
              <span>{t("ageConfirm")}</span>
            </label>
          )}
          {err && <div className="text-red-500 text-sm">{err}</div>}
          <button disabled={busy || (mode === "register" && (!agreed || !adult))}
            className="w-full bg-accent text-white rounded-lg py-2.5 font-medium disabled:opacity-50">
            {busy ? "…" : mode === "login" ? t("signIn") : t("createAccount")}
          </button>
          {mode === "login" && (
            <div className="text-center text-xs text-muted">{canReset === false ? <p>{t("recoveryUnavailable")} <Link className="underline" href="/privacy">{t("privacy")}</Link></p> : <Link href="/forgot" className="underline">{t("forgotLink")}</Link>}</div>
          )}
        </form>
        <div className="text-center text-xs text-muted mt-6">
          {t("footer")} · <a href="/privacy" className="underline">{t("privacy")}</a>
        </div>
      </div>
    </main>
  );
}
