"""Evaluate frozen forecasts on a later, person-separated holdout set.

No weights are fitted here. This establishes a reproducible benchmark against
which future rule/precision changes must be tested before deployment.
"""
from datetime import date
from math import log
from statistics import mean, median
from .prediction import scorecard, prospective_rows


def _timing_error(rows):
    errors = []
    for row in rows:
        if row.get("event_date") and row["outcome"] in ("happened", "outside_window"):
            start, end, actual = (date.fromisoformat(str(row[key])[:10])
                                  for key in ("window_start", "window_end", "event_date"))
            errors.append(max((start - actual).days, (actual - end).days, 0))
    return {"dated_events": len(errors), "median_days_outside_window": median(errors) if errors else None,
            "mean_days_outside_window": mean(errors) if errors else None}


def _probability_metrics(rows, development_rate):
    pairs = []
    for row in rows:
        p = row.get("frozen_probability")
        frozen = str(row.get("probability_frozen_at") or "")[:10]
        if type(p) in (float, int) and 0 <= p <= 1 and frozen and frozen < str(row["window_start"])[:10]:
            pairs.append((p, int(row["outcome"] == "happened")))
    if not pairs:
        return {"status": "unavailable", "observations": 0, "reason": "No pre-window probability was provided."}
    bins = {}
    for p, actual in pairs:
        bins.setdefault(min(9, int(p * 10)), []).append((p, actual))
    rates = [r.get("matched_rate", development_rate) for r in rows
             if type(r.get("frozen_probability")) in (float, int) and 0 <= r["frozen_probability"] <= 1
             and r.get("probability_frozen_at")
             and str(r["probability_frozen_at"])[:10] < str(r["window_start"])[:10]]
    return {"status": "evaluated", "observations": len(pairs),
            "brier": mean((p - actual) ** 2 for p, actual in pairs),
            "log_loss": -mean(log(max(1e-15, p if actual else 1 - p)) for p, actual in pairs),
            "base_rate_brier": mean((rate-y)**2 for rate, (_, y) in zip(rates, pairs))
            if all(rate is not None for rate in rates) else None,
            "reliability": [{"bin": level, "count": len(group),
                             "mean_forecast": mean(p for p, _ in group), "observed_rate": mean(a for _, a in group)}
                            for level, group in sorted(bins.items())]}


def evaluate_dataset(rows, *, cutoff, holdout_profiles, today=None):
    cutoff = date.fromisoformat(cutoff).isoformat()
    if not holdout_profiles:
        raise ValueError("Explicit held-out profile IDs are required.")
    holdout = set(holdout_profiles)
    train = [r for r in rows if r.get("profile_id") not in holdout
             and r.get("window_end") and str(r["window_end"])[:10] < cutoff
             and r.get("outcome_at") and str(r["outcome_at"])[:10] < cutoff
             and r.get("event_type") and r.get("protocol") and r.get("success_criteria")
             and r.get("outcome") in ("happened", "did_not", "outside_window")]
    train = prospective_rows(train)[0]
    test = [r for r in rows if r.get("profile_id") in holdout
            and r.get("created_at") and str(r["created_at"])[:10] >= cutoff
            and r.get("window_start") and str(r["window_start"])[:10] >= cutoff]
    metrics = scorecard(test, today=today)
    baselines = {}
    now = today or date.today()
    for domain, event_type in sorted({(r["domain"], r.get("event_type") or "unspecified") for r in test}):
        dev = [r for r in train if r["domain"] == domain and r["event_type"] == event_type]
        def horizon(r):
            return (r.get("protocol"), (date.fromisoformat(str(r["window_end"])[:10]) -
                                        date.fromisoformat(str(r["window_start"])[:10])).days)
        targets = {horizon(r) for r in test if r.get("event_type") == event_type and r.get("window_end")}
        dev = [r for r in dev if horizon(r) in targets]
        event_count = sum(r["outcome"] == "happened" for r in dev)
        rate = event_count / len(dev) if dev else None
        groups = {}
        for r in dev:
            groups.setdefault(horizon(r), []).append(int(r["outcome"] == "happened"))
        matched = {k: mean(v) for k, v in groups.items()}
        prospective, _ = prospective_rows([r for r in test if r["domain"] == domain and (r.get("event_type") or "unspecified") == event_type])
        resolved = [r for r in prospective if r.get("window_end")
                    and date.fromisoformat(str(r["window_end"])[:10]) < now
                    and r.get("outcome") in ("happened", "did_not", "outside_window")]
        resolved = [dict(r, matched_rate=matched.get(horizon(r))) for r in resolved]
        comparable = [r for r in resolved if r["matched_rate"] is not None]
        hits = sum((r["outcome"] == "happened") == (r["matched_rate"] >= 0.5)
                   for r in comparable) if comparable else None
        baselines[f"{domain}:{event_type}"] = {"development_observations": len(dev), "development_event_frequency": rate,
                             "test_observations": len(resolved), "baseline_hits": hits, "matched_tests": len(comparable),
                             "timing_error": _timing_error(resolved),
                             "probability_metrics": _probability_metrics(resolved, rate),
                             "scorecard": scorecard([r for r in test if r["domain"] == domain and (r.get("event_type") or "unspecified") == event_type], today=now)}
    return {"core_comparison": core_comparison(train, test, now),
            "cutoff": cutoff, "development_rows": len(train), "holdout_rows": len(test),
            "holdout": metrics, "by_domain": baselines,
            "limitations": ["Self-reported outcomes and selective reporting can bias these results.",
                            "No claim of validated accuracy without adequate prospective data and uncertainty analysis.",
                            "Do not adjust rules on this holdout; use a new future holdout for the next model selection."]}


def core_comparison(development, test, today):
    """Compare pre-recorded secondary signals without fitting on held-out outcomes."""
    def duration(row):
        return (date.fromisoformat(str(row["window_end"])[:10])
                - date.fromisoformat(str(row["window_start"])[:10])).days + 1

    def evidence(row):
        return ((row.get("snapshot") or {}).get("analysis") or {}).get("core") or {}

    def group(row):
        return (row["domain"], row["event_type"], row["protocol"], duration(row))

    rates = {}
    for row in prospective_rows(development)[0]:
        if row.get("window_end") and row["forecast"] == "event_indicated":
            rates.setdefault(group(row), []).append(int(row["outcome"] == "happened"))
    eligible = [r for r in prospective_rows(test)[0] if evidence(r) and r.get("window_end")
                and r.get("event_type") and r["forecast"] == "event_indicated"]
    resolved = [r for r in eligible if str(r["window_end"])[:10] < today.isoformat()
                and r.get("outcome") in ("happened", "did_not", "outside_window")]
    matched = [r for r in resolved if group(r) in rates]
    return {
        "issued": len(eligible), "resolved": len(resolved),
        "matched_windows": len(matched),
        "matched_event_rate": mean(r["outcome"] == "happened" for r in matched) if matched else None,
        "equal_duration_development_rate": mean(mean(rates[group(r)]) for r in matched) if matched else None,
        "confidence": {k: scorecard([r for r in eligible if evidence(r).get("confidence") == k], today=today)
                       for k in ("low", "medium", "high")},
        "shadow": {k: scorecard([r for r in eligible if evidence(r).get("shadow", {}).get("status") == k],
                                today=today) for k in ("support", "no_support", "unavailable")},
    }
