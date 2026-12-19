"""A repeatable three-event check, separate from forecasts and rectification."""
from datetime import date, timedelta
import re

from . import chart_clues, forecast_reply, language, maha_periods, memory

_VERIFY = re.compile(
    r"\b(?:(?:kundali|kundli|birth chart) verification|(?:verify|confirm|validate) my "
    r"(?:kundali|kundli|(?:birth )?chart)|(?:kundali|kundli) (?:check|verify|confirm) kar\w*)\b|"
    r"कुं[डड़]ली सत्यापन|कुण्डली सत्यापन")
_EVENTS = re.compile(r"\b(?:events?|incidents?|milestones?|turning points?|things(?= .{0,32}(?:happened|past))|ghatna\w*)\b|घटन|पड़ाव")
_THREE = re.compile(r"(?<!\w)(?:three|3|teen|तीन|३)(?!\w)")
_PAST = re.compile(r"\b(?:past|previous|earlier|life|happened|ateet|pehle|zindagi|jivan|jeevan|ghatna\w*)\b|"
                   r"अतीत|जीवन|जिंदगी|ज़िंदगी|घटन|बीती|पिछल")
_PURPOSE = re.compile(r"\b(?:verify|verification|confirm|check|test|validate|accuracy|accurate|birth time|"
                      r"kundli|kundali|maha ?dasha)\b|कुंडली|कुण्डली|सत्यापन|महादशा")
_EXCLUDE = re.compile(
    r"\b(?:future|upcoming|next (?:week|month|year|three|3)|will (?:i|happen|be|three|3|these|those)|"
    r"going to happen|yet to happen|to come|from now|what happens next|ag[lae]+|bhavishya|aane wale|"
    r"my (?:son|daughter|wife|husband|mother|father)|uske|unki|unka|unke|"
    r"(?:i (?:will|can|want to|would like to)|(?:can|should|may) i|let me) (?:give|tell|share|provide|send)|"
    r"here are|i (?:have|already) (?:given|told|shared)|you remember|you recall|what i told you|"
    r"(?:my |our )?(?:son|daughter|wife|husband|partner|friend|mother|father|sister|brother)['’]s|"
    r"reincarnation|past lives|past life(?! (?:events|incidents|milestones))|previous life(?! events)|"
    r"(?:pichh?l[aeiy]+|poorv|purv|pehle) (?:janam|janm)|accident|trauma|loss|died|death|illness|health|marriage|jobs?|career|education|"
    r"relationship|my (?:child|partner|friend|sister|brother)|"
    r"i (?:moved|got|started|told|shared|married|joined|lost))\b|"
    r"पिछल[ाे] जन्म|भविष्य|आने वाली|होंगी|अगली|शादी|नौकरी|मृत्यु|दुर्घटना|बीमारी|उनके|उसके|मेरे बेटे|मेरी बेटी")
_LESS = re.compile(r"\b(?:one|two|1|2|ek|do) (?:\w+ ){0,2}(?:events?|incidents?|milestones?|ghatna\w*)\b|"
                   r"(?:एक|दो) (?:\S+ ){0,2}घटन")
_ONLY = re.compile(r"\b(?:only|solely|strictly|sirf)\b|केवल|सिर्फ़?")
_CHANGE = re.compile(r"\bmaha[ -]?dasha\b|महादशा")
_LABELS = {
    "career": ("starting a different role at work", "काम में नई भूमिका की शुरुआत", "kaam mein naya role shuru karna"),
    "education": ("completing a course or training", "कोर्स या प्रशिक्षण पूरा करना", "course ya training poori karna"),
    "relocation": ("moving to a new home", "नए घर में जाना", "naye ghar mein shift hona"),
    "relationship": ("starting a committed relationship", "एक गंभीर रिश्ते की शुरुआत", "serious relationship ki shuruaat"),
}


def requested(t):
    t = " ".join(t.casefold().split()).rstrip("?.!। ")
    if (_EXCLUDE.search(t) or _LESS.search(t) or chart_clues.STUDY.search(t)
            or memory.is_recall(t) or language.named_mahadasha(t)):
        return False
    if _VERIFY.search(t) and (_EVENTS.search(t) or re.fullmatch(
            r"(?:please )?(?:(?:can|could) you )?(?:do (?:a |my )?)?(?:" + _VERIFY.pattern + r")(?: please)?", t)):
        return True
    if _EVENTS.search(t):
        if _THREE.search(t) and (_PAST.search(t) or _PURPOSE.search(t) or re.fullmatch(
                r"(?:please )?(?:give|tell|list|name|guess|describe|show|predict)(?: me)? (?:3|three) "
                r"(?:(?:important|major|significant|key|big) )?(?:events|milestones|incidents)", t)):
            return True
        if _PURPOSE.search(t) and _PAST.search(t):
            return True
    return bool(re.fullmatch(
        r"(?:please )?(?:describe|tell me|give me|name|list|predict|guess) (?:about |some |my |my past )*"
        r"(?:my past|past|past events(?: (?:of|from|in) my life)?|turning points in my life)|मेरा अतीत बताओ", t))


def _span(text, today):
    if re.search(r"\b(?:last year|previous year|pichh?le saal)\b|पिछले साल", text):
        return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    if "last month" in text:
        last = today.replace(day=1) - timedelta(days=1)
        return last.replace(day=1), last
    ago = re.search(r"\b(\d{1,2}) years? ago\b", text)
    if ago:
        year = today.year - int(ago[1])
        return date(year, 1, 1), date(year, 12, 31)
    return language.raw_window(text, today)


def _display_period(row, approximate):
    """Keep the actual chart interval intact. A cross-year interval uses its midpoint year."""
    first, last = (date.fromisoformat(row[k]) for k in ("start", "end"))
    if not approximate and first.year == last.year and (first.month <= 6) == (last.month <= 6):
        return {"year": first.year, "half": 1 if first.month <= 6 else 2}
    return {"year": (first + (last - first) // 2).year, "half": None}


def _label(row, approximate, say):
    # Old saved checks have only the original dates and a month-based label.
    period = row.get("display_period") or _display_period(row, approximate)
    year = period["year"]
    if period["half"] == 1:
        when = say(f"First half of {year}", f"{year} की पहली छमाही", f"{year} ka first half")
    elif period["half"] == 2:
        when = say(f"Second half of {year}", f"{year} की दूसरी छमाही", f"{year} ka second half")
    else:
        when = str(year)
    return f"{when} · {say(*_LABELS[row['domain']])}"


def _reply(rows, approximate, say, only):
    if not rows:
        if only:
            return say("I couldn’t find a supported past event near a Mahadasha change in that range.",
                       "इस अवधि में महादशा बदलने के आसपास किसी घटना के स्पष्ट संकेत नहीं मिले।",
                       "Is range mein Mahadasha badalne ke aas-paas kisi event ka clear sanket nahi mila.")
        return say("I couldn’t identify a past period with enough support for this check.",
                   "इस जाँच के लिए कोई स्पष्ट पिछली अवधि नहीं मिली।",
                   "Is check ke liye koi clear past period nahi mila.")
    lines = [say("I’d compare these possibilities with what you remember. None may fit.",
                 "ये आपकी कुंडली के अनुमान हैं। हो सकता है कोई मेल न खाए।",
                 "Ye aapki kundli ke andaze hain. Ho sakta hai koi bhi match na kare.")]
    if approximate:
        lines.append(say("Your birth time is approximate, so I’d compare years only.",
                         "जन्म समय अनुमानित है, इसलिए केवल साल देखें।",
                         "Birth time approximate hai, isliye sirf saal dekhein."))
    if len(rows) < 3:
        lines.append(say("I found fewer than three distinct possibilities.", "तीन अलग घटनाओं के पर्याप्त संकेत नहीं मिले।",
                         "Teen alag events ke liye kaafi sanket nahi mile."))
    if any(r.get("change") for r in rows):
        lines.append(say("Near a Mahadasha change", "महादशा बदलने के आसपास", "Mahadasha badalne ke aas-paas"))
    else:
        lines.append(say("I found no clear signal near a past Mahadasha change. These other periods stand out.",
                         "महादशा बदलने के आसपास स्पष्ट संकेत नहीं मिले। इन दूसरी अवधियों को देखिए।",
                         "Mahadasha badalne ke paas clear sanket nahi mile. Ye doosre periods dekhein."))
    for i, row in enumerate(rows, 1):
        edge = row.get("change")
        if not edge and i > 1 and rows[i - 2].get("change"):
            lines.append(say("Other possible periods", "अन्य संभावित अवधियाँ", "Doosre possible periods"))
        line = f"{i}. {_label(row, approximate, say)}"
        if edge:
            before, after = [say(edge[k], forecast_reply._HI_PLANETS[edge[k]], edge[k]) for k in ("from", "to")]
            line += f" ({before} → {after})"
        lines.append(line)
    lines.append(say("Count a match only if both the event and timing fit. This can’t verify your birth time.",
                     "घटना और समय दोनों सही हों तभी मेल मानें। इससे जन्म समय प्रमाणित नहीं होता।",
                     "Event aur timing dono sahi hon tabhi match maanein. Isse birth time prove nahi hota."))
    return "\n".join(lines)


def handle(turn, last):
    text, profile, say = turn.t, turn.p, turn.say
    if last.get("maha_check"):
        if re.fullmatch(r"none (?:of (?:these|them) )?(?:match(?:ed)?|fit|are right)|all (?:wrong|missed)|"
                        r"no match|nothing matched|kuch bhi match nahi hua|कोई मेल नहीं खाया", text):
            return turn.reply(say("Thanks for checking. I missed those. I won’t replace them with new guesses.",
                                  "बताने के लिए धन्यवाद। मेरे अनुमान गलत थे। मैं उन्हें नए अनुमानों से नहीं बदलूँगा।",
                                  "Batane ke liye shukriya. Mere andaze galat the. Main unhe naye guesses se nahi badlunga."),
                              free=True, past_check_miss=True)
        if re.fullmatch(r"when exactly|exact (?:dates?|months?)|which (?:day|month|quarter)|exactly when|"
                        r"can you be more specific|(?:kaun|kon) se mahine|किस महीने|कौन सा महीना", text):
            return turn.reply(say("I can’t narrow this check to a particular month or an exact date.",
                                  "इस जाँच से कोई खास महीना या पक्की तारीख नहीं बताई जा सकती।",
                                  "Is check se koi khaas mahina ya exact date confirm nahi hoti."),
                              free=True, past_check_limit=True, maha_check=True)
    if not requested(text):
        return False
    if profile.birth_time_precision == "unknown" or turn.o.is_minor(profile) or turn.o._is_other(profile):
        return turn.reply(say("This check needs your own adult chart and a recorded birth time.",
                              "इस जाँच के लिए अपनी वयस्क कुंडली और जन्म समय चाहिए।",
                              "Is check ke liye apni adult kundli aur birth time chahiye."), free=True)
    birth = turn.o.birth_input(profile)
    today = turn.o._today_at(turn.o.residence_birth(profile, birth))
    try:
        span = _span(text, today)
    except (ValueError, OverflowError):
        return turn.reply(say("Which single past date range should I check?", "कौन सी पिछली अवधि देखूँ?",
                              "Kaunsa ek past period dekhoon?"), free=True)
    born = date(birth.year, birth.month, birth.day)
    start = max(language._shift_months(born, 16 * 12), span[0] if span else born)
    end = min(today - timedelta(days=1), span[1] if span else today)
    approximate = profile.birth_time_precision == "approximate"
    only = bool(_CHANGE.search(text) and _ONLY.search(text))
    key = ["general", [str(d) for d in span] if span else None, approximate, 3, "mahadasha-v1", only,
           getattr(profile, "birth_time_margin", None)]
    for prior in reversed(turn.conv.messages):
        if prior.role != "assistant":
            continue
        meta = memory.reading_meta(prior)
        if (meta.get("fingerprint") == profile.calc_fingerprint
                and meta.get("check_key") == key and meta.get("past_checks")):
            return turn.reply(_reply(meta["past_checks"], approximate, say, only),
                              free=True, repeated_check=prior.id, maha_check=True)
    rows = maha_periods.select(turn.o.chart_facts(profile), birth, start, end, only_changes=only)
    for row in rows:
        row["display_period"] = _display_period(row, approximate)
        row["label"] = _label(row, approximate, say)
    # Check disclosure only after ranking. It must never improve the selection.
    topics = {row["domain"] for row in rows}
    disclosed = (any(m.domain in topics and (m.actual_date or m.user_feedback in ("confirmed", "partial"))
                     for m in profile.calibrations)
                 or any(m.domain in topics for m in profile.milestones)
                 or any(i.get("kind") == "milestone" and i.get("domain") in topics | {"general"}
                        for i in memory.saved(turn.conv.messages, profile.calc_fingerprint)))
    return turn.reply(_reply(rows, approximate, say, only), past_checks=rows, check_key=key,
                      maha_check=True, past_independent=not disclosed, free=not rows,
                      search_scope="known_year" if span and start.year == end.year else
                      "restricted" if span else "blind")
