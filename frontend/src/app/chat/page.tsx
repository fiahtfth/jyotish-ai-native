"use client";
import CreditWallet, { type WalletControl } from "@/components/CreditWallet";
import RecoveryCode from "@/components/RecoveryCode";
import { useOfferStudy } from "@/components/OfferStudy";
import { ReadingFeedback } from "@/components/ReadingFeedback";
import ReadingWelcome from "@/components/ReadingWelcome";
import LanguagePicker from "@/components/LanguagePicker";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { useRouter } from "next/navigation";
import Image from "next/image";
import ClassicalEvidence from "@/components/ClassicalEvidence";
import { api, apiExtra, ApiError, clearToken, errMsg, streamSend, StreamBroken, token, type Me, type Msg, type ProfileItem } from "@/lib/api";
import type { ChartData } from "@/components/Chart";
import { useI18n } from "@/lib/i18n";
import { saveFile } from "@/lib/native";
import NorthChart from "@/components/Chart";
import Numerology from "@/components/Numerology";
import RedeemCoupon from "@/components/RedeemCoupon";
import GiftCredits from "@/components/GiftCredits";
import BirthDetails from "@/components/BirthDetails";
import BirthConversation from "@/components/BirthConversation";
import ServiceAgreement from "@/components/ServiceAgreement";
import PalmScan from "@/components/PalmScan";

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
  const { t, lang } = useI18n();
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [adding, setAdding] = useState(false);
  const [editingBirth, setEditingBirth] = useState(false);
  const [showRecovery, setShowRecovery] = useState(false);
  const [numerologyOpen, setNumerologyOpen] = useState(false);
  const [reload, setReload] = useState(0);
  const [downloading, setDownloading] = useState(false);
  const [palmError, setPalmError] = useState("");
  const [palmPending, setPalmPending] = useState(false);
  const [retry, setRetry] = useState<{id: string; text: string; profile?: number; language: string} | null>(null);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const dark = useSyncExternalStore(subscribeDark, getDark, getDarkServer);
  const settings = useRef<HTMLDialogElement>(null);
  const wallet = useRef<WalletControl>(null);
  const numerologyDialog = useRef<HTMLDialogElement>(null);
  const loadedProfile = useRef<number | undefined>(undefined);
  const [me, setMe] = useState<Me | null>(null);
  const [live, setLive] = useState<string | null>(null);
  const [bannerOff, setBannerOff] = useState(false);
  const [resendMsg, setResendMsg] = useState("");
  const composer = useRef<HTMLInputElement>(null);
  const palmTrigger = useRef<HTMLButtonElement>(null);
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
  useEffect(() => { document.documentElement.classList.toggle("dark", dark); }, [dark]);

  useEffect(() => {
    if (!token()) { router.replace("/login"); return; }
    let disposed = false;
    const load = async () => {
      if (sending.current) return;
      const version = ++loadVersion.current;
      try {
        const account = await api.me();
        if (disposed || version !== loadVersion.current || sending.current) return;
        const profileId = account.active_profile_id;
        if (loadedProfile.current !== profileId) {
          setAdding(false); setLoading(true); setInput(""); setMsgs([]); setQuotaNotice(""); setRetry(null); setPalmError("");
          settings.current?.close();
          numerologyDialog.current?.close();
          setNumerologyOpen(false);
          loadedProfile.current = profileId;
        }
        setMe(account);
        setCreditsRemaining(account.credits_remaining ?? null);
        if (!account.has_profile) { setChatError(""); return; }
        const history = await api.history(profileId);
        if (disposed || version !== loadVersion.current || sending.current) return;
        setMsgs(Array.isArray(history) ? history : history.messages || []);
        setChatError("");
      } catch (e) {
        if (!disposed && version === loadVersion.current) setChatError(errMsg(e));
      } finally {
        if (!disposed && version === loadVersion.current) setLoading(false);
      }
    };
    void load();
    const onFocus = () => { if (token()) void load(); else router.replace("/login"); };
    window.addEventListener("focus", onFocus);
    return () => { disposed = true; window.removeEventListener("focus", onFocus); };
  }, [router, reload]);

  useEffect(() => { if (msgs.length || busy) endRef.current?.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" }); }, [msgs, busy, live, adding]);

  function toggleDark() {
    localStorage.setItem("jyotish_dark", dark ? "0" : "1");
    darkSubs.forEach(cb => cb());
  }

  async function send(text: string, retryId?: string) {
    text = text.trim();
    if (!text || !me?.has_profile || sending.current || loading || chatError || me.ai_terms_required) return;
    const id = retryId || Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, "0")).join("");
    setRetry(null);
    sending.current = true;
    ++loadVersion.current;
    setInput(""); setBusy(true); setChatError(""); setQuotaNotice("");
    const optimisticId = tempId.current--;
    setMsgs(m => [...m, { id: optimisticId, role: "user", content: text, kind: "text", meta: {}, created_at: "" }]);
    try {
      setLive("");
      const submit = (cost?: number) => streamSend(text, d => setLive(l => (l ?? "") + d),
        me.active_profile_id, id, me.pricing_version, cost);
      const result = await submit().catch(e => {
        const price = e instanceof ApiError && e.status === 409 && /^Confirm reading cost · (\d+) credits$/.exec(e.message);
        if (!price) throw e;
        if (confirm(lang === "hi" ? "इस रीडिंग के लिए " + price[1] + " क्रेडिट लगेंगे। आगे बढ़ें?" :
          "Use " + price[1] + " credits for this reading?")) return submit(Number(price[1]));
        return null;
      });
      if (!result) {
        setMsgs(m => m.filter(x => x.id !== optimisticId));
        setInput(text);
        return;
      }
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
        if (e.message.includes("midnight UTC")) {
          // A more expensive reading can exceed the balance while some credits remain.
          void api.me().then(account => setCreditsRemaining(account.credits_remaining ?? 0)).catch(() => {});
        }
        setQuotaNotice(e.message);
      } else {
        setMsgs(m => m.filter(x => x.id !== optimisticId));
        setInput(text);
        if (e instanceof StreamBroken || e instanceof TypeError) {
          setRetry({ id, text, profile: me.active_profile_id, language: lang });
          setQuotaNotice(t("transportRetry"));
        } else {
          setChatError(errMsg(e) || t("somethingWrong"));
        }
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
    settings.current?.close();
    try {
      const data = await api.exportMe();
      await saveFile(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }), "jyotish-ai-my-data.json");
    } catch (e) { alert(errMsg(e)); }
  }

  async function toggleAi() {
    settings.current?.close();
    const off = me?.ai_processing_enabled === false;
    if (!confirm(t(off ? "aiResumeConfirm" : "aiWithdrawConfirm"))) return;
    try {
      if (off) await api.resumeConsent(); else await api.withdrawConsent();
      setMe(m => m ? { ...m, ai_processing_enabled: off, llm_consent: off } : m);
    } catch (e) { alert(errMsg(e)); }
  }

  async function deleteAccount() {
    settings.current?.close();
    if (!confirm(t("confirmDelete"))) return;
    try { await api.deleteMe(); } catch (e) {
      alert(e instanceof Error && e.message ? e.message : "Could not delete the account. Please try again.");
      return;
    }
    clearToken(); router.replace("/login");
  }

  async function reset() {
    if (sending.current || !me?.active_profile_id || !confirm(t("confirmChatDelete", { name: subject }))) return;
    settings.current?.close();
    sending.current = true;
    ++loadVersion.current;
    setBusy(true);
    try {
      await api.resetChat(me.active_profile_id);
      const h = await api.history(me.active_profile_id);
      setMsgs(Array.isArray(h) ? h : h.messages || []);
      setChatError("");
    } catch (e) { setChatError(errMsg(e)); }
    finally { setBusy(false); sending.current = false; }
  }

  const active = me?.profiles?.find(p => p.id === me.active_profile_id);
  const other = active && active.relation !== "self";
  const study = useOfferStudy(active && !other && !adding && !me?.ai_terms_required ? active.id : undefined, busy);
  const relationship: Record<string, string> = lang === "hi"
    ? { spouse: "जीवनसाथी", mother: "माँ", father: "पिता", son: "बेटा", daughter: "बेटी",
        brother: "भाई", sister: "बहन", friend: "मित्र", other: "अन्य" } : {};
  function profileName(p?: ProfileItem) {
    if (!p || p.relation === "self") return p?.display_name.trim() || me?.display_name.trim() || t("selfLabel");
    return p.display_name.trim() || relationship[p.relation] || p.relation;
  }
  const subject = profileName(active);
  const label = (p: ProfileItem) => {
    const role = p.relation === "self" ? t("selfLabel") : relationship[p.relation] || p.relation;
    return profileName(p) === role ? role : profileName(p) + " · " + role;
  };
  const greeting = t("welcomeTitle", { name: other || subject === t("selfLabel") ? "" : (lang === "hi" ? " " : ", ") + subject });

  async function selectProfile(p: ProfileItem) {
    if (sending.current) return;
    sending.current = true;
    ++loadVersion.current;
    setBusy(true);
    try {
      if (p.relation !== "self" && !p.permission_confirmed) {
        if (!confirm(t("profilePermission") + " (" + profileName(p) + ")")) return;
        await api.profilePermission(p.id, true);
      }
      await api.activateProfile(p.id);
      window.location.reload();
    } catch (e) { alert(errMsg(e)); }
    finally { sending.current = false; setBusy(false); }
  }

  async function downloadReport(profileId: number) {
    setDownloading(true);
    try { await apiExtra.downloadPdf(profileId); }
    catch (e) { alert(errMsg(e)); }
    finally { setDownloading(false); }
  }

  function addFamily() {
    settings.current?.close();
    setAdding(true);
  }

  const finishBirthEdit = useCallback(() => {
    settings.current?.close();
    setLoading(true);
    setInput("");
    setRetry(null);
    setReload(current => current + 1);
  }, []);

  function openNumerology() {
    const dialog = numerologyDialog.current;
    if (!dialog || dialog.open) return;
    settings.current?.close();
    dialog.showModal();
    setNumerologyOpen(true);
  }

  async function changePalm(remove: boolean) {
    if (!active || palmPending || (remove && !confirm(t("palmRemoveConfirm")))) return;
    setPalmPending(true);
    setPalmError("");
    try {
      const result = remove ? await apiExtra.deletePalm(active.id)
        : await apiExtra.setPalmUse(active.id, active.palm_enabled === false);
      setMe(current => current && { ...current, profiles: current.profiles?.map(p =>
        p.id === active.id ? { ...p, ...result } : p) });
      if (remove) {
        const history = await api.history(active.id);
        setMsgs(Array.isArray(history) ? history : history.messages || []);
      }
    } catch (e) { setPalmError(errMsg(e)); }
    finally { setPalmPending(false); }
  }

  const setup = me && !me.ai_terms_required && !chatError && (!me.has_profile || adding);
  const price = me?.question_cost;
  const resetTime = new Date();
  resetTime.setUTCHours(24, 0, 0, 0);
  const localTime = resetTime.toLocaleTimeString(lang === "hi" ? "hi-IN" : "en-IN", { hour: "numeric", minute: "2-digit" });
  const remaining = price && creditsRemaining !== null ? Math.floor(creditsRemaining / price) : null;
  const balanceNote = remaining !== null ? (lang === "hi"
    ? remaining + " रीडिंग शेष। मुफ़्त क्रेडिट " + localTime + " पर फिर मिलेंगे।"
    : remaining + (remaining === 1 ? " reading" : " readings") + " available. Free credits refresh at " + localTime + " local time.") : "";
  const action = "chat-action mt-2 block rounded-xl px-4 py-2 text-sm disabled:opacity-50";
  const promptDisabled = busy || loading || !!chatError || !!me?.ai_terms_required;
  const palmDisabled = promptDisabled || me?.ai_processing_enabled === false;
  const row = "flex w-full items-center justify-between gap-3 rounded-xl px-3 py-3 text-left hover:bg-bgsoft disabled:opacity-50";
  return (
    <div className="consultation h-dvh w-full min-w-0 flex flex-col max-w-2xl mx-auto">
      <header className="chat-masthead flex items-center gap-3">
        <Image src="/jyotish-mark.webp" alt="" width={40} height={40} unoptimized className="shrink-0" />
        <div className="min-w-0 flex-1">
          <div className="font-serif-astro">{t("appName")}</div>
          {me?.has_profile && !adding && <div className="chat-subject text-xs truncate">{t("forName", { name: active && other ? label(active) : subject })}</div>}
        </div>
        <button aria-label={t("accountSettings")} aria-haspopup="dialog" onClick={() => settings.current?.showModal()}
          className="chat-profile size-11 shrink-0 rounded-full font-semibold">
          {(me?.display_name || me?.email || "•")[0].toUpperCase()}
        </button>
      </header>
      {me && showRecovery && <RecoveryCode key={"recovery-" + me.id} onClose={() => setShowRecovery(false)} />}
      {me && <CreditWallet key={me.id} email={me.email} ref={wallet} onChange={w => {
        if (sending.current) return;
        setCreditsRemaining(w.balance.total);
        setMe(current => current && { ...current, carryover_credits: w.balance.promo + w.balance.purchased,
          question_cost: w.costs.question, reading_costs: w.costs, pricing_version: w.version });
        if (w.balance.total >= w.costs.question) setQuotaNotice(old => old.includes("midnight UTC") ? "" : old);
      }} />}
      <dialog ref={settings} aria-label={t(editingBirth ? "editBirth" : "accountSettings")} onClose={() => setEditingBirth(false)} onClick={e => {
        if (e.target === e.currentTarget) settings.current?.close();
      }} className="consultation-dialog">
        <div className="dialog-heading">
          <div className="min-w-0">
            <h2 className="font-serif-astro">{t(editingBirth ? "editBirth" : "accountSettings")}</h2>
            <p className="mt-1 truncate text-sm text-muted">{me?.email}</p>
          </div>
          <button type="button" className="dialog-close" aria-label={t("dismiss")}
            onClick={() => settings.current?.close()}>×</button>
        </div>
        <div className="p-4 text-sm">
          {editingBirth ? <BirthDetails onDone={finishBirthEdit} /> : <>
          <div className="space-y-2">
          {me?.has_profile && !adding && <>
            <details className="menu-group" name="account-group">
              <summary className="menu-summary">{t("menuProfiles")}</summary>
              <div className="px-2 pb-2">
                {me.profiles?.map(p => <button key={p.id} className={row} aria-pressed={p.is_active}
                  disabled={busy || (p.is_active && (p.relation === "self" || p.permission_confirmed))}
                  onClick={() => selectProfile(p)}>
                  <span className="break-all">{label(p)}</span>{p.is_active && <span>✓</span>}
                </button>)}
                <button onClick={addFamily} disabled={busy} className={row + " text-accent"}>{t("addProfile")}</button>
                <button onClick={() => setEditingBirth(true)} disabled={busy} className={row}>{t("editBirth")}</button>
              </div>
            </details>
            <details className="menu-group" name="account-group">
              <summary className="menu-summary">{t("menuReadingTools")}</summary>
              <div className="px-2 pb-2">
                {me.active_profile_id && <>
                  <details key={`palmistry-${me.active_profile_id}`}>
                    <summary className="menu-summary">{t("menuPalmistry")}</summary>
                    <div className="px-2 pb-2">
                      <button type="button" className={row} disabled={palmDisabled || palmPending}
                        onClick={() => {
                          settings.current?.close();
                          palmTrigger.current?.click();
                        }}>{t(active?.has_palm ? "palmReplace" : "palmSharePhoto")}</button>
                      {active?.has_palm && <>
                        <p className="px-3 text-muted">{t(active.palm_enabled === false ? "palmPaused" : "palmSaved")}</p>
                        <button className={row} disabled={busy || palmPending} onClick={() => changePalm(false)}>
                          {t(active.palm_enabled === false ? "palmEnable" : "palmDisable")}
                        </button>
                        <button className={row} disabled={busy || palmPending} onClick={() => changePalm(true)}>{t("palmRemove")}</button>
                        {palmError && <p role="alert" className="px-3 py-2">{palmError}</p>}
                      </>}
                    </div>
                  </details>
                  <button type="button" className={row} disabled={promptDisabled} aria-haspopup="dialog"
                    onClick={openNumerology}>{t("numerologyTitle")}</button>
                </>}
              </div>
            </details>
          </>}
          {me && <details className="menu-group" name="account-group">
            <summary className="menu-summary">{t("menuCredits")}</summary>
            <div className="px-2 pb-2">
              {creditsRemaining !== null && <div className="rounded-xl bg-bgsoft p-3">
                <p className="font-medium">{t("creditsLeft", { count: String(creditsRemaining) })}</p>
                {!!me.carryover_credits && creditsRemaining > 0 && <p className="text-muted">
                  {Math.min(me.carryover_credits, creditsRemaining)} {lang === "hi" ? "क्रेडिट की अवधि समाप्त नहीं होगी।" : "of these credits never expire."}
                </p>}
                <p className="text-muted">{balanceNote}</p>
                {price && <p className="text-muted">{t("creditPrice", { count: String(price) })}</p>}
              </div>}
              <button className={row} type="button" aria-haspopup="dialog" onClick={() => wallet.current?.open()}>
                {lang === "hi" ? "क्रेडिट और लेनदेन" : lang === "hinglish" ? "Credits aur transactions" : "View credits and activity"}
              </button>
              <RedeemCoupon key={me.id} disabled={busy} onBalance={(total, carryover) => {
                setCreditsRemaining(total);
                setMe(current => current && { ...current, carryover_credits: carryover });
                setQuotaNotice("");
              }} />
              {me.billing_admin && <a className={row} href="/admin/billing">Billing dashboard</a>}
              {me.is_admin && <>
                {!me.managed_gifts && <GiftCredits key={me.id} price={price} />}
                <a className={row} href="/admin/quality">{lang === "hi" ? "रीडिंग गुणवत्ता" : "Reading quality"}</a>
              </>}
            </div>
          </details>}
          <details className="menu-group" name="account-group">
            <summary className="menu-summary">{t("menuPreferences")}</summary>
            <div className="px-2 pb-2">
              <button onClick={toggleDark} className={row} aria-pressed={dark}>
                {t("appearance")}<span className="text-accent">{dark ? t("dark") : t("light")}</span>
              </button>
              <LanguagePicker disabled={busy} />
              {study.preferences}
            </div>
          </details>
          <details className="menu-group" name="account-group">
            <summary className="menu-summary">{t("privacyData")}</summary>
            <div className="pl-3">
              <button type="button" aria-haspopup="dialog" className={row} onClick={() => setShowRecovery(true)}>{t("recoveryTitle")}</button>
              <button onClick={downloadData} className={row}>{t("download")}</button>
              <button onClick={toggleAi} className={row}>
                {me?.ai_processing_enabled === false ? t("aiResume") : t("aiWithdraw")}
              </button>
              <a href="/terms" className={row}>{t("termsLink")}</a>
              <a href="/privacy" className={row}>{t("privacyPolicy")}</a>
              <button disabled={busy || !msgs.length || !!chatError} onClick={reset} className={row + " text-red-600 dark:text-red-300"}>{t("deleteChat")}</button>
              <button disabled={busy} onClick={deleteAccount} className={row + " text-red-600 dark:text-red-300"}>{t("deleteAccount")}</button>
            </div>
          </details>
          </div>
          <button onClick={() => { clearToken(); router.replace("/login"); }} className={row + " mt-2 border-t border-bord"}>{t("signOut")}</button>
          </>}
        </div>
      </dialog>

      {me?.active_profile_id && !setup && <dialog ref={numerologyDialog} aria-label={t("numerologyTitle")}
        onClose={e => { if (!e.currentTarget.open) setNumerologyOpen(false); }}
        onClick={e => { if (e.target === e.currentTarget) e.currentTarget.close(); }}
        className="consultation-dialog">
        <div className="dialog-heading">
          <h2 className="font-serif-astro">{t("numerologyTitle")}</h2>
          <button type="button" className="dialog-close" aria-label={t("dismiss")}
            onClick={() => numerologyDialog.current?.close()}>×</button>
        </div>
        <div className="p-4 text-sm">
          {numerologyOpen && <Numerology key={me.active_profile_id} id={me.active_profile_id}
            profiles={me.profiles || []} disabled={busy} />}
        </div>
      </dialog>}

      {me && me.email_verified === false && me.email_delivery !== false && !bannerOff && (
        <div className="flex items-center justify-between gap-2 px-4 py-1.5 text-xs bg-accentsoft text-accent" role="status">
          <span>{resendMsg || t("verifyBanner")}</span>
          <span className="flex items-center gap-2">
            <button onClick={resendVerify} className="underline">{t("resend")}</button>
            <button onClick={() => setBannerOff(true)} aria-label={t("dismiss")} className="font-bold">×</button>
          </span>
        </div>
      )}

      {setup && me ? <BirthConversation key={me.id} accountName={me.display_name.trim()}
        family={adding} cancel={() => setAdding(false)} /> : <>
      <main className="chat-thread flex-1 min-h-0 overflow-y-auto space-y-4">
        {loading && <div className="text-center text-muted text-sm mt-10">{t("drawing")}</div>}
        {!loading && !chatError && me && !msgs.length && (
          <ReadingWelcome greeting={greeting} prompt={other ? t("helloOther", { name: subject }) : t("helloSelf")}
            note={balanceNote}
            onChoose={other || busy || me.ai_terms_required || input.trim() ? undefined : text => {
              setInput(text);
              composer.current?.focus();
            }} />
        )}
        {msgs.map(m => {
          const audit = m.meta.classical || m.meta.analysis?.classical;
          const mine = m.role === "user";
          return (
            <div key={m.id} className={`flex ${mine ? "justify-end" : "justify-start"}`}>
              <div className="min-w-0 max-w-[91%]">
              <div className={`chat-message whitespace-pre-wrap ${mine ? "chat-message--mine" : "chat-message--reply"}`}>
                {/* calculations stay internal; shown only when the user explicitly asked for details */}
                {audit && m.meta.expanded && <ClassicalEvidence audit={audit} expanded />}
                {m.meta.notice && <div className="mb-2 text-xs text-muted">{m.meta.notice}</div>}
                <span>{m.content}</span>
                {!mine && !!m.meta.pdf_profile_id && m.meta.pdf_profile_id === me?.active_profile_id && (
                  <button className={action} disabled={busy || downloading}
                    onClick={() => downloadReport(m.meta.pdf_profile_id!)}>
                    {downloading ? "…" : lang === "hi" ? "PDF डाउनलोड करें" : "Download PDF"}
                  </button>
                )}
                {!mine && m === msgs[msgs.length - 1] && (
                  <>
                    {!!m.meta.followup?.id && m.meta.followup.options?.map(option => <button key={option} type="button"
                      className={action} disabled={busy} onClick={() => send(option)}>{option}</button>)}
                    {!!m.meta.palm_capture_profile_id && m.meta.palm_capture_profile_id === me?.active_profile_id && (
                      <button type="button" className={action} disabled={palmDisabled}
                        onClick={() => palmTrigger.current?.click()}>{t("palmSharePhoto")}</button>
                    )}
                    {me?.profiles?.filter(p => m.meta.profile_choices?.includes(p.id) && !p.is_active)
                      .map(p => <button className={action} key={p.id} disabled={busy}
                        onClick={() => selectProfile(p)}>{label(p)}</button>)}
                    {m.meta.add_profile && <button disabled={busy} className={action} onClick={addFamily}>{t("addProfile")}</button>}
                  </>
                )}
                {m.meta.expanded && m.meta.career_result?.roles && m.meta.career_result.roles.length > 0 && (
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
                {m.meta.expanded && m.meta.report?.domains?.map(d => d.analysis?.classical && (
                  <ClassicalEvidence key={d.domain} label={d.domain.charAt(0).toUpperCase() + d.domain.slice(1) + " calculations"}
                    audit={d.analysis.classical} expanded={false} />
                ))}
                {m.kind === "chart" && !!m.meta?.chart && (
                  <div className="mt-3 bg-bgsoft rounded-xl p-3">
                    <NorthChart varga={vargaOf(m)} chart={chartOf(m.meta.chart)} moonChart={!!m.meta.chandra_lagna} />
                  </div>
                )}
                {m.kind === "palm" && m.meta.palm && (
                  <div className="mt-3 space-y-2 whitespace-normal">
                    {m.meta.palm.annotated && (
                      <img src={"data:image/png;base64," + m.meta.palm.annotated} alt={t("palmPreview")}
                        className="w-full rounded-xl border border-bord" />
                    )}
                    {([["heart_line", t("palmHeart")], ["head_line", t("palmHead")], ["life_line", t("palmLife")],
                       ["fate_line", t("palmFate")], ["minor_lines", t("palmMinor")],
                       ["mounts", t("palmMounts")], ["summary", t("palmSummary")]] as const)
                      .filter(([key]) => m.meta.palm?.sections?.[key])
                      .map(([key, label]) => (
                        <details key={key} className="rounded-xl bg-bgsoft px-3 py-2 text-sm">
                          <summary className="cursor-pointer font-medium text-accent">{label}</summary>
                          <p className="mt-1.5 leading-relaxed">{m.meta.palm?.sections?.[key]}</p>
                        </details>
                      ))}
                    <p className="text-xs text-muted">{t("palmInterpretive")}</p>
                  </div>
                )}
                {m.kind === "palm_match" && m.meta.palm_match && (
                  <div className="mt-3 space-y-2 whitespace-normal">
                    {m.meta.palm_match.kundli_note && (
                      <p className="rounded-xl bg-bgsoft px-3 py-2 text-sm text-muted">{m.meta.palm_match.kundli_note}</p>
                    )}
                    {([["emotional_bond", t("palmEmotional")], ["mental_harmony", t("palmMental")],
                       ["life_path", t("palmLifePath")], ["challenges", t("palmChallenges")],
                       ["guidance", t("palmGuidance")], ["summary", t("palmSummary")]] as const)
                      .filter(([key]) => m.meta.palm_match?.sections?.[key])
                      .map(([key, label]) => (
                        <details key={key} className="rounded-xl bg-bgsoft px-3 py-2 text-sm">
                          <summary className="cursor-pointer font-medium text-accent">{label}</summary>
                          <p className="mt-1.5 leading-relaxed">{m.meta.palm_match?.sections?.[key]}</p>
                        </details>
                      ))}
                    <p className="text-xs text-muted">{t("palmInterpretive")}</p>
                  </div>
                )}

              </div>
              {!mine && m.id > 0 && m.kind === "text" && !m.meta.service_free && <ReadingFeedback m={m} />}
              </div>
            </div>
          );
        })}
        {busy && live ? (
          <div className="flex justify-start">
            <div className="chat-message chat-message--reply max-w-[91%] whitespace-pre-wrap">
              {live}
            </div>
          </div>
        ) : busy && (
          <div className="flex"><div className="chat-message chat-message--reply text-muted">
            <span className="motion-safe:animate-pulse" role="status">{t("thinking")}</span>
          </div></div>
        )}
        {quotaNotice && (
          <div className="flex justify-start">
            <div role="status" className="max-w-[85%] rounded-2xl rounded-bl-sm border border-amber-500/30 bg-amber-500/15 px-4 py-2.5 text-sm leading-relaxed text-amber-800 dark:text-amber-200">
              {quotaNotice.includes("midnight UTC") && balanceNote ? balanceNote : quotaNotice}
              {quotaNotice.includes("midnight UTC") && <button className={action} type="button"
                onClick={() => wallet.current?.open()}>{lang === "hi" ? "क्रेडिट देखें" : "View credits"}</button>}
            </div>
          </div>
        )}
        {study.checkin}
        <div ref={endRef} />
      </main>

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
      <div className="composer">
        {price != null && remaining != null && <p className="composer-meta">
          <strong>{t("readingAllowance", { count: String(remaining) })}</strong> · {t("readingCost", { count: String(price) })} · {t("lookupFree")}
        </p>}
        {retry && retry.profile === me?.active_profile_id && retry.language === lang && input.trim() === retry.text && (
          <button className="mb-1 min-h-11 px-2 text-sm text-accent underline" disabled={busy} onClick={() => send(retry.text, retry.id)}>
            {t("retryTurn")}
          </button>
        )}
        <div className="composer-bar">
          {me?.active_profile_id && <PalmScan key={me.active_profile_id} price={me.reading_costs?.palm ?? price}
            compatibilityPrice={me.reading_costs?.compatibility} version={me.pricing_version} profileId={me.active_profile_id} profiles={me.profiles}
            triggerRef={palmTrigger} disabled={palmDisabled}
            onDone={result => {
              // the traced overlay is returned once for immediate display; it is
              // never stored server-side, so history shows the reading text only
              const added = result.messages.map(x =>
                x.kind === "palm" && result.annotated_image
                  ? { ...x, meta: { ...x.meta, palm: { ...x.meta.palm, annotated: result.annotated_image } } }
                  : x);
              setCreditsRemaining(result.credits_remaining);
              setMsgs(m => {
                const ids = new Set(added.map(x => x.id));
                return [...m.filter(x => !ids.has(x.id)), ...added];
              });
              // the scan count per profile changed — refresh the account snapshot
              if (me.profiles) void api.me().then(setMe).catch(() => {});
              setQuotaNotice("");
            }}
            onCompatDone={result => {
              const added = result.messages;
              setCreditsRemaining(result.credits_remaining);
              setMsgs(m => {
                const ids = new Set(added.map(x => x.id));
                return [...m.filter(x => !ids.has(x.id)), ...added];
              });
              setQuotaNotice("");
            }}
            onError={message => setQuotaNotice(message)} />}
          {me?.active_profile_id && <button type="button"
            onClick={openNumerology} disabled={promptDisabled} aria-haspopup="dialog"
            aria-label={t("numerologyTitle")} title={t("numerologyTitle")}
            className="composer-tool composer-tool--numerology">
            <svg aria-hidden="true" className="mx-auto" width="21" height="21" viewBox="0 0 24 24"
              fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
              <rect x="3" y="3" width="18" height="18" rx="4" />
              <path d="M9 3v18m6-18v18M3 9h18M3 15h18" />
            </svg>
          </button>}
          <input ref={composer} value={input} onChange={e => { setInput(e.target.value); setRetry(null); }}
            onKeyDown={e => { if (e.key === "Enter" && !e.nativeEvent.isComposing) { e.preventDefault(); if (!retry || retry.language !== lang || retry.text !== input.trim()) void send(input); } }}
            aria-label={t("askPh")} disabled={!me || loading || !!chatError || !!me.ai_terms_required}
            placeholder={t("askPh")}
            className="composer-input flex-1 min-w-0 bg-transparent" />
          <button onClick={() => send(input)} disabled={busy || !me || loading || !!chatError || !!me.ai_terms_required || (retry?.language === lang && retry.text === input.trim()) || !input.trim()}
            aria-label={t("send")} title={t("send")} className="send bg-accent text-white size-11 shrink-0">
            <svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M12 20V4m-7 7 7-7 7 7"/></svg></button>
        </div>
      </div>
      </>}
    </div>
  );
}
