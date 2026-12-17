"""Shared admission policy and reviewed, feature-specific palm tradition notes."""
import json
import re


_UNCLEAR = re.compile(
    r"\b(?:faint\w*|unclear|blurr?\w*|indistinct|obscur\w*|unreadable|invisible|unreliable|"
    r"unknown|unsure|uncertain|uncertainty|possibly|maybe|could|may|might|weak|poor|barely|"
    r"rarely|seldom|hard for|hardly|needs? to improve|not yet|still developing|"
    r"struggl\w*|difficult\w*|challeng\w*|inconsistent|conflict\w*|contradict\w*|absent|limited|"
    r"avoid\w*|unable|uncomfortable|trouble|dikkat|mushkil|kami|kamjor|pareshani|"
    r"no|not|never|without|little|lack\w*|cannot|can['’]t|\w+n['’]t|"
    r"(?:hard|difficult|impossible) to (?:trace|see|read|discern)|"
    r"dhundhl\w*|aspasht|nahi[n]?|shayad|kamzor)\b|"
    r"बाधा|संघर्ष|दिक्कत|कठिन|मुश्किल|परेशानी|अभाव|विरोध|अस्पष्ट|धुंधल|धुँधल|नही|फीक|शायद|कमज़?ोर|कमी|अनिश्चित", re.I)
SECTION_KEYS = ("heart_line", "head_line", "life_line", "fate_line", "minor_lines", "mounts", "summary")


def approved(sections, status=None):
    """Check the entire section before truncation. A summary may repeat a rejected claim."""
    if not isinstance(sections, dict) or status in ("failed", "rejected", "unusable", "poor"):
        return {}
    kept = {}
    for field in SECTION_KEYS:
        text = sections.get(field)
        if isinstance(text, str) and text.strip() and not _UNCLEAR.search(text):
            kept[field] = text.strip()[:400]
    if any(sections.get(k) and k not in kept for k in SECTION_KEYS) or status == "partial":
        kept.pop("summary", None)
    return kept


def observations(raw, views):
    """Admit only structured values for views actually supplied. Fail closed per line."""
    if not isinstance(raw, dict):
        return {}
    result = {}
    for key in SECTION_KEYS[:-1]:
        item = raw.get(key)
        if not isinstance(item, dict):
            continue
        seen = item.get("views")
        feature = item.get("feature")
        if (not isinstance(seen, list) or not seen or len(seen) > 3
                or not all(isinstance(v, str) and v in views for v in seen) or len(set(seen)) != len(seen)
                or not isinstance(feature, str) or not feature.strip() or len(feature) > 160
                or item.get("polarity") not in ("positive", "negative", "neutral", "mixed")
                or item.get("visibility") not in ("clear", "unclear", "hidden")
                or item.get("confidence") not in ("low", "medium", "high")
                or item.get("agreement") not in ("consistent", "conflicting", "single")):
            continue
        result[key] = {k: item[k] for k in ("feature", "visibility", "confidence", "polarity", "agreement")}
        result[key]["views"] = sorted(set(seen))
    return result


def photo_stats(data):
    from io import BytesIO
    from PIL import Image, ImageFilter, ImageStat
    with Image.open(BytesIO(data)) as src:
        gray = src.convert("L")
        gray.thumbnail((384, 384))
        if min(gray.size) < 4:
            return {"brightness": 0, "contrast": 0, "edge_contrast": 0}
        stats = ImageStat.Stat(gray)
        edges = gray.filter(ImageFilter.FIND_EDGES).crop((1, 1, gray.width-1, gray.height-1))
        return {"brightness": round(stats.mean[0], 1), "contrast": round(stats.stddev[0], 1),
                "edge_contrast": round(ImageStat.Stat(edges).stddev[0], 1)}


def preflight(views):
    """Cheap gross defects only. Never infer readability from a sharpness score alone."""
    stats, seen = {}, set()
    from hashlib import sha256
    for label, image in views.items():
        digest = sha256(image).digest()
        stats[label] = s = photo_stats(image)
        if digest in seen:
            return {}, (label, "duplicate")
        seen.add(digest)
        if s["brightness"] < 16 or s["brightness"] > 247 or s["contrast"] < 6:
            return {}, (label, "lighting")
        if s["edge_contrast"] < 2:
            return {}, (label, "focus")
    return stats, None


def prior_hands(raw):
    """At most one structured record per side. No old images, nested history or orphaned summaries."""
    try:
        data = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    previous = data.get("other_hand")
    return {x["hand"]: {k: v for k, v in x.items() if k != "other_hand"}
            for x in (previous, data) if isinstance(x, dict) and x.get("hand") in ("left", "right")
            and x.get("observations")}


def evidence_record(profile, record=None, hand=None):
    if not getattr(profile, "palm_enabled", True):
        return {}
    if record is None:
        raw = getattr(profile, "palm_analysis", None)
        try:
            record = prior_hands(raw).get(hand) if hand else json.loads(raw or "{}")
        except (ValueError, TypeError):
            return {}
    if not isinstance(record, dict) or not record.get("observations"):
        return {}
    return clean_record(record)


def repeatability(previous, current):
    """Compare same-hand recaptures without retaining old observations or images."""
    try:
        prior = json.loads(previous or "{}")
    except (TypeError, ValueError):
        return None
    if (not isinstance(prior, dict) or current.get("hand") not in ("left", "right")
            or prior.get("hand") != current["hand"]):
        return None
    old, new = [observations(r.get("observations"), ("full", "centre", "edge")) for r in (prior, current)]
    common = old.keys() & new.keys()
    if not common:
        return None
    clear = [k for k in common if old[k]["visibility"] == new[k]["visibility"] == "clear"]
    return {"comparable": len(common), "clear_both": len(clear),
            "same_polarity": sum(old[k]["polarity"] == new[k]["polarity"] for k in clear),
            "same_description": sum(old[k]["feature"].strip().casefold() ==
                                    new[k]["feature"].strip().casefold() for k in clear)}


def clean_record(record):
    if not isinstance(record, dict):
        return {}
    sections = approved(record.get("sections"), record.get("cv_status"))
    if "observations" in record:
        items = observations(record["observations"], ("full", "centre", "edge"))
        sections = {key: sections[key] for key, obs in items.items() if key in sections
                    and obs["polarity"] == "positive" and obs["confidence"] == "high"
                    and obs["visibility"] == "clear" and not _UNCLEAR.search(obs["feature"])
                    and obs["agreement"] == ("single" if len(obs["views"]) == 1 else "consistent")}
    if not sections:
        return {}
    metadata = {k: record[k] for k in ("hand", "analyzed_at", "cv_status") if isinstance(record.get(k), str)}
    return {**metadata, "sections": sections, "summary": sections.get("summary", "")}


def saved(profile):
    if not getattr(profile, "palm_enabled", True):
        return {}
    try:
        return clean_record(json.loads(getattr(profile, "palm_analysis", "") or "{}"))
    except (ValueError, TypeError):
        return {}


# Everybody's Book of Luck, Project Gutenberg 55082, indexed in number_library.
# Each entry is a symbolic paraphrase restricted to its recorded feature and topic.
_WORK = {"career", "education", "direction", "business"}
_RULES = (
    ("head_line", _WORK | {"relocation"}, 846, 847,
     r"branches? (?:early |off )?(?:away )?from (?:the )?life line|separates early from (?:the )?life line",
     "An early separation from the life line is associated with an independent approach."),
    ("head_line", _WORK | {"property", "finance", "debt"}, 848, 855,
     r"(?:firm|clearly defined) head line|head line (?:is|looks) firm|स्पष्ट मस्तिष्क रेखा",
     "A firm head line suggests a purposeful approach to a task."),
    ("head_line", _WORK, 848, 855, r"curv\w* towards? (?:the )?(?:mount of )?apollo",
     "A curve toward Apollo is associated with creative expression."),
    ("head_line", _WORK, 848, 855, r"(?:starts?|begins?|originates?) near (?:the )?mount (?:of )?jupiter",
     "A start near Jupiter is associated with taking the lead."),
    ("head_line", {"finance", "business", "career"}, 846, 855, r"curv\w* towards? (?:the )?(?:mount of )?saturn",
     "A curve toward Saturn is associated with a focus on practical resources."),
    ("heart_line", {"relationship", "direction"}, 869, 877,
     r"(?:starts?|begins?|rises?|originates?) (?:from )?between (?:saturn and jupiter|jupiter and saturn)",
     "A start between Saturn and Jupiter suggests weighing practical considerations in close relationships."),
    ("heart_line", {"relationship", "direction"}, 875, 883,
     r"(?:crosses|spans) (?:the )?(?:entire|whole) palm|crosses the palm entirely",
     "A heart line spanning the whole palm is associated with giving feelings a prominent role."),
    ("fate_line", _WORK | {"relocation"}, 911, 922,
     r"(?=.*\bfull[- ]length\b)(?=.*\b(?:central|centred|centered|middle)\b)",
     "A full-length central fate line is associated with determination in making decisions."),
)


def retrieve(sections, domain):
    clear = approved(sections)
    return [{"source": "luck", "edition": "55082", "lines": [start, end],
             "observation": key, "text": note}
            for key, topics, start, end, pattern, note in _RULES
            if domain in topics and key in clear and re.search(pattern, clear[key], re.I)]


def prompt_context(sections, domain):
    notes = retrieve(sections, domain)
    if not notes:
        return ""
    return "\nReviewed palm tradition notes (symbolic, conditional on the recorded line): " + " ".join(
        item["text"] for item in notes[:3])
