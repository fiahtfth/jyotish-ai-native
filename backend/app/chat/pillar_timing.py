"""Describe an existing four-pillar decision, keeping chart cycles separate from event dates."""
from datetime import date
import re

from ..astro import event_topics, stability
from ..astro.constants import DOMAINS
from . import forecast_reply, language

ODDS = re.compile(r"\b(?:probabilit(?:y|ies)|odds|percentage|percent|chances?|how likely|likelihood|sambhavna)\b|%|संभावना|प्रतिशत", re.I)
FOLLOWUP = re.compile(
    r"(?:(?:and |but )?(?:what(?:'s| is| are) (?:the |my |its )?|give me (?:a |the )?|"
    r"can you give (?:me )?(?:a |the )?)?(?:probability|odds|percentage|chances?|timing|time frame|exact dates?)"
    r"(?: of (?:it|that)(?: happening)?)?|how (?:likely|sure|confident) (?:is (?:it|that)|are you)(?: about (?:it|that|the timing))?|"
    r"when exactly|which month|what month|be more specific|can you be more specific(?: about (?:the )?timing)?|"
    r"kitne chances (?:hai|hain)|kitni sambhavna hai|kab (?:hoga|hogi)|कितनी संभावना है|कब होगा|कब होगी|किस महीने)", re.I)

# The overall strength describes the broad domain. Only the frozen decision can
# narrow it to a particular event.
_AREAS = {
    "career": ("career progress", "करियर में प्रगति", "career growth"),
    "education": ("progress in studies", "पढ़ाई में प्रगति", "padhai mein progress"),
    "relationship": ("relationship developments", "रिश्तों में बदलाव", "rishton mein badlav"),
    "relocation": ("travel or a move", "यात्रा या स्थान परिवर्तन", "travel ya relocation"),
    "property": ("property or vehicle plans", "संपत्ति या वाहन की योजना", "property ya vehicle plans"),
    "finance": ("financial changes", "आर्थिक बदलाव", "financial changes"),
    "debt": ("debt management", "कर्ज़ का प्रबंधन", "karz ki planning"),
    "direction": ("a change of direction", "जीवन की दिशा में बदलाव", "life mein badlav"),
}
_EVENTS = {
    "promotion": ("a formal promotion", "पदोन्नति", "promotion"),
    "job_change": ("starting work with a new employer", "दूसरी कंपनी में नौकरी शुरू करने", "nayi company join karne"),
    "job_offer": ("a formal job offer", "नौकरी का प्रस्ताव", "job offer"),
    "business_launch": ("opening a business", "व्यवसाय शुरू करने", "business shuru karne"),
    "marriage": ("a wedding", "शादी", "shaadi"),
    "property_purchase": ("completing a property purchase", "संपत्ति खरीदने", "property khareedne"),
}


def _event_label(key, lang):
    if key in _EVENTS:
        return _EVENTS[key][lang]
    if key in event_topics.VARIANTS:
        _, _, en, hi = event_topics.VARIANTS[key]
        return (forecast_reply._EN_TOPICS.get(key, en.lower()), hi, forecast_reply._HINGLISH[key])[lang]
    return None


def _date_label(window, lang, *, precise=False):
    a, b = (date.fromisoformat(window[key]) for key in ("start", "end"))
    if lang == 0 and not precise:
        return language.window_label((a, b))
    if not precise and (a.month, a.day, b.month, b.day) == (1, 1, 12, 31) and a.year == b.year:
        return str(a.year)
    def fmt(d):
        return f"{d.day} {forecast_reply._HI_MONTHS[d.month-1]} {d.year}" if lang == 1 else d.strftime("%d %b %Y")
    return fmt(a) if a == b else fmt(a) + (" through ", " से ", " se ")[lang] + fmt(b)


def _limit(a, lang):
    sens, audit, prec = a["sensitivity"], a["classical"], a["precision"]
    if (a.get("unavailable_count") or sens.get("status") == "incomplete"
            or "unavailable" in (prec.get("yogini"), prec.get("sudarshana")) or audit.get("promise") == "Unavailable"):
        return ("A timing check was unavailable.", "समय की एक जाँच पूरी नहीं हो सकी।",
                "Timing ka ek check poora nahi ho saka.")[lang]
    if audit.get("timing_sensitive") or not (sens.get("timing_stable") and sens.get("verdict_stable")):
        uncertainty = stability.UNCERTAINTY_S.get(sens.get("assumed_precision"))
        if audit.get("timing_sensitive") and audit.get("cusp_flips") and uncertainty:
            minutes = int(uncertainty / 60)
            return (f"The rising sign in the chart used for timing can change within {minutes} minutes of the recorded birth time.",
                    f"दर्ज जन्म समय से {minutes} मिनट के अंदर ही इस विषय की वर्ग कुंडली का लग्न बदल सकता है।",
                    f"Recorded birth time se {minutes} minute ke andar hi is topic ke chart ka lagna badal sakta hai.")[lang]
        return ("Changing the birth time within the range checked changes the reading.",
                "जन्म समय थोड़ा बदलने पर संकेत बदल जाते हैं।",
                "Birth time thoda badalne se reading badal jaati hai.")[lang]
    if audit.get("promise") == "Weak":
        # The strength is already in the lead. Explain its limits without repeating the grade.
        if a["domain"] == "career":
            return ("Your skills and experience still matter.",
                    "इस दौरान भी हुनर और अनुभव की अपनी अहमियत है।",
                    "Is dauraan bhi skills aur experience ki apni ahmiyat hai.")[lang]
        if a["domain"] == "relationship":
            return ("What you both want matters here.",
                    "रिश्ता कैसे आगे बढ़ेगा, इसमें दोनों की इच्छाएँ मायने रखती हैं।",
                    "Rishta kaise aage badhega, ismein dono ki marzi maayne rakhti hai.")[lang]
        return ("The outcome can still depend on choices and circumstances beyond the chart.",
                "नतीजा आपके फैसलों और परिस्थितियों पर भी निर्भर करता है।",
                "Natija aapke faislon aur haalaat par bhi depend karta hai.")[lang]
    if prec.get("confirmation") == "Hidden friction":
        return ("The planetary periods give a more mixed picture than the broader trend suggests.",
                "दशाओं को करीब से देखने पर मिले-जुले संकेत मिलते हैं।",
                "Dasha ko kareeb se dekhein toh mile-jule sanket milte hain.")[lang]
    if prec.get("timing_windows") and a.get("career_event_method"):
        return ("The broader career trend is clearer than the timing of this particular step.",
                "करियर में बदलाव के संकेत इस खास कदम की पुष्टि नहीं करते।",
                "Career mein badlav ke sanket is specific step ko confirm nahi karte.")[lang]
    # Only candidate samples describe tested windows. The first row is a background sample.
    candidates = audit.get("scores", [])[1:]
    if any(not row.get("complete") for row in candidates):
        return ("Some of the proposed periods could not be checked completely.",
                "कुछ अवधियों की पूरी जाँच नहीं हो सकी।",
                "Kuch periods ke saare checks poore nahi ho sake.")[lang]
    if candidates and not any(r["dasha_aligned"] and r["micro_aligned"] for r in candidates):
        if any(r["dasha_aligned"] for r in candidates) and not any(r["micro_aligned"] for r in candidates):
            return ("The planetary periods show a possible opening, but the shorter transits don’t confirm it.",
                    "दशा में अवसर दिखता है, लेकिन छोटे गोचर उसकी पुष्टि नहीं करते।",
                    "Dasha mein mauka dikhta hai, lekin short-term transits uski pushti nahi karte.")[lang]
        if any(r["micro_aligned"] for r in candidates) and not any(r["dasha_aligned"] for r in candidates):
            return ("The short transits look supportive, but the longer planetary periods don’t back them up.",
                    "छोटे गोचर अनुकूल हैं, लेकिन लंबी दशाओं से पुष्टि नहीं मिलती।",
                    "Short-term transits favourable hain, lekin lambi dasha se confirmation nahi milta.")[lang]
        return ("The planetary periods and shorter transits don’t line up in any of the windows checked.",
                "जाँची गई किसी भी अवधि में दशा और छोटे गोचर एक साथ अनुकूल नहीं हैं।",
                "Check kiye gaye kisi bhi period mein dasha aur short-term transits saath nahi aa rahe.")[lang]
    if "scores" in audit and not candidates:
        return ("The transit search found no distinct period to test more closely.",
                "गोचर में ऐसी अलग अवधि नहीं मिली जिसकी और बारीकी से जाँच की जा सके।",
                "Transits mein koi alag period nahi mila jise aur closely check kar sakein.")[lang]
    if sens.get("assumed_precision") == "approximate":
        return ("A more precise estimate depends on verifying the recorded birth time.",
                "इससे सटीक समय बताने के लिए जन्म समय की पुष्टि ज़रूरी है।",
                "Zyada specific dates ke liye birth time verify hona zaroori hai.")[lang]
    return ("The timing checks don’t agree closely enough to pick a date.",
            "दशा और गोचर से एक ही समय की पुष्टि नहीं होती।",
            "Dasha aur gochar ek hi waqt ki taraf ishara nahi karte.")[lang]


def chart_phase(a, facts):
    """Illustrate a topic-linked chart period without ranking event dates."""
    sens, audit, prec = a["sensitivity"], a["classical"], a["precision"]
    if (a["domain"] not in _AREAS or a["decision"]["disposition"] != "abstain"
            or sens.get("assumed_precision") != "exact" or not sens.get("timing_stable")
            or not sens.get("verdict_stable") or audit.get("timing_sensitive")
            or audit.get("promise") not in ("Moderate", "Strong") or a.get("unavailable_count")
            or a.get("not_indicated") or a.get("gates") or not a.get("support_count")
            or "unavailable" in (prec.get("yogini"), prec.get("sudarshana"))
            or prec.get("confirmation") in ("Hidden friction", "Unavailable")):
        return None
    w = a["analysis_window"]
    lo, hi = w["start"], w["end"]
    house = DOMAINS[a["domain"]]["houses"][0]
    ruler = facts["houses"][house]["lord"]
    # Use the chart's existing timeline. Don't resurface a discarded candidate
    # or imply that a whole-year phase singles out one month.
    excluded = [*prec.get("timing_windows", []), *prec.get("excluded_windows", []),
                *audit.get("scores", [])[1:]]
    # A period of a planet occupying the same natal house can illustrate the
    # topic too. Prefer rulership and retain the exclusion checks for either link.
    occupants = {name for name, placement in facts.get("planets", {}).items()
                 if placement.get("house") == house and name in forecast_reply._HI_PLANETS}
    rows = [*facts.get("window_pratyantar", []), *facts.get("window_vimshottari", [])]
    for row in sorted(rows, key=lambda row: row["lords"][-1] != ruler):
        lord = row["lords"][-1]
        if lord != ruler and lord not in occupants:
            continue
        start, end = max(lo, row["start"]), min(hi, row["end"])
        if (date.fromisoformat(end) - date.fromisoformat(start)).days < 7:
            continue
        if start[:7] == lo[:7] and end[:7] == hi[:7]:
            continue
        if any(start[:7] <= x["end"][:7] and x["start"][:7] <= end[:7] for x in excluded):
            continue
        return {"ruler": lord, "start": start, "end": end,
                **({"occupies": house} if lord != ruler else {})}
    return None


def _phase_text(phase, area, lang):
    def month(key):
        d = date.fromisoformat(phase[key])
        names = forecast_reply._HI_MONTHS if lang == 1 else forecast_reply._MONTHS
        return f"{names[d.month-1]} {d.year}"
    first, last = month("start"), month("end")
    span = first if first == last else f"{first}–{last}"
    ruler = phase["ruler"]
    if house := phase.get("occupies"):
        return (f"The {ruler} subperiod in {span} highlights {area} through house {house}.",
                f"{span} में {forecast_reply._HI_PLANETS[ruler]} की दशा का संबंध {area} से है क्योंकि यह ग्रह जन्म कुंडली के भाव {house} में है।",
                f"{span} mein {ruler} ka period {area} se juda hai kyunki {ruler} birth chart ke house {house} mein hai.")[lang]
    return (f"The {ruler} subperiod in {span} highlights {area} because {ruler} rules the relevant house.",
            f"इस कुंडली में {area} का संबंध {forecast_reply._HI_PLANETS[ruler]} से है, जिसकी दशा लगभग {span} में आती है।",
            f"Kundli mein {area} ka sambandh {ruler} se hai, jiski dasha {span} ke aas-paas hai.")[lang]


def _strength(support, conflicts, lang):
    """Qualitative agreement only. A conflicting signal rules out a strong reading."""
    if support >= 3 and not conflicts:
        return ("strong", "प्रबल", "strong")[lang]
    if support >= 2:
        return ("moderate", "मध्यम", "moderate")[lang]
    return ("weak", "कमज़ोर", "weak")[lang]


def _indication(a, span, area, lang, issued):
    if a.get("unavailable_count"):
        return (f"There isn’t enough information to assess {area} for {span}.",
                f"{span} में {area} का आकलन करने के लिए पर्याप्त जानकारी नहीं है।",
                f"{span} mein {area} ka andaaza lagane ke liye kaafi jaankari nahi hai.")[lang]
    if issued:
        # Only a sample in the exact issued window can describe its timing.
        window = a["decision"]["window"]
        for score in a.get("classical", {}).get("scores", [])[1:]:
            if (score.get("complete") and score.get("dasha_aligned") and score.get("micro_aligned")
                    and score.get("start") == window["start"] and score.get("end") == window["end"]
                    and score.get("count") in (3, 4)):
                level = _strength(score["count"], 0, lang)
                return (f"The timing indications are {level} because the planetary periods and short-term transits align.",
                        f"दशा और गोचर के मेल से इस समय के संकेत {level} हैं।",
                        f"Dasha aur gochar ke mel se is waqt ke indications {level} hain.")[lang]
    support = a["support_count"]
    audit, sens = a.get("classical", {}), a.get("sensitivity", {})
    if not issued and audit.get("promise") == "Weak":
        support = min(support, 1)
    if not issued and (audit.get("timing_sensitive") or sens.get("verdict_stable") is False
                       or sens.get("timing_stable") is False
                       or a.get("precision", {}).get("confirmation") == "Hidden friction"):
        support = min(support, 2)
    level = _strength(support, a.get("conflict_count", 0), lang)
    if issued:
        span = ("the broader period", "पूरी अवधि", "poore period")[lang]
    return (f"For {span}, the chart shows {level} indications of {area}.",
            f"{span} में {area} के संकेत {level} हैं।",
            f"{span} mein {area} ke indications {level} hain.")[lang]


def reading(a, question="", *, phase=None, followup=False):
    """Render only a prospective analysis selected by the caller."""
    domain = a.get("domain")
    decision = a.get("decision") or {}
    if (domain not in _AREAS or len(a.get("pillars", {})) != 4 or not decision.get("window")
            or a.get("not_indicated") or a.get("gates") or "support_count" not in a):
        return ""
    lang = forecast_reply.language_index(question)
    area = _AREAS[domain][lang]
    event = _event_label((decision.get("event") or {}).get("event_type"), lang)
    issued = decision["disposition"] == "event_indicated"
    window = decision["window"]
    span = _date_label(window, lang, precise=issued)
    if issued and event:
        prep = "on" if window["start"] == window["end"] else "from"
        lead = (f"The chart points to a possible window for {event} {prep} {span}.",
                f"{event} के लिए {span} का समय अनुकूल दिखता है।",
                f"{event} ke liye {span} ka waqt favourable lagta hai.")[lang]
    elif issued:
        return ""
    indication = _indication(a, span, area, lang, issued)
    parts = [lead, indication] if issued else [indication]
    if followup and not issued and not ODDS.search(question) and not a.get("unavailable_count"):
        parts = []
    if not issued:
        if event:
            parts.insert(0, (f"The timing for {event} is still unclear.",
                          f"{event} का समय अभी साफ़ नहीं दिखता।",
                          f"{event[:1].upper() + event[1:]} ka waqt abhi clear nahi hai.")[lang])
        if phase:
            if re.search(r"\b(?:dasha|antardasha|planetary periods?|chart (?:period|phase)s?)\b|दशा", question, re.I):
                parts.append(_phase_text(phase, area, lang))
            else:
                lord = phase["ruler"]
                parts.append((f"{lord} highlights {area} in your chart.",
                              f"कुंडली में {forecast_reply._HI_PLANETS[lord]} का संबंध {area} से है।",
                              f"Kundli mein {lord} ka sambandh {area} se hai.")[lang])
        parts.append(_limit(a, lang))
        stage = (a.get("career_context") or {}).get("stage")
        if not followup and stage in forecast_reply._TIPS:
            parts.append(forecast_reply._TIPS[stage][lang])
    if ODDS.search(question):
        parts.append(("The chart can’t give a reliable percentage.",
                      "इन संकेतों से घटना की संभावना का प्रतिशत तय नहीं होता।",
                      "In sanketon se event ka percentage chance nahi nikalta.")[lang])
    return " ".join(parts)


# Explain what would actually count when the writer supplies no useful detail.
_CHECKPOINTS = {
    "promotion": ("Has your manager set a review date or discussed a new title?",
                  "क्या आपके मैनेजर ने समीक्षा की तारीख तय की है या नए पद की बात की है?",
                  "Kya manager ne review date tay ki hai ya naye title ki baat ki hai?"),
    "job_offer": ("Are you still applying, or is a final interview already scheduled?",
                  "क्या आप अभी आवेदन कर रहे हैं या अंतिम इंटरव्यू तय हो गया है?",
                  "Abhi apply kar rahe hain ya final interview tay ho gaya hai?"),
    "job_change": ("Do you already have a written offer with a joining date?",
                   "क्या आपको काम शुरू करने की तारीख के साथ लिखित प्रस्ताव मिला है?",
                   "Kya joining date ke saath written offer mila hai?"),
    "marriage": ("If marriage is already under discussion, you could talk about what each of you needs to feel ready.",
                 "अगर शादी की चर्चा चल रही है, तो आप दोनों आराम से बात कर सकते हैं कि आगे बढ़ने के लिए क्या ज़रूरी है।",
                 "Agar shaadi ki baat chal rahi hai, toh aaram se baat kijiye ki aage badhne ke liye aap dono ko kya chahiye."),
    "foreign_settlement": ("I’d separate a trip from settling abroad. A move becomes more concrete once there’s a place to live and a date to move in.",
                           "यात्रा और बसने में अंतर है। रहने की जगह और वहाँ जाने की तारीख तय होना ज़्यादा ठोस संकेत है।",
                           "Travel aur settle hona alag hain. Rehne ki jagah aur move-in date tay hona zyada clear signal hai."),
}


def checkpoint(a, question):
    if (a.get("career_context") or {}).get("stage") or FOLLOWUP.fullmatch(question.strip().rstrip("?.!। ")):
        return ""
    key = (a["decision"].get("event") or {}).get("event_type")
    line = _CHECKPOINTS.get(key)
    return line[forecast_reply.language_index(question)] if line else ""


DETAIL_PROMPT = (
    "The app already provides the timing, strength and any validated shared theme. "
    "Keep the next step optional and kind. Respect the client’s pace. "
    "Do not repeat the sources or give another strength rating. Translate the most relevant "
    "verified tendency or a conditional book insight into a practical observation. "
    "Write ONLY one additional sentence under 35 words. Connect a specific detail from their situation "
    "or chart to a concrete sign of progress they can check. Distinguish the milestone they asked about "
    "from an earlier step. Skip generic advice. Do not repeat the conclusion, discuss birth time, give "
    "dates or percentages, predict an outcome, or mention the timing. Return SKIP if nothing useful remains."
)


def interpretation(text):
    """Keep a standalone, verified detail if the writer also returned a timing preamble."""
    for sentence in reversed(re.split(r"(?<=[.!।])\s+", " ".join(text.split()))):
        if (forecast_reply.interpretive_line(sentence) and not extra_forecast(sentence)
                and not re.match(r"^(?:but|however|yet|therefore|instead|so|this|that)\b", sentence, re.I)):
            return sentence.strip()
    return ""


def extra_forecast(text):
    """An optional interpretation must leave the deterministic timing untouched."""
    return ODDS.search(text) or re.search(
        r"\b(?:likely|unlikely|expect|soon|odds|definitely|certain|destined|inevitable|"
        r"birth time|immediate(?:ly)?|jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec|spring|autumn|summer|winter|months?|weeks?|years?|days?|timing|dates?|"
        r"pakka|zaroor|mahine|saal|din|janam|samay)\b|पक्का|निश्चित|दिन|हफ़्त|समय|तारीख", text, re.I)
