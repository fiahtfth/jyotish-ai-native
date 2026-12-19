"""Desha-Kala-Patra (place, time, circumstances) context for the model.

Traditional practice reads a chart in light of WHERE (desha), WHEN (kala) and
FOR WHOM / under what circumstances (patra). This builds that frame from what
the app actually knows, so the model resolves ambiguous questions from the
profile instead of asking the user things the profile already answers.
Only recorded facts are stated; anything unknown is marked unknown.
"""
from __future__ import annotations

from datetime import date

# Country-level education framing; only India is spelled out because it is the
# main audience. Everything else gets a neutral description.
_EDU_INDIA = ("After Class 10 students choose a stream (Science/PCM/PCB, Commerce, Arts/Humanities); "
              "after Class 12 they choose a degree and specialisation (engineering branch, B.Com, BA subjects, "
              "medicine, law, design etc.); then postgraduate study or entrance exams.")
_EDU_GENERIC = ("Secondary school subject tracks, then a university major/degree, then postgraduate study "
                "or professional training.")


def age_on(profile, today: date) -> int | None:
    try:
        y, m, d = int(profile.year), int(profile.month), int(profile.day)
    except (TypeError, ValueError):
        return None
    return today.year - y - ((today.month, today.day) < (m, d))


def life_stage(age: int | None) -> str:
    if age is None:
        return "unknown"
    if age < 0:
        return "before birth"
    if age < 12:
        return "child (primary school age)"
    if age < 15:
        return "early adolescent (middle school; stream/subject choice is approaching)"
    if age < 18:
        return "school student age (stream choice, training or college entrance may be relevant)"
    if age < 23:
        return "young adult (study, training or early work are possible)"
    if age < 30:
        return "young adult"
    if age < 60:
        return "adult"
    return "older adult"


def period_note(profile, bounds):
    if not bounds:
        return ""
    first, last = bounds
    start, end = age_on(profile, first), age_on(profile, last)
    if start is None or end is None:
        return ""
    if end < 0:
        return "The entire requested period predates birth. Do not describe events in it."
    ages = str(end) if start == end else f"{max(0, start)}–{end}"
    return (f"During {first} to {last}, age {ages} ({life_stage(max(0, start))}). "
            "Use opportunities, occupations and education appropriate to that era and age. "
            "Do not carry today's role, location or family situation into another period. "
            "Do not infer an actual event, job, marriage or retirement from age.")


def residence_label(profile) -> str:
    parts = [getattr(profile, "residence_name", None), getattr(profile, "residence_state", None),
             getattr(profile, "residence_country", None)]
    return ", ".join(x.strip() for x in parts if isinstance(x, str) and x.strip())


def time_note(profile, facts: dict | None = None) -> str:
    """How far the birth time can be trusted; empty when it is recorded as exact."""
    precision = getattr(profile, "birth_time_precision", "exact")
    if precision == "unknown":
        mm = (facts or {}).get("moon_mode") or {}
        extra = ""
        if mm.get("sign_changes"):
            extra = (" The Moon changes sign on the birth date, so give both Moon-sign possibilities and say "
                     "which readings are uncertain.")
        elif mm.get("nakshatra_changes"):
            extra = " The Moon changes nakshatra on the birth date, so dasha timing is uncertain; say so."
        return ("- Birth time: UNKNOWN. Read from the Moon sign as Lagna (Chandra Lagna) and say so briefly once. "
                "Never state a Lagna, houses from Lagna, divisional-chart Lagnas, arudhas, KP or bhava data. "
                "Sun, Moon, planets-in-signs, nakshatras and Vimshottari periods can be used." + extra)
    if precision == "approximate":
        return ("- Birth time: approximate (about plus or minus 30 minutes). Label Lagna-dependent statements "
                "(Lagna, houses, divisional-chart Lagnas, arudhas) as provisional; Moon-sign and planet-in-sign "
                "readings are solid.")
    return ""


def build(profile, today: date, facts: dict | None = None, milestones=None, stated_facts=(),
          *, bounds=None, situation=None, historical=False) -> str:
    age = age_on(profile, today)
    country = (getattr(profile, "place_country", "") or "").strip()
    residence = "" if situation and situation.location else residence_label(profile)
    resident_country = (getattr(profile, "residence_country", "") or "").strip()
    is_india = bool(residence) and resident_country.casefold() in ("india", "in", "bharat")
    historical = historical or bool(bounds and bounds[1] < today)
    run = (facts or {}).get("current_vimshottari") or []
    # engine.running_vimshottari returns rows of {"lords": [MD, AD, PD...], start, end}
    lords = (run[-1].get("lords") if run and isinstance(run, list) else None) or []
    md = lords[0] if len(lords) > 0 else None
    ad = lords[1] if len(lords) > 1 else None
    lines = [
        "CONTEXT (Desha-Kala-Patra — use it to interpret the question before asking anything):",
        f"- Kala (time): today is {today.isoformat()}; "
        + (f"the native is {age} years old — {life_stage(age)}." if age is not None else "age unknown.")
        + (f" Running Vimshottari period: {md}{'/' + str(ad) if ad else ''}." if md else ""),
        f"- Desha (place): born in {profile.place_name or 'unknown place'}"
        + (f", {profile.place_state}" if getattr(profile, "place_state", "") else "")
        + (f", {country}" if country else "")
        + ". Treat the birthplace as the chart anchor; never ask where they live. "
        + (f"The profile says the person lives in {residence}. " if residence and not historical else "")
        + "Use the reported location of the decision for practical advice. Current residence is a fallback. "
        "Never infer a school system, work eligibility, finances or culture from birthplace. "
        "Education examples only if applicable: " + (_EDU_INDIA if is_india and not historical else _EDU_GENERIC),
    ]
    if during := period_note(profile, bounds):
        lines.append(during)
    if situation and not historical and (current := situation.note()):
        lines.append(current)
    note = time_note(profile, facts)
    if note:
        lines.append(note)
    if age is not None and age < 18:
        lines.append("- Minor: the native is under 18. Frame career and education only as natural aptitude and "
                     "interests, never as predicted outcomes. No marriage, romance, health or longevity topics.")
    rel = getattr(profile, "relation", "self") or "self"
    patra = (f"- Patra (person/circumstances): chart is for the user themselves."
             if rel == "self" else
             f"- Patra (person/circumstances): chart is for the user's {rel}, not the user.")
    lines.append(patra)
    events = [m for m in (milestones or []) if getattr(m, "description", "")
              and (not historical or (bounds and bounds[0].year <= m.year <= bounds[1].year))]
    if events:
        lines.append("  Life events the user reported: " + "; ".join(
            f"{m.description} ({m.year}{'-%02d' % m.month if m.month else ''})" for m in events[:6]))
    stated = [s.strip() for s in stated_facts if isinstance(s, str) and s.strip()]
    if stated and not historical:
        # Most recent first; a later statement corrects an earlier one.
        lines.append("  Facts the user has stated about their life (most recent first; accept as true): "
                     + "; ".join(f'"{s[:200]}"' for s in stated[:5]))
    lines.append(
        "Never present a user report as an independent chart discovery or count it as a correct prediction. "
        "Use current facts over age assumptions. Respect constraints and whose chart this is. "
        "For a student, resolve 'stream' from their stated schooling or age. Gently flag any practical "
        "mismatch. Ask one focused question only if a missing fact changes the answer. For aptitude give 2–3 options "
        "with chart reasons. NEVER ask the user for a time frame. When the user states a fact, acknowledge it. "
        + ("This is historical. Interpret only what was possible then." if historical else
           "Address their NEXT step. Default future timing to the coming 12 months."))
    return "\n".join(lines)
