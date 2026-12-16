"use client";

import { useRef, useState } from "react";
import { apiExtra, type ProfileItem } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

type Digit = { root: number; steps: number[]; master: number | null; debt: number | null; matches?: string[] };
type Pair = { chaldean: Digit; pythagorean: Digit };
export type NumberReport = {
  as_of: string; mulank: Digit; bhagyank: Digit; themes: Record<number, [string, string]>;
  name: Pair | null; business?: Pair; alternate?: Pair; target?: number;
  cycles: { year: Digit; month: Digit; day: Digit };
  grid: string[][]; missing: number[]; repeated: Record<string, number>;
  mobile?: { number: Digit; matches: string[]; repeated: Record<string, number> };
  variants?: (Pair & { spelling: string })[];
  compatibility?: { other: Record<string, number>; matches: [string, string][]; shared_missing: number[]; complementary: number[] };
  notes: string[];
};

const field = "mt-1 block w-full min-w-0 rounded-xl bg-card border border-bord px-3 py-2 text-base";
const counts = (data: Record<string, number>) => Object.entries(data).map(([n, c]) => n + " × " + c).join(", ") || "—";

export default function Numerology({ id, profiles, disabled }: { id: number; profiles: ProfileItem[]; disabled: boolean }) {
  const { lang } = useI18n();
  const hi = lang === "hi";
  const [report, setReport] = useState<NumberReport>();
  const [expanded, setExpanded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const output = useRef<HTMLDivElement>(null);
  const base = (key: string) => key === "mulank" ? (hi ? "मूलांक" : "Mulank") : (hi ? "भाग्यांक" : "Bhagyank");

  async function calculate(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy || disabled) return;
    const fields = new FormData(e.currentTarget);
    const value = (key: string) => String(fields.get(key) || "").trim();
    const mobile = value("mobile").replace(/[\s()-]/g, "").replace(/^\+/, "");
    setError("");
    setReport(undefined);
    if (mobile && !/^[0-9]{7,15}$/.test(mobile)) {
      setError(hi ? "7 से 15 अंक लिखें।" : "Use 7 to 15 digits for the mobile number.");
      return;
    }
    setBusy(true);
    try {
      const result = await apiExtra.numerology({
        profile_id: id, on: value("on") || null, name: value("name"),
        alternate: value("alternate"), business: value("business"),
        target: Number(value("target")) || null, partner_id: Number(value("partner")) || null,
        frequencies: mobile ? Array.from({ length: 10 }, (_, i) => mobile.split(String(i)).length - 1) : null,
      });
      setReport(result);
      requestAnimationFrame(() => output.current?.focus());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Please try again.");
    } finally { setBusy(false); }
  }

  function line(label: string, d: Digit) {
    return <div className="border-b border-bord py-2">
      <div className="flex justify-between gap-2"><span>{label}</span>
        <strong className="text-accent">{d.steps.join(" → ")}</strong>
      </div>
      <p className="text-xs text-muted">{report?.themes[d.root][hi ? 1 : 0]}
        {d.master && " · " + (hi ? "मास्टर " : "Master ") + d.master}
        {d.debt && " · " + (hi ? "कर्म ऋण " : "Karmic debt ") + d.debt}
        {!!d.matches?.length && " · " + (hi ? "मेल " : "Matches ") + d.matches.map(base).join(", ")}
      </p>
    </div>;
  }
  function pair(title: string, data: Pair) {
    return <section><h4 className="font-semibold break-words">{title}</h4>
      {line(hi ? "कैल्डियन" : "Chaldean", data.chaldean)}
      {line(hi ? "पाइथागोरियन" : "Pythagorean", data.pythagorean)}
    </section>;
  }
  const cmp = report?.compatibility;
  return <details className="open:bg-bgsoft rounded-xl" onToggle={e => {
    if (e.target !== e.currentTarget) return;
    setExpanded(e.currentTarget.open);
    if (!e.currentTarget.open) { setReport(undefined); setError(""); }
  }}>
    <summary className="cursor-pointer p-3">{hi ? "अंक ज्योतिष" : "Numerology"}</summary>
    {expanded && <form onSubmit={calculate} onChange={() => setReport(undefined)} autoComplete="off" className="px-3 pb-4">
      <p className="mb-3 text-muted">{hi ? "प्रोफ़ाइल की जन्मतिथि से गणना मुफ़्त है।" : "Uses the saved birth date. No credits needed."}</p>
      <fieldset disabled={busy || disabled} className="min-w-0 space-y-3">
        <label className="block">{hi ? "नाम अंग्रेज़ी में" : "Name in Roman letters"}
          <input name="name" className={field} maxLength={100} placeholder={profiles.find(p => p.id === id)?.display_name} />
        </label>
        <details><summary className="cursor-pointer py-1 text-accent">{hi ? "अन्य विकल्प" : "Date, mobile, business & compatibility"}</summary>
          <div className="grid min-w-0 grid-cols-1 gap-3 pt-2">
            <label>{hi ? "गणना की तारीख" : "Cycle date"}<input name="on" type="date" className={field}/></label>
            <label>{hi ? "मोबाइल नंबर" : "Mobile number"}<input name="mobile" type="tel" inputMode="tel" className={field} maxLength={25}/>
              <span className="text-xs text-muted">{hi ? "हर अंक की गिनती भेजी जाती है। देश कोड हटाएँ।" : "Omit the country code. Only digit counts are sent."}</span></label>
            <label>{hi ? "व्यवसाय का नाम" : "Business name"}<input name="business" maxLength={100} className={field}/></label>
            <label>{hi ? "वैकल्पिक वर्तनी" : "Alternative spelling"}<input name="alternate" maxLength={100} className={field}/></label>
            <label>{hi ? "कैल्डियन लक्ष्य" : "Chaldean target for spelling ideas"}
              <select name="target" className={field}><option value="">{base("bhagyank")}</option>
                {[1,2,3,4,5,6,7,8,9].map(n => <option key={n}>{n}</option>)}</select></label>
            <label>{hi ? "प्रोफ़ाइल से मिलान" : "Compare with another profile"}
              <select name="partner" className={field}><option value="">—</option>
                {profiles.filter(p => p.id !== id && (p.relation === "self" || p.permission_confirmed)).map(p =>
                  <option key={p.id} value={p.id}>{p.display_name || p.relation}</option>)}</select></label>
          </div>
        </details>
        <button className="w-full rounded-xl py-3 bg-accent text-white disabled:opacity-50">{busy ? "…" : hi ? "गणना करें" : "Calculate numbers"}</button>
      </fieldset>
      {error && <p role="alert" className="mt-2">{error}</p>}
    </form>}
    {expanded && report && <div ref={output} tabIndex={-1} className="rounded-xl bg-card border border-bord p-3 space-y-4">
      <section><h3 className="font-serif-astro text-xl">{hi ? "जन्म अंक" : "Birth numbers"}</h3>
        {line(base("mulank"), report.mulank)}{line(base("bhagyank"), report.bhagyank)}
      </section>
      {report.name ? pair(hi ? "नामांक" : "Name numbers", report.name) :
        <p>{hi ? "नामांक के लिए अंग्रेज़ी में नाम लिखें।" : "Enter a Roman spelling for name analysis."}</p>}
      <section><h4 className="font-semibold">{hi ? "व्यक्तिगत चक्र" : "Personal cycles"} · {report.as_of}</h4>
        {line(hi ? "वर्ष" : "Year", report.cycles.year)}{line(hi ? "महीना" : "Month", report.cycles.month)}{line(hi ? "दिन" : "Day", report.cycles.day)}
      </section>
      <section><h4 className="font-semibold">Lo Shu</h4>
        <table aria-label="Lo Shu" className="my-2 w-full table-fixed border-separate border-spacing-1">
          <tbody>{report.grid.map((row, r) => <tr key={r}>{row.map((cell, col) =>
            <td key={col} className="rounded-lg p-2 text-center text-accent bg-accentsoft break-all">
              {cell || <><span aria-hidden="true">—</span><span className="sr-only">{hi ? "खाली" : "Empty"}</span></>}
            </td>)}</tr>)}</tbody>
        </table>
        <p>{hi ? "अनुपस्थित" : "Missing"} · {report.missing.join(", ") || "—"}</p>
        <p>{hi ? "दोहराए गए" : "Repeated"} · {counts(report.repeated)}</p>
      </section>
      {report.mobile && <section>{line(hi ? "मोबाइल" : "Mobile", {...report.mobile.number, matches: report.mobile.matches})}
        <p>{hi ? "दोहराए गए" : "Repeated"} · {counts(report.mobile.repeated)}</p></section>}
      {report.business && pair(hi ? "व्यवसाय" : "Business name", report.business)}
      {report.alternate && pair(hi ? "वैकल्पिक नाम" : "Alternative spelling", report.alternate)}
      {cmp && <section className="space-y-1"><h4 className="font-semibold">{hi ? "अंक मिलान" : "Compatibility"}</h4>
        <p>{hi ? "दूसरी प्रोफ़ाइल" : "Other profile"} · {base("mulank")} {cmp.other.mulank}, {base("bhagyank")} {cmp.other.bhagyank}</p>
        <p>{hi ? "समान अंक" : "Matches"} · {cmp.matches.map(([a,b]) => base(a) + " ↔ " + base(b)).join(", ") || "—"}</p>
        <p>{hi ? "दोनों में अनुपस्थित" : "Missing in both"} · {cmp.shared_missing.join(", ") || "—"}</p>
        <p>{hi ? "केवल एक में" : "Present in just one grid"} · {cmp.complementary.join(", ") || "—"}</p>
      </section>}
      {report.name && <details><summary className="cursor-pointer text-accent">{hi ? "वर्तनी सुझाव" : "Spelling ideas"} · {report.target}</summary>
        {report.variants?.length ? report.variants.map(v => <div key={v.spelling} className="mt-3">{pair(v.spelling,v)}</div>) :
          <p>{report.name.chaldean.root === report.target ? (hi ? "लक्ष्य पहले से मिलता है।" : "Your spelling already matches.")
            : (hi ? "एक बदलाव से मेल नहीं मिला।" : "No match from a single letter repetition or removal of a double letter.")}</p>}
      </details>}
      <details><summary className="cursor-pointer text-accent">{hi ? "मास्टर अंक और कर्म ऋण" : "Master numbers and karmic debt"}</summary>
        <p className="mt-2 text-sm text-muted">{hi
          ? "ये अंक कम करने के दौरान दिखने वाले पारंपरिक नाम हैं। इनसे आपके चरित्र या भविष्य का फैसला नहीं होता।"
          : "These are traditional labels for numbers that appear during reduction. They describe symbolic themes and do not determine character or future events."}</p>
      </details>
      {!hi && <details><summary className="cursor-pointer text-accent">How to read these numbers</summary>
        {report.notes.map(note => <p key={note} className="mt-2">{note}</p>)}</details>}
      <p className="text-xs text-muted">{hi ? "ये प्रतीकात्मक संकेत हैं। नाम बदलना ज़रूरी नहीं है।" : "These are symbolic themes. Spelling changes are optional and cannot guarantee results."}</p>
    </div>}
  </details>;
}
