"use client";
// Public account-deletion page. Linked from the Play Store / PhonePe Appstore
// listing so users (and reviewers) can request deletion without hunting for it.
import { useEffect, useState } from "react";
import { api, clearToken, errMsg, token, type Me } from "@/lib/api";

export default function DeleteAccount() {
  const [me, setMe] = useState<Me | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => {
    if (token()) api.me().then(setMe).catch(() => {});
  }, []);

  async function doDelete() {
    setErr("");
    if (!confirm("Delete your account permanently? Your birth details, conversations and credit records will be removed right away. This cannot be undone.")) return;
    setBusy(true);
    try {
      await api.deleteMe();
      clearToken();
      setDone(true);
    } catch (e) {
      setErr(errMsg(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="min-h-screen flex justify-center p-6">
      <article className="w-full max-w-2xl space-y-4 text-[15px] leading-relaxed">
        <h1 className="font-serif-astro text-3xl">Delete your account</h1>

        {done ? (
          <>
            <p>Your account has been deleted. Your birth details, conversations and credit records have been removed.</p>
            <p className="text-sm text-muted">Backups and logs are kept for a limited period (30 days) and then erased. You can close this page.</p>
          </>
        ) : (
          <>
            <p>
              Deleting your account removes your account, birth details, conversations and credit records right away.
              Backups and logs are kept for a limited period (30 days) after deletion, then erased.
            </p>

            {me ? (
              <div className="border border-bord rounded-lg p-4 space-y-3">
                <p>You are signed in as <strong>{me.email}</strong>.</p>
                <button
                  type="button"
                  onClick={doDelete}
                  disabled={busy}
                  className="bg-red-600 text-white rounded-lg px-4 py-2 disabled:opacity-50"
                >
                  {busy ? "Deleting…" : "Permanently delete my account"}
                </button>
                {err && <p className="text-red-500 text-sm">{err}</p>}
              </div>
            ) : (
              <div className="border border-bord rounded-lg p-4 space-y-3">
                <p>To delete your account, sign in first — deletion is self-service and immediate:</p>
                <ol className="list-decimal pl-6 space-y-1">
                  <li><a href="/login" className="underline">Sign in</a> with the email you registered with.</li>
                  <li>Return to this page, or in the app open the account settings (top right) → Privacy and data → <em>Delete account</em>.</li>
                </ol>
              </div>
            )}

            <h2 className="text-xl font-semibold">Deleting without signing in</h2>
            <p>
              If you can no longer sign in, email <a href="mailto:cotkaks@gmail.com" className="underline">cotkaks@gmail.com</a> from
              the address you registered with, with the subject <em>Delete my account</em>. We will delete the account and confirm.
            </p>

            <h2 className="text-xl font-semibold">What is deleted</h2>
            <ul className="list-disc pl-6 space-y-1">
              <li>Your sign-in details (email, display name, password hash)</li>
              <li>All birth profiles you saved</li>
              <li>All conversations and anything the chat remembered from them</li>
              <li>Your credit balance and personal credit history, including unused purchased credits</li>
            </ul>
          </>
        )}

        <p>Limited payment records remain without the account link for reconciliation and duplicate payment prevention. Account deletion does not request a Google Play refund.</p>
        <p><a href="/login" className="underline">Back</a> · <a href="/privacy" className="underline">Privacy policy</a></p>
      </article>
    </main>
  );
}
