"""Resolve explicit numerology questions without asking a model to calculate."""
from calendar import month_abbr, month_name
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
import re
import unicodedata

from ..astro import number_library, numerology as num
from ..reply_language import choose

_DATES = re.compile(r"(?<!\d)(?:\d{4}-\d{2}-\d{2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{4})(?!\d)")
_PHONES = re.compile(r"(?<!\d)(?:\+\s*)?\(?\d(?:[ \u00a0().-]*\d){6,}(?!\d)")
_PHONE_WORD = re.compile(r"\b(?:phone|mobile|cell(?:phone)?)\b|मोबाइल|फ़ोन|फोन", re.I)
_METHODS = re.compile(r"kund[al]?li|kundali|palm(?:istry)?|birth chart|कुंडली|हस्तरेखा|हथेली", re.I)
_INTERPRET = re.compile(r"\b(?:mean(?:ing)?|significance|interpret\w*|career|work|relationship|marriage|stud(?:y|ies)|suggest|lucky|align\w*)\b|मतलब|अर्थ|करियर|नौकरी|विवाह|शादी", re.I)
_FIELDS = {
    "mulank": r"m[ou]+lank|birth number|मूलांक",
    "bhagyank": r"bhagyaank|bhagyank|life path|destiny number|भाग्यांक",
    "chaldean": r"chaldean|कैल्डियन|चाल्डियन",
    "pythagorean": r"pythagorean|पाइथागोरियन|पायथागोरियन",
    "name": r"name numbers?|नामांक",
    "compound": r"compound numbers?|संयुक्त अंक",
    "grid": r"lo[ -]+shu(?: grid)?|लो शू(?: ग्रिड)?|missing (?:digits|numbers)|repeated (?:digits|numbers)|अनुपस्थित अंक|दोहराए गए अंक",
    "master": r"master numbers?|मास्टर अंक|मास्टर नंबर",
    "debt": r"karmic debt(?: numbers?)?|कर्म ऋण",
    "year": r"personal year|व्यक्तिगत वर्ष",
    "month": r"personal month|व्यक्तिगत महीना",
    "day": r"personal day|व्यक्तिगत दिन",
    "business": r"business names?|company names?|व्यवसाय का नाम|कंपनी का नाम",
    "variants": r"name corrections?|spelling (?:ideas|corrections?|suggestions?)|नाम सुधार|वर्तनी सुझाव",
    "compatibility": r"compatibility|अंक मिलान|अंक अनुकूलता",
    "report": r"numerology|ank jyotish|अंक ज्योतिष",
}
_FIELD_PATTERNS = {key: re.compile(r"(?<!\w)(?:" + pattern + r")(?!\w)", re.I)
                   for key, pattern in _FIELDS.items()}
_NUM_FIELDS = {"mulank", "bhagyank", "chaldean", "pythagorean", "name", "grid", "master", "debt", "year", "month", "day", "report", "compound"}
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_MONTHS = {name.casefold(): i for i in range(1, 13) for name in (month_name[i], month_abbr[i])}
_HINDI_MONTHS = ("जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर")
_MONTHS.update({name: i for i, name in enumerate(_HINDI_MONTHS, 1)})
_MONTH_AND_YEAR = re.compile(
    r"(?<!\w)(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\s+((?:19|20)\d{2})(?!\d)", re.I)
_ISO_MONTH = re.compile(r"(?<!\d)((?:19|20)\d{2})-(\d{2})(?![-\d])")
_QUOTES = re.compile(r'"([^"\n]{1,100})"|“([^”\n]{1,100})”|‘([^’\n]{1,100})’')
_COMPARATIVE = re.compile(r"\b(?:compare|comparison|versus|vs\.?|between|both|alternatives|तुलना)\b|की तुलना", re.I)
_NAME = r"[A-Za-z][A-Za-z .'’\-]{0,99}?"
_NAME_PAIR = re.compile(
    rf"\b(?:names?|between)\s+(?P<a>{_NAME})\s+(?:and|or|versus|vs\.?|ya)\s+"
    rf"(?P<b>{_NAME})(?=\s+(?:using|under|in|for|with|according)\b|[.!?;,:]|$)", re.I)
_NAMED = re.compile(rf"(?:\b(?:names?|for)\b\s*[:=]\s*|\b(?:name|named)\b\s+)"
                    rf"(?P<a>{_NAME})(?=\s+(?:using|under|in|for|with|according)\b|[!?;,:]|\.$|$)", re.I)
_STOP_NAME = {"is", "numerology", "number", "numbers", "analysis", "both", "mean", "means", "does", "suggest", "should", "my"}

@dataclass(frozen=True)
class NumberRequest:
    safe_text: str
    route: str = "ordinary"
    fields: tuple[str, ...] = ()
    names: tuple[str, ...] = field(default=(), repr=False)
    dates: tuple[date, ...] = field(default=(), repr=False)
    frequencies: tuple[tuple[int, ...], ...] = field(default=(), repr=False)
    year: int | None = None
    target: int | None = None
    problem: str = ""
    combined: bool = False

    @property
    def free(self) -> bool:
        return self.route in {"lookup", "compare", "clarification"} or (
            self.route == "interpretation" and not self.combined)


@dataclass(frozen=True)
class NumberAnswer:
    text: str
    facts: dict
    free: bool


def _parse_date(token):
    for separator in "-/.":
        if separator not in token:
            continue
        a, b, c = token.split(separator)
        try:
            if len(a) == 4:
                return date(int(a), int(b), int(c))
            if int(a) > 12 or a == b:
                return date(int(c), int(b), int(a))
            if int(b) > 12:
                return date(int(c), int(a), int(b))
        except ValueError:
            return None
    return None


def _phone_matches(text):
    """Preserve visibly formatted dates and redact even invalid long candidates."""
    formatted = _DATES.sub(lambda m: " " * len(m[0]), text)
    return list(_PHONES.finditer(formatted))


def redact(text):
    result = text
    for match in reversed(_phone_matches(text)):
        start, end = match.span()
        result = result[:start] + "[private number]" + result[end:]
    return result


def _counts(token):
    digits = Counter(int(c) for c in token if c.isdecimal())
    return tuple(digits[i] for i in range(10))


def _names(text):
    quoted = tuple(next(s for s in m.groups() if s is not None).strip() for m in _QUOTES.finditer(text))
    if quoted:
        return quoted
    pair = _NAME_PAIR.search(text)
    if pair:
        return pair["a"].strip(), pair["b"].strip()
    direct = re.fullmatch(rf"compare\s+({_NAME})\s+(?:and|or|versus|vs\.?)\s+({_NAME})\s+(?:using|in|with)\s+(?:chaldean|pythagorean)(?: numerology)?[.?!]?", text, re.I)
    if direct:
        return tuple(value.strip() for value in direct.groups())
    one = _NAMED.search(text)
    if one and not set(re.findall(r"[a-z]+", one["a"].casefold())) & _STOP_NAME:
        return (one["a"].strip(),)
    return ()


def classify(text: str) -> NumberRequest:
    normalized = unicodedata.normalize("NFKC", text)
    fields = tuple(key for key, pattern in _FIELD_PATTERNS.items() if pattern.search(normalized))
    phones = _phone_matches(normalized)
    safe_text = redact(normalized) if phones else text
    phone_topic = bool(_PHONE_WORD.search(normalized) or (phones and re.search(r"lucky|शुभ", normalized, re.I)))
    if phone_topic:
        fields = (*fields, "mobile")
    numeric_compatibility = ("compatibility" in fields
                             and bool(re.search(r"\b(?:number|digit|root)\b|अंक", normalized, re.I)))
    if not fields or (not set(fields) & _NUM_FIELDS and not phone_topic and "business" not in fields
                      and "variants" not in fields and not numeric_compatibility):
        return NumberRequest(safe_text)
    if "business" in fields and not set(fields) & (_NUM_FIELDS | {"mobile", "variants"}):
        if not _COMPARATIVE.search(normalized) and not re.search(r"\b(?:calculate|total|number)\b|अंक", normalized, re.I):
            return NumberRequest(safe_text)
    selected = tuple(k for k in fields if k != "report") or ("report",)
    if _METHODS.search(normalized) and not ({"mobile", "business", "variants"} & set(selected)):
        return NumberRequest(safe_text, "interpretation", selected, combined=True)
    names = _names(normalized) if set(selected) & {"business", "name", "chaldean", "pythagorean", "variants", "compound"} else ()
    dates = tuple(_parse_date(m[0]) for m in _DATES.finditer(normalized)) if set(selected) & {
        "year", "month", "day", "compatibility"} else ()
    if not dates and "month" in selected and "day" not in selected:
        named_month = _MONTH_AND_YEAR.search(normalized)
        iso_month = _ISO_MONTH.search(normalized)
        if named_month:
            dates = (date(int(named_month[2]), _MONTHS[named_month[1].casefold()], 1),)
        elif iso_month and 1 <= int(iso_month[2]) <= 12:
            dates = (date(int(iso_month[1]), int(iso_month[2]), 1),)
    if dates and (None in dates or len(dates) > (2 if "compatibility" in selected else 1)):
        return NumberRequest(safe_text, "clarification", selected, problem="date")
    if phones and phone_topic and any("+" in m[0] for m in phones):
        return NumberRequest(safe_text, "clarification", selected, problem="country")
    if phone_topic and not phones:
        return NumberRequest(safe_text, "clarification", selected, problem="phone")
    if "compatibility" in selected and not dates:
        return NumberRequest(safe_text, "clarification", selected, problem="partner")
    if ("business" in selected and not names) or (_COMPARATIVE.search(normalized)
            and set(selected) & {"business", "chaldean", "pythagorean", "name", "mobile"}
            and len(names) + len(phones) < 2):
        return NumberRequest(safe_text, "clarification", selected, problem="comparison" if _COMPARATIVE.search(normalized) else "spelling")
    year_match = _YEAR.search(normalized) if set(selected) & {"year", "month", "day"} and not dates else None
    if year_match and set(selected) & {"month", "day"}:
        return NumberRequest(safe_text, "clarification", selected, problem="date")
    target_match = re.search(r"(?:target|लक्ष्य)\s*([1-9])(?!\d)", normalized, re.I) if "variants" in selected else None
    frequencies = tuple(_counts(m[0]) for m in phones) if phone_topic else ()
    route = "compare" if len(names) + len(frequencies) > 1 or "compatibility" in selected else "lookup"
    if _INTERPRET.search(normalized) and "grid" in selected and re.search(r"career|work|relationship|study|करियर|नौकरी|शादी|पढ़ाई", normalized, re.I):
        route = "interpretation"
    return NumberRequest(safe_text, route, selected, names, dates, frequencies,
                         int(year_match[0]) if year_match else None, int(target_match[1]) if target_match else None)


def _clarify(problem):
    prompts = {
        "date": ("Use an unambiguous date such as 2027-04-15.", "2027-04-15 जैसे स्पष्ट प्रारूप में तारीख दें।", "Date 2027-04-15 jaise clear format mein likhein."),
        "country": ("Enter local mobile digits without a country code.", "देश कोड के बिना स्थानीय मोबाइल अंक दें।", "Country code ke bina local mobile digits dein."),
        "phone": ("Use the Numerology calculator for mobile numbers, or supply the 7–15 local digits.", "मोबाइल के लिए अंक ज्योतिष कैलकुलेटर खोलें या 7–15 स्थानीय अंक दें।", "Numerology calculator use karein ya 7–15 local digits dein."),
        "comparison": ('Provide both spellings in quotes, or both local mobile numbers.', "दोनों वर्तनियाँ उद्धरण चिह्नों में या दोनों स्थानीय मोबाइल नंबर दें।", "Dono spellings quotes mein ya dono local mobile numbers dein."),
        "spelling": ('Provide the Roman spelling in quotes, for example "ARYA".', 'नाम की अंग्रेज़ी वर्तनी उद्धरण चिह्नों में दें, जैसे "ARYA"।', 'Roman spelling quotes mein dein, jaise "ARYA".'),
        "partner": ("Select both permitted profiles in the Numerology calculator to compare them.", "अंक ज्योतिष कैलकुलेटर में दोनों अनुमत प्रोफ़ाइल चुनें।", "Comparison ke liye calculator mein dono permitted profiles chunein."),
    }
    return NumberAnswer(choose(*prompts[problem]), {}, True)


def _format(label, row):
    en, hi = num.THEMES[row["root"]]
    return f'{label} · {" → ".join(map(str, row["steps"]))} · {choose(en, hi, en)}'


def _grid_lines(base):
    return ["Lo Shu", *("  |  ".join(v or "–" for v in row) for row in base["grid"]),
            choose("Missing", "अनुपस्थित", "Missing") + " · " + (", ".join(map(str, base["missing"])) or "—"),
            choose("Repeated", "दोहराए गए", "Repeated") + " · " +
            (", ".join(f"{n} × {v}" for n, v in base["repeated"].items()) or "—")]


def resolve(request: NumberRequest, profile, on: date) -> NumberAnswer:
    if request.problem:
        return _clarify(request.problem)
    if request.route == "ordinary":
        return NumberAnswer("", {}, False)
    fields = set(request.fields)
    if request.dates and "compatibility" not in fields:
        on = request.dates[0]
    elif request.year:
        if fields & {"month", "day"} and on.year != request.year:
            return _clarify("date")
        on = on.replace(year=request.year, month=1, day=1)
    base = num.birth(num.profile_birth(profile), on)
    report = "report" in fields
    result, lines = {}, []
    labels = {"mulank": choose("Mulank", "मूलांक", "Mulank"), "bhagyank": choose("Bhagyank", "भाग्यांक", "Bhagyank"),
              "chaldean": choose("Chaldean", "कैल्डियन", "Chaldean"), "pythagorean": choose("Pythagorean", "पाइथागोरियन", "Pythagorean")}
    for field_name in ("mulank", "bhagyank"):
        if report or field_name in fields:
            result[field_name] = base[field_name]
            lines.append(_format(labels[field_name], base[field_name]))
    if report or fields & {"chaldean", "pythagorean", "name", "business", "compound", "variants"}:
        names = request.names or (getattr(profile, "display_name", "") or "",)
        schemes = fields & {"chaldean", "pythagorean"} or {"chaldean", "pythagorean"}
        for index, name in enumerate(names, 1):
            try:
                pair = num.name_numbers(name)
            except ValueError:
                if report and not request.names:
                    break
                return _clarify("spelling")
            if len(names) > 1 or request.names:
                lines.append(num.letters(name) if not request.names else name.strip())
            result.setdefault("names", {})[index] = {scheme: pair[scheme] for scheme in sorted(schemes)}
            for scheme in sorted(schemes):
                lines.append(_format(labels[scheme], pair[scheme]))
            if "variants" in fields:
                target = request.target or base["bhagyank"]["root"]
                variants = num.variants(name, base, target)
                result.setdefault("variants", {})[index] = {n: variant["chaldean"] for n, variant in enumerate(variants, 1)}
                if variants:
                    lines.extend(f'{variant["spelling"]} · {variant["chaldean"]["total"]} → {target}' for variant in variants)
                else:
                    lines.append(choose("No one-letter suggestion is needed or available for this target.", "इस लक्ष्य के लिए एक अक्षर का सुझाव आवश्यक या उपलब्ध नहीं है।", "Is target ke liye single-letter suggestion zaroori ya available nahi hai."))
    for key, labels_for_key in (("year", ("Personal year", "व्यक्तिगत वर्ष", "Personal year")),
                                ("month", ("Personal month", "व्यक्तिगत महीना", "Personal month")),
                                ("day", ("Personal day", "व्यक्तिगत दिन", "Personal day"))):
        if report or key in fields:
            cycle_date = str(on.year) if key == "year" else (on.strftime("%Y-%m") if key == "month" else on.isoformat())
            row = base["cycles"][key]
            result[key] = {"date": cycle_date, **row}
            lines.append(_format(f"{choose(*labels_for_key)} {cycle_date}", row))
    if report or "grid" in fields:
        result.update({key: base[key] for key in ("grid", "missing", "repeated")})
        lines.extend(_grid_lines(base))
        if request.route == "interpretation" and base["repeated"]:
            ranked = sorted(base["repeated"], key=lambda n: (-base["repeated"][n], n))[:3]
            en = ", ".join(f"{n} ({num.THEMES[n][0]})" for n in ranked)
            hi = ", ".join(f"{n} ({num.THEMES[n][1]})" for n in ranked)
            lines.append(choose(
                f"Repeated digits to reflect on · {en}. Missing digits carry no assessment of ability.",
                f"इन दोहराए गए अंकों पर विचार करें · {hi}। अनुपस्थित अंक क्षमता का आकलन नहीं करते।",
                f"Repeated digits for reflection · {en}. Missing digits se ability ka pata nahi chalta."))

    if request.frequencies:
        for index, counts in enumerate(request.frequencies, 1):
            try:
                value = num.mobile(counts, base)
            except ValueError:
                return _clarify("phone")
            prefix = choose("Mobile total", "मोबाइल योग", "Mobile total")
            label = f"{prefix} {index}" if len(request.frequencies) > 1 else prefix
            result.setdefault("mobile", {})[index] = value
            lines.append(_format(label, value["number"]))
    if "compatibility" in fields:
        if not request.dates:
            return _clarify("partner")
        first, second = (base, num.birth(request.dates[0], on)) if len(request.dates) == 1 else (
            num.birth(request.dates[0], on), num.birth(request.dates[1], on))
        value = num.compare(first, second)
        result["compatibility"] = value
        for tag, row in enumerate((first, second), 1):
            lines.append(f'{choose("Profile", "प्रोफ़ाइल", "Profile")} {tag} · {labels["mulank"]} {row["mulank"]["root"]} · {labels["bhagyank"]} {row["bhagyank"]["root"]}')
        shared = ", ".join(map(str, value["shared_missing"])) or "—"
        lines.append(f'{choose("Missing in both grids", "दोनों ग्रिड में अनुपस्थित", "Dono grids mein missing")} · {shared}')
    for flag, label in (("master", choose("Master", "मास्टर", "Master")), ("debt", choose("Karmic debt", "कर्म ऋण", "Karmic debt"))):
        if report or flag in fields:
            rows = [base["mulank"], base["bhagyank"]]
            try:
                rows += list(num.name_numbers(getattr(profile, "display_name", "") or "").values())
            except ValueError:
                pass
            flags = sorted({row[flag] for row in rows if row[flag] is not None})
            result[flag] = flags
            lines.append(f'{label} · {", ".join(map(str, flags)) or "—"}')
    if report and re.search(r"\bdetailed\b|विस्तृत", request.safe_text, re.I):
        birth_root, path = base["mulank"]["root"], base["bhagyank"]["root"]
        cycle = base["cycles"]["year"]["root"]
        focus = num.THEMES[cycle]
        theme = num.THEMES[birth_root]
        goal = num.THEMES[path]
        lines.append(choose(
            f"Your day number highlights {theme[0]}, while the life path theme is {goal[0]}. "
            f"For {on.year}, use the personal year theme of {focus[0]} to choose one practical goal. "
            f"Where would applying {theme[0]} help you take a first step?",
            f"मूलांक का संकेत {theme[1]} और भाग्यांक का संकेत {goal[1]} है। "
            f"{on.year} के व्यक्तिगत वर्ष की थीम {focus[1]} है। इससे जुड़ा एक छोटा लक्ष्य चुनें। "
            f"पहले कदम में {theme[1]} कहाँ उपयोगी हो सकता है?",
            f"Mulank ka theme {theme[0]} hai aur Bhagyank ka {goal[0]}. "
            f"{on.year} mein personal year ka focus {focus[0]} hai. Isse juda ek chhota goal chunein."))
        if choose(True, False, False):
            notes = number_library.request_notes(("mulank", "bhagyank", "year"), result, limit=4)
            lines.extend(n["text"] for n in notes if n["source"] != "method")
    if not report and choose(True, False, False):
        notes = number_library.request_notes(request.fields, result, limit=3)
        reviewed = next((note["text"] for note in notes if note["source"] != "method"), "")
        if reviewed:
            lines.append(reviewed)
    lines.append(choose("These are traditional symbolic themes for reflection.",
                        "ये आत्मचिंतन के लिए पारंपरिक प्रतीकात्मक संकेत हैं।",
                        "Ye reflection ke liye traditional symbolic themes hain."))
    return NumberAnswer("\n".join(lines), result, request.free)
