"use client";

import TimingReview from "./TimingReview";
import Link from "next/link";
import { useState } from "react";
import { api, errMsg, type QualityMetrics, type ForecastCoverage } from "@/lib/api";

function Counts({ title, rows }: { title: string; rows: Record<string, number> }) {
  return <section className="min-w-0 wrap-anywhere rounded-xl border border-bord bg-card p-4">
    <h2 className="font-semibold mb-2">{title}</h2>
    {Object.keys(rows).length ? <dl>
      {Object.entries(rows).map(([label, count]) => <div className="flex justify-between gap-3 py-1" key={label}>
        <dt>{label.replaceAll("_", " ")}</dt><dd>{count}</dd>
      </div>)}
    </dl> : <p className="text-muted">No records in this sample.</p>}
  </section>;
}

export default function QualityDashboard() {
  const [data, setData] = useState<{ quality: QualityMetrics; coverage: ForecastCoverage }>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function load() {
    setError("");
    setBusy(true);
    try {
      const [quality, coverage] = await Promise.all([api.responseQuality(), api.forecastCoverage()]);
      setData({ quality, coverage });
    } catch (err) {
      setData(undefined);
      setError(errMsg(err));
    } finally { setBusy(false); }
  }

  const quality = data?.quality;
  const coverage = data?.coverage;
  return <main className="mx-auto max-w-3xl p-5 space-y-4">
    <Link href="/chat" className="text-accent underline">Back to Jyotish AI</Link>
    <h1 className="font-serif-astro text-3xl">Reading quality</h1>
    <p className="text-muted">Aggregate response and forecast data for administrators.</p>
    <button className="min-h-11 px-4 bg-accent text-white rounded-xl" onClick={load} disabled={busy}>
      {busy ? "Loading report…" : "Load report"}
    </button>
    {error && <p role="alert">{error}</p>}
    {quality && coverage && <>
      <p>Recent replies · {quality.sample} ({quality.timed_sample} with timing)</p>
      <p>Forecast assessments since {new Date(coverage.since).toLocaleDateString()} · {coverage.recorded_assessments}</p>
      {coverage.timing_review && <TimingReview review={coverage.timing_review} />}
      <div className="grid gap-3 sm:grid-cols-2">
        <Counts title="Turn duration in milliseconds" rows={quality.turn_duration_ms} />
        <Counts title="Provider attempts by purpose" rows={quality.attempts_by_purpose} />
        <Counts title={`Provider tokens reported for ${quality.attempts_with_reported_usage} attempts`} rows={quality.reported_tokens} />
        <Counts title="Incomplete replies charged" rows={{ "detected cases": quality.charged_incomplete }} />
        <Counts title="Negative feedback categories" rows={quality.reasons} />
        <Counts title="Forecast decisions" rows={coverage.recorded_decisions} />
        <Counts title="Abstention reasons" rows={coverage.abstention_reasons} />
        <Counts title="Reported and pending outcomes" rows={coverage.outcome_counts} />
      </div>
    </>}
  </main>;
}
