import type { ForecastCoverage, TimingCounts } from "@/lib/api";

const sources: Record<string, string> = {
  palm: "Palmistry only", numbers: "Numerology only", palm_and_numbers: "Palmistry and numerology",
  neither: "Neither addition", untracked: "Use unverified",
};
const steps = [
  ["days", "Screened"], ["slow_sign", "Slow transit in a target sign"],
  ["slow_charged", "Active subdivision with support"], ["slow_sav", "Overall bindu threshold"],
  ["slow_bav", "Planet bindu threshold"], ["both_contacts", "Fast transit on the same day"],
  ["qualified_days", "Passed initial timing checks"],
];
const stops = [
  ["dasha_main_contact", "Major or subperiod contact"], ["dasha_period_angle", "Angle between period lords"],
  ["dasha_yogini_angle", "Yogini angle"], ["dasha_yogini_contact", "Yogini contact"],
  ["dasha_chara_contact", "Chara contact"],
];

function Results({ rows, bySource = false }: { rows: Record<string, TimingCounts>; bySource?: boolean }) {
  if (!Object.keys(rows).length) return <p className="text-sm text-muted">No eligible records yet.</p>;
  return <ul className="divide-y divide-bord">
    {Object.entries(rows).sort(([a], [b]) => a.localeCompare(b)).map(([name, row]) =>
      <li key={name} className="py-2 text-sm tabular-nums">
        <h4 className="font-medium first-letter:uppercase">{bySource ? sources[name] : name.replaceAll("_", " ")}</h4>
        {!bySource && <p>{row.issued ?? 0} windows issued in {row.assessed ?? 0} registered assessments</p>}
        <p className="text-muted">{row.eligible ?? 0} eligible · {row.matured ?? 0} ended · {row.scored ?? 0} scored</p>
        {!!row.scored && <p>{row.hits ?? 0} within the window · {row.outside ?? 0} outside · {row.scored - (row.hits ?? 0) - (row.outside ?? 0)} did not happen</p>}
      </li>)}
  </ul>;
}

export default function TimingReview({ review }: { review: NonNullable<ForecastCoverage["timing_review"]> }) {
  const days = review.screen_days;
  return <details className="rounded-xl border border-bord bg-card p-4 space-y-3">
    <summary className="cursor-pointer font-semibold">Timing by event and reading method</summary>
    <p className="text-sm text-muted">Only verified registrations count here. Timing scores use unique prospective windows
      and a clear report after the window ends. A missing, partial or uncertain report stays unscored.</p>
    <h3 className="font-medium">By event</h3>
    <Results rows={review.events} />
    <h3 className="font-medium">Additional methods in the reply</h3>
    <p className="text-sm text-muted">These groups reflect verified use in the original reply.
      People chose different inputs, so the counts cannot show whether adding a method improved timing.</p>
    <Results rows={review.sources} bySource />
    {days.days > 0 && <>
      <h3 className="font-medium">Four-pillar timing checks</h3>
      <p className="text-sm text-muted">Days remaining across {review.screen_assessments.days} exact-time assessments with detailed checks.
        Final safeguards can still withhold a window.</p>
      <dl className="space-y-1 text-sm tabular-nums">{steps.map(([key, title]) =>
        <div key={key} className="flex justify-between gap-2"><dt>{title}</dt><dd>{days[key] ?? 0}</dd></div>)}</dl>
      <h4 className="font-medium">First dasha check that ruled out a day</h4>
      <dl className="space-y-1 text-sm tabular-nums">{stops.map(([key, title]) =>
        <div key={key} className="flex justify-between gap-2"><dt>{title}</dt><dd>{days[key] ?? 0}</dd></div>)}</dl>
      <p className="text-sm text-muted">Further exclusions · {days.incomplete} incomplete · {days.micro} micro-timing · {days.independent} insufficient independent support</p>
    </>}
  </details>;
}
