"""Aggregate coverage and outcome counts for recorded forecasts."""

from collections import Counter
import json


_REASON_LABELS = {
    "This is a retrospective interval, not a future event forecast.": "past_interval",
    "The question needs one observable event before it can be scored.": "missing_event",
    "One or more core methods are unavailable.": "method_unavailable",
    "The conclusion changes across sampled birth times, or a sample is unavailable.": "unstable_verdict",
    "The proposed timing changes across sampled birth times, or a sample is unavailable.": "unstable_timing",
    "A confirmation method is unavailable.": "confirmation_unavailable",
    "The secondary methods conflict with a positive event forecast.": "conflicting_signals",
    "The natal and divisional checks give limited or unavailable support.": "limited_chart_support",
    "The relevant divisional ascendant changes within five minutes.": "sensitive_divisional_chart",
    "No prospective window passed the aligned dasha and micro-timing checks.": "no_timing_window",
    "No window also met the rules for this specific career event.": "no_event_window",
    "The methods do not provide sufficient conflict-free support for an event forecast.": "insufficient_support",
}


def summarize(records, today):
    outcome = Counter()
    decisions = Counter()
    reasons = Counter()
    by_domain = {}
    registered = 0
    stages = Counter()
    checks = Counter()
    for row in records:
        decision = row.forecast or "legacy"
        decisions[decision] += 1
        by_domain.setdefault(row.domain or "unknown", Counter())[decision] += 1
        if decision != "event_indicated":
            if decision == "abstain":
                try:
                    analysis = json.loads(row.snapshot_json or "{}").get("analysis") or {}
                    gate = (analysis.get("classical") or {}).get("timing_checks") or {}
                    if gate:
                        checks["candidates"] += gate["candidates"]
                        checks["qualified"] += gate["qualified"]
                        checks["stable_exact"] += int(gate["stable_exact"])
                    stage = (analysis.get("career_context") or {}).get("stage")
                    if stage:
                        stages[stage] += 1
                    raw_reasons = (analysis.get("decision") or {}).get("reasons") or []
                    labels = {_REASON_LABELS.get(reason, "unclassified") for reason in raw_reasons
                              if isinstance(reason, str)}
                except (ValueError, AttributeError, TypeError, KeyError):
                    labels = set()
                reasons.update(labels or {"unclassified"})
            continue
        registered += int(row.registration is not None)
        if row.outcome in ("happened", "partly", "did_not", "outside_window", "unsure"):
            outcome[row.outcome] += 1
        elif row.window_end and row.window_end < today:
            outcome["expired_unreported"] += 1
        else:
            outcome["pending"] += 1
    eligible = decisions["abstain"] + decisions["event_indicated"]
    return {
        "recorded_decisions": dict(decisions),
        "recorded_assessments": eligible,
        "issued_share_of_recorded_assessments": decisions["event_indicated"] / eligible if eligible else None,
        "registered_issued": registered,
        "abstention_timing_checks": dict(checks), "abstention_career_stages": dict(stages),
        "outcome_counts": dict(outcome),
        "abstention_reasons": dict(reasons),
        "decisions_by_domain": {k: dict(v) for k, v in by_domain.items()},
    }
