"""Digit-sum numerology. Symbolic conventions only, never a forecast score."""
from collections import Counter
from datetime import date
import re
import unicodedata

CHALDEAN = {c: n for n, group in enumerate(
    ("AIJQY", "BKR", "CGLS", "DMT", "EHNX", "UVW", "OZ", "FP"), 1) for c in group}
PYTHAGOREAN = {chr(65 + n): n % 9 + 1 for n in range(26)}
LO_SHU = ((4, 9, 2), (3, 5, 7), (8, 1, 6))
MASTERS = (11, 22, 33)
DEBTS = (13, 14, 16, 19)
THEMES = {
    1: ("initiative", "पहल"), 2: ("cooperation", "सहयोग"), 3: ("expression", "अभिव्यक्ति"),
    4: ("structure", "व्यवस्था"), 5: ("adaptability", "लचीलापन"), 6: ("care", "देखभाल"),
    7: ("reflection", "मनन"), 8: ("organisation", "प्रबंधन"), 9: ("service", "सेवा"),
}


def digit_sum(value):
    return sum(map(int, str(value)))


def reduce_number(total: int) -> dict:
    if total <= 0:
        raise ValueError("Use a positive total.")
    steps = [total]
    while steps[-1] > 9:
        steps.append(digit_sum(steps[-1]))
    return {"total": total, "steps": steps, "root": steps[-1],
            "master": next((n for n in steps if n in MASTERS), None),
            "debt": next((n for n in steps if n in DEBTS), None)}


def letters(text):
    decomposed = unicodedata.normalize("NFD", text.strip())
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    if not re.fullmatch(r"[A-Za-z .’'\-]+", plain) or not re.search("[A-Za-z]", plain):
        raise ValueError("Use a Roman spelling with A–Z letters for name calculations.")
    return re.sub("[^A-Za-z]", "", plain).upper()


def name_numbers(text):
    name = letters(text)
    return {key: reduce_number(sum(table[c] for c in name))
            for key, table in (("chaldean", CHALDEAN), ("pythagorean", PYTHAGOREAN))}


def grid(digits):
    counts = Counter(int(d) for d in digits if int(d))
    return {"grid": [[str(n) * counts[n] for n in row] for row in LO_SHU],
            "missing": [n for n in range(1, 10) if n not in counts],
            "repeated": {n: counts[n] for n in sorted(counts) if counts[n] > 1}}


def cycles(dob, on):
    year = reduce_number(digit_sum(dob.day) + digit_sum(dob.month) + digit_sum(on.year))
    month = reduce_number(year["root"] + on.month)
    day = reduce_number(month["root"] + on.day)
    return {"year": year, "month": month, "day": day}


def birth(dob, on):
    digits = dob.isoformat().replace("-", "")
    return {"mulank": reduce_number(dob.day), "bhagyank": reduce_number(digit_sum(digits)),
            "cycles": cycles(dob, on), **grid(digits)}


def profile_birth(profile):
    return date(profile.year, profile.month, profile.day)


def alignment(number, base):
    return [k for k in ("mulank", "bhagyank") if number["root"] == base[k]["root"]]


def compare(a, b):
    left = {k: a[k]["root"] for k in ("mulank", "bhagyank")}
    right = {k: b[k]["root"] for k in left}
    return {"other": right,
            "matches": [[k, j] for k, x in left.items() for j, y in right.items() if x == y],
            "shared_missing": sorted(set(a["missing"]) & set(b["missing"])),
            "complementary": sorted(set(a["missing"]) ^ set(b["missing"]))}


def variants(text, base, target):
    """Try a single spelling edit. Never change a profile or rank people."""
    original = name_numbers(text)
    if original["chaldean"]["root"] == target:
        return []
    options = {}
    for i, c in enumerate(text):
        if not c.isascii() or not c.isalpha():
            continue
        candidates = []
        if i and text[i-1].lower() == c.lower():
            candidates.append(text[:i] + text[i+1:])
        elif (i + 1 == len(text) or text[i+1].lower() != c.lower()) and c.lower() in "aeioulmnrsht":
            candidates.append(text[:i+1] + (c if text.isupper() else c.lower()) + text[i+1:])
        for spelling in candidates:
            pair = name_numbers(spelling)
            if pair["chaldean"]["root"] == target:
                options[spelling] = {"spelling": spelling, **pair}
    return sorted(options.values(), key=lambda x: (not alignment(x["pythagorean"], base),
                                                  len(x["spelling"]), x["spelling"]))[:4]


def mobile(counts, base):
    # Digit frequencies suffice. Never require the ordered phone number.
    if len(counts) != 10 or any(n < 0 for n in counts) or not 7 <= sum(counts) <= 15:
        raise ValueError("Enter 7–15 mobile digits.")
    number = reduce_number(sum(i * n for i, n in enumerate(counts)))
    return {"number": number, "matches": alignment(number, base),
            "repeated": {i: n for i, n in enumerate(counts) if n > 1}}


def report(profile, on, *, name="", alternate="", business="", target=None, frequencies=None, partner=None):
    result = birth(profile_birth(profile), on)
    result["as_of"] = on.isoformat()
    display = name.strip() or (profile.display_name or "").strip()
    result["name"] = None
    if display:
        try:
            result["name"] = name_numbers(display)
        except ValueError:
            if name.strip():
                raise
        if result["name"]:
            result["target"] = target or result["bhagyank"]["root"]
            result["variants"] = variants(display, result, result["target"])
    for key, text in (("business", business), ("alternate", alternate)):
        if text.strip():
            pair = name_numbers(text)
            result[key] = {k: {**v, "matches": alignment(v, result)} for k, v in pair.items()}
    if frequencies is not None:
        result["mobile"] = mobile(frequencies, result)
    if partner:
        result["compatibility"] = compare(result, birth(profile_birth(partner), on))
    return result


LOOKUP = re.compile(
    r"(?:(?:please |what(?:'s| is| are) |show |tell me |calculate |give me |mera |meri |मेरा |मेरी )*"
    r"(?:my |me |a )?(?:numerology(?: (?:report|numbers|reading|chart))?|mulank|moolank|bhagyank|"
    r"(?:mulank|moolank) (?:and|&) bhagyank|मूलांक और भाग्यांक|life path(?: number)?|lo shu(?: grid)?|name number|chaldean name number|pythagorean name number|"
    r"personal (?:year|month|day)(?: number)?|master numbers?|karmic debt(?: numbers?)?|"
    r"मूलांक|भाग्यांक|अंक ज्योतिष|नामांक|लो शू ग्रिड)(?: kya hai| क्या है| बताओ| बताइए)?)[ ?.!।]*",
    re.I)
PHONE = re.compile(r"(?<!\d)\+?\d(?:[ ().-]*\d){6,14}(?!\d)")
PHONE_TOPIC = re.compile(r"mobile|phone|मोबाइल|फ़ोन|फोन", re.I)


YEAR_QUERY = re.compile(
    r"(?:what(?:'s| is) |calculate |show )?(?:my )?personal year(?: number)?(?: for| in)? ((?:19|20)\d\d)[?.! ]*",
    re.I)


def lookup(text):
    text = text.strip()
    return bool(LOOKUP.fullmatch(text) or YEAR_QUERY.fullmatch(text) or (PHONE_TOPIC.search(text) and PHONE.search(text)))


def answer(profile, on, text):
    from ..reply_language import choose
    if requested := YEAR_QUERY.fullmatch(text.strip()):
        year = int(requested[1])
        row = cycles(profile_birth(profile), date(year, 1, 1))["year"]
        en, hi = THEMES[row["root"]]
        return (choose("Personal year", "व्यक्तिगत वर्ष", "Personal year") + f" {year} · "
                + " → ".join(map(str, row["steps"])) + " · " + choose(en, hi, en))
    b = birth(profile_birth(profile), on)
    phone = PHONE.search(text)
    if phone:
        counts = Counter(int(c) for c in phone[0] if c.isdecimal())
        try:
            info = mobile([counts[i] for i in range(10)], b)
        except ValueError:
            return choose("Check the digits.", "अंक जाँचें।", "Digits check karein.")
        row = info["number"]
        en, hi = THEMES[row["root"]]
        path = " → ".join(map(str, row["steps"]))
        match = ", ".join(info["matches"]) or "—"
        return choose(f"Mobile total {path} · {en}. Matching birth roots · {match}.",
                      f"मोबाइल योग {path} · {hi}। समान अंक · {match}।",
                      f"Mobile ka total {path} · {en}. Matching ank · {match}.")
    labels = [choose("Mulank", "मूलांक", "Mulank"), choose("Bhagyank", "भाग्यांक", "Bhagyank")]
    rows = [b["mulank"], b["bhagyank"]]
    try:
        rows.extend(name_numbers(profile.display_name or "").values())
        labels.extend([choose("Chaldean", "कैल्डियन", "Chaldean"), choose("Pythagorean", "पाइथागोरियन", "Pythagorean")])
    except ValueError:
        pass
    lines = []
    for label, row in zip(labels, rows):
        en, hi = THEMES[row["root"]]
        lines.append(label + " · " + " → ".join(map(str, row["steps"])) + " · " + choose(en, hi, en))
    if len(rows) == 2:
        lines.append(choose("Enter a Roman spelling in Settings → Numerology for name numbers.",
                            "नामांक के लिए सेटिंग्स में अंक ज्योतिष खोलकर नाम अंग्रेज़ी में लिखें।",
                            "Name numbers ke liye Settings → Numerology mein Roman spelling likhein."))
    for key, title in [("master", choose("Master", "मास्टर", "Master")),
                       ("debt", choose("Karmic debt", "कर्म ऋण", "Karmic debt"))]:
        lines.append(title + " · " + (", ".join(map(str, sorted({r[key] for r in rows if r[key]}))) or "—"))
    lines.append(choose("Personal year / month / day", "व्यक्तिगत वर्ष / महीना / दिन", "Personal year / month / day")
                 + " · " + " / ".join(str(n["root"]) for n in b["cycles"].values()))
    lines.append("Lo Shu\n" + "\n".join("  |  ".join(v or "–" for v in row) for row in b["grid"]))
    lines.append(choose("Missing", "अनुपस्थित", "Missing") + " · " + (", ".join(map(str, b["missing"])) or "—"))
    lines.append(choose("Repeated", "दोहराए गए", "Repeated") + " · " +
                 (", ".join(f"{n} × {v}" for n,v in b["repeated"].items()) or "—"))
    lines.append(choose("These are symbolic themes, not measures of ability or predictions of events.",
                        "ये प्रतीकात्मक संकेत हैं। इनसे क्षमता या घटनाएँ तय नहीं होतीं।",
                        "Ye symbolic themes hain. Inse ability ya events tay nahi hote."))
    return "\n".join(lines)
