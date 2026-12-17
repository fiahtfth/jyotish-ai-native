"use client";

import { useEffect, useRef, useState } from "react";
import { api, errMsg } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

type Status = Awaited<ReturnType<typeof api.offerStudy>>;
type Actions = { data: Status; pending: boolean; change: (method: string, body?: object) => void;
  text: (en: string, hi: string, mixed: string) => string };

export function useOfferStudy(id: number | undefined, busy: boolean) {
  const { lang } = useI18n();
  const [state, setState] = useState<{ id: number; data: Status }>();
  const [error, setError] = useState<{ id: number; message: string }>();
  const [pending, setPending] = useState(false);
  const [failed, setFailed] = useState<number>();
  const [retry, setRetry] = useState(0);
  const version = useRef(0);
  const data = state?.id === id ? state?.data : undefined;
  const checkinAt = !data?.due && data?.checkin_at;
  useEffect(() => {
    if (!id || pending) return;
    let loading = false, active = true;
    async function refresh() {
      if (!id || loading || document.hidden) return;
      loading = true;
      const request = ++version.current;
      try {
        const data = await api.offerStudy(id);
        if (active && version.current === request) {
          setState({ id, data });
          setFailed(undefined);
        }
      } catch {
        if (active && version.current === request) setFailed(id);
      } finally { loading = false; }
    }
    void refresh();
    window.addEventListener("online", refresh);
    window.addEventListener("focus", refresh);
    window.addEventListener("pageshow", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      active = false;
      window.removeEventListener("online", refresh);
      window.removeEventListener("focus", refresh);
      window.removeEventListener("pageshow", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [id, pending, retry]);
  useEffect(() => {
    if (!checkinAt || pending || failed === id) return;
    const delay = Date.parse(checkinAt) - Date.now();
    if (!Number.isFinite(delay)) return;
    const timer = window.setTimeout(() => setRetry(v => v + 1), delay < 0 ? 30_000 : Math.min(delay + 1000, 2_000_000_000));
    return () => window.clearTimeout(timer);
  }, [checkinAt, pending, id, failed, retry]);
  const text = (en: string, hi: string, mixed: string) => lang === "hi" ? hi : lang === "hinglish" ? mixed : en;
  if (!id) return {};
  if (failed === id) return { preferences: <div className="mt-3 text-sm" role="alert">
    {text("Couldn’t load follow-ups.", "फ़ॉलो-अप लोड नहीं हुए।", "Follow-ups load nahi hue.")}
    <button className={button} onClick={() => setRetry(v => v + 1)}>{text("Retry", "फिर कोशिश करें", "Phir try karein")}</button>
  </div> };
  if (!data) return {};
  async function change(method: string, body?: object) {
    if (!id || !data || pending) return;
    version.current++;
    setPending(true);
    setError(undefined);
    try {
      if (method === "reminders") {
        const res = await api.predictionFollowups(!data.followups);
        setState({ id, data: { ...data, followups: res.followups_enabled } });
      } else {
        setState({ id, data: await api.offerStudy(id, method, body) });
      }
    } catch (e) { setError({ id, message: errMsg(e) }); }
    finally { setPending(false); }
  }
  const props = { data, change, text, pending: pending || busy };
  const alert = error?.id === id && <p className="text-sm" role="alert">{error.message}</p>;
  return {
    preferences: <div className="mt-3 space-y-3 text-sm">
      <label className="flex gap-2 items-center">
        <input type="checkbox" disabled={props.pending} checked={!!data.followups} onChange={() => change("reminders")} />
        {text("Ask me how past forecasts turned out", "पिछली भविष्यवाणियों का नतीजा पूछें", "Pichhli predictions ka result poochhein")}
      </label>
      {(data.eligible || data.enrolled) && <Study key={id} {...props} />}
      {alert}
    </div>,
    checkin: data.due && <div className="rounded-2xl bg-card border border-bord p-4 text-sm">
      <Checkin key={id} {...props} />{alert}
    </div>,
  };
}

const button = "chat-action px-3 py-2 rounded-xl disabled:opacity-50";
const field = "block rounded-xl border border-bord p-2 bg-card w-full mt-1";

function Study({ data, pending, change, text }: Actions) {
  const [stage, setStage] = useState("");
  const [scheduled, setScheduled] = useState("");
  const [consent, setConsent] = useState(false);
  return <details className="space-y-3">
    <summary className="cursor-pointer font-semibold">{text("Job offer study · Optional", "नौकरी का प्रस्ताव · वैकल्पिक अध्ययन", "Job offer study · Optional")}</summary>
    <p>{text("Help compare chart readings with job search stage. We save your stage, optional interview date, calculated signals and answer with your profile. After 90 days we’ll ask about your first written offer. Free, even if no date was suggested. Withdraw anytime.",
      "तुलना के लिए आपकी नौकरी की तलाश का चरण, वैकल्पिक इंटरव्यू तारीख, गणना के संकेत और जवाब प्रोफ़ाइल के साथ सहेजेंगे। 90 दिन बाद पहले लिखित प्रस्ताव के बारे में मुफ़्त में पूछेंगे। आप कभी भी हट सकते हैं।",
      "Job search stage, optional interview date, chart signals aur jawab profile ke saath save honge. 90 din baad pehle written offer ka free check-in hoga. Kabhi bhi hat sakte hain.")}</p>
    {data.enrolled ? <>
      <p>{data.start} – {data.end} {data.completed && "✓"}</p>
      <button className={button} disabled={pending} onClick={() => {
        if (confirm(text("Delete your study data?", "अध्ययन का डेटा हटाएँ?", "Study data delete karein?"))) {
          setConsent(false); setScheduled(""); setStage(""); change("DELETE");
        }
      }}>{text("Withdraw and delete study data", "अध्ययन छोड़ें और डेटा हटाएँ", "Study se hat kar data delete karein")}</button>
    </> : <>
      <label className="block">{text("Current stage", "वर्तमान स्थिति", "Abhi ka stage")}
        <select className={field} value={stage} onChange={e => setStage(e.target.value)}>
          <option value="">—</option>
          <option value="not_searching">{text("Not looking", "तलाश में नहीं", "Job nahi dhoondh raha/rahi")}</option>
          <option value="applying">{text("Applying", "आवेदन कर रहे हैं", "Apply kar raha/rahi hoon")}</option>
          <option value="interviewing">{text("Interviewing", "इंटरव्यू चल रहे हैं", "Interviews chal rahe hain")}</option>
          <option value="awaiting_approval">{text("Final interview done, awaiting approval", "अंतिम इंटरव्यू के बाद मंज़ूरी का इंतज़ार", "Final interview ho gaya, approval ka intezar hai")}</option>
        </select>
      </label>
      {stage === "interviewing" && <label className="block">
        {text("Interview within the next 90 days (optional)", "अगले 90 दिन में इंटरव्यू की तारीख (वैकल्पिक)", "Agle 90 din mein interview date (optional)")}
        <input className={field} type="date" value={scheduled} onChange={e => setScheduled(e.target.value)} />
      </label>}
      <label className="flex gap-2">
        <input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)} />
        {text("I’m 18 or older and agree to participate.", "मेरी आयु 18 या अधिक है और मैं सहमत हूँ।", "Main 18+ hoon aur meri sahmati hai.")}
      </label>
      <button className={button} disabled={pending || !stage || !consent}
        onClick={() => change("POST", { consent, stage, scheduled: stage === "interviewing" && scheduled || undefined })}>
        {text("Join for free", "मुफ़्त जुड़ें", "Free join karein")}
      </button>
    </>}
  </details>;
}

function Checkin({ data, pending, text, change }: Actions) {
  const [day, setDay] = useState("");
  return <div className="space-y-2">
    <p>{text("Free check-in · Did you receive a written job offer?", "मुफ़्त सवाल · क्या आपको लिखित नौकरी का प्रस्ताव मिला?", "Free check-in · Kya written job offer mila?")}</p>
    <p>{data.start} – {data.end}</p>
    <label className="block">{text("First offer date if yes", "यदि हाँ, पहले प्रस्ताव की तारीख", "Haan toh pehle offer ki date")}
      <input className={field} type="date" min={data.start} max={data.end} value={day} onChange={e => setDay(e.target.value)} />
    </label>
    <div className="flex flex-wrap gap-2">
      <button className={button} disabled={pending || !day} onClick={() => change("PUT", { outcome: "happened", event_date: day })}>
        {text("Save date", "तारीख सहेजें", "Date save karein")}
      </button>
      {[["did_not", text("No", "नहीं", "Nahi")], ["unsure", text("Unsure", "पता नहीं", "Pata nahi")],
        ["skip", text("Skip", "छोड़ें", "Skip")]].map(([outcome, label]) =>
        <button key={outcome} className={button} disabled={pending} onClick={() => change("PUT", { outcome })}>{label}</button>)}
    </div>
  </div>;
}
