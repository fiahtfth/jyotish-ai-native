"use client";
import { useState } from "react";
import { api, type Msg, type PredictionsResponse } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

const chip = "rounded-full border border-bord bg-card px-3 py-2 text-xs hover:bg-bgsoft aria-pressed:bg-bgsoft aria-pressed:text-accent disabled:opacity-60";
const reasons = [
  ["Wrong question", "सवाल गलत समझा"], ["Wrong person", "गलत व्यक्ति"],
  ["Chart error", "कुंडली की गलती"], ["Incomplete", "अधूरा"],
  ["Too generic", "बहुत सामान्य"], ["Contradiction", "विरोधाभास"],
  ["Wrong language", "गलत भाषा"], ["Other", "अन्य"],
];
const matches = [["match", "Matched", "सही"], ["partial", "Partly", "आंशिक"],
  ["miss", "Missed", "गलत"], ["unsure", "Unsure", "पता नहीं"]];

export function ReadingFeedback({ m }: { m: Msg }) {
  const hi = useI18n().lang === "hi";
  const [vote, setVote] = useState(m.rating ?? 0);
  const [open, setOpen] = useState(false);
  const [pending, setPending] = useState(false);
  const [failed, setFailed] = useState(false);
  const [saved, setSaved] = useState(m.meta.past_ratings);
  const [answers, setAnswers] = useState<string[]>(m.meta.past_ratings ?? []);
  const checks = m.meta.past_checks ?? [];
  async function save(score?: number, comment = "") {
    setPending(true);
    setFailed(false);
    try {
      if (score === undefined) {
        await api.rateChecks(m.id, answers);
        setSaved(answers);
      } else {
        await api.rateReply(m.id, score, comment);
        setVote(score);
        setOpen(false);
      }
    } catch { setFailed(true); }
    finally { setPending(false); }
  }
  return <div className="mt-2 whitespace-normal text-muted text-xs">
    {checks.length > 0 && <div className="mb-2 space-y-2 border-t border-bord pt-2">
      {checks.map((item, i) => <label key={item.domain} className="flex items-center justify-between gap-1">
        {i + 1}. {item.label}
        <select disabled={pending || !!saved} className="rounded bg-bgsoft p-2" value={answers[i] || ""}
          onChange={e => { const a = answers.slice(); a[i] = e.target.value; setAnswers(a); }}>
          <option value="">{hi ? "चुनें" : "Select"}</option>
          {matches.map(([value, en, hindi]) => <option key={value} value={value}>{hi ? hindi : en}</option>)}
        </select>
      </label>)}
      {saved ? <p>{hi ? "जवाब दर्ज हुए" : "Responses saved"}</p> :
        <button className={chip} disabled={pending || checks.some((_, i) => !answers[i])}
          onClick={() => save()}>{hi ? "अंतिम जवाब दर्ज करें" : "Save final responses"}</button>}
    </div>}
    <div className="flex flex-wrap gap-1">
      <button className={chip} disabled={pending} aria-pressed={vote === 1}
        onClick={() => save(vote === 1 ? 0 : 1)}>{hi ? "उपयोगी" : "Helpful"}</button>
      <button className={chip} disabled={pending} aria-pressed={vote === -1} aria-expanded={open}
        onClick={() => setOpen(!open)}>{hi ? "सुधार चाहिए" : "Needs work"}</button>
      {vote !== 0 && <button className={chip} disabled={pending} onClick={() => save(0)}>{hi ? "हटाएँ" : "Undo"}</button>}
    </div>
    {open && <div className="mt-1 flex flex-wrap gap-1">{reasons.map(([en, hindi]) =>
      <button key={en} className={chip} disabled={pending} onClick={() => save(-1, en)}>{hi ? hindi : en}</button>)}</div>}
    {failed && <p role="alert">{hi ? "दर्ज नहीं हुआ। फिर कोशिश करें।" : "Couldn’t save. Please retry."}</p>}
  </div>;
}

export function ForecastHistory() {
  const hi = useI18n().lang === "hi";
  const [data, setData] = useState<PredictionsResponse>();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  async function load(action?: () => Promise<unknown>) {
    setBusy(true);
    setFailed(false);
    try {
      if (action) await action();
      setData(await api.predictions());
    } catch { setFailed(true); }
    finally { setBusy(false); }
  }
  const card = data?.scorecard;
  const today = new Date().toISOString().slice(0, 10);
  const due = data?.predictions.filter(p => p.forecast === "event_indicated" && p.window_end && p.window_end < today && !p.outcome);
  return <details onToggle={e => { if (e.currentTarget.open) void load(); }}>
    <summary className="cursor-pointer p-3">{hi ? "पूर्वानुमान के परिणाम" : "Forecast outcomes"}</summary>
    <div className="space-y-3 p-3 text-sm">
      {card && <p>{hi ? "आपके दर्ज परिणाम" : "Self-reported results"} · {card.hits} {hi ? "सही" : "hits"} · {card.misses} {hi ? "गलत" : "misses"} · {card.partial} {hi ? "आंशिक" : "partial"} · {card.unresolved} {hi ? "अनिर्णीत" : "unresolved"}</p>}
      {data && <label className="flex gap-2"><input type="checkbox" disabled={busy} checked={!!data.followups_enabled}
        onChange={e => { const enabled = e.target.checked; void load(() => api.predictionFollowups(enabled)); }} />
        {hi ? "चैट में परिणाम पूछें" : "Ask about outcomes in chat"}</label>}
      {due?.map(p => <form key={p.id} className="space-y-2 border-t border-bord pt-2" onSubmit={e => {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        const status = String(form.get("status"));
        const date = status === "happened" ? String(form.get("date") || "") : undefined;
        if (status === "happened" && !date) {
          e.currentTarget.querySelector("input")?.focus();
          return;
        }
        void load(() => api.predictionOutcome(p.id, status, date));
      }}>
        <p>{p.question}</p><p>{p.success_criteria || (p.window_start + " – " + p.window_end)}</p>
        <select className="bg-bgsoft p-2" name="status" aria-label={hi ? "परिणाम" : "Outcome"} required defaultValue="">
          <option value="" disabled>{hi ? "परिणाम चुनें" : "Choose outcome"}</option>
          <option value="happened">{hi ? "हुआ" : "Happened"}</option>
          <option value="did_not">{hi ? "नहीं हुआ" : "Didn’t happen"}</option>
          <option value="outside_window">{hi ? "अन्य समय में" : "Outside the window"}</option>
          <option value="partly">{hi ? "आंशिक" : "Partly"}</option>
          <option value="unsure">{hi ? "पता नहीं" : "Unsure"}</option>
        </select>
        <label className="block">{hi ? "हुआ तो तारीख ज़रूरी है" : "Date required if it happened"}
          <input type="date" name="date" max={today} className="block rounded bg-bgsoft p-2" /></label>
        <button className={chip} disabled={busy}>{hi ? "दर्ज करें" : "Save outcome"}</button>
      </form>)}
      {busy && <p role="status">…</p>}
      {failed && <button className={chip} onClick={() => load()}>{hi ? "फिर लोड करें" : "Couldn’t update. Reload"}</button>}
    </div>
  </details>;
}
