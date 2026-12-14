"""Narrow, explicitly speculative readings about background, never event dates."""
import re

from .. import geo
from ..astro.constants import SIGN_NAMES

_SIGN_HI = "मेष वृषभ मिथुन कर्क सिंह कन्या तुला वृश्चिक धनु मकर कुंभ मीन".split()
_LORD_HI = {"Sun": "सूर्य", "Moon": "चंद्र", "Mars": "मंगल", "Mercury": "बुध",
            "Jupiter": "गुरु", "Venus": "शुक्र", "Saturn": "शनि"}

OWN = re.compile(r"\b(?:my|meri|mera|apni) (?:own |birth |natal )?(?:kundali|kundli|kindle|chart|horoscope)\b|मेरी कुंडली|मेरी कुण्डली")
PARTNER = re.compile(r"\b(?:partner|spouse|husband|wife|bride|groom|jeevan ?saathi|jeevan ?sathi|patni|pati)\b|जीवनसाथी|पति|पत्नी")
FUTURE_PARTNER = re.compile(
    r"\b(?:life partner|(?:future|would[- ]be) (?:partner|spouse|wife|husband)|jeevan ?sa?athi)\b|जीवनसाथी")
STUDY = re.compile(r"\b(?:graduat\w*|college|university|degree|studied|undergrad\w*|bachelor\w*|padhai)\b|कॉलेज|ग्रेजुएशन|स्नातक|पढ़ाई")
FIELD = re.compile(r"\b(?:stream|field|branch|major|subject|speciali[sz]ation|discipline)\b|विषय|स्ट्रीम")
STATE = re.compile(r"\b(?:states?|rajya)\b|राज्य")
PLACE = re.compile(r"\b(?:where|location|region|hometown|city|direction|kahan|kaha|shehar)\b|कहाँ|कहां|शहर|दिशा|स्थान")
PARTNER_PLACE = re.compile(
    r"\b(?:town|village|place|district|birthplace|kasb[ae]|gaon|jagah|shahar|origin|roots)\b|गाँव|गांव|जगह|ज़िला|जन्मस्थान")
PARTNER_STATE = re.compile(
    r"\b(?:states?\s+of\s+(?:(?:my|the|future)\s+)*"
    r"(?:spouse|partner|wife|husband|bride|groom)|"
    r"(?:spouse|partner|wife|husband|bride|groom)(?:[’']s)?\s+(?:indian\s+)?states?)\b"
)
PARTNER_ORIGIN = re.compile(
    r"\b(?:from|origin|roots|hometown|birthplace|born|belong\w*|native|grew up|se|ki|ka)\b|से|की|का|जन्म")
GUESS = re.compile(r"\b(?:guess\w*|estimate|andaza|andaaza)\b|अनुमान|अंदाज़")
CHECK = re.compile(r"birth ?time|confirm my (?:kund|chart)|jan[am]+ samay|जन्म समय")
RETRY = re.compile(
    r"(?:[\w ]{0,42} )?(?:my |meri )?(?:own )?(?:kundali|kundli|kindle|chart)(?: only| se hi| se batao)"
    r"|(?:please |just )?(?:make a |take a )?guess|which (?:state|city|town|place)|kis state se|किस राज्य से")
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
    asking = re.search(
        r"\b(?:where|which|what|kis|kahan|kaha|kaun\s*se|batao|bataiye|tell|predict)\b|किस|कहाँ|कहां|बताओ|बताइए", t
    )
    asks_partner_state = PARTNER_STATE.search(t) and re.search(
        r"\b(?:recheck|calculate|check|identify|find out|estimate|guess\w*|tell|which|what)\b", t
    )
    if asks_partner_state:
        return "partner"
    if (PARTNER.search(t) and (where or PARTNER_PLACE.search(t))
            and (asking or GUESS.search(t)) and (PARTNER_ORIGIN.search(t) or (
                FUTURE_PARTNER.search(t) and re.search(
                    r"\b(?:state|location|city|town|place|district|village)\b|राज्य|शहर|स्थान", t)))):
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
            f"मेरा पहला अनुमान {first} है। आपकी कुंडली में आगे की पढ़ाई का संबंध {_LORD_HI[lords[0]]} से है।",
            f"Mera pehla andaza {first} hai. Aapki kundli mein higher studies ka sambandh {lords[0]} se hai."))
        if other:
            sentences.append(say(f"I’d also consider {other}.", f"दूसरी संभावना {other} भी है।",
                                 f"{other} bhi possible hai."))
    if topic == "partner":
        sentences = _partner_reading(text, facts, profile, say) + sentences
    elif topic != "stream":
        lord = facts["houses"][9]["lord"]
        sign = facts["planets"][lord]["sign"]
        # Brihat Jataka I.11 assigns directions to sign triplicities. Applying
        # this to a house lord and using birthplace as origin is a heuristic.
        direction = sign % 4
        en = ("east", "south", "west", "north")[direction]
        hi = ("पूर्व", "दक्षिण", "पश्चिम", "उत्तर")[direction]
        sentences.append(say(
            f"For your college, I’d lean {en} of your birthplace. That’s the traditional direction associated with {SIGN_NAMES[sign]}, where {lord} sits in your chart.",
            f"मेरा अनुमान है कि आपका कॉलेज जन्मस्थान के {hi} में रहा होगा। आपकी कुंडली में {_LORD_HI[lord]} {_SIGN_HI[sign]} राशि में हैं, जिसे परंपरा में उस दिशा से जोड़ा जाता है।",
            f"Mera andaza hai ki aapka college birthplace se {en} ki taraf tha. Aapki kundli mein {lord}, {SIGN_NAMES[sign]} mein hai. Parampara mein is rashi ko us disha se jodte hain."))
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



def _partner_reading(text, facts, profile, say):
    lord = facts["houses"][7]["lord"]
    sign = facts["planets"][lord]["sign"]
    direction = ("east", "south", "west", "north")[sign % 4]
    hindi_direction = ("पूर्व", "दक्षिण", "पश्चिम", "उत्तर")[sign % 4]
    sign_name = SIGN_NAMES[sign]
    state_only = bool(STATE.search(text))
    place = geo.indian_directional_place(
        profile.latitude, profile.longitude, direction, states_only=state_only,
        origin_name=profile.place_name or "",
    )
    if place:
        name = place["state"] if state_only else f"{place['name']}, {place['state']}"
        lead = say(
            f"My best guess for where your future partner is from would be {name}.",
            f"आपके जीवनसाथी के मूल स्थान के लिए मेरा पहला अनुमान {name} है।",
            f"Aapke future partner ke hometown ke liye mera pehla andaza {name} hai.",
        )
        uncertainty = say(
            "That direction covers many places, so this is a tentative guess.",
            "इस दिशा में कई जगहें आती हैं, इसलिए इसे सिर्फ़ एक अंदाज़ा मानिए।",
            "Us taraf kai jagah hain, isliye ise sirf ek andaza samajhiye.",
        )
    else:
        lead = say(
            f"I’d look {direction} of your birthplace for your future partner’s roots.",
            f"जीवनसाथी के मूल स्थान के लिए मैं जन्मस्थान के {hindi_direction} की ओर देखूँगा।",
            f"Future partner ke hometown ke liye main birthplace se {direction} ki taraf dekhunga.",
        )
        uncertainty = say(
            "I can’t narrow it down to a particular place on the map.",
            "हमारे नक्शे में उस दिशा में कोई भारतीय स्थान नहीं मिला।",
            "Hamare map mein us direction mein koi Indian place nahi mila.",
        )
    reason = say(
        f"In your chart, {lord} is linked to partnership and sits in {sign_name}. Traditionally, that suggests looking {direction} of your birthplace.",
        f"आपकी कुंडली में जीवनसाथी से जुड़े ग्रह {_LORD_HI[lord]} {_SIGN_HI[sign]} राशि में हैं। परंपरा के अनुसार इससे आपके जन्मस्थान के {hindi_direction} की ओर संकेत मिलता है।",
        f"Aapki kundli mein rishte ka sanket {lord} se milta hai. {lord} ka {sign_name} mein hona parampara ke hisaab se birthplace se {direction} ki taraf ishara karta hai.",
    )
    return [lead, reason, uncertainty]
