"""One explicit choice per chat turn, scoped to its request or streaming worker."""
from contextvars import ContextVar
from typing import Literal

Language = Literal["en", "hi", "hinglish"]
selected: ContextVar[Language | None] = ContextVar("reply_language", default=None)
_INSTRUCTIONS = {
    "en": "English only, in Latin script. Do not switch to Hindi or Hinglish.",
    "hi": "natural Hindi in Devanagari script. Use Hindi terms for planets and signs.",
    "hinglish": "conversational Hinglish in Roman script. Mix everyday Hindi and English, without Devanagari.",
}


def instruction():
    lang = selected.get()
    if lang:
        return ("\n\nThe user selected the reply language in Settings. Write in " + _INSTRUCTIONS[lang]
                + " Keep this selection regardless of the language of the question, history or examples.")
    return ""


def choose(en, hi, hinglish):
    return {"en": en, "hi": hi, "hinglish": hinglish}[selected.get() or "en"]
