"use client";
import Image from "next/image";
import { useEffect, useState } from "react";
import { api, clearToken, errMsg, token, type Me } from "@/lib/api";

const retention = process.env.NEXT_PUBLIC_RETENTION_PERIOD || "30 days";

// Keep both paths in the static HTML. A reviewer or former tester may have
// neither a session nor access to the closed Play track.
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
    <main className="min-h-screen [background:inherit] px-5 py-8 sm:py-12">
      <article className="mx-auto max-w-2xl space-y-6 text-[15px] leading-relaxed">
        <header className="space-y-4">
          <div className="flex items-center gap-3 font-serif-astro text-2xl">
            <Image src="/jyotish-mark.webp" alt="" width={36} height={36} unoptimized />
            Jyotish AI
          </div>
          <h1 className="font-serif-astro text-4xl sm:text-5xl">Delete your account</h1>
        </header>

        {done ? (
          <p role="status">Your Jyotish AI account has been deleted. You can close this page.</p>
        ) : (
          <>
            <p>You can delete your Jyotish AI account in the app or by email. Deletion is permanent.</p>
            {me && (
              <section className="space-y-3 rounded-2xl border border-bord bg-card p-5">
                <h2 className="text-xl font-semibold">Delete this account</h2>
                <p>You are signed in as <strong className="[overflow-wrap:anywhere]">{me.email}</strong>.</p>
                <button type="button" onClick={doDelete} disabled={busy}
                  className="rounded-lg bg-red-700 px-4 py-2 text-white disabled:opacity-50">
                  {busy ? "Deleting…" : "Permanently delete my account"}
                </button>
                {err && <p role="alert" className="text-sm">{err}</p>}
              </section>
            )}

            <section className="space-y-3 rounded-2xl border border-bord bg-card p-5">
              <h2 className="text-xl font-semibold">Request deletion by email</h2>
              <p>
                From the email address you used to register, write to{" "}
                <a className="inline-block max-w-full font-semibold text-accent underline underline-offset-4 [overflow-wrap:anywhere]"
                  href="mailto:cotkaks@gmail.com?subject=Delete%20my%20account">cotkaks@gmail.com</a>{" "}
                with the subject <strong>Delete my account</strong>.
              </p>
              <p>You can use this option without the app or a password. We’ll confirm by email once your account is deleted.</p>
              <p className="text-sm text-muted">Never include your password or recovery code.</p>
            </section>

            <section className="space-y-3">
              <h2 className="text-xl font-semibold">Delete in the Android app</h2>
              <ol className="list-decimal space-y-2 pl-5">
                <li>Open Jyotish AI. In chat, tap your initial at the top right to open <strong>Account settings</strong>.</li>
                <li>Expand <strong>Privacy and data</strong> and tap <strong>Delete account</strong>.</li>
                <li>Confirm permanent deletion. This removes your account immediately.</li>
              </ol>
            </section>
          </>
        )}
        <section className="space-y-3 border-t border-bord pt-5">
          <h2 className="text-xl font-semibold">What happens to your data</h2>
          <p>Deletion removes your sign-in details, birth profiles, saved palm readings, conversations, chat memory,
            credit balance and personal credit history. You lose any unused purchased credits. Deleting your account
            does not request a Google Play refund.</p>
          <p>Backups and logs are kept for {retention} after deletion, then erased. We retain limited payment records
            without the account link for reconciliation and to prevent duplicate claims. See the{" "}
            <a className="underline underline-offset-4" href="/privacy">privacy policy</a> for details.</p>
        </section>

        <nav aria-label="Account help" className="flex flex-wrap gap-x-6 gap-y-2 border-t border-bord pt-4 text-sm">
          {/* The server chooses the home document by hostname, outside Next routing. */}
          {/* eslint-disable-next-line @next/next/no-html-link-for-pages */}
          <a className="underline underline-offset-4" href="/">Back</a>
          <a className="underline underline-offset-4" href="/forgot">Forgot password?</a>
        </nav>
      </article>
    </main>
  );
}
