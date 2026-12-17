"use client";

import { useEffect, useState } from "react";
import { api, errMsg } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

type Status = Awaited<ReturnType<typeof api.offerStudy>>;
type Actions = { data: Status; pending: boolean; change: (method: string, body?: object) => void;
  text: (en: string, hi: string, mixed: string) => string };

export function useOfferStudy(id: number | undefined, busy: boolean) {
  const { lang } = useI18n();
  const [state, setState] = useState<{ id: number; data: Status }>();
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  useEffect(() => {
    let active = true;
    if (id) void api.offerStudy(id).then(data => {
      if (active) setState({ id, data });
    }).catch(() => {});
    return () => { active = false; };
  }, [id]);
  if (!id || !state || state.id !== id) return {};
  const data = state.data;
  const text = (en: string, hi: string, mixed: string) => lang === "hi" ? hi : lang === "hinglish" ? mixed : en;
  async function change(method: string, body?: object) {
    if (!id || pending) return;
    setPending(true);
    setError("");
    try {
      if (method === "reminders") {
        const res = await api.predictionFollowups(!data.followups);
        setState({ id, data: { ...data, followups: res.followups_enabled } });
      } else {
        setState({ id, data: await api.offerStudy(id, method, body) });
      }
    } catch (e) { setError(errMsg(e)); }
    finally { setPending(false); }
  }
  const props = { data, change, text, pending: pending || busy };
  const alert = error && <p className="text-sm" role="alert">{error}</p>;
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
