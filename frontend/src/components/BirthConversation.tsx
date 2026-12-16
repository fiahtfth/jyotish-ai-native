"use client";

import { useEffect, useRef, useState } from "react";
import { api, errMsg, TzError, type Place, type Profile, type ProfileIn } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

type Step = "relation" | "name" | "date" | "time" | "place" | "review";
const relations = ["spouse", "mother", "father", "son", "daughter", "brother", "sister", "friend", "other"];
const hindi = ["जीवनसाथी", "माँ", "पिता", "बेटा", "बेटी", "भाई", "बहन", "मित्र", "अन्य"];
const field = "w-full min-w-0 border border-bord rounded-xl px-3 py-2.5 bg-card text-base";
const primary = "rounded-full bg-accent text-white px-5 py-2.5 font-medium disabled:opacity-50";
const label = (p: Place) => [p.name, p.state, p.country].filter(Boolean).join(", ");

// Until confirmation, answers stay in this component, outside the chat transcript.
export default function BirthConversation({ accountName, family, cancel }: {
  accountName: string; family: boolean; cancel: () => void;
}) {
  const { t, lang } = useI18n();
  const hi = lang === "hi";
  const [name, setName] = useState(family ? "" : accountName);
  const [relation, setRelation] = useState(family ? "" : "self");
  const [permission, setPermission] = useState(false);
  const [day, setDay] = useState("");
  const [month, setMonth] = useState("");
  const [year, setYear] = useState("");
  const [hour, setHour] = useState("");
  const [minute, setMinute] = useState("");
  const [ampm, setAmpm] = useState("");
  const [precision, setPrecision] = useState<ProfileIn["birth_time_precision"]>("exact");
  const [query, setQuery] = useState("");
  const [places, setPlaces] = useState<Place[]>([]);
  const [place, setPlace] = useState<Place | null>(null);
  const [error, setError] = useState("");
  const [offsets, setOffsets] = useState<number[]>([]);
  const [saved, setSaved] = useState<Profile | null>(null);
  const [busy, setBusy] = useState(false);
  const [index, setIndex] = useState(0);
  const scroll = useRef<HTMLDivElement>(null);
  const steps: Step[] = [];
  if (family) steps.push("relation");
  if (family || !accountName) steps.push("name");
  steps.push("date", "time", "place", "review");
  const step = steps[index];
  const unknown = precision === "unknown";
  const person = name.trim();
  const [today] = useState(() => {
    const local = new Date();
    return Date.UTC(local.getFullYear(), local.getMonth(), local.getDate());
  });
  const date = new Date(Date.UTC(+year, +month - 1, +day));
  const validDate = !!month && +year >= 1900 && +year <= 2030 && date.getUTCDate() === +day &&
    date.getUTCMonth() === +month - 1 && date.getTime() <= today;
  const validTime = unknown || (+hour > 0 && +hour <= 12 && minute !== "" && +minute >= 0 && +minute < 60 && !!ampm);
  const dateText = validDate ? date.toLocaleDateString(hi ? "hi-IN" : "en-GB",
    { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }) : "";
  const clock = unknown ? t("precUnknown") : hour + ":" + minute.padStart(2, "0") + " " + ampm +
    (precision === "approximate" ? " · " + t("precApprox") : "");
  const prompts = {
    relation: t("profileRelation"),
    name: family ? (hi ? "उन्हें किस नाम से बुलाएँ?" : "What name should I use for them?") : t("callYou"),
    date: family ? (hi ? person + " की जन्म तारीख क्या है?" : "When was " + person + " born?")
      : (hi ? "आपकी जन्म तारीख क्या है?" : "What’s your date of birth?"),
    time: family ? (hi ? "उनका जन्म कितने बजे हुआ था?" : "What time were they born?")
      : (hi ? "आपका जन्म कितने बजे हुआ था?" : "What time were you born?"),
    place: family ? (hi ? "उनका जन्म किस शहर में हुआ था?" : "Which city were they born in?")
      : (hi ? "आपका जन्म किस शहर में हुआ था?" : "Which city were you born in?"),
    review: hi ? "क्या ये विवरण सही हैं? इन्हीं से मैं कुंडली बनाऊँगा।" : "Do these details look right? I’ll use them to prepare the chart.",
  };
  const answers = { relation: hi ? hindi[relations.indexOf(relation)] : relation, name: person,
    date: dateText, time: clock, place: place ? label(place) : "", review: "" };

  useEffect(() => {
    if (scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [index, error, offsets, saved]);
  useEffect(() => {
    if (step !== "place" || place || query.trim().length < 2) return;
    let stale = false;
    const timer = setTimeout(async () => {
      try {
        const results = await api.geoSearch(query.trim());
        if (!stale) {
          setPlaces(results);
          if (!results.length) setError(hi ? "शहर नहीं मिला। अंग्रेज़ी में लिखकर देखें।" : "I couldn’t find that city. Try a nearby town or use coordinates.");
        }
      } catch (e) { if (!stale) setError(errMsg(e)); }
    }, 250);
    return () => { stale = true; clearTimeout(timer); };
  }, [step, query, place, hi]);

  function go(next: number) {
    setError(""); setOffsets([]); setIndex(next);
  }

  async function save(fold: 0 | 1 | null = null) {
    if (!place || busy || saved || !validDate || !validTime || (family && !permission)) return;
    setBusy(true); setError("");
    try {
      const result = await api.createProfile({
        display_name: person, relation, permission_confirmed: family && permission,
        year: +year, month: +month, day: +day,
        hour: unknown ? 12 : +hour % 12 + (ampm === "PM" ? 12 : 0),
        minute: unknown ? 0 : +minute, second: 0, birth_time_precision: precision,
        place_name: place.name, place_state: place.state, place_country: place.country,
        latitude: place.latitude, longitude: place.longitude, time_basis: "zone",
        utc_offset_manual: null, dst_fold: fold, calc_preset: "default",
      });
      setSaved(result);
      if (!result.tz_warnings?.length && result.offset_source === "tzdb") window.location.reload();
    } catch (e) {
      if (e instanceof TzError && e.detail.code === "ambiguous_time") setOffsets(e.detail.offsets);
      else setError(errMsg(e));
    } finally { setBusy(false); }
  }

  function advance(e: React.FormEvent) {
    e.preventDefault();
    if (step === "date" && !validDate) return setError(hi ? "तारीख फिर से जाँचें।" : "Please check the birth date. It can’t be in the future.");
    if (step === "time" && !validTime) return setError(t("fillDateTime"));
    if (step === "place" && !place) return setError(t("pickPlace"));
    if (step === "review") void save();
    else go(index + 1);
  }

  const bubble = "w-fit max-w-[90%] bg-card border border-bord rounded-2xl rounded-bl-sm px-4 py-2.5 break-words";
  return <>
    <div className="steps" aria-hidden="true">
      {steps.map((key, i) => <span key={key} className={i <= index ? "bg-accent" : "bg-bord"} />)}
    </div>
    <div ref={scroll} className="flex-1 min-h-0 overflow-y-auto px-4 py-5 space-y-4 text-[15px] leading-relaxed" aria-live="polite">
      {!family && <p className={bubble}>{hi ? "नमस्ते" : "Namaste"}{accountName ? ", " + accountName : ""}.
        {hi ? " मैं ज्योतिष AI हूँ। आपकी कुंडली बनाने के लिए कुछ विवरण चाहिए।" : " I’m Jyotish AI. Let’s get your birth details so I can prepare your chart."}</p>}
      {steps.slice(0, index + 1).map((key, i) => <div key={key} className="space-y-3">
        <p className={bubble}>{prompts[key]}</p>
        {i < index && <div className="flex justify-end"><button type="button" disabled={busy || !!saved}
          onClick={() => go(i)} aria-label={(hi ? "बदलें " : "Edit ") + answers[key]}
          className="max-w-[85%] rounded-2xl rounded-br-sm px-4 py-2.5 bg-accent text-white text-left break-words">
          {answers[key]}</button></div>}
      </div>)}
      {step === "review" && <p className={bubble}>{person}<br/>{dateText}<br/>{clock}<br/>{answers.place}</p>}
      {saved && <p className={bubble}>{t("offsetUsed")} UTC{saved.utc_offset_hours >= 0 ? "+" : ""}{saved.utc_offset_hours} · {saved.offset_source} {saved.tz_warnings?.join(" ")}</p>}
      {error && <p role="alert" className="text-red-600 dark:text-red-300">{error}</p>}
    </div>
    <form key={step} onSubmit={advance} className="birth-fields bg-card border-t border-bord p-4 space-y-3 max-h-[58dvh] overflow-y-auto text-sm">
      {step === "relation" && <>
        <select required aria-label={t("profileRelation")} className={field} value={relation}
          onChange={e => { setRelation(e.target.value); setPermission(false); }}>
          <option value="" disabled>{t("profileRelation")}</option>
          {relations.map((r,i) => <option key={r} value={r}>{hi ? hindi[i] : r}</option>)}
        </select>
        <label className="flex gap-2 items-start"><input type="checkbox" required checked={permission}
          onChange={e => setPermission(e.target.checked)} className="mt-1"/>{t("profilePermission")}
          {hi ? " नाबालिग के लिए मैं माता-पिता या अभिभावक हूँ।" : " For a minor, I’m their parent or guardian."}</label>
      </>}
      {step === "name" && <input className={field} value={name} required placeholder={prompts.name} onChange={e => setName(e.target.value)}/>}
      {step === "date" && <div className="grid grid-cols-[1fr_1.6fr_1.15fr] gap-2">
        <input className={field} type="number" inputMode="numeric" min="1" max="31" required value={day} placeholder={t("day")} onChange={e => setDay(e.target.value)}/>
        <select className={field} required aria-label={t("month")} value={month} onChange={e => setMonth(e.target.value)}>
          <option value="" disabled>{t("month")}</option>{t("months").split("|").map((m,i) => <option key={m} value={i+1}>{m}</option>)}
        </select>
        <input className={field} type="number" inputMode="numeric" min="1900" max="2030" required value={year} placeholder={t("year")} onChange={e => setYear(e.target.value)}/>
      </div>}
      {step === "time" && <>
        <select className={field} aria-label={t("timeOfBirth")} value={precision} onChange={e => setPrecision(e.target.value as ProfileIn["birth_time_precision"])}>
          <option value="exact">{t("precExact")}</option><option value="approximate">{t("precApprox")}</option><option value="unknown">{t("precUnknown")}</option>
        </select>
        {unknown ? <p>{t("unknownTimeNote")}</p> : <div className="grid grid-cols-3 gap-2">
          <input className={field} type="number" inputMode="numeric" required min="1" max="12" value={hour} aria-label={t("hour12")} placeholder={t("hour12")} onChange={e => setHour(e.target.value)}/>
          <input className={field} type="number" inputMode="numeric" required min="0" max="59" value={minute} aria-label={t("minute12")} placeholder={t("minute12")} onChange={e => setMinute(e.target.value)}/>
          <div className="flex border border-bord rounded-xl overflow-hidden" role="radiogroup" aria-label="AM or PM">
            {["AM","PM"].map(a => <button className={"flex-1 " + (ampm === a ? "bg-accent text-white" : "")} type="button" role="radio" aria-checked={ampm === a} key={a} onClick={() => setAmpm(a)}>{a}</button>)}
          </div>
        </div>}
      </>}
      {step === "place" && <>
        <input className={field} required placeholder={t("placePh")} value={query} onChange={e => { setQuery(e.target.value); setPlaces([]); setPlace(null); setError(""); }}/>
        {places.map((p,i) => <button type="button" className="block w-full text-left p-2 hover:bg-bgsoft" key={i}
          onClick={() => { setPlace(p); setPlaces([]); setQuery(label(p)); go(index + 1); }}>{label(p)}</button>)}
        {!place && <a className="block text-muted underline" href={family ? "/birth?new=1" : "/birth"}>
          {t("manualCoords")} · {hi ? "अलग फ़ॉर्म में फिर से भरें" : "Start over in the detailed form"}
        </a>}
      </>}
      {offsets.length > 0 && <div>{t("dstChoose")}{offsets.map((v,i) => <button key={i} disabled={busy} type="button" className="block py-2 text-accent"
        onClick={() => save(i as 0|1)}>{i === 0 ? t("dstEarlier") : t("dstLater")} · UTC{v >= 0 ? "+" : ""}{v}</button>)}</div>}
      <div className="flex items-center gap-3">
        {saved ? <><a href="/birth" className="underline">{t("changeTime")}</a><button type="button" className={primary + " ml-auto"} onClick={() => window.location.reload()}>{t("confirmContinue")}</button></> : <>
          {family && <button type="button" disabled={busy} onClick={cancel}>{hi ? "रद्द करें" : "Cancel"}</button>}
          {index > 0 && <button type="button" className="p-2 text-muted" disabled={busy} onClick={() => go(index - 1)}>{t("back")}</button>}
          {!offsets.length && <button className={primary + " ml-auto"} disabled={busy || (step === "name" && !person) || (step === "place" && !place)}>
            {busy ? t("computing") : step === "review" ? (hi ? "सहेजें और आगे बढ़ें" : "Save and continue") : t("continue")}</button>}
        </>}
      </div>
    </form>
  </>;
}
