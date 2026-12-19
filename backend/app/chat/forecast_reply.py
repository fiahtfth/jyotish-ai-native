"""Local, language-locked forecast statements with optional practical advice."""
from datetime import date, timedelta
import re

from .. import reply_language
from ..astro import core

_MONTHS = "January February March April May June July August September October November December".split()
_HI_MONTHS = "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()
_HI_PLANETS = dict(zip("Sun Moon Mars Mercury Jupiter Venus Saturn Rahu Ketu".split(),
                       "सूर्य चंद्रमा मंगल बुध गुरु शुक्र शनि राहु केतु".split()))
_HINGLISH = {
    "career": "career", "promotion": "promotion", "job_change": "job switch",
    "job_offer": "job offer", "first_job": "pehli naukri", "government_job": "sarkari naukri",
    "teaching_role": "teaching role", "leadership_role": "leadership role", "business": "business", "marriage": "shaadi",
    "engagement": "sagai", "meet_partner": "partner se mulaqat", "relationship": "rishta",
    "education": "padhai", "exam_pass": "exam clear karne", "exam_result": "exam result",
    "admission": "admission", "graduation": "degree poori karne", "education_start": "padhai shuru karne",
    "foreign": "videsh jaane", "foreign_settlement": "videsh mein basne", "foreign_travel": "foreign travel",
    "relocation": "ghar badalne", "vehicle_purchase": "gaadi khareedne", "property": "property",
    "wealth": "aamdani", "debt_cleared": "karz chukane", "children": "parivaar", "wellbeing": "sehat",
}

# Offline advice and explicit, user-reported stages. Never infer a stage from a planet.
_TIPS = {
    "applying": ("Since you’re applying, tailor the first lines of your CV to each role.",
                 "आप आवेदन कर रहे हैं, तो हर पद के हिसाब से सीवी की शुरुआत बदलिए।",
                 "Aap apply kar rahe hain, toh har role ke hisaab se CV ki shuruaat badaliye."),
    "not_searching": ("Since you’re taking a break from applications, think about what would make a role worth pursuing.",
                      "आपने आवेदन रोक रखे हैं, तो सोचिए किस तरह की भूमिका के लिए फिर कोशिश करना चाहेंगे।",
                      "Abhi aap apply nahi kar rahe hain, toh sochiye kis role ke liye dobara try karna chahenge."),
    "teaching_role": ("Try a short lesson with a small group and ask what became clearer.",
                      "छोटे समूह को एक विषय पढ़ाकर पूछिए कि उन्हें क्या बेहतर समझ आया।",
                      "Chhote group ko ek topic padhakar poochhiye kya clear hua."),
    "interviewing": ("For your interview, prepare an example of a problem you solved.",
                     "इंटरव्यू के लिए किसी ऐसी समस्या का उदाहरण तैयार रखिए जिसे आपने सुलझाया हो।",
                     "Interview ke liye ek aisi problem ka example taiyaar rakhiye jo aapne solve ki ho."),
    "offer_received": ("Since you have an offer, confirm the joining date in writing.",
                       "आपको प्रस्ताव मिल चुका है, तो काम शुरू करने की तारीख लिखित में ले लीजिए।",
                       "Offer mil chuka hai, toh joining date likhit mein confirm kar lijiye."),
    "promotion_discussed": ("Since you’ve discussed promotion, ask what evidence your manager needs for the decision.",
                            "पदोन्नति पर बात हो चुकी है, तो पूछिए कि फ़ैसले के लिए काम के कौन से उदाहरण चाहिए।",
                            "Promotion ki baat ho chuki hai, toh poochhiye ki decision ke liye kaun se examples chahiye."),
    "review_scheduled": ("For the review you mentioned, bring two examples of work you now own.",
                         "जिस समीक्षा की आपने बात की थी, उसमें अपनी नई ज़िम्मेदारियों के दो उदाहरण रखिए।",
                         "Aapne review ka zikr kiya tha. Apni nayi zimmedariyon ke do examples taiyaar rakhiye."),
    "job_offer": ("When you interview, ask when the team expects to make its decision.",
                  "इंटरव्यू में पूछ लीजिए कि फ़ैसला कब तक होगा।", "Interview mein pooch lijiye ki decision kab tak aayega."),
    "job_change": ("Before giving notice, check the joining date and terms in writing.",
                   "इस्तीफ़े से पहले शर्तें और नई नौकरी की तारीख लिखित में ले लीजिए।",
                   "Resign karne se pehle joining date aur terms likhit mein le lijiye."),
    "first_job": ("Put a project that shows your skills at the top of your CV.",
                  "अपने सीवी में सबसे पहले वह प्रोजेक्ट रखिए जिससे आपका हुनर दिखे।",
                  "CV mein sabse pehle woh project rakhiye jo aapki skills dikhata hai."),
    "promotion": ("Ask your manager which responsibility would demonstrate readiness for the next role.",
                  "अपने मैनेजर से पूछिए कि अगली भूमिका के लिए कौन सी ज़िम्मेदारी लेना उपयोगी होगा।",
                  "Manager se poochhiye ki agle role ke liye kaunsi zimmedari lena useful hoga."),
    "exam_pass": ("Try a timed mock paper and review where you lose marks.",
                  "समय बाँधकर एक पेपर हल कीजिए और देखिए कि अंक कहाँ कट रहे हैं।",
                  "Ek timed mock dijiye aur dekhiye ki marks kahan kat rahe hain."),
    "admission": ("Keep a second course on your list until you have a written offer.",
                  "लिखित प्रस्ताव मिलने तक एक और कोर्स का विकल्प रखिए।",
                  "Written offer milne tak ek aur course ka option rakhiye."),
    "graduation": ("Check whether any credits or submissions are still pending.",
                   "देख लीजिए कि कोई क्रेडिट या असाइनमेंट बाक़ी तो नहीं है।",
                   "Check kar lijiye ki koi credit ya submission pending toh nahi hai."),
    "engagement": ("If you're discussing engagement, start with what each of you wants.",
                   "सगाई की बात चल रही हो तो पहले एक-दूसरे की उम्मीदें समझिए।",
                   "Sagai ki baat chal rahi ho toh pehle ek doosre ki expectations samajhiye."),
    "marriage": ("If you're discussing marriage, talk about where you’d both like to live.",
                 "शादी की बात चल रही हो तो यह भी बात कीजिए कि आप दोनों कहाँ रहना चाहेंगे।",
                 "Shaadi ki baat chal rahi ho toh ye bhi discuss kijiye ki aap dono kahan rehna chahenge."),
    "foreign_travel": ("Check your travel documents before booking.",
                       "बुकिंग से पहले यात्रा के दस्तावेज़ जाँच लीजिए।", "Booking se pehle travel documents check kar lijiye."),
    "foreign_settlement": ("Compare housing costs and work options in the city you have in mind.",
                           "जहाँ बसना चाहते हैं, वहाँ घर का खर्च और काम के विकल्प देखिए।",
                           "Jahan basna chahte hain, wahan rent aur job options compare kijiye."),
}


def language_index(text):
    selected = reply_language.selected.get()
    if selected:
        return ("en", "hi", "hinglish").index(selected)
    if re.search(r"[\u0900-\u097f]", text):
        return 1
    return 2 if re.search(r"\b(?:meri|mera|mujhe|kab|kaise|kya|shaadi|naukri|hogi|hoga|kyu[nm]?|"
                          r"matlab|kitni|kitne|mahine|mein|rahi|raha|hai|hain)\b", text, re.I) else 0


def _span(window, lang):
    def fmt(d):
        return f"{d.day} {(_HI_MONTHS if lang == 1 else _MONTHS)[d.month - 1]} {d.year}"
    a, b = date.fromisoformat(window["start"]), date.fromisoformat(window["end"]) - timedelta(days=1)
    return fmt(a) if a == b else fmt(a) + (" to ", " से ", " se ")[lang] + fmt(b)


_EN_TOPICS = {
    "job_offer": "receiving a job offer", "first_job": "starting your first job", "job_change": "changing jobs",
    "government_job": "a government appointment", "leadership_role": "moving into leadership",
    "teaching_role": "taking up teaching", "promotion": "a promotion", "marriage": "getting married",
    "engagement": "getting engaged", "admission": "an admission offer", "exam_pass": "clearing the exam",
    "graduation": "finishing your degree", "business": "your business plans", "career": "your career",
    "education": "your studies", "relationship": "your relationship", "property": "buying property",
    "vehicle_purchase": "buying a vehicle", "meet_partner": "meeting a potential partner",
}


def summary(card, text, unclear, *, advice="", stage=None, prior_outcome=None):
    lang = language_index(text)
    topic = card.topic
    details = getattr(card, "details", {})
    if card.tense == "future" and not card.window and topic in unclear and card.verdict == "not_indicated" and not (advice or stage or prior_outcome):
        return unclear[topic][lang]
    label = core.topic(topic)["label"]
    hindi = {"job_offer": "नौकरी का प्रस्ताव मिलने", "exam_result": "परीक्षा का परिणाम आने",
             "admission": "दाखिला मिलने", "graduation": "डिग्री पूरी होने",
             "education_start": "पढ़ाई शुरू करने", "debt_cleared": "कर्ज़ चुकाने",
             "foreign_settlement": "विदेश में बसने", "relocation": "घर बदलने",
             "vehicle_purchase": "वाहन खरीदने"}.get(topic, label["hi"])
    name = (_EN_TOPICS.get(topic, label["en"].lower()), hindi, _HINGLISH[topic])[lang]
    if card.tense == "natal":
        return (f"I’d read {name} as a broader theme in your chart. There’s no specific date attached to it.",
                f"कुंडली में {name} को एक व्यापक संकेत की तरह देखिए। इससे कोई तारीख तय नहीं होती।",
                f"Kundli mein {name} ko ek broader theme samajhiye. Isse koi date tay nahi hoti.")[lang]
    sensitive = details.get("sensitivity", {}).get("status")
    if sensitive in {"verdict_sensitive", "timing_sensitive", "incomplete", "unknown"}:
        lead = (f"The birth time makes a real difference for {name}. I’d leave the dates open here.",
                f"{name} के लिए जन्म समय बदलने से संकेत बदल सकते हैं। इसलिए किसी एक तारीख पर ज़ोर देना ठीक नहीं होगा।",
                f"Kundli mein {name} ke liye birth time se farq padta hai. Abhi exact dates par bharosa karna mushkil hai.")[lang]
    elif not card.window:
        lead = (f"I can’t narrow down the timing for {name} from this chart. The possibility is still open.",
                f"अभी कुंडली से {name} का समय साफ़ नहीं दिखता। संभावना फिर भी खुली है।",
                f"Kundli mein {name} ka waqt abhi saaf nahi hai. Possibility phir bhi hai.")[lang]
    else:
        span = _span(card.window, lang)
        if card.tense == "past":
            return (f"For {name}, I’d look back at {span}. A chart alone can’t confirm what happened.",
                    f"{name} के लिए मैं {span} का समय देखूँगा। कुंडली से घटना की पुष्टि नहीं होती।",
                    f"{name} ke liye main {span} ka waqt dekhunga. Kundli se event confirm nahi hota.")[lang]
        if card.verdict == "likely":
            english = f"I’d give {span} a closer look for {name}."
            if topic in ("exam_pass", "admission", "graduation"):
                english = f"Your chart suggests {span} could be favourable for {name}."
            if topic in ("first_job", "job_offer", "job_change", "teaching_role", "government_job"):
                english = f"The period from {span} looks more promising for {name}."
            if card.confidence == "low":
                english = f"I’d treat {span} as a tentative possibility for {name}."
            if card.window["start"] == str(date.fromisoformat(card.window["end"]) - timedelta(days=1)):
                english = f"I’d treat {span} as a tentative point of interest for {name}."
            lead = (english,
                    f"{name} के लिए {span} का समय कुछ अनुकूल दिखता है।",
                    f"{name.capitalize()} ke liye {span} ko ek favourable period samajhiye.")[lang]
        else:
            lead = (f"For {name}, the signs around {span} are mixed.",
                    f"{name} के लिए {span} के संकेत मिले-जुले हैं।",
                    f"Kundli mein {name} ke liye {span} ke signals mixed hain.")[lang]
        if sensitive == "shared_antar":
            lead += (" I’d keep that window broad because small changes in birth time shift the shorter periods.",
                     "जन्म समय बदलने से छोटे अंतराल बदलते हैं, इसलिए पूरे समय को एक संभावना मानिए।",
                     "Birth time se chhote periods badalte hain, isliye poore window ko ek possibility samajhiye.")[lang]
        lords = details.get("selected_lords", [])
        if len(lords) >= 2:
            ad = lords[1]
            english_ad = {"Sun": "the Sun", "Moon": "the Moon"}.get(ad, ad)
            if details.get("window_trigger"):
                lead += (" " + (f"During {english_ad}’s sub-period, Saturn and Jupiter both support that reading.",
                                f"{_HI_PLANETS[ad]} की अंतर्दशा में शनि और गुरु दोनों इस विषय से जुड़ते हैं।",
                                f"{ad} ki antardasha mein Shani aur Guru dono is pehlu se judte hain.")[lang])
            else:
                lead += " " + (f"The sub-period of {ad} is relevant, though the transits give less support.",
                               f"{_HI_PLANETS[ad]} की अंतर्दशा जुड़ती है, लेकिन गोचर से कम समर्थन मिलता है।",
                               f"{ad} ki antardasha relevant hai, lekin gochar se kam support milta hai.")[lang]
    if (card.verdict == "likely" and not details.get("selected_lords")
            and card.tense == "future"):
        lead += (" The dates overlap, but the period rulers vary with the birth time.",
                 "समय तो मिलता है, लेकिन जन्म समय बदलने पर दशा के स्वामी बदलते हैं।",
                 "Dates milti hain, lekin birth time ke saath dasha ke lord badalte hain.")[lang]
    if prior_outcome in ("did_not", "outside_window"):
        lead = ("You told me the earlier timing was off. ", "आपने बताया था कि पिछला समय सही नहीं निकला। ",
                "Aapne bataya tha ki pichhli timing sahi nahi thi. ")[lang] + lead
    tip = _TIPS.get(stage) or _TIPS.get(topic)
    tail = (tip[lang] if tip and stage in _TIPS else advice) or (tip[lang] if tip else "")
    return (lead + " " + tail).strip()


# The writer may only contribute one practical suggestion. Dates, calculations
# and outcomes always come from the renderer above in every supported language.
_FORBIDDEN = re.compile(
    r"\d|[\n:;?]|\b(?:will|won't|cannot|likely|unlikely|may|expect|predict\w*|guarantee\w*|"
    r"certain\w*|definit\w*|never|always|sure\w*|destin\w*|impossible|inevitable|assured|confirmed|"
    r"tomorrow|today|next|soon|week|month|year|spring|summer|winter|autumn|"
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|"
    r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|pak+k\w*|hoga|hogi|honge|milegi|milega|zar+oor|"
    r"kundli|chart|planet\w*|dasha|gochar|transit\w*|house|sun|moon|mars|mercury|jupiter|venus|saturn|"
    r"rahu|ketu|shani|guru|budh|mangal|shukra|surya|chandra)\b|"
    r"पक्क|ज़रूर|जरूर|निश्चित|तय है|होग|मिलेग|गारंटी|संभव|असंभव|साल|महीन|अगले|अगली|कुंडली|दशा|ग्रह|"
    r"गोचर|शनि|मंगल|गुरु|राहु|केतु|सूर्य|चंद्र|शुक्र|बुध|जनवरी|फरवरी|फ़रवरी|मार्च|अप्रैल|मई|जून|जुलाई|अगस्त|सितंबर|अक्टूबर|नवंबर|दिसंबर", re.I)


def practical_line(reply, lang):
    if not reply or len(reply) > 240 or _FORBIDDEN.search(reply) or re.search(r"[.!।].+\S", reply):
        return False
    if lang == 1:
        return not re.search("[a-z]", reply, re.I) and bool(re.search(r"(?:िए|ें|ीजिए|िये)[।.]?$", reply))
    if re.search(r"[\u0900-\u097f]", reply):
        return False
    if lang == 2:
        return bool(re.search(r"\b(?:kijiye|kariye|lijiye|rakhiye|dekhiye|poochhiye|karein|karen|lein)[.!]?$", reply, re.I))
    return bool(re.match(r"(?:Ask|Try|Consider|Check|Keep|Compare|Write|Review|Talk|Discuss|Prepare|Make|Take|List|Focus|Start|Share|Give|Set|Update|Spend)\b", reply, re.I))


_REFINEMENT_FORBIDDEN = re.compile(
    r"[\d\n\[\]?:;]|\b(?:will|won't|guarantee\w*|certainly|definitely|inevitably|"
    r"today|tomorrow|next(?! steps?\b)|soon|week|month|year|hoga|hogi|honge|milega|milegi|"
    r"strong|moderate|weak|prabal|madhyam|kamzor|according to|chapter|verse|page|BPHS|Saravali|Phaladeepika|SKIP)\b|"
    r"प्रबल|मध्यम|कमज़?ोर|"
    r"पक्क|ज़रूर|जरूर|गारंटी|होग|मिलेग|अगले|अगली|महीन|साल|अध्याय|"
    + r"\b(?:in |by |after |before )may\b|\b(?:"
    + "|".join(month for month in _MONTHS if month != "May") + r")\b|" + "|".join(_HI_MONTHS),
    re.I,
)


def interpretive_line(reply):
    """Accept a short explanation without a second forecast or numeric claim."""
    reply = reply.strip()
    return (len(reply) <= 240 and len(reply.split()) > 1
            and not _REFINEMENT_FORBIDDEN.search(reply)
            and not re.search(r"[.!।].+\S", reply))


def explain(card, say):
    """Explain the saved calculation without making a second forecast."""
    status = card["sensitivity"]["status"]
    if status in {"incomplete", "unknown"}:
        return say("I couldn't check how the dates hold up at other possible birth times. I’d keep the timing open.",
                   "जन्म समय के अलग-अलग अनुमान जाँच नहीं पाया। अभी तारीख तय करना ठीक नहीं होगा।",
                   "Alag birth times par dates check nahi ho paayin. Filhaal timing open rakhiye.")
    if status in {"verdict_sensitive", "timing_sensitive"}:
        return say("I checked nearby birth times. The results changed enough that picking one period could mislead you.",
                   "मैंने आसपास के जन्म समय भी देखे। संकेत इतने बदल गए कि एक समय चुनना भ्रामक हो सकता है।",
                   "Maine aas-paas ke birth times bhi dekhe. Sanket itne badle ki ek period chunna misleading ho sakta hai.")
    if not card.get("window"):
        return say("I looked for a connection between the relevant houses and the planets ruling that period. The chart gives too little support to narrow down a date.",
                   "मैंने इस विषय के भाव और उस समय के दशा स्वामियों के संबंध देखे। तारीख चुनने के लिए पर्याप्त संकेत नहीं मिले।",
                   "Maine relevant houses aur dasha ke lords ka sambandh dekha. Date chunne ke liye kaafi sanket nahi mile.")
    lords = card.get("lords") or []
    if len(lords) < 2:
        return say("The dates overlap for several birth times, but the ruling planets vary. That makes this a tentative reading.",
                   "अलग जन्म समय पर तारीखें मिलती हैं, मगर दशा के स्वामी बदलते हैं। इसलिए इसे एक अंदाज़ा मानिए।",
                   "Dates milti hain, lekin birth time badalne par dasha ke lord badalte hain. Ise ek andaza samajhiye.")
    md, ad = lords[:2]
    lead = say(f"The main period is ruled by {md}, with {ad} ruling the shorter period within it.",
               f"उस समय {_HI_PLANETS[md]} की महादशा में {_HI_PLANETS[ad]} की अंतर्दशा है।",
               f"Us waqt {md} ki mahadasha mein {ad} ki antardasha hai.")
    if card.get("transit") and card["verdict"] == "likely":
        return lead + " " + say(
            "I kept only the days when both Saturn and Jupiter connect with the relevant house or its ruler across the birth times checked.",
            "मैंने वही दिन रखे जब जाँचे गए जन्म समय में शनि और गुरु दोनों उस भाव या उसके स्वामी से जुड़ते हैं।",
            "Maine wahi din rakhe jab check kiye gaye birth times par Shani aur Guru dono us house ya uske lord se judte hain.")
    return lead + " " + say("The other indications are mixed, so I’d keep some flexibility.",
                            "बाक़ी संकेत मिले-जुले हैं, इसलिए थोड़ा लचीलापन रखिए।",
                            "Baaki sanket mixed hain, isliye thodi flexibility rakhiye.")
