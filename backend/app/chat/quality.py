"""Checks on the final prose and optional, explicitly retrospective chart checks."""
from datetime import date, timedelta
import re

from . import context, retrospective
from .. import reply_language

COMPARISONS = {
    "career": re.compile(r"\b(?:job|employment|naukri)\s*(?:or|ya|vs\.?|/)\s*(?:business|self.employment|vyapar)|business (?:or|vs) (?:a )?job|नौकरी या (?:व्यापार|बिजनेस)", re.I),
    "relationship": re.compile(r"love\s*(?:marriage\s*)?(?:or|vs\.?|/|ya)\s*arrang|arranged? (?:marriage )?or love|लव या अरेंज", re.I),
}
EXCEPTIONAL = re.compile(r"\b(?:crores?|billionaire|millionaire|ias|prime minister|chief minister|president|richest)\b|करोड़|प्रधानमंत्री", re.I)
CHECK = re.compile(r"\b(?:kundli verification|kundali verification|verify my (?:kundali|kundli|chart)|"
                   r"(?:past|life|previous|three|3) (?:\w+ ){0,3}events?\b.{0,90}(?:confirm|verify|check|birth time)|"
                   r"(?:verify|check|confirm).{0,70}(?:past|life|three|3) (?:\w+ ){0,3}events?)|कुंडली सत्यापन", re.I)
LABELS = ("match", "partial", "miss", "unsure")
REASONS = {"Wrong question", "Wrong person", "Chart error", "Incomplete", "Too generic",
           "Contradiction", "Wrong language"}


# Keep the check narrow. A weak indication or an admission of uncertainty is
# legitimate. Only flag direct judgments, never the client's question.
_FATALISM = re.compile(
    r"(?:^|[.!?।:\n])\s*(?:[-*]+\s*)?"
    r"(?:(?:your (?:chart|palm|numbers|kundali|kundli) (?:shows?|says?|indicates?) (?:that )?)?"
    r"(?:you(?: are|['’]re) (?:doomed|cursed|a failure|unlovable|destined to fail|unlucky)\b|"
    r"you (?:will|can) never (?:marry|get married|have children|succeed|find love|(?:get|find|have|land) (?:a |another )?(?:job|role|offer)|get promoted)\b|"
    r"(?:your|this) (?:marriage|relationship|career|business) (?:is doomed|will (?:definitely )?fail|has no future)\b|"
    r"(?:you have|there is) (?:absolutely )?no (?:hope|chance) of (?:receiving|getting|finding|a job|an offer|marriage|success|promotion|reconciliation)\b)|"
    r"आप(?:की|का)? (?:शादी कभी नहीं होगी|रिश्ता टूटना तय है|कभी सफल नहीं होंगे|बदकिस्मत हैं)|"
    r"aap(?:ki|ka)? (?:shaadi kabhi nahi[n]? hogi|kabhi successful nahi[n]? honge|badkismat hain))",
    re.I,
)


def fatalistic(text):
    return bool(_FATALISM.search(text))


def issues(question, text):
    errors = []
    if not text.strip() or re.search(r"^(?:all three|these three|both options|the above|as listed above)\b", text.strip(), re.I):
        errors.append("Give the missing answer before summarizing it.")
    if re.search(
        r"(?:[:,]|\b(?:and|or|because|such as|including|what|whether|when the|"
        r"points to|suggests that|look at|the next|what the chart|your chart suggests|yeh ki)|"
        r"यह कि|क्योंकि|इशारा करता है कि|बताता है कि)[.।…]*\s*$", text, re.I,
    ):
        errors.append("Finish the incomplete sentence or list.")
    if re.search(r"\b(?:3|three) (?:choices|options|fields|careers|examples|professions|reasons|streams|guesses)\b", question, re.I):
        if not re.search(r"(?:^|\s)(?:3[.)]|\(3\)|third\b|तीसर)", text, re.I) and len(re.findall(r"(?m)^\s*[-•]", text)) < 3:
            if not re.search(r"cannot|can’t|can't|only|insufficient|नहीं|nahi", text, re.I):
                errors.append("Give three numbered items or explain why fewer are justified.")
    for name, pattern in COMPARISONS.items():
        if pattern.search(question):
            terms = (("job|employ|salar|naukri|नौकरी", "business|entrepren|self.employ|vyapar|व्यापार|बिजनेस")
                     if name == "career" else ("love|choice|प्रेम|लव", "arrang|family|परिवार|अरेंज"))
            if not all(re.search(t, text, re.I) for t in terms):
                errors.append("Compare both alternatives in the question.")
    if EXCEPTIONAL.search(question) and re.search(r"\b(?:guaranteed|certain to|destined to|will (?:reach|earn|become))\b", text, re.I):
        errors.append("Separate aptitude from achievement. Do not promise a rank, office or sum.")
    return errors


def final_issues(question, text, *, completion="unknown", required_labels=()):
    """Stable result codes for billing and bounded regeneration."""
    findings = [
        {"code": "incomplete_answer" if msg.startswith(("Finish", "Give the missing"))
         else "missing_requested_content", "message": msg}
        for msg in issues(question, text)
    ]
    if fatalistic(text):
        findings.append({"code": "fatalistic_claim", "message":
                         "Remove the personal judgment or permanent prediction. Describe only what the "
                         "available indications suggest for the period, gently and without guarantees."})
    if completion in {"truncated", "blocked", "failed"}:
        findings.append({"code": f"provider_{completion}",
                         "message": "The provider did not return a complete answer."})
    normalized = text.casefold()
    if any(not re.search(rf"(?<!\w){re.escape(label.casefold())}(?!\w)", normalized)
           for label in required_labels if label):
        findings.append({"code": "missing_requested_content",
                         "message": "Address every requested item separately."})
    return findings


def claims_discovery(reply, reports):
    """Reject claiming independent credit for a date the person supplied."""
    years = set(re.findall(r"\b(?:19|20)\d\d\b", " ".join(reports)))
    if not years:
        return False
    for clause in re.split(r"[.!?।\n]", reply):
        if not years.intersection(re.findall(r"\b\d{4}\b", clause)):
            continue
        if re.search(r"\bi (?:correctly |independently )?(?:predicted|guessed|foresaw)|"
                     r"\bmy prediction (?:was right|came true)|मैंने सही बताया|maine sahi bataya", clause, re.I):
            return True
        if not re.search(r"you (?:said|told|mentioned|reported|shared)|आपने|aapne", clause, re.I) and re.search(
                r"(?:chart|kundali|kundli) (?:clearly )?(?:shows|reveals|confirms).{0,60}"
                r"(?:you (?:got|married|moved|changed|started|joined|were)|your (?:wedding|marriage|move|promotion|job))|"
                r"कुंडली से (?:साफ़ )?पता चलता|kund[al]+i se pata", clause, re.I):
            return True
    return False


def historical_checks(facts, profile, today, *, reported=()):
    """Rank from the chart alone. Disclosed dates can only exclude a check."""
    say = reply_language.choose
    labels = {
        "career": say("a change of work role", "काम की भूमिका में बदलाव", "kaam mein role badalna"),
        "relocation": say("a change of residence", "घर बदलना", "ghar badalna"),
        "education": say("a change in studies or training", "पढ़ाई या प्रशिक्षण में बदलाव", "padhai ya training mein badlav"),
    }
    start = max(date(profile.year, profile.month, profile.day) + timedelta(days=365*16),
                today - timedelta(days=5479))
    table = [r for r in retrospective.antardasha_table(facts, today)
             if str(start) <= r["start"] < r["end"] < str(today)]
    checks = []
    for domain, label in labels.items():
        reports = [m.get("quote", "") for m in reported
                   if m.get("kind") == "milestone" and m.get("domain") == domain]
        if any(not retrospective.dated_in(quote, None) for quote in reports):
            continue
        for row in retrospective.likely_periods(table, facts, domain, limit=len(table)):
            if any(c["start"] <= row["end"] and row["start"] <= c["end"] for c in checks):
                continue
            if not all(retrospective.lord_links(facts, lord, domain)["links"]
                       for lord in (row["maha"], row["antar"])):
                continue
            if any(m.domain == domain and int(row["start"][:4]) <= m.year <= int(row["end"][:4])
                   for m in getattr(profile, "milestones", ())):
                continue
            bounds = (date.fromisoformat(row["start"]), date.fromisoformat(row["end"]))
            age = context.age_on(profile, bounds[0])
            if age < 16 or any(retrospective.dated_in(quote, bounds) for quote in reports):
                continue
            if domain == "career" and age < 18:
                label = say("a change in practical training or early work experience",
                            "व्यावहारिक प्रशिक्षण या काम के शुरुआती अनुभव में बदलाव",
                            "practical training ya kaam ke shuruaati tajurbe mein badlav")
            checks.append({**row, "domain": domain, "label": label, "age_start": age})
            break
    return checks


def check_reply(rows):
    say = reply_language.choose
    if not rows:
        return say("I can’t isolate a completed period with enough support for a check.",
                   "जाँच के लिए कोई स्पष्ट पिछली अवधि नहीं मिली।",
                   "Check ke liye koi clear past period nahi mila.")
    return say("These are possibilities from past planetary periods. A match cannot verify your birth time.",
               "ये पिछली दशाओं के अनुमान हैं। मेल मिलने से जन्म समय प्रमाणित नहीं होता।",
               "Ye purani dashao se andaze hain. Match se birth time prove nahi hota.") + "\n" + "\n".join(
        f"{i}. {r['start']} – {r['end']} · {r['label']}" for i, r in enumerate(rows, 1))


def comparison_fallback(question):
    say = reply_language.choose
    parts = []
    if COMPARISONS["career"].search(question):
        parts.append(say(
            "A job offers structured responsibility. Business puts customer acquisition and uncertain income on you. I can’t establish a clear preference from these indicators.",
            "नौकरी में तय ज़िम्मेदारी होती है। व्यवसाय में ग्राहक और अनिश्चित आय का जोखिम है। यहाँ किसी एक के स्पष्ट संकेत नहीं हैं।",
            "Job mein defined responsibility hai. Business mein customers aur variable income ka risk hai. Clear preference nahi dikh rahi."))
    if COMPARISONS["relationship"].search(question):
        parts.append(say(
            "Love and arranged marriage can overlap. The chart can’t settle who introduces you or how much family is involved.",
            "प्रेम और अरेंज मैरिज दोनों में परिवार की भूमिका हो सकती है। कुंडली से परिचय का तरीका तय नहीं होता।",
            "Love aur arranged marriage dono mein family involved ho sakti hai. Kundli se introduction ka tareeka confirm nahi hota."))
    return " ".join(parts)
