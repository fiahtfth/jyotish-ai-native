"""Reviewed palmistry paraphrases keyed to clear recorded observations."""
import re

# Everybody's Book of Luck, Project Gutenberg edition 55082. Line numbers
# follow the plain-text edition indexed by number_library.SOURCES.
_HEAD = (
    (846, 847, r"branches? (?:early )?(?:away )?from (?:the )?life line|separates early from (?:the )?life line",
     "An early separation of the head line from the life line is traditionally associated with an independent approach."),
    (848, 855, r"(?:firm|clearly defined) head line|head line (?:is|looks) firm",
     "A firm head line is traditionally associated with a purposeful approach. Treat this as a reflection prompt."),
)
_UNCERTAIN = re.compile(r"\b(?:unclear|unsure|blur\w*|cannot|may|might|not|poor|no)\b|अस्पष्ट|नहीं", re.I)


def retrieve(sections, domain):
    """Select only exact observation matches. Unclear scans contribute no notes."""
    if domain not in {"career", "education"} or not isinstance(sections, dict):
        return []
    text = sections.get("head_line")
    if not isinstance(text, str) or _UNCERTAIN.search(text):
        return []
    hits = []
    for start, end, pattern, note in _HEAD:
        if re.search(pattern, text, re.I):
            hits.append({"source": "luck", "edition": "55082", "lines": [start, end],
                         "observation": "head_line", "text": note})
    return hits


def prompt_context(sections, domain):
    notes = retrieve(sections, domain)
    if not notes:
        return ""
    return "\nReviewed palm tradition notes (symbolic, conditional on the recorded line): " + " ".join(
        item["text"] for item in notes)
