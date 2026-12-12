"""Narrow, explicitly speculative readings about background, never event dates."""
import re

from .. import geo
from ..astro.constants import SIGN_NAMES

OWN = re.compile(r"\b(?:my|meri|mera|apni) (?:own |birth |natal )?(?:kundali|kundli|kindle|chart|horoscope)\b|मेरी कुंडली|मेरी कुण्डली")
PARTNER = re.compile(r"\b(?:partner|spouse|husband|wife|bride|groom|jeevan ?sathi|patni|pati)\b|जीवनसाथी|पति|पत्नी")
FUTURE_PARTNER = re.compile(r"\b(?:life partner|future (?:partner|spouse|wife|husband)|jeevan ?sathi)\b|जीवनसाथी")
STUDY = re.compile(r"\b(?:graduat\w*|college|university|degree|studied|undergrad\w*|bachelor\w*|padhai)\b|कॉलेज|ग्रेजुएशन|स्नातक|पढ़ाई")
FIELD = re.compile(r"\b(?:stream|field|branch|major|subject|speciali[sz]ation|discipline)\b|विषय|स्ट्रीम")
STATE = re.compile(r"\b(?:state|rajya)\b|राज्य")
PLACE = re.compile(r"\b(?:where|location|region|hometown|city|direction|kahan|kaha|shehar)\b|कहाँ|कहां|शहर|दिशा|स्थान")
GUESS = re.compile(r"\b(?:guess\w*|estimate|andaza|andaaza)\b|अनुमान|अंदाज़")
CHECK = re.compile(r"birth ?time|confirm my (?:kund|chart)|jan[am]+ samay|जन्म समय")
RETRY = re.compile(
    r"(?:[\w ]{0,42} )?(?:my |meri )?(?:own )?(?:kundali|kundli|kindle|chart)(?: only| se hi| se batao)"
    r"|(?:please |just )?(?:make a |take a )?guess|which state|kis state se|किस राज्य से")
OTHER_INTENT = re.compile(
    r"\b(?:when|kab|admission|should i|should we|business partner|work partner|meet|met|currently|"
    r"current location|live now|track|address|missing|mental state|state of mind|emotional state|"
    r"state board|state university|relocate|move to|study abroad|will i study)\b|कब|मिलेंगे")
# Interpretive associations, not measured probabilities or a record of the degree.
FIELDS = {
    "Mercury": ("commerce or accounting", "कॉमर्स या अकाउंटिंग"),
    "Mars": ("engineering", "इंजीनियरिंग"),
    "Jupiter": ("law or education", "कानून या शिक्षा"),
    "Venus": ("design or fine arts", "डिज़ाइन या ललित कला"),
    "Saturn": ("civil engineering or applied science", "सिविल इंजीनियरिंग या अनुप्रयुक्त विज्ञान"),
    "Sun": ("public administration", "लोक प्रशासन"),
    "Moon": ("psychology or social science", "मनोविज्ञान या सामाजिक विज्ञान"),
}


def request(t):
    if OTHER_INTENT.search(t):
        return None
    where = bool(STATE.search(t) or PLACE.search(t))
    asking = re.search(r"\b(?:where|which|what|kis|kahan|kaha|kaunse|batao|tell|predict)\b|किस|कहाँ|कहां|बताओ", t)
    if PARTNER.search(t) and where and (asking or GUESS.search(t)) and re.search(
            r"\b(?:from|origin|hometown|belong\w*|native|se|ki|ka)\b|से|की|का", t):
        return "partner"
    if not STUDY.search(t) or PARTNER.search(t):
        return None
    field = bool(FIELD.search(t))
    past = re.search(r"\b(?:did|done|completed|studied|was|attended|my graduation|my college|kiya|hua|thi|tha)\b"
                     r"|की थी|किया|हुई|मेरी", t)
    if not GUESS.search(t) and not (asking and past):
        return None
    if where:
        return "both" if field else "college"
    return "stream" if field else None


def reading(topic, text, facts, profile, say, hindi, *, retry=False):
    """Use recorded D1 placements. No D24 inference when testing a birth time."""
    sentences = []
    if retry:
        sentences.append(say("I’m using only your own kundli here.", "मैं सिर्फ़ आपकी कुंडली देख रहा हूँ।",
                             "Main sirf aapki kundli dekh raha hoon."))
    if profile.birth_time_precision == "approximate":
        sentences.append(say("With an approximate birth time, this reading is tentative.",
                             "जन्म समय अनुमानित है, इसलिए ये संकेत बदल सकते हैं।",
                             "Birth time approximate hai, isliye ye sanket badal sakte hain."))
    if topic in ("both", "stream"):
        # Start with higher studies, then consider learning and early education.
        lords = [facts["houses"][h]["lord"] for h in (9, 5, 4)]
        names = list(dict.fromkeys(lords))
        fields = [FIELDS[name][int(hindi)] for name in names]
        first = fields[0]
        count = 3 if re.search(r"\b(?:3|three)\b", text) else 2
        other = ", ".join(fields[1:count])
        sentences.append(say(
            f"My first guess would be {first}. I’m taking my cue from {lords[0]}, which is linked to higher studies in your chart.",
            f"उच्च शिक्षा के नौवें भाव का स्वामी {lords[0]} है, इसलिए मेरा पहला अनुमान {first} है।",
            f"Graduation ke liye mera pehla guess {first} hai, kyunki higher studies ke ninth house ka lord {lords[0]} hai."))
        if other:
            sentences.append(say(f"I’d also consider {other}.", f"दूसरी संभावना {other} भी है।",
                                 f"{other} bhi possible hai."))
    if topic != "stream":
        partner = topic == "partner"
        h = 7 if partner else 9
        lord = facts["houses"][h]["lord"]
        sign = facts["planets"][lord]["sign"]
        # Brihat Jataka I.11 assigns directions to sign triplicities. Applying
        # this to a house lord and using birthplace as origin is a heuristic.
        direction = sign % 4
        en = ("east", "south", "west", "north")[direction]
        hi = ("पूर्व", "दक्षिण", "पश्चिम", "उत्तर")[direction]
        label = say("your partner’s roots" if partner else "your college",
                    "जीवनसाथी के मूल स्थान" if partner else "कॉलेज",
                    "partner ke hometown" if partner else "college")
        ruler = f"{lord} ({SIGN_NAMES[sign]})"
        sentences.append(say(
            f"For {label}, I’d lean {en} of your birthplace. That’s the traditional direction associated with {SIGN_NAMES[sign]}, where {lord} sits in your chart.",
            f"{label} के लिए मेरा अनुमान जन्मस्थान के {hi} में है। भाव {h} के स्वामी {ruler} से यह पारंपरिक दिशा मिलती है।",
            f"{label.capitalize()} ke liye mera guess birthplace se {en} ki taraf hai. House {h} ke lord {ruler} ki rashi se ye direction milti hai."))
        example = None
        if STATE.search(text) and (profile.place_country or "").casefold() in ("india", "in"):
            example = geo.indian_state_example(profile.latitude, profile.longitude, profile.place_state, en)
        if example:
            sentences.append(say(
                f"{example} fits that direction as one example, though the exact state is uncertain.",
                f"जन्म राज्य के बाहर उस दिशा में {example} एक उदाहरण है। कुंडली से राज्य तय नहीं होता।",
                f"Birth state ke bahar us taraf {example} ek example hai. Kundli se exact state confirm nahi hoti."))
        else:
            sentences.append(say("That gives us a symbolic clue, but the exact place is uncertain.",
                                 "ये दिशा एक संकेत है, सटीक जगह नहीं।", "Ye bas ek sanket hai, exact jagah nahi."))
    if CHECK.search(text):
        sentences.append(say("Even a match wouldn’t verify your birth time.",
                             "अनुमान सही होने पर भी जन्म समय की पुष्टि नहीं होती।",
                             "Guess sahi ho tab bhi birth time confirm nahi hota."))
    return " ".join(sentences)
