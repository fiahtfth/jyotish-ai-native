"use client";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { useRouter } from "next/navigation";
import ClassicalEvidence from "@/components/ClassicalEvidence";
import AnswerCard, { type Card as AnswerCardData } from "@/components/AnswerCard";
import { api, ApiError, clearToken, errMsg, getHome, streamSend, token, type HomeOverview, type Me, type Msg } from "@/lib/api";
import type { ChartData } from "@/components/Chart";
import { useI18n } from "@/lib/i18n";
import { dashaTheme, lagnaStyle, personalityLine } from "@/lib/personality";
import NorthChart from "@/components/Chart";
import AppNav from "@/components/AppNav";
import ServiceAgreement from "@/components/ServiceAgreement";

// chart messages carry either the chart map directly or {varga, chart: map}
const chartOf = (c: unknown) => ((c as { chart?: ChartData }).chart ?? (c as ChartData));
const vargaOf = (m: Msg) => m.meta.varga || (m.meta.chart as { varga?: string }).varga || "";

// dark mode lives in localStorage; read it as an external store (no setState in effects)
const darkSubs = new Set<() => void>();
const subscribeDark = (cb: () => void) => { darkSubs.add(cb); return () => { darkSubs.delete(cb); }; };
const getDark = () => localStorage.getItem("jyotish_dark") === "1";
const getDarkServer = () => false;

export default function Chat() {
  const router = useRouter();
  const { t, lang, setLang } = useI18n();
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const dark = useSyncExternalStore(subscribeDark, getDark, getDarkServer);
  const [menu, setMenu] = useState(false);
  const [me, setMe] = useState<Me | null>(null);
  const [home, setHome] = useState<HomeOverview | null>(null);
  const [live, setLive] = useState<string | null>(null);
  const [bannerOff, setBannerOff] = useState(false);
  const [resendMsg, setResendMsg] = useState("");
  const endRef = useRef<HTMLDivElement>(null);
  const tempId = useRef(-1);
  const sending = useRef(false);
  const loadVersion = useRef(0);
  const [chatError, setChatError] = useState("");
  const [quotaNotice, setQuotaNotice] = useState("");
  const [creditsRemaining, setCreditsRemaining] = useState<number | null>(null);
  const [termsAgreed, setTermsAgreed] = useState(false);
  const [termsBusy, setTermsBusy] = useState(false);
  const [termsError, setTermsError] = useState("");
  const [synthesis, setSynthesis] = useState<{ key: string; text: string } | null>(null);
  const synthesisRequested = useRef("");

  useEffect(() => { document.documentElement.classList.toggle("dark", dark); }, [dark]);

  useEffect(() => {
    if (!token()) { router.replace("/login"); return; }
    let disposed = false;
    const load = async () => {
      if (sending.current) return;
      const version = ++loadVersion.current;
      try {
        const [account, history, overview] = await Promise.all([
          api.me(), api.history(), getHome().catch(() => null),
        ]);
        if (disposed || version !== loadVersion.current || sending.current) return;
        setMe(account);
        setHome(overview);
        setMsgs(Array.isArray(history) ? history : history.messages || []);
        setChatError("");
      } catch (e) {
        if (!disposed && version === loadVersion.current) setChatError(errMsg(e));
      } finally {
        if (!disposed) setLoading(false);
      }
    };
    void load();
    const onFocus = () => { if (token()) void load(); else router.replace("/login"); };
    window.addEventListener("focus", onFocus);
    return () => { disposed = true; window.removeEventListener("focus", onFocus); };
  }, [router]);

  // /chat?q=...: ask that question once, after history has loaded
  const preAsked = useRef(false);
  useEffect(() => {
    if (preAsked.current || loading || chatError || !me || me.ai_terms_required) return;
    preAsked.current = true;
    const q = new URLSearchParams(window.location.search).get("q");
    if (!q) return;
    window.history.replaceState(null, "", "/chat");
    void send(q);
  });

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs, busy, live]);

  function toggleDark() {
    localStorage.setItem("jyotish_dark", dark ? "0" : "1");
    darkSubs.forEach(cb => cb());
  }

  async function send(text: string) {
    text = text.trim();
    if (!text || sending.current || loading || chatError || me?.ai_terms_required) return;
    sending.current = true;
    ++loadVersion.current;
    setInput(""); setBusy(true); setChatError(""); setQuotaNotice("");
    const optimisticId = tempId.current--;
    setMsgs(m => [...m, { id: optimisticId, role: "user", content: text, kind: "text", meta: {}, created_at: "" }]);
    try {
      setLive("");
      const result = await streamSend(text, d => setLive(l => (l ?? "") + d));
      const added = result.messages;
      setCreditsRemaining(result.creditsRemaining);
      setMsgs(m => {
        const ids = new Set(added.map(x => x.id));
        return [...m.filter(x => x.id !== optimisticId && !ids.has(x.id)), ...added];
      });
    } catch (e) {
      if (e instanceof ApiError && e.status === 429) {
        // The daily quota refusal happens before the turn is processed. Keep
        // the draft intact and remove only the optimistic bubble.
        setMsgs(m => m.filter(x => x.id !== optimisticId));
        setInput(text);
        if (e.message.includes("midnight UTC")) setCreditsRemaining(0);
        setQuotaNotice(e.message);
      } else {
        // A failed fetch may still have reached the server. Never automatically
        // POST the same turn again; let the user reload the saved conversation.
        setChatError(errMsg(e) || t("somethingWrong"));
      }
    } finally {
      setLive(null); setBusy(false); sending.current = false;
    }
  }

  async function resendVerify() {
    try { await api.resendVerify(); setResendMsg(t("resent")); } catch (e) { setResendMsg(errMsg(e)); }
  }

  async function acceptTerms() {
    if (!termsAgreed || termsBusy) return;
    setTermsBusy(true); setTermsError("");
    try {
      const accepted = await api.acceptTerms();
      setMe(m => m ? { ...m, ...accepted } : m);
    } catch (e) { setTermsError(errMsg(e)); }
    finally { setTermsBusy(false); }
  }

  async function downloadData() {
    setMenu(false);
    try {
      const data = await api.exportMe();
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
      const a = document.createElement("a");
      a.href = url; a.download = "jyotish-ai-my-data.json"; a.click();
      URL.revokeObjectURL(url);
    } catch {}
  }

  async function toggleAi() {
    setMenu(false);
    const off = me?.ai_processing_enabled === false;
    if (!confirm(t(off ? "aiResumeConfirm" : "aiWithdrawConfirm"))) return;
    try {
      if (off) await api.resumeConsent(); else await api.withdrawConsent();
      setMe(m => m ? { ...m, ai_processing_enabled: off } : m);
    } catch (e) { setChatError(errMsg(e)); }
  }

  async function deleteAccount() {
    setMenu(false);
    if (!confirm(t("confirmDelete"))) return;
    try { await api.deleteMe(); } catch (e) {
      alert(e instanceof Error && e.message ? e.message : "Could not delete the account. Please try again.");
      return;
    }
    clearToken(); router.replace("/login");
  }

  async function reset() {
    if (sending.current) return;
    sending.current = true;
    ++loadVersion.current;
    setBusy(true);
    try {
      await api.resetChat();
      const h = await api.history();
      setMsgs(Array.isArray(h) ? h : h.messages || []);
      setChatError("");
    } catch (e) { setChatError(errMsg(e)); }
    finally { setBusy(false); sending.current = false; }
  }

  const lastOptIdx = msgs.reduce((acc, m, i) => (m.kind === "options" && m.meta?.options?.length ? i : acc), -1);
  const optionsActive = lastOptIdx >= 0 && lastOptIdx > msgs.reduce((acc, m, i) => (m.role === "user" ? i : acc), -1);

  const brief = home?.chart_brief;
  const dasha = brief?.current_dasha;
  const dashaText = typeof dasha === "string" ? dasha
    : dasha ? `${dasha.maha} major period, ${dasha.antar} sub-period until ${dasha.until}` : "";
  const emailName = me?.email?.split("@")[0]?.trim() || "";
  const displayName = me?.display_name?.trim() || emailName;
  const namePrefix = lang === "hi" ? " " : ", ";
  const greetingParts = [t("greetNamaste", { name: displayName ? `${namePrefix}${displayName}` : "" })];
  const personality = personalityLine(brief?.nakshatra, brief?.moon_sign, lang, t);
  const outerStyle = lagnaStyle(brief?.lagna, lang, t);
  const personalityPart = personality ? [personality, outerStyle].filter(Boolean).join(" ") : "";
  if (personalityPart) greetingParts.push(personalityPart);
  const chapterTheme = dashaText ? dashaTheme(dasha, lang, t) : null;
  const dashaSentence = dashaText ? t("greetDasha", { dasha: dashaText }) : "";
  const synthesisInput = [personalityPart, [dashaSentence, chapterTheme].filter(Boolean).join(" ")]
    .filter(Boolean).join("\n\n");
  const closing = [dashaSentence, chapterTheme, t("greetInvite")].filter(Boolean).join(" ");
  greetingParts.push(closing);
  const templateGreeting = greetingParts.join("\n\n");
  const synthesisKey = `${lang}\n${synthesisInput}`;
  const synthesized = synthesisInput && synthesis?.key === synthesisKey ? synthesis.text : "";
  const greeting = synthesized
    ? [greetingParts[0], synthesized, t("greetInvite")].filter(Boolean).join("\n\n")
    : templateGreeting;
  const canSynthesize = !!me && !me.ai_terms_required && me.ai_processing_enabled !== false && !!me.llm_consent;

  useEffect(() => {
    if (!canSynthesize || loading || msgs.length !== 0 || !synthesisInput || synthesisRequested.current === synthesisKey) return;
    synthesisRequested.current = synthesisKey;
    api.synthesizePersonality(synthesisInput, lang)
      .then(res => {
        // Stale responses are harmless: their key no longer matches the current input.
        if (res.synthesis) setSynthesis({ key: synthesisKey, text: res.synthesis });
      })
      .catch(() => {});          // the deterministic template is already visible
  }, [canSynthesize, loading, msgs.length, synthesisInput, synthesisKey, lang]);

  return (
    <div className="h-dvh w-full min-w-0 flex flex-col max-w-2xl mx-auto">
      <AppNav />
      <header className="flex items-center justify-between px-4 py-3 border-b border-bord">
        <div>
          <div className="font-serif-astro text-lg leading-tight">{t("appName")}</div>
          <div className="text-xs text-muted">{me ? t("forName", { name: me.display_name || me.email }) : ""}</div>
        </div>
        <div className="flex items-center gap-2">
          <button onClick={toggleDark} className="text-sm text-muted border border-bord rounded-lg px-3 py-1.5">
            {dark ? t("light") : t("dark")}
          </button>
          <div className="relative">
            <button onClick={() => setMenu(!menu)} className="w-8 h-8 rounded-full bg-accentsoft text-accent font-bold">
              {(me?.display_name || me?.email || "?")[0].toUpperCase()}
            </button>
            {menu && (
              <div className="absolute right-0 mt-2 w-56 bg-card border border-bord rounded-lg shadow-lg text-sm z-20">
                <button onClick={() => router.push("/birth")} className="w-full text-left px-3 py-2 hover:bg-bgsoft">{t("editBirth")}</button>
                <a href="/dashboard" className="block px-3 py-2 hover:bg-bgsoft">{t("chartDashboard")}</a>
                <button onClick={() => { setLang(lang === "en" ? "hi" : "en"); setMenu(false); }} className="w-full text-left px-3 py-2 hover:bg-bgsoft">{t("language")}</button>
                <button onClick={() => { setMenu(false); reset(); }} className="w-full text-left px-3 py-2 hover:bg-bgsoft">{t("restart")}</button>
                <button onClick={downloadData} className="w-full text-left px-3 py-2 hover:bg-bgsoft">{t("download")}</button>
                <button onClick={toggleAi} className="w-full text-left px-3 py-2 hover:bg-bgsoft">
                  {me?.ai_processing_enabled === false ? t("aiResume") : t("aiWithdraw")}
                </button>
                <a href="/terms" className="block px-3 py-2 hover:bg-bgsoft">{t("termsLink")}</a>
                <a href="/privacy" className="block px-3 py-2 hover:bg-bgsoft">{t("privacyPolicy")}</a>
                <button onClick={deleteAccount} className="w-full text-left px-3 py-2 hover:bg-bgsoft text-red-500">{t("deleteAccount")}</button>
                <button onClick={() => { clearToken(); router.replace("/login"); }} className="w-full text-left px-3 py-2 hover:bg-bgsoft text-red-500">{t("signOut")}</button>
              </div>
            )}
          </div>
        </div>
      </header>

      {me && me.email_verified === false && !bannerOff && (
        <div className="flex items-center justify-between gap-2 px-4 py-1.5 text-xs bg-accentsoft text-accent" role="status">
          <span>{resendMsg || t("verifyBanner")}</span>
          <span className="flex items-center gap-2">
            <button onClick={resendVerify} className="underline">{t("resend")}</button>
            <button onClick={() => setBannerOff(true)} aria-label={t("dismiss")} className="font-bold">×</button>
          </span>
        </div>
      )}

      <div className="flex-1 min-h-0 overflow-y-auto px-4 py-4 space-y-4">
        {loading && <div className="text-center text-muted text-sm mt-10">{t("drawing")}</div>}
        {!loading && msgs.length === 0 && (
          <div className="flex justify-start">
            <div className="chat-message max-w-[85%] rounded-2xl px-4 py-2.5 text-[15px] leading-relaxed whitespace-pre-wrap bg-card border border-bord rounded-bl-sm">
              {greeting}
            </div>
          </div>
        )}
        {msgs.map((m, i) => {
          if (m.kind === "options") {
            return (
              <div key={m.id}>
                <div className="flex justify-start">
                  <div className="chat-message max-w-[85%] rounded-2xl px-4 py-2.5 text-[15px] leading-relaxed whitespace-pre-wrap bg-card border border-bord rounded-bl-sm">
                    {m.content}
                  </div>
                </div>
                {i === lastOptIdx && optionsActive && !busy && (
                  <div className="flex flex-wrap gap-2 justify-end mt-2">
                    {(m.meta.options ?? []).map(o => (
                      <button key={o} onClick={() => (m.meta.actions?.[o] === "edit_birth" ? router.push("/birth") : send(o))}
                        className="border border-accent text-accent rounded-full px-4 py-1.5 text-sm hover:bg-accent hover:text-white transition">
                        {o}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            );
          }
          const audit = m.meta.classical || m.meta.analysis?.classical;
          const mine = m.role === "user";
          return (
            <div key={m.id} className={`flex ${mine ? "justify-end" : "justify-start"}`}>
              <div className={`chat-message max-w-[85%] rounded-2xl px-4 py-2.5 text-[15px] leading-relaxed whitespace-pre-wrap
                ${mine ? "bg-accent text-white rounded-br-sm" : "bg-card border border-bord rounded-bl-sm"}`}>
                {/* calculations stay internal; shown only when the user explicitly asked for details */}
                {audit && m.meta.expanded && <ClassicalEvidence audit={audit} expanded />}
                {m.meta.notice && <div className="mb-2 text-xs text-muted">{m.meta.notice}</div>}
                {m.content}
                {!!m.meta.card && (
                  <div className="mt-3 whitespace-normal">
                    <AnswerCard card={m.meta.card as AnswerCardData}
                      onSecondOpinion={() => send(`Give me a second opinion on ${(m.meta.card as AnswerCardData).topic?.toLowerCase() || "that"}`)} />
                  </div>
                )}
                {i === msgs.length - 1 && !busy && !!m.meta.followup?.options?.length && (
                  <div className="mt-2 flex flex-wrap gap-2">
                    {m.meta.followup.options.map(o => (
                      <button key={o} onClick={() => send(o)}
                        className="border border-accent text-accent rounded-full px-3 py-1 text-sm hover:bg-accent hover:text-white transition">{o}</button>
                    ))}
                  </div>
                )}
                {m.meta.career_result?.roles && m.meta.career_result.roles.length > 0 && (
                  <details className="mt-2 text-sm whitespace-normal">
                    <summary className="cursor-pointer text-accent">Career comparison evidence</summary>
                    <ul className="mt-2 space-y-2">
                      {m.meta.career_result.roles.map((role, index) => (
                        <li key={index}>
                          <div className="font-medium">{role.title}</div>
                          {role.matched.length > 0 && <div>Experience mentioned · {role.matched.join(", ")}</div>}
                          {role.preferred.length > 0 && <div>Work preferences · {role.preferred.join(", ")}</div>}
                          {role.blockers.length > 0 && <div>Conflicts · {role.blockers.join(", ")}</div>}
                          {role.unknown.length > 0 && <div>Open questions · {role.unknown.join(", ")}</div>}
                          {role.code && <a className="underline" href={`https://www.onetonline.org/link/details/${role.code}`}>Occupation profile</a>}
                        </li>
                      ))}
                    </ul>
                    {m.meta.career_result.india_reference && (
                      <a className="mt-2 block underline" href={m.meta.career_result.india_reference}>Related Indian qualification</a>
                    )}
                    {m.meta.career_sources?.attribution && (
                      <p className="mt-2 text-muted">{m.meta.career_sources.attribution}{" "}
                        <a className="underline" href={m.meta.career_sources.database}>Database</a>{" · "}
                        <a className="underline" href={m.meta.career_sources.license}>License</a>
                      </p>
                    )}
                  </details>
                )}
                {m.meta.report?.domains?.map(d => d.analysis?.classical && (
                  <ClassicalEvidence key={d.domain} label={d.domain.charAt(0).toUpperCase() + d.domain.slice(1) + " calculations"}
                    audit={d.analysis.classical} expanded={false} />
                ))}
                {m.kind === "chart" && !!m.meta?.chart && (
                  <div className="mt-3 bg-bgsoft rounded-xl p-3">
                    <NorthChart varga={vargaOf(m)} chart={chartOf(m.meta.chart)} moonChart={!!m.meta.chandra_lagna} />
                  </div>
                )}

              </div>
            </div>
          );
        })}
        {busy && live ? (
          <div className="flex justify-start">
            <div className="chat-message max-w-[85%] rounded-2xl px-4 py-2.5 text-[15px] leading-relaxed whitespace-pre-wrap bg-card border border-bord rounded-bl-sm">
              {live}
            </div>
          </div>
        ) : busy && (
          <div className="flex"><div className="bg-card border border-bord rounded-2xl rounded-bl-sm px-4 py-3 text-muted text-sm">
            <span className="animate-pulse">{t("thinking")}</span>
          </div></div>
        )}
        {quotaNotice && (
          <div className="flex justify-start">
            <div role="status" className="max-w-[85%] rounded-2xl rounded-bl-sm border border-amber-500/30 bg-amber-500/15 px-4 py-2.5 text-sm leading-relaxed text-amber-800 dark:text-amber-200">
              {quotaNotice}
            </div>
          </div>
        )}
        <div ref={endRef} />
      </div>

      {me?.ai_terms_required && (
        <section className="border-t border-bord bg-card px-4 py-4 space-y-3" aria-label={t("updatedTerms")}>
          <h2 className="font-semibold">{t("updatedTerms")}</h2>
          <p className="text-sm text-muted">{t("updatedTermsNote")}</p>
          <ServiceAgreement checked={termsAgreed} onChange={setTermsAgreed} />
          {termsError && <p role="alert" className="text-sm text-red-500">{termsError}</p>}
          <button onClick={acceptTerms} disabled={!termsAgreed || termsBusy} className="bg-accent text-white rounded-lg px-4 py-2 disabled:opacity-40">
            {termsBusy ? t("loading") : t("acceptContinue")}
          </button>
        </section>
      )}
      {chatError && (
        <div role="alert" className="px-4 py-3 text-sm border-t border-bord">
          <p>{chatError}</p>
          <button onClick={() => window.location.reload()} className="text-accent underline mt-1">
            {t("reloadChat")}
          </button>
        </div>
      )}
      <div className="border-t border-bord p-3">
        {creditsRemaining !== null && (
          <div className="mb-1.5 px-2 text-right text-xs text-muted">
            {t(creditsRemaining < 10 ? "creditsLeftLow" : "creditsLeft", { count: String(creditsRemaining) })}
          </div>
        )}
        <div className="flex gap-2">
          <input value={input} onChange={e => setInput(e.target.value)}
            onKeyDown={e => { if (e.key === "Enter" && !e.nativeEvent.isComposing) { e.preventDefault(); void send(input); } }}
            aria-label={t("askPh")} disabled={loading || !!chatError || !!me?.ai_terms_required}
            placeholder={t("askPh")}
            className="flex-1 min-w-0 border border-bord rounded-full px-4 py-2.5 bg-transparent text-[15px] outline-none focus:border-accent" />
          <button onClick={() => send(input)} disabled={busy || loading || !!chatError || !!me?.ai_terms_required || !input.trim()}
            className="bg-accent text-white rounded-full px-5 py-2.5 font-medium disabled:opacity-40">{t("send")}</button>
        </div>
      </div>

    </div>
  );
}
