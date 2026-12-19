"""Interpretation of the open chart. Never activate or look up a relative's profile here."""
from dataclasses import dataclass
import json
import re

from . import career


@dataclass(frozen=True)
class Request:
    topic: str
    subject: str = ""
    followup: str = ""

    @property
    def domain(self):
        return {"strengths": "career", "personality": "direction", "past_life": "direction",
                "studies": "education", "relationship": "relationship"}.get(self.topic, "parents")


RELATIVES = {
    "father": r"\b(?:father|dad|papa|pita|pitaji)\b|पिता|पापा",
    "mother": r"\b(?:mother|mom|mum|maa|mummy|mata|mataji)\b|माँ|मां|माता|मम्मी",
    "younger": r"\b(?:younger|little|chhot[ai]|chot[ai]) (?:sibling|brother|sister|bhai|behen)\b|छोट[ेी] (?:भाई|बहन)",
    "elder": r"\b(?:elder|older|big|bad[aei]) (?:sibling|brother|sister|bhai|behen)\b|बड़[ेी] (?:भाई|बहन)",
    "spouse": r"\b(?:spouse|husband|wife|pati|patni)\b|पति|पत्नी",
    "child": r"\b(?:child|daughter|son|beta|beti)\b|बेट[ेी]|पुत्र|पुत्री",
}
_WORK = re.compile(r"\b(?:job|profession|occupation|line of work|career|work does|does .{0,25}do(?:$| for (?:a living|work))|"
                   r"kaam|naukri|pesha)\b|पेशा|व्यवसाय|क्या काम|नौकरी|प्रोफेशन")
_NATURE = re.compile(r"\b(?:nature|temperament|character|personality|traits?|swabhav|svabhav|kaise hain|kaisi hain|"
                     r"what (?:is|are) .{1,28} like)\b|स्वभाव|व्यक्तित्व|कैस[ेी] हैं")
_PAST = re.compile(r"\b(?:past|previous|prior|last) (?:life|lives|incarnation)\b|"
                   r"\b(?:pichh?le|pichh?la|poorva) jan(?:a)?m\b|पिछल[ेा] जन्म|पूर्वजन्म|पूर्व जन्म")
_OTHER_CHART = re.compile(
    r"\b(?:profile|switch|add|open|consult for|show|generate|download|pdf|match|compare|compatibility|"
    r"birth details|birth time|birth data|(?:their|his|her|another) (?:own )?(?:birth |natal )?(?:chart|kund[al]*i)|"
    r"(?:father|mother|wife|husband|son|daughter|sister|brother|dad|mom|spouse)(?:'s|s)? (?:own )?(?:birth |natal )?(?:chart|kund[al]*i|horoscope)|"
    r"(?:pita|papa|maa|mata) ki (?:apni )?kund[al]*i)\b|(?:माँ|मां|माता|पिता|पापा) की (?:अपनी )?कुंडली|प्रोफ़ाइल|दिखा")
# Other services, safety-sensitive topics, event forecasts and combined readings
# keep their own controls. The focus below is strictly untimed.
_OTHER = re.compile(
    r"\b(?:when|timing|how soon|next (?:week|month|year)|this year|will i|will my|future|forecast|dasha|"
    r"transit|gochar|annual|palm\w*|numerolog\w*|remed\w*|health|illness|sick|medical|pregnan\w*|"
    r"longevity|death|die|died|curse\w*|disease|invest\w*|salary|promotion|marry|divorce|kab|shaadi|"
    r"kundli verification|past events?|(?:19|20)\d\d)\b|कब|मृत्यु|सेहत|बीमारी|हथेली|अंक ज्योतिष|दशा|शादी|भविष्य|"
    r"\b(?:risk|horary|muhurta|prashna|panchang|matching|chart rectification)\b")
_ONLY = re.compile(
    r"(?:(?:please |just )?(?:deduce|infer|tell me|guess|read|answer|do)(?: it| this)? )?"
    r"(?:(?:based on|from|using|use|according to|as per) )?(?:only )?my (?:own |birth )?"
    r"(?:chart|kundali|kundli|horoscope)(?: only)?|"
    r"(?:sirf )?meri kund[al]*i se (?:hi )?batao|(?:सिर्फ )?मेरी कुंडली से (?:ही )?बताओ")
_WHY = re.compile(r"why|how so|why is that|how do you know|explain(?: that| it| this)?|"
                  r"what makes you say that|which (?:planet|placement|house)|kyun|kyon|kaise|क्यों|कैसे|समझाइए")
_REVISE = re.compile(r"(?:that(?:'s| is) |this is )?(?:too |very )?(?:generic|vague|repetitive)|"
                     r"(?:please )?(?:be more specific|try again|you repeated yourself|kuch specific batao|कुछ खास बताओ)")
_MISS = re.compile(r"(?:that(?:'s| is) |this is |you are )?(?:wrong|incorrect)|that does not fit|that's not me|"
                   r"galat hai|galat|गलत है|गलत")


def clean(text):
    return " ".join(text.casefold().replace("’", "'").split()).rstrip("?.!। ")


def classify(text, previous=None):
    t = clean(text)
    if _OTHER_CHART.search(t) or _OTHER.search(t):
        return None
    subjects = [key for key, pattern in RELATIVES.items() if re.search(pattern, t)]
    if len(subjects) > 1:
        return None
    if not subjects and previous and previous.subject and re.fullmatch(
            r"(?:and |what about )?(?:his |her |their )?(?:job|profession|occupation|nature|personality|work|swabhav|kaam)", t):
        subjects = [previous.subject]
    if subjects:
        subject = subjects[0]
        if re.search(r"\b(?:relationship|bond|connection) with\b|(?:my |our )?(?:friend|cousin|neighbour)'s", t):
            return None
        if _WORK.search(t) and not re.search(r"\b(?:my career|my job|my profession)\b", t):
            return Request("profession", subject)
        if _NATURE.search(t):
            return Request("nature", subject)
        if previous and previous.subject and re.fullmatch(
                r"(?:and |what about |how about )(?:my )?(?:father|mother|dad|mom|papa|maa)", t):
            return Request(previous.topic, subject)
        return None
    if _PAST.search(t) and not re.search(r"\b(?:partner|friend|boss|parents?|brother|sister)\b", t) and re.search(
            r"\b(?:who|what|my|i|me|main|mera|meri|kaun)\b|मैं|मेरा|मेरे|कौन", t):
        return Request("past_life")
    if re.search(r"\b(?:he|she|they|his|her|their|friend|brother|sister|parents?|partner|sibling|boss)\b", t):
        return None
    if career.STRENGTHS.search(t):
        return Request("strengths")
    if re.fullmatch(r"(?:please )?(?:(?:what (?:are|is)|tell me(?: about)?|describe|analyse|analyze|explain) )?"
                    r"(?:(?:my|meri|mera|apni) )?(?:(?:key|main|strongest|negative|positive) )?"
                    r"(?:nature|personality(?: traits?)?|character traits?|temperament|swabhav|strengths and weaknesses)"
                    r"(?: (?:as per|based on|from|according to) (?:my |the )?(?:chart|kund[al]*i))?"
                    r"(?: kya hai| batao)?|(?:मेरा |मेरी )?(?:व्यक्तित्व|स्वभाव)(?: कैसा है| बताओ)?", t):
        return Request("personality")
    if re.fullmatch(r"(?:what is |describe )?my (?:learning style|academic strengths)|"
                    r"how do i learn best|पढ़ाई में मेरी खूबियाँ क्या हैं|padhai mein meri strengths kya hain", t):
        return Request("studies")
    if t in {"what do i need in a relationship", "मुझे रिश्ते में क्या चाहिए", "mujhe rishte mein kya chahiye"}:
        return Request("relationship")
    return None


def resolve(conv, profile, text):
    """Only an immediate, same-profile reply may reuse a prior question for free."""
    t = clean(text)
    messages = conv.messages
    pos = next((i for i in range(len(messages)-1, -1, -1) if messages[i].role == "assistant"), -1)
    meta = json.loads(messages[pos].meta_json or "{}") if pos >= 0 else {}
    if meta.get("fingerprint") != profile.calc_fingerprint:
        meta = {}
    prior = None
    if info := meta.get("reading_focus"):
        prior = Request(info["topic"], info["subject"])
    elif (meta.get("add_profile") or meta.get("profile_choices")) and pos > 0 and messages[pos-1].role == "user":
        prior = classify(messages[pos-1].content)
    if prior:
        action = (("chart" if info else "recover") if prior.subject and _ONLY.fullmatch(t) and
                  not re.fullmatch(r"my (?:chart|kundali|kundli|horoscope)", t) else
                  "explain" if info and _WHY.fullmatch(t) else
                  "miss" if info and _MISS.fullmatch(t) else
                  "revise" if info and _REVISE.fullmatch(t) else "")
        if action:
            return Request(prior.topic, prior.subject, action)
    request = classify(t, prior)
    if request and request.subject and request.subject == profile.relation:
        # Already reading the relative's own saved chart.
        return None
    return request


def free_followup(conv, profile, text):
    request = resolve(conv, profile, text)
    return bool(request and request.followup)
