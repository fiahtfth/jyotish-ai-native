"""Narrow, explicitly speculative readings about background, never event dates."""
import re
from collections import Counter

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


PROFESSIONS = {
    "Mercury": ("analysis, writing or commerce", "विश्लेषण, लेखन या वाणिज्य"),
    "Mars": ("engineering or technical operations", "इंजीनियरिंग या तकनीकी संचालन"),
    "Jupiter": ("teaching, mentoring or advisory work", "शिक्षण, मार्गदर्शन या सलाह"),
    "Venus": ("design or creative work", "डिज़ाइन या रचनात्मक काम"),
    "Saturn": ("infrastructure or operations management", "बुनियादी ढाँचा या संचालन प्रबंधन"),
    "Sun": ("administration or leadership", "प्रशासन या नेतृत्व"),
    "Moon": ("public-facing or community work", "जनसंपर्क या सामुदायिक काम"),
}
_DIRECTIONS = ("east", "south", "west", "north")


def ranked_clues(facts, work=False, verify_time=False):
    """Rank broad themes by independent recorded factors. No user biography as evidence."""
    houses = (10, 6, 2) if work else (9, 5, 4)
    scores = Counter()
    for h, weight in zip(houses, (3, 2, 1)):
        scores[facts["houses"][h]["lord"]] += weight
        for planet, rec in facts["planets"].items():
            if planet in FIELDS and rec["house"] == h:
                scores[planet] += 1
    if work:
        amk = facts.get("jaimini", {}).get("karakas", {}).get("Amatyakaraka")
        if amk in FIELDS:
            scores[amk] += 2
    v = "D10" if work else "D24"
    if not verify_time and facts.get("varga_reliability", {}).get(v) == "reliable":
        chart = facts.get("vargas", {}).get(v, {})
        if "Lagna" in chart:
            for planet in FIELDS:
                if planet in chart and (chart[planet]["sign"] - chart["Lagna"]["sign"]) % 12 + 1 in houses:
                    scores[planet] += 1
    return [n for n, _ in scores.most_common()]


def partner_clues(facts):
    """Primary D1 direction, independent symbolic cross-checks and distance clues."""
    planets = facts["planets"]
    lord = facts["houses"][7]["lord"]
    primary = planets[lord]["sign"] % 4
    secondary = {}
    jaimini = facts.get("jaimini", {})
    dk = jaimini.get("karakas", {}).get("Darakaraka")
    if dk in planets and dk != lord:
        secondary["Darakaraka"] = planets[dk]["sign"] % 4
    ul = (jaimini.get("upapada_lagna") or {}).get("sign")
    if ul is not None:
        secondary["Upapada"] = ul % 4
    d9 = facts.get("vargas", {}).get("D9", {})
    if facts.get("varga_reliability", {}).get("D9") == "reliable" and lord in d9:
        secondary["D9"] = d9[lord]["sign"] % 4
    distant = planets[lord]["house"] in (9, 12) or planets["Rahu"]["house"] == 7
    local = planets[lord]["house"] == 4 or facts["houses"][4]["lord"] == lord
    return primary, secondary, distant and not local


def map_example(profile, direction, distant):
    """Use one common state/town example. Avoid an invariant home-state answer."""
    def find(d, exclude=""):
        return geo.indian_directional_place(profile.latitude, profile.longitude, d,
                                            states_only=True, exclude_region=exclude,
                                            origin_name=profile.place_name or "")
    nearby = find(direction)
    home = profile.place_state
    if not home or not nearby or nearby["state"] != home:
        return nearby, False
    if distant or all((find(d) or {}).get("state") == home for d in _DIRECTIONS if d != direction):
        alternative = find(direction, home)
        if alternative:
            return alternative, True
    return nearby, False


def request(t):
    if (re.search(r"\b(?:what is|what.s|guess|tell me) my (?:current |present )?(?:profession|occupation|job profile)\b", t)
            and not re.search(r"future|years?|will|business|partner", t)):
        return "profession"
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
    if GUESS.search(t) and re.search(r"\bmy (?:current )?(?:profession|occupation|line of work|job profile)\b|mera (?:kaam|profession)|मेरा पेशा", t) and not PARTNER.search(t):
        return "profession"
    if not STUDY.search(t) or PARTNER.search(t):
        return None
    field = bool(FIELD.search(t))
    past = re.search(r"\b(?:did|done|completed|studied|was|attended|my graduation|my college|kiya|hua|thi|tha)\b"
                     r"|की थी|किया|हुई|मेरी", t)
    short = re.fullmatch(r"my (?:graduation|college|degree) (?:stream|subject|state|location|field|branch)", t)
    if not GUESS.search(t) and not (short or (asking and past)):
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
    if topic in ("both", "stream", "profession"):
        work = topic == "profession"
        names = ranked_clues(facts, work, bool(CHECK.search(text)))
        fields = [(PROFESSIONS if work else FIELDS)[n][int(hindi)] for n in names]
        first = fields[0]
        count = 3 if re.search(r"\b(?:3|three)\b", text) else 2
        other = ", ".join(fields[1:count])
        ruler = facts["houses"][10 if work else 9]["lord"]
        area = say("work" if work else "higher studies", "काम" if work else "उच्च शिक्षा",
                   "career" if work else "higher studies")
        sentences.append(say(
            f"My first guess would be {first}. I’m weighing {ruler}’s link with {area} alongside the other house connections.",
            f"मेरा पहला अनुमान {first} है। मैंने {area} से जुड़े {_LORD_HI[ruler]} के साथ दूसरे भावों के संकेत भी देखे हैं।",
            f"Mera pehla andaza {first} hai. Maine {area} se jude {ruler} ke saath doosre houses ke sanket bhi dekhe hain."))
        if other:
            sentences.append(say(f"I’d also consider {other}.", f"दूसरी संभावना {other} भी है।",
                                 f"{other} bhi possible hai."))
    if topic == "partner":
        sentences = _partner_reading(text, facts, profile, say) + sentences
    elif topic not in ("stream", "profession"):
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
    primary, secondary, distant = partner_clues(facts)
    direction = _DIRECTIONS[primary]
    hindi_direction = ("पूर्व", "दक्षिण", "पश्चिम", "उत्तर")[sign % 4]
    sign_name = SIGN_NAMES[sign]
    state_only = bool(STATE.search(text))
    place, outside = map_example(profile, direction, distant)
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
    if outside:
        uncertainty = say("I’ve picked a tentative map example beyond your home state. The direction leaves several possibilities.",
                          "यह जन्म राज्य के बाहर का एक उदाहरण है। इस दिशा में कई जगहें हो सकती हैं।",
                          "Ye home state ke bahar ka ek tentative example hai. Is taraf aur bhi jagah ho sakti hain.")
    if secondary and not CHECK.search(text):
        if primary not in secondary.values():
            reason += " " + say("The other relationship clues point in different directions.",
                                "रिश्ते के दूसरे संकेत अलग दिशाएँ दिखाते हैं।",
                                "Rishte ke doosre sanket alag directions dikhate hain.")
        elif secondary.get("D9") == primary:
            reason += " " + say("The Navamsa repeats that direction.", "नवांश में भी यही दिशा उभरती है।",
                                "Navamsa mein bhi yahi direction dikhti hai.")
    if place:
        uncertainty += " " + say(
            "The place is a map example. A chart cannot establish a hometown.",
            "यह नक्शे का उदाहरण है। कुंडली से जन्मस्थान तय नहीं होता।",
            "Ye map ka example hai. Kundli se hometown confirm nahi hota.")
        if re.search(r"\b(?:three|3|teen)\b|तीन", text):
            examples = [place["state"]]
            for _ in range(2):
                other = geo.indian_directional_place(profile.latitude, profile.longitude, direction,
                                                     states_only=True, exclude_states=examples)
                if not other:
                    break
                examples.append(other["state"])
            lead = say("Possible map examples in that direction are ",
                       "इस दिशा के भौगोलिक उदाहरण हैं ", "Is direction ke map examples hain ") + ", ".join(examples) + "."
            if len(examples) < 3:
                uncertainty += " " + say("I couldn’t find three distinct states in that direction.",
                                         "इस दिशा में तीन अलग राज्य नहीं मिले।", "Is taraf teen states nahi mile.")
    if re.search(r"profession|career|occupation|पेशा", text):
        uncertainty += " " + say("Your chart cannot identify a partner’s actual occupation.",
                                 "आपकी कुंडली से साथी का वास्तविक पेशा तय नहीं होता।",
                                 "Aapki kundli se partner ka actual profession confirm nahi hota.")
    return [lead, reason, uncertainty]
