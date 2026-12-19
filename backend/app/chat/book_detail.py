"""Allow a reviewed event distinction only with the matching cached natal chart."""
import re

from ..astro import book_library, event_guidance
from ..astro.preregistration import sha256
from . import forecast_reply

# These are locally authored applications of the reviewed event notes.
# Keep the requested milestone separate from its neighbours in all languages.
_DETAILS = {
    "marriage": ("For marriage, the useful distinction is whether you’ve agreed to marry or set a ceremony date.",
                 "शादी की बात पक्की होना और विवाह की तारीख तय होना दो अलग पड़ाव हैं।",
                 "Shaadi ki baat pakki hona aur ceremony ki date tay hona do alag padaav hain."),
    "wedding": ("I’m looking at the ceremony here. The registration could fall on a different day.",
                "यहाँ मैं विवाह समारोह की बात कर रहा हूँ। पंजीकरण का दिन अलग हो सकता है।",
                "Yahaan baat shaadi ki ceremony ki hai. Registration ka din alag ho sakta hai."),
    "marriage_registration": ("For registration, the date on the legal record is the one to track.",
                              "पंजीकरण के लिए कानूनी दस्तावेज़ में दर्ज तारीख को आधार मानिए।",
                              "Registration ke liye legal record mein darj tareekh ko dekhiye."),
    "engagement": ("For an engagement, I’d look for a formal commitment from both of you.",
                   "सगाई के लिए आप दोनों की औपचारिक सहमति अहम है।",
                   "Sagai ke liye aap dono ki formal commitment aham hai."),
    "meet_partner": ("You can identify a first meeting as a turning point only as the relationship develops.",
                     "रिश्ता आगे बढ़ने पर ही पता चलता है कि पहली मुलाक़ात कितनी अहम थी।",
                     "Rishta aage badhne par hi pata chalega ki pehli mulaqat kitni aham thi."),
    "job_offer": ("If you get a verbal yes, ask when you’ll receive the offer in writing. The joining date can come later.",
                  "अगर बातचीत में हाँ मिल जाए तो पूछ लीजिए कि लिखित प्रस्ताव कब मिलेगा। जॉइन करने की तारीख बाद में भी तय हो सकती है।",
                  "Agar baat-cheet mein haan mil jaaye toh pooch lijiye ki written offer kab aayega. Joining date baad mein bhi tay ho sakti hai."),
    "job_joining": ("For joining, I’d check the first working day confirmed by your new employer.",
                    "जॉइनिंग के लिए नई कंपनी से काम के पहले दिन की पुष्टि लीजिए।",
                    "Joining ke liye nayi company se pehle working day ki pushti lijiye."),
    "job_change": ("If you have an offer, check how the joining date fits with your notice period.",
                   "ऑफ़र मिल गया है तो देख लीजिए कि नोटिस की अवधि नई नौकरी शुरू होने से पहले पूरी हो जाएगी या नहीं।",
                   "Agar offer mil gaya hai, toh dekh lijiye ki joining se pehle notice period poora ho jayega ya nahi."),
    "promotion": ("If your duties expand, check when the new title takes effect.",
                  "ज़िम्मेदारियाँ बढ़ें तो पूछिए कि नया पद कब से लागू होगा।",
                  "Zimmedariyan badhein toh poochhiye ki naya title kab se laagu hoga."),
    "admission": ("For admission, look for a formal offer from the institution. Classes can start later.",
                  "दाखिले के लिए संस्थान का औपचारिक प्रस्ताव अहम है। कक्षाएँ बाद में शुरू हो सकती हैं।",
                  "Admission ke liye institution ka formal offer dekhiye. Classes baad mein shuru ho sakti hain."),
    "graduation": ("For graduation, I’d track the institution’s confirmation that your degree is complete.",
                   "डिग्री पूरी होने के लिए संस्थान की औपचारिक पुष्टि को आधार मानिए।",
                   "Degree poori hone ke liye institution ki formal confirmation dekhiye."),
    "exam_pass": ("For a pass, the milestone is the official result, which can come well after the exam.",
                  "सफलता की पुष्टि आधिकारिक नतीजे से होती है। वह परीक्षा के काफ़ी बाद आ सकता है।",
                  "Pass hone ki pushti official result se hogi. Woh exam ke kaafi baad aa sakta hai."),
    "property_purchase": ("A move and a purchase can happen separately. I’d track completion of the purchase.",
                          "घर बदलना और खरीद पूरी होना अलग पड़ाव हैं। यहाँ खरीद पूरी होने पर ध्यान दीजिए।",
                          "Ghar badalna aur khareed poori hona alag hain. Yahaan khareed poori hone par dhyan dijiye."),
    "foreign_travel": ("For this trip, I’d track your departure. A visa approval can come earlier.",
                       "इस यात्रा के लिए प्रस्थान का दिन अहम है। वीज़ा पहले मिल सकता है।",
                       "Is safar ke liye departure ka din dekhiye. Visa pehle mil sakta hai."),
    "foreign_settlement": ("For settlement, the key change is making the new country your main home.",
                           "बसने का अहम पड़ाव नए देश में अपना मुख्य निवास बनाना है।",
                           "Settlement ke liye naye desh mein apna main ghar banana aham hai."),
}


# Practical prompts, never extra evidence of an event. Keep a legal
# registration or ceremony question on its narrower, reviewed distinction.
_MARRIAGE = {
    2: ("If marriage is under discussion, have you agreed on a wedding budget?",
        "अगर शादी की बात चल रही है तो क्या आप दोनों ने खर्च की सीमा तय की है?",
        "Agar shaadi ki baat chal rahi hai toh kya aap dono ne budget tay kiya hai?"),
    4: ("If you’re discussing marriage, have you agreed on where you’d live together?",
        "अगर शादी की बात चल रही है तो क्या आपने तय किया है कि साथ कहाँ रहेंगे?",
        "Agar shaadi ki baat chal rahi hai toh kya aapne tay kiya hai ki saath kahaan rahenge?"),
    7: ("If you’re in a relationship, have you both spoken about when you’d feel ready to marry?",
        "अगर आप रिश्ते में हैं तो क्या आपने बात की है कि आप दोनों शादी के लिए कब तैयार होंगे?",
        "Agar aap relationship mein hain toh kya aapne baat ki hai ki aap dono shaadi ke liye kab ready honge?"),
    10: ("If you’re planning a wedding, which work commitments would you need to plan around?",
         "अगर आप शादी की योजना बना रहे हैं तो काम की किन ज़िम्मेदारियों को ध्यान में रखना होगा?",
         "Agar shaadi plan kar rahe hain toh kaun si work commitments dhyan mein rakhni hongi?"),
    12: ("If a move is part of your marriage plans, have you discussed which would come first?",
         "अगर शादी के साथ जगह बदलने का भी विचार है तो क्या आपने तय किया है कि पहले क्या करना है?",
         "Agar shaadi ke saath shift karne ka plan hai toh kya aapne socha hai pehle kya karna hai?"),
}

_TOPICS = {"relationship": ("partnership", "साझेदारी", "partnership"),
           "career": ("work", "करियर", "career"),
           "education": ("education", "पढ़ाई", "studies"),
           "property": ("home", "घर", "ghar"),
           "relocation": ("relocation", "स्थान परिवर्तन", "relocation")}


_PLACEMENT = re.compile(r"\b(?:(?:which|what) houses?|house \d+|\d+(?:th|st|nd|rd) house|placements?|"
                        r"lords?|bhaav|bhav|technical|detailed|reasoning|explain|why|kyun|kaaran)\b|"
                        r"भाव|स्वामी|विस्तार|कारण|क्यों", re.I)


def milestone(a, references, lang, *, question=None):
    """No OCR, user or model text can populate the returned sentence."""
    if not references or "parashari" not in book_library._signals(a):
        return ""
    expected = event_guidance.reference(a)
    if not expected:
        return ""
    if not any(isinstance(r, dict) and r.get("hash") == sha256(expected)
               and all(r.get(k) == expected[k] for k in ("rule", "scope", "method", "provenance"))
               for r in references):
        return ""
    decision = a["decision"]
    domain = a["domain"]
    target = expected["provenance"]["event"]
    house = event_guidance.HOUSES[domain]
    natal = a["book_conditions"]
    lord = natal["lords"][str(house)]
    placed = natal["houses"][lord.lower()]
    hindi = forecast_reply._HI_PLANETS[lord]
    topic = _TOPICS[domain][lang]
    planet = "the " + lord if lord in ("Sun", "Moon") else lord
    if house == placed:
        link = (f"For {topic}, I’d look at {planet}, which rules and occupies house {house} in your chart.",
                f"आपकी कुंडली में {topic} के भाव {house} के स्वामी {hindi} उसी भाव में हैं।",
                f"Aapki kundli mein {topic} ke house {house} ka lord {lord} usi house mein hai.")
    else:
        link = (f"For {topic}, I’d look at {planet}, which rules house {house} and sits in house {placed} in your chart.",
                f"आपकी कुंडली में {topic} के भाव {house} के स्वामी {hindi} भाव {placed} में हैं।",
                f"Aapki kundli mein {topic} ke house {house} ka lord {lord} house {placed} mein hai.")
    guidance = _DETAILS[target]
    stage = (a.get("career_context") or {}).get("stage")
    if target == "job_offer" and stage == "applying":
        guidance = ("An invitation to interview is progress. A written offer is a later step.",
                    "इंटरव्यू का बुलावा भी प्रगति है। लिखित प्रस्ताव उसके बाद का पड़ाव है।",
                    "Interview call bhi progress hai. Written offer uske baad ka step hai.")
    if target == "job_offer" and stage == "interviewing":
        guidance = ("At the end of the interview, ask when to expect a written decision.",
                    "इंटरव्यू के आखिर में पूछ लीजिए कि लिखित जवाब कब तक मिल सकता है।",
                    "Interview ke end mein pooch lijiye ki written decision kab tak mil sakta hai.")
    if target == "job_joining" and stage == "offer_received":
        guidance = ("Check whether that date depends on any remaining approvals.",
                    "देख लीजिए कि उस तारीख़ के लिए कोई मंज़ूरी अभी बाकी तो नहीं है।",
                    "Dekh lijiye ki us date ke liye koi approval abhi baaki toh nahi hai.")
    if target == "marriage" and decision.get("disposition") == "abstain":
        guidance = _MARRIAGE.get(placed, guidance)
    # The same reference and placement checks apply to both renderings.
    # Keep the full link available to the reviewer and on explicit requests.
    if question is not None and not _PLACEMENT.search(question):
        return guidance[lang]
    return link[lang] + " " + guidance[lang]
