"""Reviewed, locally written distinctions for the existing book retriever.

Each entry was checked against the edition, page and indexed passage at
packaging time. Source IDs are work digests. No book text or paths are stored.
These notes can clarify an already resolved event, never change its timing.
"""
import re
from typing import NamedTuple


class Note(NamedTuple):
    domain: str
    events: tuple[str, ...]
    page: int
    edition: str
    source_id: str
    text: str


HOUSES = {'career': 10, 'relationship': 7, 'education': 4, 'relocation': 12, 'property': 4}
NOTES = {
    "offer": Note("career", ('job_offer',), 234,
        "2a7b62173fbfe9c2c3b9a246d3f5f2e11d7d8404b44d47fad0ce4618dc805574",
        "3e2819ddf33ea664304986228bafca1c7af4cbb514400c45c85b8c909cdff723",
        'Keep a written offer separate from starting work or travelling for the role. Discuss the '
        'offer stage only.'),
    "joining": Note("career", ('job_joining',), 169,
        "2a7b62173fbfe9c2c3b9a246d3f5f2e11d7d8404b44d47fad0ce4618dc805574",
        "3e2819ddf33ea664304986228bafca1c7af4cbb514400c45c85b8c909cdff723",
        'Use the actual start with the new employer as the milestone. Separate signing, travel and '
        'the first day at work.'),
    "career_stage": Note("career", ('job_change',), 66,
        "59463d55b9b4bfe3be52de67bcdceb4daff5e94169104a6d6141bcc46802d88f",
        "80688b3292408c73257c1a754a47feb86599028ddf9664aedc255739e4996350",
        'Use the stated stage of the job search. A move to a new employer, a first job and an '
        'internal change are distinct.'),
    "promotion": Note("career", ('promotion',), 259,
        "23a366c0b5f9894844dac371c17ce5948250dd26e024ed1f5402926870078ce0",
        "c98412dd57338454577f6072e6de26ed58b9495a49cee39e70eca1e8943a45ad",
        'Explain the existing career-house connection through the active period. Distinguish '
        'increased duties from a formal promotion.'),
    "marriage": Note("relationship", ('marriage', 'marriage_registration', 'wedding', 'engagement', 'meet_partner'), 50,
        "23a366c0b5f9894844dac371c17ce5948250dd26e024ed1f5402926870078ce0",
        "c98412dd57338454577f6072e6de26ed58b9495a49cee39e70eca1e8943a45ad",
        'Separate a general partnership theme from the named marriage milestone. Meeting, engagement, '
        'registration and the ceremony have different dates.'),
    "higher_studies": Note("education", ('admission',), 242,
        "10ead0e58c709df83d739935825ea6834f2d136d1bc83076df06087fbb88254d",
        "dccee25e59f30512a66da3ec113aeaddeb010f0a5a0e5f71dfe2c19b28f3d78a",
        'Admission, starting classes and travelling to study are separate events. Keep the study '
        'finding attached to the education question.'),
    "graduation": Note("education", ('graduation',), 260,
        "23a366c0b5f9894844dac371c17ce5948250dd26e024ed1f5402926870078ce0",
        "c98412dd57338454577f6072e6de26ed58b9495a49cee39e70eca1e8943a45ad",
        'A common period can cover completing a course and starting work. Keep the study milestone '
        'separate from employment.'),
    "relocation_stage": Note("relocation", ('foreign_settlement', 'foreign_travel'), 108,
        "59463d55b9b4bfe3be52de67bcdceb4daff5e94169104a6d6141bcc46802d88f",
        "80688b3292408c73257c1a754a47feb86599028ddf9664aedc255739e4996350",
        'Keep earning from overseas clients, living abroad and a permanent move separate. Refer only '
        'to the requested stage.'),
    "property_stage": Note("property", ('property_purchase',), 80,
        "1cafa828f34764ed5e85816882df2e8f0bc014c5c57ccdb27169416e117fd4db",
        "d1e49ac43dac0c4c5934aa14771777a1a0394b6d7b9942818fafaabe2179b955",
        'A change in home circumstances can mean a move without a purchase. Keep a purchase distinct '
        'from a change of residence.'),
    "examinations": Note("education", ('exam_pass',), 133,
        "ec6921f04ce7762a75f4f4a495c55ec39a800a889593ad977777c060363fdf73",
        "3e2819ddf33ea664304986228bafca1c7af4cbb514400c45c85b8c909cdff723",
        'Keep the study finding separate from an exam outcome. The examination, its result '
        'announcement and graduation can occur at different times.'),
}


def target(event_type, question):
    """Joining remains a new-employer start in the outcome registry."""
    if event_type == "job_change" and re.search(
            r"\bjoin(?:ing)?\b|start (?:my |a |the )?new job|जॉइन|ज्वाइन", question, re.I):
        return "job_joining"
    if event_type == "marriage":
        if re.search(r"register|registration|court marriage|legal marriage|पंजीकरण", question, re.I):
            return "marriage_registration"
        if re.search(r"wedding|ceremony|फेरे", question, re.I):
            return "wedding"
    return event_type


def reference(analysis):
    """Called only for a Parashari finding with evidence in this reading."""
    event = ((analysis.get("decision") or {}).get("event") or {}).get("event_type")
    name = (analysis.get("milestone") or {}).get("target") or event
    domain = analysis.get("domain")
    stability = analysis.get("sensitivity") or {}
    if (not event or analysis.get("background") or stability.get("assumed_precision") != "exact"
            or stability.get("verdict_stable") is not True
            or (analysis.get("classical") or {}).get("timing_sensitive") is not False):
        return None
    if name != event and (event, name) not in {
            ("marriage", "wedding"), ("marriage", "marriage_registration"), ("job_change", "job_joining")}:
        return None
    natal = analysis.get("book_conditions") or {}
    lord = (natal.get("lords") or {}).get(str(HOUSES.get(domain)))
    if lord not in ("Sun", "Moon", "Mercury", "Venus", "Mars", "Jupiter", "Saturn"):
        return None
    placed = (natal.get("houses") or {}).get(lord.lower())
    if type(placed) is not int or not 1 <= placed <= 12:
        return None
    for rule, note in NOTES.items():
        if note.domain == domain and name in note.events:
            return {"method": "parashari", "scope": "event", "rule": rule, "text": note.text,
                    "pdf_page": note.page,
                    "provenance": {"condition": rule, "school": "parashari", "event": name,
                                   "page": note.page, "edition": note.edition, "source_id": note.source_id,
                                   "timing_weight": 0, "exception_policy": "reviewed_only"}}
    return None
