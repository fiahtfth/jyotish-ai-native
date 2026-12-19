"""Retrospective data bundle for past-tense questions ("when did I switch
careers, and in which direction?").

A past question is never a forecast: the model is given the Antardasha table
for the last ~15 years, the user's own reported events and the Saturn/Jupiter
transits over the domain's key houses, and matches the event to a period
itself. Nothing here writes the answer."""
from datetime import date, timedelta
import re

from ..astro import constants as K
from ..astro import transits
from .context import age_on

HORIZON_YEARS = 15
_MAX_ROWS = 40


def _d(value) -> date:
    return date.fromisoformat(value) if isinstance(value, str) else value


def _house(sign, lagna_sign) -> int:
    return (int(sign) - int(lagna_sign)) % 12 + 1


def lord_links(facts, lord, domain) -> dict:
    """How a dasha lord connects to the domain's houses and its varga."""
    spec = K.DOMAINS[domain]
    houses = spec["houses"]
    owned = [h for h in range(1, 13) if facts["houses"][h]["lord"] == lord]
    placed = (facts["planets"].get(lord) or {}).get("house")
    varga = facts.get("vargas", {}).get(spec["varga"]) or {}
    varga_house = None
    if lord in varga and "Lagna" in varga:
        varga_house = _house(varga[lord]["sign"], varga["Lagna"]["sign"])
    return {"lord": lord, "owns": owned, "house": placed, "varga": spec["varga"],
            "varga_house": varga_house,
            "links": sorted(set(owned) & set(houses)) + ([placed] if placed in houses else []),
            "varga_links": varga_house in houses if varga_house else False}


def antardasha_table(facts, today: date, years=HORIZON_YEARS, born: date | None = None, *, bounds=None) -> list[dict]:
    """Antardashas overlapping [today - years, today] with their dates."""
    start, end = bounds or (today - timedelta(days=int(365.25 * years)), today)
    start, end = max(start, born or date.min), min(end, today)
    rows = []
    for p in facts["vimshottari"]["periods"]:
        if len(p["lords"]) != 2:
            continue
        s, e = _d(p["start"]), _d(p["end"])
        if e < start or s > end:
            continue
        rows.append({"maha": p["lords"][0], "antar": p["lords"][1], "start": s.isoformat(),
                     "end": e.isoformat(), "running": s <= today <= e})
    return rows[-_MAX_ROWS:]


def transit_years(birth, facts, domain, today: date, years=HORIZON_YEARS, *, bounds=None) -> list[dict]:
    """Saturn/Jupiter stays over the domain's two key houses."""
    houses = K.DOMAINS[domain]["houses"][:2]
    lagna = facts["lagna"]["sign"]
    start, end = bounds or (today - timedelta(days=int(365.25 * years)), today)
    out = []
    for planet in ("Saturn", "Jupiter"):
        try:
            intervals = transits.sign_intervals(birth, planet, start, end)
        except Exception:
            continue
        for sign, first, last in intervals:
            h = _house(sign, lagna)
            if h in houses:
                out.append({"planet": planet, "house": h, "start": first.isoformat(), "end": last.isoformat()})
    return out


def dated_in(quote, bounds):
    return any(not bounds or bounds[0].year <= int(year) <= bounds[1].year
               for year in re.findall(r"\b(?:19|20)\d{2}\b", quote))


def reported_events(profile, remembered=(), *, domain=None, bounds=None) -> list[str]:
    """What the user has said happened: dated milestones and remembered quotes."""
    lines = []
    for m in getattr(profile, "milestones", []) or []:
        if domain and m.domain != domain or bounds and not bounds[0].year <= m.year <= bounds[1].year:
            continue
        when = f"{m.year}-{m.month:02d}" if m.month else str(m.year)
        lines.append(f"{when}: {m.description or m.domain}")
    for item in remembered:
        quote = item.get("quote") if isinstance(item, dict) else None
        if (quote and item.get("kind") == "milestone" and item.get("slot") != "goal"
                and (not domain or item.get("domain") == domain)
                and dated_in(quote, bounds) and quote not in lines):
            lines.append(quote[:200])
    return lines[:10]


def likely_periods(table, facts, domain, limit=2) -> list[dict]:
    """The Antardashas whose lords best link to the domain, for use when the
    user has not said when the event happened."""
    scored = []
    for row in table:
        score = 0
        for lord in (row["maha"], row["antar"]):
            info = lord_links(facts, lord, domain)
            score += (1 if info["links"] else 0) + (1 if info["varga_links"] else 0)
        if score:
            scored.append((score, row["end"], row))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [r for _, _, r in scored[:limit]]


def build(facts, birth, profile, domain, today: date, remembered=(), *, bounds=None) -> dict:
    """Return {'data': {...}, 'note': str} for the model."""
    spec = K.DOMAINS[domain]
    born = date(profile.year, profile.month, profile.day)
    lo, hi = bounds or (today - timedelta(days=int(365.25 * HORIZON_YEARS)), today)
    span = (max(lo, born), min(hi, today))
    table = antardasha_table(facts, today, born=born, bounds=span)
    for row in table:
        row["age_start"] = age_on(profile, max(_d(row["start"]), span[0]))
        row["age_end"] = age_on(profile, min(_d(row["end"]), span[1]))
        row["antar_links"] = lord_links(facts, row["antar"], domain)
        row["maha_links"] = lord_links(facts, row["maha"], domain)
    events = reported_events(profile, remembered, domain=domain, bounds=span)
    transit = transit_years(birth, facts, domain, today, bounds=span) if span[0] < span[1] else []
    likely = [] if events else likely_periods(table, facts, domain)
    lines = []
    for r in table:
        a = r["antar_links"]
        lines.append(f"{r['maha']}/{r['antar']} {r['start']} to {r['end']} "
                     f"(age {r['age_start']}–{r['age_end']} in the relevant interval)"
                     f"{' (running)' if r['running'] else ''}; {r['antar']} owns {a['owns']}, in house {a['house']}, "
                     f"{a['varga']} house {a['varga_house']}")
    note = [
        f"PAST-TENSE QUESTION about {domain}. Do not forecast and do not give a future window. "
        "Use age and opportunities at the time. For a school-age period consider studies or training "
        "before employment. Do not assume a job, partner or today's circumstances. "
        f"Antardasha periods overlapping {span[0]} to {span[1]} (key houses {spec['houses']}, "
        f"varga {spec['varga']}): " + " | ".join(lines) + ".",
    ]
    if events:
        note.append("The user has reported these events: " + "; ".join(events) + ". Match the event they ask "
                    "about to the Antardasha running at that date. Attribute reported facts to the user. "
                    "Never claim to have independently predicted them.")
    else:
        names = "; ".join(f"{r['maha']}/{r['antar']} ({r['start']} to {r['end']})" for r in likely)
        note.append("The user has not said when it happened. Offer the 1-2 most likely periods from the chart"
                    + (f" ({names})" if names else "") + " and ask ONE short natural question to confirm which "
                    "fits what they remember.")
    if transit:
        note.append("Saturn/Jupiter transits over the key houses: " + "; ".join(
            f"{t['planet']} in house {t['house']} {t['start']} to {t['end']}" for t in transit) + ".")
    note.append("For 'in which direction' or 'what changed', compare the old and new Antardasha lords' links to "
                f"the key houses and their {spec['varga']} placement. Keep the answer concise.")
    return {"data": {"domain": domain, "antardasha": table, "reported_events": events,
                     "likely_periods": likely, "transits": transit},
            "note": " ".join(note)}
