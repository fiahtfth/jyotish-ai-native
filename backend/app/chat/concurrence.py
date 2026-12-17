"""Compare independently sourced symbolic themes at the interpretation layer."""
from dataclasses import dataclass
import json
import re

from ..reply_language import choose
from ..astro import numerology, palm_library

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


# These mappings describe approaches to a topic. They carry no event weight.
_CHART_RULES = {
    "career": (("Saturn", 10, 4), ("Mercury", 10, 3), ("Mars", 10, 1), ("Sun", 10, 1)),
    "education": (("Mercury", 5, 3), ("Saturn", 5, 4), ("Jupiter", 9, 7)),
    "relationship": (("Venus", 7, 2), ("Mercury", 7, 3), ("Saturn", 7, 4), ("Moon", 7, 6)),
    "finance": (("Saturn", 2, 4), ("Mercury", 2, 8), ("Saturn", 11, 4)),
    "property": (("Saturn", 4, 4), ("Mars", 4, 1)),
    "relocation": (("Mercury", 9, 5), ("Mercury", 12, 5), ("Saturn", 9, 4)),
    "business": (("Mercury", 7, 3), ("Mars", 10, 1), ("Saturn", 10, 4)),
    "direction": (("Mars", 1, 1), ("Mercury", 1, 3), ("Saturn", 1, 4), ("Moon", 1, 6), ("Jupiter", 1, 9)),
    "debt": (("Saturn", 6, 4), ("Mercury", 6, 8)),
}
_PALM_RULES = {
    1: (("fate_line", "head_line"), r"independent initiative|self.directed initiative|takes? (?:the )?initiative|स्वतंत्र पहल|khud pehal"),
    2: (("heart_line",), r"cooperative approach|seeks? mutual understanding|सहयोगी|milkar kaam"),
    3: (("heart_line", "head_line"), r"open communication|open expression|express\w* ideas clearly|खुला संवाद|khul kar baat"),
    4: (("head_line",), r"planning skills|plans? practical tasks carefully|योजना बनाने का कौशल|(?:practical|careful|methodical|structured|organised|organized) (?:approach to )?(?:planning|thinking)|व्यावहारिक योजना|योजनाबद्ध सोच|soch samajh kar planning"),
    5: (("head_line",), r"adaptability|adaptable thinking|adapts? easily|लचीली सोच|लचीलापन"),
    6: (("heart_line",), r"caring nature|care for others|दूसरों की देखभाल"),
    7: (("head_line",), r"reflective thinking|careful reflection|चिंतनशील|गहन विचार"),
    9: (("heart_line",), r"service to others|सेवा भाव|seva bhav"),
    8: (("head_line", "fate_line"), r"organisational skills|organizational skills|managing resources|प्रबंधन कौशल"),
}
_LABELS = {"chart": ("the birth chart", "कुंडली", "Kundali"),
           "palm": ("the saved palm observations", "सहेजी गई हस्तरेखा", "saved palm observations"),
           "numbers": ("the birth numbers", "जन्म अंक", "birth numbers")}


def for_profile(profile, facts, domain, *, include_palm=True, record=None, window=None) -> Comparison:
    rules = _CHART_RULES.get(domain)
    if not rules:
        return Comparison((), {})
    evidence = []
    scope = str(getattr(profile, "calc_fingerprint", "") or "")
    planets = (facts or {}).get("planets") or {}
    if getattr(profile, "birth_time_precision", "exact") == "exact":
        for planet, house, theme in rules:
            if planets.get(planet, {}).get("house") == house:
                evidence.append(Evidence("chart", f"D1.{planet}.house.{house}", theme))
    if include_palm and getattr(profile, "palm_enabled", True):
        data = palm_library.saved(profile) if record is None else palm_library.clean_record(record)
        sections = data.get("sections", {})
        for theme in dict.fromkeys(t for _, _, t in rules):
            fields, pattern = _PALM_RULES[theme]
            for key in (*fields, "minor_lines"):
                if re.search(r"(?<!\w)(?:" + pattern + r")(?!\w)", sections.get(key, ""), re.I):
                    evidence.append(Evidence("palm", f"palm.{key}", theme))
                    break
    try:
        dob = numerology.profile_birth(profile)
    except (AttributeError, TypeError, ValueError):
        pass
    else:
        for key, total in (("mulank", dob.day), ("bhagyank", numerology.digit_sum(dob.strftime("%Y%m%d")))):
            evidence.append(Evidence("numbers", key, numerology.reduce_number(total)["root"]))
        # One method per theme. Only use a name when both systems agree.
        try:
            roots = {v["root"] for v in numerology.name_numbers(getattr(profile, "display_name", "")).values()}
            if len(roots) == 1:
                evidence.append(Evidence("numbers", "name", roots.pop()))
        except (TypeError, ValueError):
            pass
        for digit, count in numerology.grid(dob.isoformat().replace("-", ""))["repeated"].items():
            if count >= 3:
                evidence.append(Evidence("numbers", "grid", digit))
        if window and window[0] <= window[1] and window[0].year == window[1].year:
            first, last = window
            scope_key = "day" if first == last else "month" if first.month == last.month else "year"
            evidence.append(Evidence("numbers", scope_key, numerology.cycles(dob, first)[scope_key]["root"]))
    grouped = {}
    for item in evidence:
        grouped.setdefault(item.theme, {}).setdefault(item.method, item)
    agreement = {theme: tuple(methods.values()) for theme, methods in grouped.items() if len(methods) >= 2}
    return Comparison(tuple(evidence), agreement, scope)


def _best(result, require_palm=False):
    matches = [items for items in result.agreement.values()
               if not require_palm or any(e.method == "palm" for e in items)]
    return max(matches, key=lambda rows: (len(rows), any(e.method == "chart" for e in rows)), default=())


def promotion_step(result, lang):
    items = _best(result)
    if not items:
        return ""
    steps = {
        1: ("Ask which project you could lead and how its results would count at your promotion review.",
            "पूछिए कि किस प्रोजेक्ट का नेतृत्व आपको मिल सकता है और पदोन्नति की समीक्षा में उसके नतीजे कैसे देखे जाएँगे।",
            "Poochhiye ki aap kaunsa project lead kar sakte hain aur promotion review mein uska result kaise dekha jayega."),
        3: ("Bring a specific example of a decision you influenced and ask how that fits the next role.",
            "ऐसा उदाहरण दीजिए जहाँ आपकी बात से कोई फ़ैसला बदला हो और पूछिए कि अगली भूमिका में इसकी क्या अहमियत है।",
            "Ek example dijiye jahan aapki baat se decision badla aur poochhiye ki next role mein ye kitna zaroori hai."),
        4: ("Document a process you improved and ask which results would justify a change in title.",
            "आपने जिस काम का तरीका सुधारा है उसका नतीजा दिखाकर पूछिए कि पद बदलने के लिए और क्या चाहिए।",
            "Aapne jo process sudhaara uska result dikhaiye aur poochhiye ki title change ke liye aur kya chahiye."),
    }
    return steps.get(items[0].theme, ("", "", ""))[lang]


def personal_detail(result, lang=0, *, require_palm=False):
    """Render an auditable symbolic connection even when provider prose is discarded."""
    from .forecast_reply import _HI_PLANETS

    if not result:
        return ""
    items = _best(result, require_palm)
    if not items:
        return ""
    labels = []
    for item in items:
        if item.method == "chart":
            _, planet, _, house = item.reference.split(".")
            labels.append((f"{planet} in house {house}", f"भाव {house} में {_HI_PLANETS[planet]}",
                           f"house {house} mein {planet}")[lang])
        elif item.method == "palm":
            labels.append({"palm.head_line": ("the palm’s head line", "हथेली की मस्तिष्क रेखा", "palm ki head line"),
                           "palm.heart_line": ("the palm’s heart line", "हथेली की हृदय रेखा", "palm ki heart line"),
                           "palm.minor_lines": ("the finer palm lines", "हथेली की सूक्ष्म रेखाएँ", "palm ki minor lines"),
                           "palm.fate_line": ("the palm’s fate line", "हथेली की भाग्य रेखा", "palm ki fate line")
                           }[item.reference][lang])
        else:
            key = ("मूलांक" if item.reference == "mulank" else "भाग्यांक") if lang == 1 else item.reference.title()
            if item.reference not in ("mulank", "bhagyank"):
                key = {"grid": ("Repeated digit", "दोहराया अंक"), "name": ("Name number", "नामांक"),
                       "day": ("Personal day", "व्यक्तिगत दिन"), "month": ("Personal month", "व्यक्तिगत माह"),
                       "year": ("Personal year", "व्यक्तिगत वर्ष")}[item.reference][int(lang == 1)]
            labels.append(f"{key} {item.theme}")
    joined = ", ".join(labels[:-1]) + (" and ", " और ", " aur ")[lang] + labels[-1]
    en, hi = numerology.THEMES[items[0].theme]
    emphasis = "all" if len(items) == 3 else "both"
    return (f"{joined[0].upper() + joined[1:]} {emphasis} highlight {en}.",
            f"{joined} में {hi} का साझा संकेत मिलता है।",
            f"{joined} mein {en} ka common theme dikhta hai.")[lang]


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
