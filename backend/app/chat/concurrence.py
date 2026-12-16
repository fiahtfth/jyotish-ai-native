"""Compare independently sourced symbolic themes at the interpretation layer."""
from dataclasses import dataclass
import json
import re

from ..reply_language import choose
from ..astro import numerology

@dataclass(frozen=True)
class Evidence:
    method: str
    reference: str
    theme: int


@dataclass(frozen=True)
class Comparison:
    evidence: tuple[Evidence, ...]
    agreement: dict[int, tuple[Evidence, ...]]
    scope: str = ""


# Reviewed mappings are intentionally narrow. Placement alone does not
# support a prediction, disability assessment, or a relationship judgment.
_CHART_RULES = {
    "career": (("Saturn", 10, 4), ("Mercury", 10, 3), ("Mars", 10, 1)),
    "education": (("Mercury", 5, 3), ("Saturn", 5, 4), ("Jupiter", 9, 7)),
    "relationship": (("Venus", 7, 2), ("Mercury", 7, 3), ("Saturn", 7, 4)),
}
_PALM_RULES = {
    "career": (("head_line", 4, r"practical planning|structured thinking|methodical thinking|व्यावहारिक योजना"),
               ("fate_line", 1, r"independent initiative|self.directed initiative|स्वतंत्र पहल")),
    "education": (("head_line", 4, r"practical planning|structured thinking|methodical thinking|व्यावहारिक योजना"),
                  ("head_line", 7, r"reflective thinking|careful reflection|चिंतनशील")),
    "relationship": (("heart_line", 2, r"cooperative approach|seeks mutual understanding|सहयोगी"),
                     ("heart_line", 3, r"open communication|open expression|खुला संवाद")),
}
_UNCERTAIN = re.compile(
    r"\b(?:no|not|never|without|unclear|unsure|unreliable|unknown|cannot|can.t|could|may|might|maybe|blur\w*|obscur\w*)\b|नहीं|अस्पष्ट|शायद",
    re.I,
)
_LABELS = {"chart": ("the birth chart", "कुंडली", "Kundali"),
           "palm": ("the saved palm observations", "सहेजी गई हस्तरेखा", "saved palm observations"),
           "numbers": ("the birth numbers", "जन्म अंक", "birth numbers")}


def for_profile(profile, facts, domain, *, include_palm=True) -> Comparison:
    if domain not in _CHART_RULES:
        return Comparison((), {})
    evidence = []
    scope = str(getattr(profile, "calc_fingerprint", "") or "")
    planets = (facts or {}).get("planets") or {}
    # D1 whole-sign facts retain their frame in every reference.
    for planet, house, theme in _CHART_RULES[domain]:
        if planets.get(planet, {}).get("house") == house:
            evidence.append(Evidence("chart", f"D1.{planet}.house.{house}", theme))
    if include_palm and getattr(profile, "palm_enabled", True):
        try:
            sections = json.loads(getattr(profile, "palm_analysis", "") or "{}").get("sections", {})
        except (AttributeError, TypeError, ValueError):
            sections = {}
        if isinstance(sections, dict):
            for key, theme, pattern in _PALM_RULES[domain]:
                observation = sections.get(key, "")
                if isinstance(observation, str) and not _UNCERTAIN.search(observation) and re.search(pattern, observation, re.I):
                    evidence.append(Evidence("palm", f"palm.{key}", theme))
    try:
        dob = numerology.profile_birth(profile)
        numbers = numerology.birth(dob, dob)
    except (AttributeError, TypeError, ValueError):
        numbers = {}
    for key in ("mulank", "bhagyank"):
        row = numbers.get(key)
        if row:
            evidence.append(Evidence("numbers", key, row["root"]))
    grouped = {}
    for item in evidence:
        grouped.setdefault(item.theme, {})[item.method] = item
    agreement = {theme: tuple(methods.values()) for theme, methods in grouped.items() if len(methods) >= 2}
    return Comparison(tuple(evidence), agreement, scope)


def prompt(result: Comparison) -> str:
    allowed = {numerology.THEMES[theme][0]: [item.method for item in rows]
               for theme, rows in result.agreement.items()}
    observed = {method: [numerology.THEMES[item.theme][0] for item in result.evidence if item.method == method]
                for method in _LABELS}
    return ("\nValidated symbolic themes by method " + json.dumps(observed)
            + "\nValidated symbolic overlaps " + json.dumps(allowed)
            + ". Mention shared themes only when listed here. Separate different emphases, and avoid inferring "
            "disagreement from missing evidence. Never infer timing or outcome from the comparison.")


def line(result: Comparison, *, include_timing=False, explain_limits=False) -> str:
    if result.agreement:
        theme, evidence = max(result.agreement.items(), key=lambda item: len(item[1]))
        en, hi = numerology.THEMES[theme]
        joined = ", ".join(choose(*_LABELS[item.method]) for item in evidence)
        text = choose(f"A shared symbolic theme across {joined} is {en}.",
                      f"{joined} में एक साझा प्रतीकात्मक विषय है · {hi}।",
                      f"{joined} mein ek shared symbolic theme hai · {en}.")
    else:
        evidence_by_method = {}
        for item in result.evidence:
            evidence_by_method.setdefault(item.method, item)
        if len(evidence_by_method) >= 2:
            themes = {method: numerology.THEMES[item.theme] for method, item in evidence_by_method.items()}
            en = ", ".join(f"{_LABELS[method][0]} points to {label[0]}" for method, label in themes.items())
            hi = ", ".join(f"{_LABELS[method][1]} में {label[1]}" for method, label in themes.items())
            hinglish = ", ".join(f"{_LABELS[method][2]} mein {label[0]}" for method, label in themes.items())
            text = choose(f"The available readings emphasize different themes · {en}.",
                          f"उपलब्ध पद्धतियों में अलग विषय उभरते हैं · {hi}।",
                          f"Available readings alag themes par zor deti hain · {hinglish}.")
        elif explain_limits:
            text = choose("This question has too little comparable evidence to identify a shared theme.",
                          "इस प्रश्न पर साझा विषय पहचानने के लिए पर्याप्त तुलनीय संकेत उपलब्ध नहीं हैं।",
                          "Is sawaal par shared theme pehchanne ke liye comparable evidence kam hai.")
        else:
            return ""
    if include_timing:
        text += " " + choose("Timing comes from the Kundali forecast.",
                             "समय का आकलन कुंडली के पूर्वानुमान से आता है।",
                             "Timing Kundali forecast se aati hai.")
    return text
