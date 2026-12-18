"use client";
import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

export default function RecoveryCode({ onClose }: { onClose: () => void }) {
  const { t } = useI18n();
  const dialog = useRef<HTMLDialogElement>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { dialog.current?.showModal(); }, []);

  function dismiss() {
    if (busy) return;
    dialog.current?.close();
    onClose();
  }

  async function create(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const current = String(new FormData(form).get("current"));
    setError("");
    setBusy(true);
    form.reset();
    try {
      const result = await api.createRecoveryCode(current);
      setCode(result.code);
    } catch (e) {
      setError(e instanceof ApiError && e.status === 403 ? t("wrongPassword")
        : e instanceof ApiError && e.status === 429 ? t("recoveryLimit") : t("recoveryTryAgain"));
    } finally { setBusy(false); }
  }

  return (
    <dialog ref={dialog} aria-label={t("recoveryTitle")} className="consultation-dialog"
      onCancel={e => { e.preventDefault(); dismiss(); }}>
      <div className="dialog-heading">
        <h2 className="font-serif-astro">{t("recoveryTitle")}</h2>
        <button className="dialog-close" aria-label={t("dismiss")} disabled={busy} onClick={dismiss}>×</button>
      </div>
      {code ? (
        <div className="p-5 space-y-4 text-sm">
          <p role="status">{t("saveRecovery")}</p>
          <code className="block font-mono text-lg text-center select-all rounded-xl p-4 bg-bgsoft break-words" dir="ltr">{code}</code>
          <button className="w-full rounded-xl py-3 bg-accent text-white" onClick={dismiss}>{t("close")}</button>
        </div>
      ) : (
        <form method="post" onSubmit={create} className="p-5 space-y-4 text-sm">
          <p>{t("generateIntro")}</p>
          <input name="current" required type="password" autoComplete="current-password" maxLength={1024}
            aria-label={t("currentPassword")} placeholder={t("currentPassword")}
            className="w-full border border-bord rounded-lg px-3 py-3 bg-transparent" />
          {error && <p role="alert">{error}</p>}
          <button disabled={busy} className="w-full rounded-xl py-3 bg-accent text-white">{busy ? "…" : t("createRecovery")}</button>
        </form>
      )}
    </dialog>
  );
}
