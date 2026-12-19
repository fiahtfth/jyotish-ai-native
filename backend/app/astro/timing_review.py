"""Aggregate previously frozen evidence. No new questions, chart calculations or date proposals."""
from collections import Counter, defaultdict

from . import prediction

TRANSITS = ("days", "slow_sign", "slow_charged", "slow_sav", "slow_bav", "both_contacts")
DASHA = ("dasha_main_contact", "dasha_period_angle", "dasha_yogini_angle",
         "dasha_yogini_contact", "dasha_chara_contact")
STOPS = ("incomplete", "dasha", "micro", "independent", "qualified_days")
EVENTS = frozenset(key for _, _, key, _ in prediction.EVENTS)


def freeze_screen(analysis):
    """Store counts only for complete exact-time screens. Old registrations stay unchanged."""
    if (analysis.get("engine") != "pillars" or
            (analysis.get("sensitivity") or {}).get("assumed_precision") != "exact"):
        return None
    screen = (analysis.get("classical") or {}).get("screen")
    if not isinstance(screen, dict) or any(k not in screen for k in TRANSITS + STOPS):
        return None
    values = {k: screen.get(k, 0) for k in TRANSITS + DASHA + STOPS}
    if not all(type(x) is int and x >= 0 for x in values.values()):
        return None
    if (not values["days"] or any(values[a] < values[b] for a, b in zip(TRANSITS, TRANSITS[1:]))
            or sum(values[k] for k in STOPS) != values["both_contacts"]
            or sum(values[k] for k in DASHA) != values["dasha"]):
        return None
    return values


def source_group(payload):
    """Capture exposure at registration, never today's profile or palm settings."""
    sources = payload.get("sources")
    if not isinstance(sources, dict):
        return "untracked"
    steps = [sources.get(k) for k in ("supplied", "verified", "rendered")]
    if not all(isinstance(s, dict) for s in steps):
        return "untracked"
    names = []
    for key in ("palm", "numbers"):
        if any(type(s.get(key)) is not bool for s in steps):
            return "untracked"
        if steps[-1][key]:
            if not all(s[key] for s in steps):
                return "untracked"
            names.append(key)
    return "_and_".join(names) or "neither"


class Review:
    def __init__(self):
        self.days = Counter()
        self.profiles = Counter()
        self.assessments = defaultdict(Counter)

    def include(self, payload):
        screen = payload.get("timing_screen")
        if isinstance(screen, dict):
            self.days.update({k: screen[k] for k in TRANSITS + STOPS + DASHA
                              if type(screen.get(k)) is int and screen[k] >= 0})
            self.profiles.update(k for k in TRANSITS + ("qualified_days",)
                                 if type(screen.get(k)) is int and screen[k] > 0)
        key = (payload.get("event") or {}).get("event_type")
        if key in EVENTS and payload.get("disposition") in ("abstain", "event_indicated"):
            self.assessments[key]["assessed"] += 1
            self.assessments[key]["issued"] += int(payload["disposition"] == "event_indicated")

    def report(self, issued, today):
        # Reuse the same eligibility and overlap rules as the overall scorecard.
        rows, _ = prediction.prospective_rows(issued)
        by_source = defaultdict(Counter)
        by_event = {k: c.copy() for k, c in self.assessments.items()}
        for r in rows:
            event = r["event_type"]
            if event not in by_event:
                continue
            for group in (by_event[event], by_source[r["source_group"]]):
                group["eligible"] += 1
                if r["window_end"] >= today:
                    continue
                group["matured"] += 1
                if (r["outcome"] in ("happened", "outside_window", "did_not")
                        and str(r.get("outcome_at") or "")[:10] <= today.isoformat()):
                    group["scored"] += 1
                    group["hits"] += int(r["outcome"] == "happened")
                    group["outside"] += int(r["outcome"] == "outside_window")
        return {"events": dict(by_event), "sources": dict(by_source),
                "screen_days": dict(self.days), "screen_assessments": dict(self.profiles)}
