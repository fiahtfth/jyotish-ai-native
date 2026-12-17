"""Exact-key retrieval of reviewed book notes, with optional local source verification.

Line ranges refer to the pinned plain-text editions. Only the reviewed paraphrase
is supplied to a model. OCR, examples and unsupported claims stay out of prompts.
"""
from datetime import date
from pathlib import Path
from functools import lru_cache
from contextlib import closing
import json
import re
import sqlite3
from . import numerology as num

INDEX = Path(__file__).resolve().parents[2] / "data" / "numerology_books.db"
SOURCES = {
    "taylor": ("Numerology Made Plain", "numerologymadepl00tayl_0"),
    "luck": ("Everybody's Book of Luck", "55082"),
    "kabala": ("The Kabala of Numbers", "1911-sephariel-kabala-of-numbers"),
    "cosmic": ("Cosmic Symbolism", "70749"),
    "westcott": ("Numbers, Their Occult Power and Mystic Virtues", "numberstheiroccu1911west"),
    "philosophy": ("The Philosophy of Numbers", "philosophyofnumb00ball"),
    "wisdom": ("The Day of Wisdom", "dayofwisdomaccor00ball"),
    "success": ("How to Attain Success Through the Strength of Vibration", "howtoattainsucce00ball"),
    "householder": ("Four Basic Principles of Numerology", "fourbasicprincip00hous"),
}
# One edition per work. Search keys distinguish numerical symbolism from
# stray page numbers, sample birthdays and competing calculation conventions.
NOTES = [
    ("taylor",1388,1396,"r1", "One suggests originating a project. Initiative can leave little space for consultation."),
    ("taylor",1420,1429,"r2", "Two suggests gathering perspectives and helping people cooperate. Tact can turn into hesitation."),
    ("taylor",1441,1452,"r3", "Three suggests creative expression, especially communicating an idea in a form others enjoy."),
    ("taylor",1473,1481,"r4", "Four favours making a repeatable system and attending to details. Too much routine can restrict change."),
    ("taylor",1495,1507,"r5", "Five suggests learning through variety and new contacts. A useful question is how to finish what one starts."),
    ("taylor",1525,1536,"r6", "Six suggests taking responsibility for others. Consider the boundary between care and overcommitment."),
    ("taylor",1560,1567,"r7", "Seven suggests careful reflection before sharing a view. Others may read quietness as distance."),
    ("taylor",1601,1614,"r8", "Eight suggests organising people and resources to make an idea practical. Check whether drive becomes pressure."),
    ("taylor",1625,1658,"r9", "Nine connects expression with a wider community. Generosity works best with limits."),
    ("taylor",1681,1699,"m11", "Eleven is associated with inspiring others through an idea."),
    ("taylor",1710,1718,"m22", "Twenty-two connects a large vision with practical coordination."),
    ("luck",2997,3034,"birth", "The full date gives a single root. A birthday on its own is only one input."),
    ("luck",3054,3090,"pythagorean", "In the repeating alphabet, the next group restarts at one. The spelling can yield a different root from the birth date."),
    ("kabala",1220,1242,"compound chaldean", "Keep the letter table and original sum distinct from the reduced digit. Historical alphabets differ."),
    ("cosmic",3552,3569,"concurrence", "Some traditions already associate planets with numbers. Similar symbolic patterns are not independent evidence."),
    ("westcott",1691,1704,"relationship", "Two can stand for contrast as well as pairing. Different preferences need not be a conflict."),
    ("westcott",2291,2303,"education", "The tetrad has been linked to mathematical order. Use it only as a metaphor for organised study."),
    ("philosophy",545,566,"direction name", "Reading a name and a birth date side by side preserves distinct themes when the totals differ."),
    ("wisdom",1167,1176,"career", "Compare how a person expresses themselves now with what they hope to develop."),
    ("success",1668,1683,"correction", "An initial, a nickname and a full name represent different usages. Choose a spelling the person actually uses."),
    ("householder",614,623,"temperament", "This tradition relates name values to temperament. Treat that link as a question for the person to consider."),
    ("taylor",3784,3795,"business finance", "A business name and an individual's name can be examined separately. A numerical match cannot establish commercial success."),
    ("taylor",3999,4012,"compatibility", "Shared patterns can prompt discussion about home life. Avoid assumptions about marriage roles or changing a surname."),
    ("luck",3036,3052,"cycles", "A date can be compared to a personal root as a reflective exercise. It cannot establish an event date."),
    ("kabala",1772,1786,"grid", "In a three-by-three magic square the full arrangement balances to fifteen along each row, column and diagonal. A birth digit grid records presence and repetition in those positions."),
    ("taylor",475,480,"correction name", "One spelling can receive a different numerical interpretation from another spelling. This comparison can prompt reflection without changing a person's identity or recommending a legal name change."),
]
# Contemporary conventions and product rules are kept separate from book claims.
METHODS = {
    "m33": "Read 33 as a secondary theme of responsible guidance, with root 6.",
    "debt": "Traditional labels 13, 14, 16 and 19 are reflection prompts only. Never infer guilt, karma, danger or a need for remedies.",
    "grid": "The Lo Shu counts birth digits without zero. Missing digits are not deficits and repeats do not measure ability.",
    "mobile": "Compare the sum of the supplied digits with the birth roots. It cannot predict outcomes or make a number lucky.",
    "cycles": "Calendar cycles describe symbolic themes only. Never use them as a timing trigger.",
    "correction": "Spelling variants explore a chosen numerical target only. Never prescribe a name change.",
    "compatibility": "Compare shared roots and complementary digit sets. Do not calculate a relationship success percentage.",
    "compound": "Show the original total and every reduction step. Compound values with the same root can have different intermediate totals. Apply the stated mapping consistently.",
    "grid_repeat": "Repeated digits record a count. Reflect on the theme associated with that digit without assuming a stronger trait.",
    "grid_missing": "An empty cell records that a digit is absent from the date. Its theme can be discussed as a prompt rather than a personal deficiency.",
    "year": "Treat the personal year as a broad symbolic theme for a specified calendar year.",
    "month": "The personal month is interpreted for one specified month. Keep it within the chosen personal year.",
    "day": "The personal day is a daily reflection for the selected date. It cannot time or establish an event.",
    "business": "Show the results for the supplied spellings under each requested alphabet. Commercial factors such as availability, clarity and pronunciation have a separate role.",
    "name_pair": "Describe each spelling's result independently before comparing any shared roots. Similar totals imply neither an identity match nor a better business name.",

}


@lru_cache(maxsize=1)
def catalog():
    index = {}
    for note in NOTES:
        for key in note[3].split():
            index.setdefault(key, []).append(note)
    return index


def retrieve(keys, limit=6):
    """Return ranked book passages identified by source span, plus original method notes."""
    keys = tuple(dict.fromkeys(keys))
    hits = []
    seen = set()
    for key in keys:
        for book, start, end, _, note in catalog().get(key, []):
            span = (book, start, end)
            if span not in seen:
                seen.add(span)
                hits.append({"source": book, "lines": [start, end], "text": note})
        if key in METHODS:
            hits.append({"source": "method", "text": METHODS[key]})
        if len(hits) >= limit:
            break
    # Rank a companion reading by searching the archived text. Only admit
    # reviewed spans and never let retrieval introduce a different root.
    try:
        version = INDEX.stat().st_mtime_ns
    except OSError:
        return hits[:limit]
    if version:
        for topic in keys:
            if topic in QUERIES:
                related = related_note(INDEX, version, topic)
                if related and related not in hits:
                    hits.insert(min(3, len(hits)), related)
                break
    return hits[:limit]


def search_sources(terms, limit=5, index=None):
    """Find candidate OCR passages. No text from this search goes directly to a model."""
    index = index or INDEX
    words = re.findall(r"[a-zA-Z0-9]+", terms)[:10]
    if not words or not index.is_file():
        return []
    with closing(sqlite3.connect(index.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute("SELECT source, start, end, body FROM passages WHERE passages MATCH ? "
                          "ORDER BY rank LIMIT ?", (" AND ".join(words), min(max(limit, 1), 20))).fetchall()


QUERIES = {"career": "birth number express", "relationship": "marriage harmony",
           "education": "mathematical", "direction": "birth number",
           "finance": "business name", "business": "name vibration",
           "compatibility": "marriage harmony", "correction": "initial"}


@lru_cache(maxsize=64)
def related_note(index_path, version, topic):
    # Cache by file version, never by a user identifier.
    topics = {"relationship": {"relationship", "compatibility"},
              "finance": {"finance", "business"}, "business": {"business", "name"}}
    allowed = topics.get(topic, {topic})
    try:
        for source, first, last, _ in search_sources(QUERIES[topic], limit=20, index=index_path):
            for book, start, end, tags, text in NOTES:
                if (source == book and first <= end and last >= start
                        and allowed.intersection(tags.split())):
                    return {"source": book, "lines": [start, end], "text": text}
    except (OSError, sqlite3.Error):
        pass
    return None


def request_notes(fields, facts, limit=6):
    """Rank method notes for the requested calculation before general symbolism."""
    keys = []
    for key in fields:
        if key in {"year", "month", "day"}:
            keys.extend((key, "cycles"))
        elif key in {"business", "chaldean", "pythagorean", "compound", "mobile", "compatibility"}:
            keys.append(key)
        elif key == "grid":
            keys.append("grid")
            if facts.get("repeated"):
                keys.append("grid_repeat")
            if facts.get("missing"):
                keys.append("grid_missing")
        elif key == "variants":
            keys.append("correction")
        elif key == "master":
            keys.extend(f"m{n}" for n in facts.get("master", []))
        elif key == "debt":
            keys.append("debt")
    if len(facts.get("names", {})) > 1:
        keys.append("name_pair")
    for alias, row in facts.items():
        if alias in {"mulank", "bhagyank", "year", "month", "day"} and row.get("root"):
            keys.append("r" + str(row["root"]))
    for pair in facts.get("names", {}).values():
        for row in pair.values():
            keys.append("r" + str(row["root"]))
    return retrieve(keys, limit=limit)


# Reviewed paraphrases of the vocation section of Numerology Made Plain.
# Use one applicable root only. Keep example lives, occupational stereotypes
# and raw OCR out of model prompts. The source span must exist in the archive.
_WORK = {
    1: (3627, "inventor", "For one, explore the difference between originating a project and carrying someone else's plan."),
    2: (3641, "arbitrator", "For two, look for a concrete example of reconciling different interests at work."),
    3: (3655, "expression", "For three, explore how much room a role leaves for communicating original ideas."),
    4: (3655, "builder", "For four, look for work that combines technical skill with sustained follow-through."),
    5: (3669, "schedule", "For five, compare the freedom to set a schedule with the demands of routine work."),
    6: (3669, "educator", "For six, explore the mentoring and service responsibilities of the role."),
    7: (3683, "quality", "For seven, compare a specialist role focused on quality with one measured by volume."),
    8: (3697, "organizer", "For eight, consider who actually coordinates people and makes resource decisions."),
    9: (3697, "humanitarian", "For nine, explore how creative work could serve a wider community."),
}


@lru_cache(maxsize=32)
def _work_note(index, version, root):
    start, anchor, note = _WORK[root]
    try:
        with closing(sqlite3.connect(index.as_uri() + "?mode=ro", uri=True)) as db:
            hit = db.execute("SELECT 1 FROM passages WHERE passages MATCH ? "
                             "AND source = 'taylor' AND start = ? LIMIT 1", (anchor, start)).fetchone()
            return note if hit else ""
    except (sqlite3.Error, OSError):
        return ""


def work_note(root):
    try:
        return _work_note(INDEX, INDEX.stat().st_mtime_ns, root) if root in _WORK else ""
    except OSError:
        return ""


def context(profile, on, domain, palm=False, include_cycle=True, *, window=None):
    """Derived numbers only. No name, birth date, phone, photo or source titles."""
    try:
        dob = num.profile_birth(profile)
        b = num.birth(dob, on)
    except (AttributeError, TypeError, ValueError):
        return ""
    values = {k: b[k] for k in ("mulank", "bhagyank")}
    try:
        values.update(num.name_numbers(profile.display_name or ""))
    except ValueError:
        pass
    keys = ["r" + str(values[k]["root"]) for k in ("mulank", "bhagyank")]
    keys += [domain or "direction"]
    keys += ["m" + str(n["master"]) for n in values.values() if n["master"]]
    keys += ["concurrence", "name" if "chaldean" in values else "birth"]
    data = {k: n["steps"] for k, n in values.items()}
    # Scope the cycles to the resolved question. Never use today's month for an annual reading.
    if window:
        first, last = window
        if 0 <= last.year - first.year <= 1 and first <= last:
            years = [[yr, num.cycles(dob, date(yr, 1, 1))["year"]["root"]]
                     for yr in range(first.year, last.year + 1)]
            if len(years) == 1:
                data["calendar_year"] = years[0]
            else:
                data["calendar_years"] = years
            roots = [v for _, v in years]
            if first.replace(day=1) == last.replace(day=1):
                cycles = num.cycles(dob, first)
                data["personal_month"] = [first.strftime("%Y-%m"), cycles["month"]["root"]]
                roots.insert(0, cycles["month"]["root"])
                if first == last:
                    data["personal_day"] = [first.isoformat(), cycles["day"]["root"]]
                    roots.insert(0, cycles["day"]["root"])
            keys.extend(["cycles", *("r" + str(root) for root in roots)])
    elif include_cycle:
        data["calendar_year"] = [on.year, b["cycles"]["year"]["root"]]
        keys.extend(["cycles", "r" + str(b["cycles"]["year"]["root"])])
    if any(row["debt"] for row in values.values()):
        keys.append("debt")
    keys += ["r" + str(n["root"]) for n in values.values()]
    if "chaldean" in values:
        keys += ["chaldean", "pythagorean"]
    data["missing_digits"] = b["missing"]
    data["repeated_digits"] = b["repeated"]
    if domain in {"direction", "education", "career"}:
        keys.append("grid")
    data["reference_notes"] = [p["text"] for p in retrieve(keys, limit=10)]
    if domain in {"business", "career"}:
        if insight := work_note(b["bhagyank"]["root"]):
            data["bhagyank_work_reflection"] = insight
    return ("\nNUMEROLOGY (calculated symbolic context, each sequence ends in its root): "
            + json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            + "\nGive one integrated reading. Keep the Kundali verdict, dates and uncertainty fixed. "
            + ("Compare the supplied palm evidence and numerology with the chart. " if palm else
               "Compare numerology with the chart. No reliable palm data is supplied, so omit it. ")
            + "When relevant, name one specific shared tendency or tension in everyday language. "
            "Distinguish the sources. Do not claim agreement without evidence, count votes, change "
            "confidence, infer events from numbers or give citations. Do not infer missing values. "
            "Treat name values as the display spelling only. Use calendar cycles only within their labelled dates. "
            "Use the applicable reviewed note to connect a strength with a specific trade-off. Missing digits are never deficits. Skip symbolism for factual lookups.\n")


def report_notes(data):
    keys = ["r" + str(data[k]["root"]) for k in ("mulank", "bhagyank")]
    if data.get("name"):
        keys += ["r" + str(row["root"]) for row in data["name"].values()]
        keys += ["m" + str(row["master"]) for row in data["name"].values() if row["master"]]
        if any(row["debt"] for row in data["name"].values()):
            keys.append("debt")
    for key in ("mulank", "bhagyank"):
        if data[key]["master"]:
            keys.append("m" + str(data[key]["master"]))
        if data[key]["debt"]:
            keys.append("debt")
    for key in ("mobile", "business", "compatibility"):
        if key in data:
            keys.append(key)
    if data.get("mobile"):
        keys.append("r" + str(data["mobile"]["number"]["root"]))
    for option in ("business", "alternate"):
        if data.get(option):
            keys.extend("r" + str(row["root"]) for row in data[option].values())
    if data.get("name"):
        keys.append("correction")
    return [p["text"] for p in retrieve(keys + ["grid", "cycles"], limit=24)]


def comparison(profile, domain, reply):
    """Conservative fallback when a forecast omits both supporting methods.

    Match only explicit, non-negated tendencies already in the saved line reading.
    Never derive personality from a line's shape or infer confirmation of a date.
    """
    from .. import reply_language
    from . import palm_library
    fields = {"career": ("head_line", "fate_line"), "education": ("head_line",),
              "relationship": ("heart_line",)}.get(domain)
    sections = palm_library.saved(profile).get("sections")
    if not fields or not sections:
        return ""
    # This vocabulary is deliberately small. Unsupported descriptions are skipped.
    terms = {
        1: r"initiative|independen\w*|पहल|स्वतंत्रता",
        2: r"cooperation|cooperative|teamwork|सहयोग",
        3: r"expression|communication|अभिव्यक्ति|संवाद",
        4: r"planning|structure|structured|methodical|योजना|व्यवस्था",
        5: r"adaptability|adaptable|flexibility|लचीलापन",
        6: r"care|caring|responsibility|देखभाल|जिम्मेदारी",
        7: r"reflection|introspection|मनन|चिंतन",
        8: r"organisation|organization|management|प्रबंधन",
        9: r"service|सेवा",
    }
    def contains(text, pattern):
        return re.search(r"(?<!\w)(?:" + pattern + r")(?!\w)", text, re.I)

    def themes(text):
        if (not isinstance(text, str) or palm_library._UNCLEAR.search(text)
                or contains(text, r"no|not|never|without|lack\w*|little|poor|weak|isn't|doesn't|cannot|नहीं|कमी|नही|nahi")):
            return []
        return [k for k, pattern in terms.items() if contains(text, pattern)]

    palm = [n for field in fields for n in themes(sections.get(field))]
    if not palm:
        return ""
    dob = num.profile_birth(profile)
    roots = [num.reduce_number(dob.day)["root"],
             num.reduce_number(num.digit_sum(dob.isoformat().replace("-", "")))["root"]]
    shared = next((n for n in roots if n in palm), None)
    if shared and shared in themes(reply):
        en, hi = num.THEMES[shared]
        return reply_language.choose(
            f"The chart, palm reading and birth numbers all point to {en} as a theme. This does not establish timing.",
            f"कुंडली, हस्तरेखा और जन्म अंक तीनों में {hi} का संकेत है। इससे समय तय नहीं होता।",
            f"Kundali, palm aur birth numbers mein {en} ka sanket hai. Isse timing confirm nahi hoti.")
    if shared:
        en, hi = num.THEMES[shared]
        return reply_language.choose(
            f"The palm reading and birth numbers both suggest {en}. That overlap cannot confirm the event or its timing.",
            f"हस्तरेखा और जन्म अंक दोनों में {hi} का संकेत है। इससे घटना या समय की पुष्टि नहीं होती।",
            f"Palm reading aur birth numbers dono mein {en} ka sanket hai. Isse event ya timing confirm nahi hoti.")
    a, ah = num.THEMES[palm[0]]
    b, bh = num.THEMES[roots[0]]
    return reply_language.choose(
        f"The palm reading points to {a}, while the birth number highlights {b}. Neither establishes when or whether this happens.",
        f"हस्तरेखा में {ah} और मूलांक में {bh} का संकेत है। इनसे घटना या समय की पुष्टि नहीं होती।",
        f"Palm reading mein {a} aur Mulank mein {b} ka sanket hai. Isse event ya timing confirm nahi hoti.")
