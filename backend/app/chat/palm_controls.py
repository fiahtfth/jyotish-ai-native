"""Palm capture routing and profile-scoped controls for saved observations."""

import re

from fastapi import HTTPException
from sqlalchemy import update

from .. import reply_language
from ..config import settings
from ..db import BirthProfile


_CAPTURE = re.compile(
    r"(?:"
    r"(?:(?:i (?:want|would like|need) to|can i|may i|could i|how (?:do|can) i|please) )?"
    r"(?:show(?: you)?|share(?: with you)?|send(?: you)?|upload|attach|take|scan)"
    r" (?:you )?(?:(?:a |the |my )?(?:photo(?:graph)?|picture|image|scan) (?:of )?)?"
    r"(?:my |a |the )?(?:left |right )?palm(?: (?:photo|picture|image|scan))?(?: (?:here|to you|with you))?"
    r"|(?:(?:can|could|would) you |please )?(?:read|scan|look at) my (?:left |right )?palm"
    r"|(?:palm (?:reading|scan|photo)|palmistry)"
    r"|(?:meri |apni )?(?:hatheli|hath|haath|palm)(?: ki)?(?: (?:photo|tasveer|scan))?"
    r" (?:dikhani|dikhana|bhejni|bhejna|upload karni|upload karna|scan karna)(?: hai)?"
    r"|(?:main |mujhe |mai )?(?:aapko )?(?:apni |meri )?(?:hatheli|haath|palm)(?: ki photo)?"
    r" (?:dikhana|dikhani|bhejna|bhejni|upload karna|upload karni)(?: (?:chahta hun|chahti hun|chahta hoon|chahti hoon|hai))?"
    r"|(?:मैं |मुझे |क्या मैं )?(?:आपको )?(?:अपनी |मेरी )?हथेली(?: की (?:फ़ोटो|फोटो|तस्वीर))?"
    r" (?:दिखाना|दिखानी|भेजना|भेजनी|दिखा सकता हूँ|दिखा सकती हूँ|भेज सकता हूँ|भेज सकती हूँ|अपलोड करना)"
    r"(?: (?:चाहता हूँ|चाहती हूँ|है))?"
    r"|(?:हस्तरेखा पठन|हथेली स्कैन)"
    r")[?.!। ]*"
)


def is_capture_request(text: str) -> bool:
    return bool(_CAPTURE.fullmatch(" ".join(text.casefold().split())))


def capture_available() -> bool:
    return (settings.LLM_PROVIDER == "gemini" and bool(settings.GEMINI_API_KEY)
            and settings.LLM_EXTERNAL_CONSENT)


def capture_reply(profile):
    meta = {"service": "palm_capture", "service_free": True}
    user = profile.user
    if user.ai_withdrawn_at is not None or not user.llm_consent:
        return reply_language.choose(
            "To share a palm photo, first enable AI processing under Privacy and data in the name menu.",
            "हथेली की तस्वीर भेजने के लिए नाम वाले मेनू में गोपनीयता और डेटा के तहत AI प्रोसेसिंग चालू करें।",
            "Palm photo bhejne ke liye name menu mein Privacy aur data ke andar AI processing on karein.",
        ), meta
    if not capture_available():
        return reply_language.choose(
            "Palm photo reading is temporarily unavailable. Please try again later.",
            "अभी हथेली की तस्वीर से रीडिंग उपलब्ध नहीं है। कृपया बाद में कोशिश करें।",
            "Palm photo reading abhi available nahi hai. Thodi der baad phir try karein.",
        ), meta
    meta["palm_capture_profile_id"] = profile.id
    return reply_language.choose(
        "Yes, you can show me your palm here. Tap Share palm photo to take or choose a full hand photo. You can add close-ups of the centre and little-finger edge of the same palm.",
        "हाँ, आप यहीं अपनी हथेली दिखा सकते हैं। हथेली की तस्वीर भेजें पर टैप करें और पूरे हाथ की तस्वीर लें या गैलरी से चुनें। उसी हथेली के बीच और छोटी उँगली के नीचे के किनारे की तस्वीरें भी जोड़ सकते हैं।",
        "Haan, aap yahin apni palm dikha sakte hain. Share palm photo par tap karein aur poore haath ki photo lein ya gallery se chunein. Usi palm ke centre aur little finger ke neeche ke edge ke close-ups bhi jod sakte hain.",
    ), meta


def status(profile):
    return {
        "has_palm": bool(profile.palm_analysis),
        "palm_enabled": bool(profile.palm_enabled),
        "palm_scan_used": bool(profile.palm_scan_used or profile.palm_analysis),
    }


def update_saved(db, profile, *, enabled=None, delete=False):
    table = BirthProfile
    values = {"palm_revision": table.palm_revision + 1}
    if delete:
        values.update(palm_analysis=None, palm_enabled=False)
    else:
        values["palm_enabled"] = enabled
    db.execute(update(table).where(table.id == profile.id).values(**values))
    db.commit()
    db.refresh(profile)
    return status(profile)


def reserve_completed_scan(db, profile, revision):
    # The conditional update also takes a write lock while billing and saving.
    table = BirthProfile
    changed = db.execute(update(table).where(table.id == profile.id, table.palm_revision == revision)
                         .values(palm_revision=table.palm_revision + 1, palm_scan_used=True))
    if not changed.rowcount:
        raise HTTPException(409, "The saved palm settings changed. Try the scan again.")
    db.refresh(profile)
