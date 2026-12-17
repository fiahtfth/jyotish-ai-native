"""Opt-in comparison. No access to chat generation or automatic model selection."""
from collections import Counter
from datetime import date, datetime, timedelta
from .. import geo
import json
import logging
from statistics import mean, stdev
from . import core, kp, prediction, preregistration as pr
from .backtest import wilson

LEGACY = "written-offer-90-v1"
VERSION = "written-offer-90-v2"
QUESTION = "Will I receive a written job offer in the next 90 days?"
METHODS = ("pillars", "convergence_v2", "core", "kp_contact")
MIN_TRAIN, MIN_TEST, MIN_GAIN = 100, 200, 0.01
log = logging.getLogger(__name__)


def engines(profile, today, start, end):
    from ..chat import orchestrator as o
    b, facts = o.birth_input(profile), o.chart_facts(profile)
    event = prediction.event_spec(QUESTION, "career")
    results = {key: None for key in METHODS}

    def window(w, exclusive=False):
        if not w:
            return {"signal": False}
        lo = date.fromisoformat(w["start"])
        hi = date.fromisoformat(w["end"]) - timedelta(days=int(exclusive))
        if start <= lo <= hi <= end:
            return {"signal": True, "days": [(lo-start).days, (hi-start).days]}
        return None

    if b.birth_time_precision != "unknown":
        for name in METHODS[:2]:
            try:
                a, _ = o._precision_analysis(facts, b, "career", start, end, profile, QUESTION, event,
                                            as_of=today, use_v2=name == "convergence_v2")
                d = a["decision"]
                if a["engine"] != name:
                    continue
                stop = next((g["gate"] for g in a.get("gates", []) if g["status"] == "stopped"), None)
                if (name == "convergence_v2" and stop in ("promise", "dasha", "transit")
                        and d["disposition"] == "abstain" and a["sensitivity"].get("status") != "incomplete"):
                    results[name] = {"signal": False, "abstained_at": stop}
                elif not a.get("unavailable_count") and a["sensitivity"].get("status") != "incomplete":
                    results[name] = window(d["window"] if d["disposition"] == "event_indicated" else None)
            except Exception:
                log.exception("Study calculation unavailable for %s", name)
    try:
        card = core.answer(facts, b, o._core_topic_id("career", event), question_tense="future",
                           start=start, end=end+timedelta(days=1), today=today, personal_fit=None)
        results["core"] = window(card.window if card.verdict == "likely" else None, True)
    except Exception:
        log.exception("Core study calculation unavailable")
    if b.birth_time_precision == "exact":
        try:
            chart = kp.calculate(b)
            sub = chart["cusps"][9]["sub_lord"]
            contacts = [h["house"] for h in chart["significators"] if h["house"] in (2, 6, 10, 11)
                        and sub in [h["owner"], *h["occupants"], *h["stars_of_occupants"], *h["stars_of_owner"]]]
            # Exploratory static feature only. KP cannot supply event dates here.
            results["kp_contact"] = {"signal": len(contacts) >= 2}
        except Exception:
            log.exception("KP study calculation unavailable")
    return results


def read(row):
    try:
        p = json.loads(row.payload_json)
        if pr.sha256(p) != row.payload_sha256:
            return None
        local = geo.forecast_day(row.registered_at, p.get("calendar", {}))
        if (p["version"] not in (VERSION, LEGACY)
                or p["owner"] != pr.sha256([row.user_id, row.profile_id])
                or p["registered_at"] != row.registered_at.isoformat()
                or row.event_type != "job_offer" or p["start"] != str(local+timedelta(days=1))
                or p["end"] != str(local+timedelta(days=90))):
            return None
        return p
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
        return None


def cases(rows, today):
    for row in rows:
        p = read(row)
        if not p or row.outcome not in ("happened", "did_not") or not row.outcome_at:
            continue
        calendar = p.get("calendar", {})
        cutoff = geo.forecast_day(today, calendar) if isinstance(today, datetime) else today
        reported = geo.forecast_day(row.outcome_at, calendar)
        if not p["end"] < str(reported) <= str(cutoff) or (
                isinstance(today, datetime) and row.outcome_at > today):
            continue
        day = (row.event_date - date.fromisoformat(p["start"])).days if row.event_date else None
        if (row.outcome == "happened") != (day is not None) or (day is not None and not 0 <= day < 90):
            continue
        yield dict(p, actual=int(day is not None), day=day, resolved_at=row.outcome_at.isoformat())


def probabilities(train, p):
    """Only earlier resolved development cases. Freeze all rates before follow-up."""
    def rate(rows, prior=0.5, weight=2):
        return (sum(x["actual"] for x in rows) + weight*prior)/(len(rows)+weight)

    base = rate(train)
    peers = [x for x in train if x["stage"] == p["stage"] and bool(x["scheduled"]) == bool(p["scheduled"])]
    stage = rate(peers, base, 10)
    values = {"historical": base, "stage": stage}
    for key, result in p["methods"].items():
        if result is None:
            continue

        def estimate(rows, flag, prior):
            known = [x for x in rows if x["methods"].get(key) is not None]
            if len({x["methods"][key]["signal"] for x in known}) < 2:
                return prior
            return rate([x for x in known if x["methods"][key]["signal"] == flag], prior, 10)
        values[key] = estimate(train, result["signal"], base)
        values["stage+"+key] = estimate(peers, result["signal"], stage)
        donors = [x for x in peers if x["precision"] == p["precision"] and x["methods"][key]]
        if donors:
            # Random assignment by pre-outcome hash, conditional on stage and precision.
            donor = donors[int(pr.sha256([p["owner"], key]), 16) % len(donors)]["methods"][key]
            values["shuffled+"+key] = estimate(peers, donor["signal"], stage)
    return values


def freeze(profile, now, stage, scheduled, rows):
    from ..chat.orchestrator import birth_input, residence_birth
    birth = birth_input(profile)
    calendar = geo.forecast_calendar(residence_birth(profile, birth))
    today = geo.forecast_day(now, calendar)
    lo, hi = today + timedelta(days=1), today + timedelta(days=90)
    p = dict(version=VERSION, calendar=calendar, question=QUESTION, registered_at=now.isoformat(), start=str(lo), end=str(hi),
             definition="First written offer received in the 90-day period", stage=stage,
             scheduled=str(scheduled) if scheduled else None, owner=pr.sha256([profile.user_id, profile.id]),
             precision=profile.birth_time_precision, fingerprint=profile.calc_fingerprint,
             settings=pr.sha256(birth.settings.fingerprint_dict()),
             revision=pr.APP_VERSION, rules=pr.rule_pack_hash(), calibration=profile.calibration_state,
             methods=engines(profile, today, lo, hi), protocol=prediction.VERSION, kp_version=kp.VERSION)
    # Freeze the first resolved cohort. A late response from an earlier enrollee cannot displace it.
    train = sorted((x for x in cases(rows, now) if x["group"] == "development" and x["owner"] != p["owner"]
                    and x["version"] == VERSION and x["protocol"] == p["protocol"] and x["rules"] == p["rules"]
                    and x["resolved_at"] < p["registered_at"]), key=lambda x: (x["resolved_at"], x["owner"]))[:MIN_TRAIN]
    p["group"] = "development" if len(train) < MIN_TRAIN else "holdout"
    if p["group"] == "holdout":
        p["training"] = {"n": len(train), "cutoff": train[-1]["resolved_at"], "manifest": pr.sha256(train)}
        p["probabilities"] = probabilities(train, p)
    return p


def timing(data, key):
    valid = [x for x in data if x["methods"][key] is not None]
    issued = [x for x in valid if x["methods"][key].get("days")]
    covered, errors, controls = [], [], []
    for x in issued:
        a, b = x["methods"][key]["days"]
        covered.append((b-a+1)/90)
        if x["day"] is None:
            continue
        day = x["day"]
        errors.append(max(a-day, day-b, 0))
        # Same length and weekday within this person's own season and schedule.
        floor = (date.fromisoformat(x["scheduled"])-date.fromisoformat(x["start"])).days if x["scheduled"] else 0
        starts = [i for i in range(a % 7, 90-(b-a), 7) if (i >= floor) == (a >= floor)]
        controls.append(mean(int(i <= day <= i+b-a) for i in starts))
    hits = errors.count(0)
    groups = Counter(x["methods"][key].get("abstained_at") for x in valid)
    return dict(opportunities=len(data), unavailable=len(data)-len(valid),
                stopped={k: n for k, n in groups.items() if k},
                full_horizon=sum(v == 1 for v in covered),
                timing_lift=hits / len(errors) - mean(controls) if errors else None,
                available=len(valid), signals=sum(x["methods"][key]["signal"] for x in valid),
                events=sum(x["actual"] for x in valid), issued=len(issued), timed_events=len(errors),
                hits=hits, missed_windows=len(issued)-hits, no_offer=len(issued)-len(errors),
                events_without_window=sum(x["actual"] for x in valid)-len(errors),
                hit_interval=wilson(hits, len(errors)), mean_days_outside=mean(errors) if errors else None,
                equal_length_control=mean(controls) if controls else None,
                days_covered=mean(covered) if covered else None)


def losses(data):
    out = {}
    for key in sorted({k for x in data for k in x["probabilities"]}):
        sample = [x for x in data if key in x["probabilities"]]
        if len(sample) < MIN_TEST:
            continue
        def loss(x, k):
            return (x["probabilities"][k]-x["actual"])**2
        bins = []
        for i in range(5):
            group = [x for x in sample if int(5*x["probabilities"][key]) == i]
            if group:
                bins.append(dict(n=len(group), predicted=mean(x["probabilities"][key] for x in group),
                                 observed=mean(x["actual"] for x in group)))
        out[key] = dict(n=len(sample), brier=mean(loss(x, key) for x in sample), reliability=bins)
        for control in ("stage", "shuffled+"+key.removeprefix("stage+")):
            diffs = [loss(x, control)-loss(x, key) for x in sample if control in x["probabilities"]]
            if len(diffs) >= MIN_TEST:
                radius = 1.96*stdev(diffs)/len(diffs)**0.5
                out[key][control+"_gain_95"] = [mean(diffs)-radius, mean(diffs)+radius]
    return out


def report(rows, today):
    intact = [(row, p) for row in rows if (p := read(row))]
    valid = [row for row, p in intact if p["version"] == VERSION and p.get("rules") == pr.rule_pack_hash()
             and p.get("protocol") == prediction.VERSION]
    resolved = sorted(cases(valid, today), key=lambda p: (p["resolved_at"], p["owner"]))
    all_test = [p for p in resolved if p["group"] == "holdout"]
    # Never pool different training cohorts after a withdrawal or revision.
    manifest = all_test[0]["training"]["manifest"] if all_test else None
    test = [p for p in all_test if p["training"]["manifest"] == manifest]
    sealed = len(test) < MIN_TEST
    visible = [r for r in valid if read(r)["group"] == "development" or
               (not sealed and read(r)["training"]["manifest"] == manifest)]
    result = dict(version=VERSION, enrolled=len(valid), invalid=len(rows)-len(intact),
                  prior_versions=len(intact)-len(valid), other_training_cohorts=len(all_test)-len(test),
                  unresolved=len(valid)-len(resolved), outcomes=dict(Counter(r.outcome or "pending" for r in visible)),
                  resolved=len(resolved), test_count=len(test), sealed=sealed, min_gain=MIN_GAIN,
                  min_train=MIN_TRAIN, min_test=MIN_TEST)
    data = [p for p in resolved if p["group"] == "development"] if sealed else test
    result["cohort"] = "development" if sealed else "holdout"
    result["timing"] = {k: timing(data, k) for k in METHODS}
    for name, stats in result["timing"].items():
        available = [x for x in data if x["methods"][name] is not None]
        issued = [x for x in available if x["methods"][name]["signal"]]
        stats["issuance_rate"] = len(issued)/len(available) if available else None
        stats["events_with_signal"] = sum(x["actual"] for x in issued)
        stats["false_signals"] = len(issued)-stats["events_with_signal"]
        stats["occurrence_interval"] = wilson(stats["events_with_signal"], len(issued))
        if name == "kp_contact":
            stats["timing_supported"] = False
    result["stage_counts"] = {stage: dict(n=len(group), offers=sum(x["actual"] for x in group))
                              for stage in {p["stage"] for p in data}
                              if (group := [x for x in data if x["stage"] == stage])}
    result["by_precision"] = {t: {k: timing([p for p in data if p["precision"] == t], k)
                                    for k in METHODS} for t in {p["precision"] for p in data}}
    result["comparisons"] = {}
    for name in METHODS:
        needed = {"stage", "stage+" + name, "shuffled+" + name}
        n = sum(needed <= p["probabilities"].keys() for p in test)
        result["comparisons"][name] = {"paired": n, "pending": n < MIN_TEST, "needed": max(0, MIN_TEST-n)}
    # Each paired comparison is opened once, at its predeclared size.
    result["losses"] = {} if sealed else losses(test[:MIN_TEST])
    if not sealed:
        for name in METHODS:
            needed = {"stage", "stage+" + name, "shuffled+" + name}
            sample = [p for p in test if needed <= p["probabilities"].keys()][:MIN_TEST]
            result["losses"].pop("stage+" + name, None)
            if len(sample) == MIN_TEST:
                result["losses"]["stage+" + name] = losses(sample)["stage+" + name]
    result["passes_comparison"] = {
        name: all(stats.get(control + "_gain_95", [0])[0] >= MIN_GAIN
                  for control in ("stage", "shuffled+" + name.removeprefix("stage+")))
        for name, stats in result["losses"].items() if name.startswith("stage+")}
    return result
