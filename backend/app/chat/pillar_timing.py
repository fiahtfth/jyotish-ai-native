"""Describe an existing four-pillar decision, keeping chart cycles separate from event dates."""
from datetime import date
import re

from ..astro import event_topics, stability
from ..astro.constants import DOMAINS
from . import forecast_reply, language

ODDS = re.compile(r"\b(?:probabilit(?:y|ies)|odds|percentage|percent|chances?|how likely|likelihood|sambhavna)\b|%|संभावना|प्रतिशत", re.I)
# These have to match the entire message. A new event, a correction, or even
# "which month NEXT YEAR?" must go back through the regular dating/intent checks.
FOLLOWUP = re.compile(
    r"(?:(?:and|but|so)[, ]+)?(?:"
    r"(?P<answer>is that a (?:yes|no)|(?:does that mean |are you saying )?it (?:won't|will not) happen|"
    r"yes or no|(?:toh? |matlab )?(?:nahi|nahin) (?:hoga|hogi)|haan ya nahi|(?:तो |मतलब )?नहीं होग[ाी]|हाँ या नहीं)|"
    r"(?P<meaning>what does (?:that|this|it) mean(?: for me)?|what do you mean|(?:can you )?explain (?:it )?simply|"
    r"(?:iska )?matlab(?: kya hai)?|(?:इसका )?मतलब(?: क्या है)?|आसान भाषा में समझाइए)|"
    r"(?:(?:what(?:'s| is| are) (?:the |my |its )?|give me (?:a |the )?|"
    r"can you give (?:me )?(?:a |the )?)?(?:probability|odds|percentage|chances?|timing|time frame|exact dates?)"
    r"(?: of (?:it|that)(?: happening)?)?|(?P<confidence>are you sure|how (?:likely|sure|confident) "
    r"(?:is (?:it|that)|are you)(?: about (?:it|that|the timing))?)|"
    r"when(?: exactly)?|(?:which|what) month(?: exactly)?|be more specific|can you be more specific(?: about (?:the )?timing)?|"
    r"kitne chances (?:hai|hain)|kitni sambhavna hai|(?:exactly )?kab(?: hoga| hogi| tak)?|kis (?:month|mahine)(?: mein| me)?|"
    r"(?:क्या|कितनी) संभावना है|कब(?: होगा| होगी| तक)?|(?:किस|कौन से|कौनसे) महीने(?: में)?))", re.I)

# Short answers to our own career questions. Don't infer a stage from a
# hypothetical, a question, a different person's experience, or a bare "yes".
_STAGE_ANSWERS = re.compile(
    r"(?P<interviewing>(?:i'm |i am )?(?:already |currently )?interviewing(?: for a (?:job|role))?|"
    r"(?:(?:my |the )?(?:final )?interview (?:is )?|i have (?:a final |an )?interview )(?:scheduled|booked)|"
    r"(?:mera )?(?:final )?interview (?:tay|scheduled|fix) hai|(?:मेरा )?(?:अंतिम )?इंटरव्यू (?:तय|फिक्स) है)|"
    r"(?P<applying>(?:i'm |i am )?(?:still |already )?applying(?: for jobs)?|"
    r"(?:abhi )?apply kar rah[ai] h(?:oo|u)n|(?:अभी )?आवेदन कर रह[ाी] हूँ)|"
    r"(?P<review_scheduled>(?:my |the )?(?:performance )?review (?:is )?(?:already )?(?:scheduled|booked)|"
    r"i have a (?:performance )?review scheduled|(?:mera )?review tay hai|(?:मेरा )?रिव्यू तय है)|"
    r"(?P<offer_received>i(?:'ve| have)? (?:already )?(?:received|got|accepted) (?:a |my )?written (?:job )?offer)")


def clarification(text, *, allow_stage=True):
    t = " ".join(text.lower().replace("’", "'").split()).rstrip("?.!। ")
    if allow_stage and not re.search(r"[?？]", text) and (stage := _STAGE_ANSWERS.fullmatch(t)):
        return stage.lastgroup
    match = FOLLOWUP.fullmatch(t)
    if not match:
        return ""
    if match.lastgroup == "confidence" or ODDS.search(t):
        return "odds"
    if match.lastgroup:
        return match.lastgroup
    return "month" if re.search(r"month|mahin|महीन", t) else "timing"

# The overall strength describes the broad domain. Only the frozen decision can
# narrow it to a particular event.
_AREAS = {
    "career": ("career progress", "करियर में प्रगति", "career growth"),
    "education": ("progress in studies", "पढ़ाई में प्रगति", "padhai mein progress"),
    "relationship": ("change in relationships", "रिश्तों में बदलाव", "rishton mein badlav"),
    "relocation": ("travel or a move", "यात्रा या स्थान परिवर्तन", "travel ya relocation"),
    "property": ("property or vehicle plans", "संपत्ति या वाहन की योजना", "property ya vehicle plans"),
    "finance": ("financial changes", "आर्थिक बदलाव", "financial changes"),
    "debt": ("debt management", "कर्ज़ का प्रबंधन", "karz ki planning"),
    "direction": ("a change of direction", "जीवन की दिशा में बदलाव", "life mein badlav"),
}
_EVENTS = {
    "promotion": ("a formal promotion", "पदोन्नति", "promotion"),
    "job_change": ("starting work with a new employer", "दूसरी कंपनी में नौकरी शुरू करने", "nayi company join karne"),
    "job_offer": ("a written job offer", "लिखित नौकरी का प्रस्ताव", "written job offer"),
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


def _limit(a, lang, *, brief=False, explain=False):
    sens, audit, prec = a["sensitivity"], a["classical"], a["precision"]
    if (a.get("unavailable_count") or sens.get("status") == "incomplete"
            or "unavailable" in (prec.get("yogini"), prec.get("sudarshana")) or audit.get("promise") == "Unavailable"):
        return ("A timing check was unavailable.", "समय की एक जाँच पूरी नहीं हो सकी।",
                "Timing ka ek check poora nahi ho saka.")[lang]
    if audit.get("timing_sensitive") or not (sens.get("timing_stable") and sens.get("verdict_stable")):
        uncertainty = stability.UNCERTAINTY_S.get(sens.get("assumed_precision"))
        if audit.get("timing_sensitive") and audit.get("cusp_flips") and uncertainty:
            minutes = int(uncertainty / 60)
            if explain:
                return ("The rising sign affects which houses the planets fall in. Here it can change, so I’d be cautious about giving a date.",
                        "लग्न बदलने पर ग्रहों के भाव भी बदल जाते हैं। इसीलिए यहाँ किसी एक तारीख़ पर भरोसा करना मुश्किल है।",
                        "Lagna badalne se grahon ke houses bhi badal jaate hain. Isliye yahan ek tareekh par bharosa karna mushkil hai.")[lang]
            return (f"A difference of {minutes} minutes in the birth time can change the rising sign I’d use here.",
                    f"जन्म समय में {minutes} मिनट के फ़र्क़ से ही इस गणना में लग्न बदल सकता है।",
                    f"Birth time mein {minutes} minute ka farq bhi is calculation mein lagna badal sakta hai.")[lang]
        if explain:
            return ("I get different results at nearby birth times, so I’d hesitate to rely on a single date.",
                    "आसपास के जन्म समय लेकर देखने पर नतीजे अलग आते हैं। इसलिए किसी एक तारीख़ पर भरोसा करना मुश्किल है।",
                    "Aas-paas ke birth times par alag results aate hain. Isliye kisi ek date par bharosa karna mushkil hai.")[lang]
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
    if brief:
        return ""  # A specific clue already explains the first reply. Keep the detail for "why".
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
    screen = audit.get("screen") or {}
    if (sens.get("assumed_precision") == "exact" and screen.get("days")
            and not screen.get("incomplete") and not screen.get("qualified_days")):
        if screen.get("slow_sign") == 0:
            return ("I’d look to Jupiter or Saturn to narrow down the timing. Neither gives a clear signal here.",
                    "समय तय करने के लिए गुरु या शनि के गोचर से भी संकेत चाहिए। यहाँ दोनों से समय साफ़ नहीं होता।",
                    "Timing ke liye Guru ya Shani ka gochar bhi dekhte hain. Yahan dono se waqt saaf nahi hota.")[lang]
        if screen.get("slow_bav") and not screen.get("both_contacts"):
            return ("The slower transits stood out, but the Sun and Mars gave no matching short-term signal.",
                    "धीमे गोचर के संकेत मिले, पर साथ में सूर्य या मंगल से समय की पुष्टि नहीं मिली।",
                    "Slow transits dikhe, lekin saath mein Surya ya Mangal se timing ki pushti nahi mili.")[lang]
    if "scores" in audit and not candidates:
        return ("The transits don’t narrow it to a particular stretch of time.",
                "गोचर से किसी खास अवधि का संकेत साफ़ नहीं है।",
                "Transits se koi khaas period clear nahi hota.")[lang]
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


def display_label(a, *, timing=False):
    """Keep the broad-domain label separate from an issued window's strength."""
    if a.get("unavailable_count") or "support_count" not in a:
        return None
    audit, sens = a.get("classical", {}), a.get("sensitivity", {})
    if timing and a["decision"]["disposition"] == "event_indicated":
        window = a["decision"]["window"]
        for score in audit.get("scores", [])[1:]:
            if (score.get("complete") and score.get("dasha_aligned") and score.get("micro_aligned")
                    and all(score.get(k) == window[k] for k in ("start", "end"))
                    and score.get("count") in (3, 4)):
                return _strength(score["count"], 0, 0)
        return None
    support = a["support_count"]
    if audit.get("promise") == "Weak":
        support = min(support, 1)
    if (audit.get("timing_sensitive") or sens.get("verdict_stable") is False
            or sens.get("timing_stable") is False
            or a.get("precision", {}).get("confirmation") == "Hidden friction"):
        support = min(support, 2)
    return _strength(support, a.get("conflict_count", 0), 0)


_EVENT_FOCUS = {
    "job_offer": ("a written offer", "लिखित प्रस्ताव", "written offer"),
    "promotion": ("a formal change in title", "औपचारिक पदोन्नति", "formal promotion"),
    "job_change": ("a move to another employer", "नई कंपनी में काम शुरू करने", "nayi company join karne"),
}


def event_detail(a, lang):
    key = ((a.get("decision") or {}).get("event") or {}).get("event_type")
    sample = (a.get("career_event_method") or {}).get("background_sample")
    if key == "exam_pass":
        ruler = a.get("book_conditions", {}).get("lords", {}).get("4")
        if ruler:
            return (f"{ruler} rules your house of learning. I’d weigh your practice results more heavily for the pass mark.",
                    f"आपकी कुंडली में शिक्षा के भाव का स्वामी {forecast_reply._HI_PLANETS.get(ruler, ruler)} है। पास होने का अंदाज़ा लगाने में अभ्यास के अंक ज़्यादा मदद करेंगे।",
                    f"Aapke learning house ka ruler {ruler} hai. Pass mark ka andaaza lagane ke liye mock scores ko zyada weight dijiye.")[lang]
    if key not in _EVENT_FOCUS or not sample:
        return ""
    goal = _EVENT_FOCUS[key][lang]
    # A midpoint sample gives context only. It cannot support a new date.
    contacts = sample.get("contacts", [])
    missing = sample.get("missing", [])
    if (a.get("classical", {}).get("timing_sensitive") or
            a.get("sensitivity", {}).get("assumed_precision") in {"approximate", "unknown"}):
        return {
            "job_offer": ("An encouraging interview can still leave the written offer undecided.",
                          "अच्छे इंटरव्यू के बाद भी लिखित प्रस्ताव का फ़ैसला बाकी हो सकता है।",
                          "Achhe interview ke baad bhi written offer ka decision baaki ho sakta hai."),
            "promotion": ("More responsibility can come before a change in title or pay.",
                          "पद या वेतन बदलने से पहले ज़िम्मेदारियाँ बढ़ सकती हैं।",
                          "Title ya pay badalne se pehle zimmedariyan badh sakti hain."),
            "job_change": ("A start with another employer also depends on notice and release terms.",
                           "नई जगह काम शुरू करने का समय नोटिस और कार्यमुक्ति की शर्तों पर भी निर्भर है।",
                           "Nayi job ki joining notice aur release terms par bhi depend karti hai."),
        }[key][lang]
    if sample.get("qualifies") and contacts:
        planets = list(dict.fromkeys(item["planet"] for item in contacts))
        name = (" and ", " और ", " aur ")[lang].join(
            forecast_reply._HI_PLANETS.get(p, p) if lang == 1 else p for p in planets)
        return (f"Both your birth and career charts connect {name} with {goal}.",
                f"जन्म कुंडली और करियर कुंडली, दोनों में {name} का संबंध {goal} से दिखता है।",
                f"Birth aur career charts dono mein {name} ka connection {goal} se dikhta hai.")[lang]
    if "corroboration in D10" in missing:
        return (f"The signs of {goal} are less clear in the career chart.",
                f"करियर कुंडली में {goal} का अलग से स्पष्ट संकेत नहीं है।",
                f"Career chart mein {goal} ka alag sanket clear nahi hai.")[lang]
    if "work-house contact in D1" in missing:
        return (f"When I look specifically for {goal}, the signs are less clear.",
                f"सक्रिय दशाओं में {goal} के लिए कामकाज से जुड़ा संकेत हल्का है।",
                f"Active dasha mein {goal} ke liye work ka link halka hai.")[lang]
    return (f"The chart highlights work, but the link to {goal} is less clear.",
            f"कामकाज के संकेत हैं, पर {goal} की बात अभी स्पष्ट नहीं है।",
            f"Kaam ke sanket hain, par {goal} ka link abhi clear nahi hai.")[lang]


def _grade(a, lang):
    return {"strong": ("strong", "प्रबल", "strong"), "moderate": ("moderate", "मध्यम", "moderate"),
            "weak": ("weak", "कमज़ोर", "weak")}[display_label(a)][lang]


def _indication(a, span, area, lang, issued, *, ruler=None):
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
    level = _grade(a, lang)
    if issued:
        span = ("the broader period", "पूरी अवधि", "poore period")[lang]
    # Only the initial, rolling outlook can be described relative to today.
    if not issued and a.get("default_window"):
        when = ("over the next 12 months", "अगले बारह महीनों में", "agle 12 mahino mein")[lang]
    else:
        when = (f"for {span}", f"{span} में", f"{span} mein")[lang]
    if ruler:
        name = forecast_reply._HI_PLANETS[ruler]
        planet = "The " + ruler if ruler in ("Sun", "Moon") else ruler
        return (f"{planet} is one reason I see {level} indications of {area} {when}.",
                f"{name} की दशा को देखते हुए {when} {area} के {level} संकेत हैं।",
                f"{ruler} ki dasha ko dekhein toh {when} {area} ke signals {level} hain.")[lang]
    return (f"There are {level} indications of {area} {when}.",
            f"{when} {area} के संकेत {level} हैं।",
            f"{when[:1].upper() + when[1:]} {area} ke signals {level} hain.")[lang]


def _clarify(a, intent, event, area, lang):
    """Answer just the new part of an inconclusive timing question."""
    if intent == "answer":
        return ("I’d leave the possibility open. It’s the timing I’m unsure about.",
                "गुंजाइश अभी भी है। बस ये साफ़ नहीं है कि ऐसा कब हो सकता है।",
                "Gunjaish abhi bhi hai. Bas ye saaf nahi hai ki aisa kab ho sakta hai.")[lang]
    if intent == "month":
        return ("No single month stands out clearly enough. Picking one would be a guess.",
                "किसी एक महीने का साफ़ संकेत नहीं है। एक महीना बताना सिर्फ़ अंदाज़ा होगा।",
                "Koi ek mahina saaf nazar nahi aa raha. Ek month chunna sirf andaaza hoga.")[lang]
    if intent == "timing":
        return ("I can’t narrow the timing any further from this reading.",
                "इस कुंडली से इससे ज़्यादा सटीक समय बताना मुश्किल है।",
                "Abhi isse zyada exact timing batana mushkil hai.")[lang]
    level = _grade(a, lang)
    if intent == "odds":
        return (f"I see {level} indications of {area}. I can’t turn that into a reliable percentage"
                + (f" for {event}." if event else "."),
                f"{area} के संकेत {level} हैं। इनके आधार पर भरोसे से कोई प्रतिशत बताना मुश्किल है।",
                f"{area[:1].upper() + area[1:]} ke signals {level} hain. Inse bharosemand percentage nahi nikalta.")[lang]
    key = (a["decision"].get("event") or {}).get("event_type")
    if intent == "meaning" and event:
        if key == "job_offer":
            return ("Getting an interview is a step forward. When a written offer might follow is still unclear.",
                    "इंटरव्यू तक पहुँचना भी तरक्की है। लिखित प्रस्ताव कब मिल सकता है, यह अभी साफ़ नहीं है।",
                    "Interview tak pahunchna bhi progress hai. Written offer kab aa sakta hai, ye abhi clear nahi hai.")[lang]
        if key == "promotion":
            return ("More responsibility can come before a change in title. I can’t put a date on a promotion.",
                    "पद बदलने से पहले ज़िम्मेदारियाँ बढ़ सकती हैं। पदोन्नति का समय अभी साफ़ नहीं है।",
                    "Title badalne se pehle zimmedariyan badh sakti hain. Promotion ka waqt abhi clear nahi hai.")[lang]
        if key == "marriage":
            return ("A relationship can grow more serious even while a wedding date is still an open question.",
                    "रिश्ता आगे बढ़ सकता है, भले ही शादी का समय अभी तय न हो।",
                    "Rishta aage badh sakta hai, bhale hi shaadi ka waqt abhi tay na ho.")[lang]
        return (f"The {level} indications are about {area}. The timing of {event} is still open.",
                f"{level} संकेत {area} को लेकर हैं। {event} का समय अभी साफ़ नहीं है।",
                f"{level.capitalize()} signals {area} ke hain. {event[:1].upper() + event[1:]} ka waqt abhi clear nahi hai.")[lang]
    if key == "marriage":
        scope = (f"The {level} indications are about relationships in general.",
                 f"{level} संकेत रिश्ते को लेकर हैं।",
                 f"{level.capitalize()} signals rishte ko lekar hain.")[lang]
    else:
        scope = (f"There are {level} indications of {area} overall.",
                 f"कुल मिलाकर {area} के संकेत {level} हैं।",
                 f"Overall {area} ke signals {level} hain.")[lang]
    return scope + " " + _limit(a, lang, explain=True)


def reading(a, question="", *, phase=None, followup=False):
    """Render only a prospective analysis selected by the caller."""
    domain = a.get("domain")
    decision = a.get("decision") or {}
    if (domain not in _AREAS or len(a.get("pillars", {})) != 4 or not decision.get("window")
            or a.get("not_indicated") or a.get("gates") or "support_count" not in a):
        return ""
    lang = forecast_reply.language_index(question)
    area = _AREAS[domain][lang]
    key = (decision.get("event") or {}).get("event_type")
    event = _event_label(key, lang)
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
    intent = clarification(question) if followup else ""
    if intent in _STAGE_ANSWERS.groupindex:
        if decision["disposition"] != "abstain" or intent not in _CHECKPOINT_STAGES.get(key, ()):
            return ""
        if intent == "interviewing":
            return ("Since you’re already interviewing, I’d ask the recruiter, “If this round goes well, when should I expect a decision?”",
                    "इंटरव्यू में आप पूछ सकते हैं, “अगर यह दौर अच्छा रहा, तो फ़ैसला कब तक पता चलेगा?”",
                    "Interview mein aap pooch sakte hain, “Agar ye round achha gaya, toh decision kab tak pata chalega?”")[lang]
        return forecast_reply._TIPS[intent][lang]
    if followup and not issued and not a.get("unavailable_count"):
        return _clarify(a, intent, event, area, lang)
    show_phase = phase and re.search(r"\b(?:dasha|antardasha|planetary periods?|chart (?:period|phase)s?)\b|दशा", question, re.I)
    indication = _indication(a, span, area, lang, issued,
                             ruler=phase["ruler"] if phase and not show_phase and not issued else None)
    if issued and followup and intent in ("timing", "month", "meaning", "answer"):
        return lead + " " + ("I’d treat that as a possibility.", "यह एक संभावना है।",
                             "Ise ek possibility samajhiye.")[lang]
    parts = [lead, indication] if issued else [indication]
    if not issued:
        if event:
            lead = {"job_offer": "I can’t put a date on a written job offer yet.",
                    "promotion": "I can’t tell when a formal promotion might come through.",
                    "job_change": "It’s hard to say when you might start work with a new employer."}
            parts.insert(0, (lead.get(key, f"The timing for {event} is still unclear."),
                          f"{event} का समय अभी साफ़ नहीं दिखता।",
                          f"{event[:1].upper() + event[1:]} ka waqt abhi clear nahi hai.")[lang])
        if show_phase:
            parts.append(_phase_text(phase, area, lang))
        detail = "" if followup else event_detail(a, lang)
        # Don't say "mixed" twice. A specific career clue can explain the
        # uncertainty, but must never displace a data or birth-time warning.
        defer_reason = (phase and not show_phase) or (detail and
                        a["precision"].get("confirmation") == "Hidden friction")
        if reason := _limit(a, lang, brief=defer_reason):
            parts.append(reason)
        context = a.get("career_context") or {}
        stage = context.get("stage")
        # When the specific offer has little support, the lead already says
        # we cannot date it. Save the technical explanation for a follow-up.
        sample = (a.get("career_event_method") or {}).get("background_sample") or {}
        if detail and not (key == "job_offer"
                           and "work-house contact in D1" in sample.get("missing", [])):
            parts.append(detail)
        if not followup and context.get("scheduled") and stage == "interviewing":
            day = _date_label(dict.fromkeys(("start", "end"), context["scheduled"]), lang)
            parts.append((f"For the interview you mentioned on {day}, ask which approvals remain before a written offer.",
                          f"आपने {day} के इंटरव्यू का ज़िक्र किया था। पूछिए कि लिखित प्रस्ताव से पहले कौन सी मंज़ूरी बाकी है।",
                          f"Aapne {day} ke interview ka zikr kiya tha. Poochhiye ki written offer se pehle kya approval baaki hai.")[lang])
        elif not followup and stage in forecast_reply._TIPS:
            parts.append(forecast_reply._TIPS[stage][lang])
    if intent == "odds" or ODDS.search(question):
        parts.append(("The chart can’t give a reliable percentage.",
                      "इन संकेतों से घटना की संभावना का प्रतिशत तय नहीं होता।",
                      "In sanketon se event ka percentage chance nahi nikalta.")[lang])
    return " ".join(parts)


_CHECKPOINT_STAGES = {"job_offer": {"applying", "interviewing"}, "promotion": {"review_scheduled"},
                      "job_change": {"offer_received", "applying", "interviewing"}}

# Explain what would actually count when the writer supplies no useful detail.
_CHECKPOINTS = {
    "promotion": ("Has your manager set a review date or discussed a new title?",
                  "क्या आपके मैनेजर ने समीक्षा की तारीख तय की है या नए पद की बात की है?",
                  "Kya manager ne review date tay ki hai ya naye title ki baat ki hai?"),
    "job_offer": ("Are you still applying, or have you started interviewing?",
                  "आप अभी आवेदन कर रहे हैं या इंटरव्यू शुरू हो गए हैं?",
                  "Abhi apply kar rahe hain ya interviews shuru ho gaye hain?"),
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
    if (a.get("career_context") or {}).get("stage") or clarification(question):
        return ""
    key = (a["decision"].get("event") or {}).get("event_type")
    line = _CHECKPOINTS.get(key)
    return line[forecast_reply.language_index(question)] if line else ""


# The model may choose a relevant observation. Only these local strings are
# eligible for display, including when a request combines multiple readings.
_MILESTONES = {
    "job_offer": {
        "terms": ("Check the responsibilities of the role before making a decision.",
                  "फ़ैसला करने से पहले पद की ज़िम्मेदारियाँ साफ़ कर लीजिए।",
                  "Faisla lene se pehle role ki responsibilities samajh lijiye."),
        "process": ("You could ask the recruiter about the next steps.",
                    "भर्ती करने वाले से आगे के चरणों के बारे में पूछ सकते हैं।",
                    "Recruiter se agle steps poochh sakte hain."),
        "response": ("You could ask the recruiter when to expect a written response.",
                     "भर्ती करने वाले से पूछ सकते हैं कि लिखित जवाब कब तक आएगा।",
                     "Recruiter se poochh sakte hain ki written reply kab tak aayega."),
        "approval": ("Ask the recruiter which approvals remain before a written decision.",
                     "भर्ती करने वाले से पूछिए कि लिखित निर्णय से पहले कौन सी मंज़ूरी बाकी है।",
                     "Recruiter se poochhiye ki written decision se pehle kya approval baaki hai."),
    },
    "promotion": {
        "scope": ("Extra responsibility can precede formal recognition.",
                  "कभी-कभी पद बदलने से पहले नई ज़िम्मेदारियाँ मिलती हैं।",
                  "Kabhi kabhi title badalne se pehle zimmedariyan badhti hain."),
        "terms": ("Ask whether the new title and pay take effect together.",
                  "पूछिए कि नया पद और वेतन एक साथ लागू होंगे या अलग-अलग।",
                  "Poochhiye ki naya title aur pay saath lagu honge ya alag."),
    },
    "job_change": {
        "transition": ("Check how your notice period fits with the proposed start.",
                       "नोटिस की अवधि और नई नौकरी शुरू करने के बीच का अंतर देख लीजिए।",
                       "Apna notice period aur joining plan saath mein check kijiye."),
    },
    "business_launch": {
        "customer": ("Try the offer with a small group of potential customers before committing to a launch.",
                     "शुरुआत करने से पहले कुछ संभावित ग्राहकों से अपनी पेशकश पर राय लीजिए।",
                     "Launch se pehle kuch potential customers se feedback lijiye."),
    },
    "exam_pass": {
        "gap": ("Compare your last two practice papers with the pass mark and look for repeated mistakes.",
                "पिछले दो अभ्यास पेपर में पास अंक से अपना अंतर और बार-बार होने वाली गलतियाँ देखिए।",
                "Pichhle do mock papers mein pass marks ka gap aur repeated mistakes dekhiye."),
    },
    "foreign_settlement": {
        "home": ("Separate the travel plan from the arrangements for a longer stay.",
                 "यात्रा की तैयारी और लंबे समय तक रहने के इंतज़ाम अलग-अलग देखिए।",
                 "Travel plan aur lambe stay ki taiyari alag se dekhiye."),
    },
    "marriage": {
        "readiness": ("Talk through what feeling ready for marriage means to each of you.",
                      "आप दोनों के लिए शादी की तैयारी का क्या अर्थ है, इस पर आराम से बात कीजिए।",
                      "Shaadi ke liye ready hone ka matlab dono ke liye kya hai, is par baat kijiye."),
    },
}


def detail_options(a, question, palm="", *, references=()):
    event = (a["decision"].get("event") or {}).get("event_type")
    lang = forecast_reply.language_index(question)
    choices = {key: lines[lang] for key, lines in _MILESTONES.get(event, {}).items()}
    stage = (a.get("career_context") or {}).get("stage")
    from . import book_detail
    if detail := book_detail.milestone(a, references, lang, question=question):
        choices["event_context"] = detail
    if event in forecast_reply._TIPS and not stage:
        choices["step"] = forecast_reply._TIPS[event][lang]
    if event == "job_offer":
        if stage in ("not_searching", "applying"):
            for key in ("approval", "process", "response"):
                choices.pop(key, None)
        if stage == "interviewing" and a["career_context"].get("scheduled"):
            choices.pop("approval", None)  # The base answer already describes this approval.
    if event == "promotion":
        # Admit the reviewed exception only after retrieval and placement checks.
        planets = a.get("book_conditions", {}).get("d1_debilitated_d9_exalted", [])
        if planets and any(r.get("rule") == "d1_d9_recognition" for r in references):
            name = planets[0]
            choices["recognition"] = (
                f"{name} is weaker in the birth chart and stronger in the Navamsha, so I’d keep recognition separate from a formal title change.",
                f"जन्म कुंडली में {forecast_reply._HI_PLANETS.get(name, name)} कमजोर और नवांश में प्रबल है। काम की सराहना और औपचारिक पदोन्नति अलग हो सकती हैं।",
                f"{name} birth chart mein kamzor aur Navamsha mein mazboot hai. Kaam ki pehchaan aur formal promotion alag ho sakte hain.")[lang]
        if (display_label(a) in ("strong", "moderate") and a["decision"]["disposition"] == "abstain"):
            choices["distinction"] = ("Career growth looks more supported than a formal title change.",
                                      "पद बदलने की तुलना में काम में आगे बढ़ने के संकेत साफ़ हैं।",
                                      "Title change se zyada career growth ke sanket hain.")[lang]
        if re.search(r'"head_line"\s*:\s*"[^"]*\b(?:patience|patient)\b', palm, re.I):
            choices["palm"] = ("Your palm’s head line suggests patience as responsibilities grow.",
                               "हथेली की मस्तिष्क रेखा बढ़ती ज़िम्मेदारियों में धैर्य का संकेत देती है।",
                               "Head line badhti zimmedariyon ke saath patience ka sanket deti hai.")[lang]
    return choices


def select_detail(raw, choices):
    """Never promote untrusted model output to a forecast, even after translation."""
    answer = raw.strip()
    if answer in choices:
        return choices[answer]
    # Some providers echo the entire option. Exact match only, no trailing prose.
    return next((text for text in choices.values() if answer == text), "")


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
        r"\b(?:sure|no hope|no chance|never|bound to|destined|guarantee\w*|certain\w*|confirmed|"
        r"diwali|deepavali|eid|holi|christmas|easter|navratri|dussehra|fortnight|quarter|festiv\w*|"
        r"likely|unlikely|expect|soon|odds|definitely|certain|destined|inevitable|"
        r"birth time|immediate(?:ly)?|jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec|spring|autumn|summer|winter|months?|weeks?|years?|days?|timing|dates?|"
        r"pakka|zaroor|mahine|saal|din|janam|samay)\b|पक्का|निश्चित|दिन|हफ़्त|समय|तारीख|दिवाली|दीपावली|होली|ईद|ज़रूर|असंभव", text, re.I)
