"""Retrospective chart checks around elapsed Vimshottari changes.

All inputs are chart facts and elapsed dates. Never use a reported event,
feedback, a prediction or model text to select a period.
"""
from datetime import date, timedelta

from ..astro import constants, transits, vimshottari
from ..astro.engine import _ymd
from . import language, retrospective

DOMAINS = ("career", "relocation", "education", "relationship")
# A search heuristic, not a probability or an independent vote.
MONTHS_EACH_SIDE = 6
_ONE_DAY = timedelta(days=1)


def changes(periods, start, end):
    """Use adjoining AD rows from the saved chart, never its first row alone."""
    result = []
    for left, right in zip(periods, periods[1:]):
        old, new = left["lords"][0], right["lords"][0]
        if old == new or left["end"] != right["start"] or left.get("end_jd") != right.get("start_jd"):
            continue
        day = date.fromisoformat(right["start"])
        if start <= day <= end:
            result.append((day, old, new))
    return result


def _transits(birth, facts, start, end):
    visits = []
    for planet in ("Saturn", "Jupiter"):
        try:
            periods = transits.sign_intervals(birth, planet, start, end)
        except (ArithmeticError, RuntimeError, KeyError, ValueError):
            continue
        for sign, first, last in periods:
            house = (sign - facts["lagna"]["sign"]) % 12 + 1
            visits.append((planet, house, first, last))
    return visits


def _parts(ad, birth, approximate):
    if approximate:
        yield ad["lords"], date.fromisoformat(ad["start"]), date.fromisoformat(ad["end"])
        return
    # Respect the user's dasha clock. Only subdivide the cached Antardasha.
    try:
        parts = vimshottari.chart_pd_periods(ad, birth)
    except (KeyError, ValueError, ArithmeticError, RuntimeError):
        return  # An incomplete saved period cannot justify guessing a date.
    for part in parts:
        yield (part["lords"], date.fromisoformat(_ymd(part["start_jd"])),
               date.fromisoformat(_ymd(part["end_jd"])))


def _candidates(facts, birth, start, end, visits, approximate, only_changes):
    periods = sorted((r for r in facts["vimshottari"]["periods"] if len(r["lords"]) == 2),
                     key=lambda r: r["start"])
    edges = changes(periods, start, end)
    bands = [(max(start, language._shift_months(day, -MONTHS_EACH_SIDE)),
              min(end, language._shift_months(day, MONTHS_EACH_SIDE)), day, old, new)
             for day, old, new in edges]
    links = {key: {p: set(retrospective.lord_links(facts, p, key)["links"]) for p in facts["planets"]}
             for key in DOMAINS}
    min_age = {d: language._shift_months(date(birth.year, birth.month, birth.day),
                                        12 * (18 if d == "relationship" else 16)) for d in DOMAINS}
    minimum = 90 if approximate else 14
    for ad in periods:
        if ad["end"] < start.isoformat() or ad["start"] > end.isoformat():
            continue
        for lords, first, last in _parts(ad, birth, approximate):
            first, last = max(start, first), min(end, last)
            if (last - first).days < minimum:
                continue
            # One period cannot straddle a Mahadasha handover. Exclude the
            # change day on the outgoing side at calendar-day precision.
            near = None
            for lo, hi, day, old, new in bands:
                if lords[0] == old:
                    a, b = max(first, lo), min(last, day - _ONE_DAY)
                elif lords[0] == new:
                    a, b = max(first, day), min(last, hi)
                else:
                    continue
                if (b - a).days >= minimum:
                    near = (day, old, new)
                    first, last = a, b
                    break
            if not near and only_changes:
                continue
            mid = first + (last - first) // 2
            for domain, by_planet in links.items():
                if first < min_age[domain]:
                    continue
                primary = constants.DOMAINS[domain]["houses"][0]
                active = {p for p in lords if by_planet.get(p)}
                if lords[-1] not in active:
                    continue
                linked = set(active)
                if near:
                    # At a change both the exiting and entering lords matter.
                    connected = {p for p in near[1:] if by_planet.get(p)}
                    if not connected:
                        continue
                    linked.update(connected)
                if len(linked) < 2:
                    continue
                direct = sum(primary in by_planet[p] for p in linked)
                crossings = sorted({p for p, house, a, b in visits if primary == house and a <= mid <= b})
                if not direct and (not crossings or domain == "relationship"):
                    continue
                row = dict(domain=domain, primary=primary, maha=lords[0], antar=lords[1],
                           start=first.isoformat(), end=last.isoformat(), crossings=crossings)
                if not approximate:
                    row["pratyantar"] = lords[2]
                if near:
                    row["change"] = {"date": near[0].isoformat(), "from": near[1], "to": near[2]}
                score = 2 * direct + len(linked) + len(crossings)
                yield (score, -abs((mid - near[0]).days) if near else 0, last), row


def _choose(candidates, approximate):
    """Prefer distinct changes, then other linked topics, then other periods."""
    ranked = [row for _, row in sorted(candidates, key=lambda pair: pair[0], reverse=True)]
    chosen, used = [], set()
    width = 4 if approximate else 7
    for phase in ("distinct", "same", "other"):
        for row in ranked:
            change = row.get("change")
            if bool(change) != (phase != "other"):
                continue
            if phase == "distinct" and change["date"] in used:
                continue
            if any(r["domain"] == row["domain"] or
                   r["start"][:width] <= row["end"][:width] and row["start"][:width] <= r["end"][:width]
                   for r in chosen):
                continue
            if change:
                used.add(change["date"])
            chosen.append(row)
            if len(chosen) == 3:
                return chosen
    return chosen


def select(facts, birth, start, end, *, only_changes=False):
    """Return at most three distinct, chart-supported checks in elapsed time."""
    if (start >= end or birth.birth_time_precision not in ("exact", "approximate")
            or not (facts.get("vimshottari") or {}).get("periods")):
        return []
    approximate = birth.birth_time_precision == "approximate"
    visits = _transits(birth, facts, start, end)
    return _choose(_candidates(facts, birth, start, end, visits, approximate, only_changes), approximate)
