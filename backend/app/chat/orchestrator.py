"""Conversation orchestrator.

Past-event checks and birth-time refinement are optional parts of a reading.
"""
from dataclasses import asdict, dataclass, replace
import inspect
import json
import logging
import re
import time
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from ..astro import number_library, numerology, palm_library
from ..astro import book_library, forecast_log, event_topics, career_events, classical, calibration, core, inspection, panchang, pillars, precision, preregistration, prediction, registry, report, sensitivity, transits, verify, vimshottari
from ..astro.constants import DOMAINS, DOMAIN_REMEDIES, SIGN_NAMES
from ..astro import reading_evidence
from .. import geo, moonmode, reply_language
from . import concurrence, number_requests, palm_controls
from . import book_detail, forecast_reply, pillar_timing, quality
from ..config import settings
from ..policy import TERMS_VERSION
from ..astro.engine import BirthInput, birth_fingerprint, engine, _ymd
from ..astro.settings import CalcSettings
from ..db import (
    BirthProfile, CalibrationEvent, Conversation, Message, PredictionRecord, UserMilestone,
    _utcnow,
)
from ..llm import decider, providers
from . import career, circumstances, language, memory, retrospective, safety, services, reading_intent, reading_text
from . import context as dkp_context

log = logging.getLogger(__name__)

RECTIFY_STATES = ("rectify", "rectify_collect", "rectify_domain", "rectify_confirm")


# ------------------------------------------------------------------ helpers

def birth_input(profile: BirthProfile) -> BirthInput:
    try:
        calc = CalcSettings.from_preset(profile.calc_preset or "default")
    except ValueError:
        calc = CalcSettings()
    return BirthInput(
        name=profile.display_name or "", year=profile.year, month=profile.month,
        day=profile.day, hour=profile.hour, minute=profile.minute,
        second=profile.second or 0, lat=profile.latitude, lon=profile.longitude,
        tz_offset=profile.utc_offset_hours, place_label=profile.place_name,
        birth_time_precision=profile.birth_time_precision, settings=calc,
    )


def _subject(profile: BirthProfile) -> str | None:
    """None when the chart is the account owner's own ("you"), otherwise the
    family member's name — used to word calibration questions and messages."""
    if (profile.relation or "self") == "self":
        return None
    return (profile.display_name or "").strip() or "this person"


def _words(profile: BirthProfile) -> dict:
    return calibration.subject_words(_subject(profile))


def _is_other(profile: BirthProfile) -> bool:
    return _subject(profile) is not None


def _context_prefix(profile: BirthProfile) -> str:
    """Extra LLM context when the chart belongs to someone other than the user."""
    if not _is_other(profile):
        return ""
    return (f"This chart belongs to {_subject(profile)} (the user's {profile.relation}), "
            f"not to the user. Address the user as 'you' and refer to {_subject(profile)} "
            "in the third person. ")


def _external_ok(profile: BirthProfile) -> bool:
    """External AI is included after accepting the current service terms, unless the user
    withdrew consent for AI processing (then replies are computed-only)."""
    user = profile.user
    return bool(user is not None and user.terms_version == TERMS_VERSION and user.ai_withdrawn_at is None)


def is_minor(profile: BirthProfile, today: date | None = None) -> bool:
    age = dkp_context.age_on(profile, today or _utcnow().date())
    return age is not None and age < 18


def residence_birth(profile: BirthProfile, birth=None) -> BirthInput:
    """BirthInput with the current residence as the place (for panchang and 'today'); the birthplace
    when no residence is set. Never used for the chart itself."""
    b = birth or birth_input(profile)
    if (getattr(profile, "residence_lat", None) is None or getattr(profile, "residence_lon", None) is None
            or not getattr(profile, "residence_name", None)):
        return b
    now = _utcnow()
    tz = geo.historical_utc_offset(profile.residence_lat, profile.residence_lon,
                                   now + timedelta(hours=b.tz_offset), b.tz_offset)
    return replace(b, lat=profile.residence_lat, lon=profile.residence_lon, tz_offset=tz,
                   place_label=profile.residence_name)


def _calibrated(profile: BirthProfile) -> bool:
    """Lagna-sensitive layers (Shadbala, varsha chart, Lagna Sudarshana,
    Lagna-degree eclipse hits) apply only when the chart passed the
    three-check calibration — an unverified time moves the Lagna ~1 deg
    every 4 minutes."""
    return profile.calibration_state == "calibrated"


def _precision_analysis(facts, birth, domain, start, end, profile, question="", event=None, *, as_of=None, use_v2=None):
    """Run the four pillars plus the precision filters; returns
    (analysis_for_llm, precision_result). The merged analysis keeps every
    key the existing consumers read (pillars/convergence/evidence) and
    adds a compact 'precision' block for the model."""
    # Elapsed portions of a year cannot be credited as prospective forecasts.
    today = as_of or _today_at(residence_birth(profile, birth))
    requested = {"start": str(start), "end": str(end)}
    if start <= today <= end:
        start = min(end, today + timedelta(days=1))
    analysis, prec = None, None
    if (settings.CONVERGENCE_V2 if use_v2 is None else use_v2):
        analysis = _convergence_analysis(facts, birth, domain, start, end, profile,
                                         question, event)
    if analysis is None:
        natal = classical.promise(facts, domain)
        prec = precision.evaluate(facts, birth, domain, start, end,
                                  calibrated=_calibrated(profile))
        analysis = dict(prec["verdict"])
        analysis["precision"] = {
            "calibrated": prec["calibrated"],
            "confirmation": prec["confirmation"]["label"],
            "yogini": prec["confirmation"]["yogini"]["verdict"],
            "sudarshana": prec["confirmation"]["sudarshana"]["verdict"],
            "timing_windows": prec["timing"]["windows"],
            "excluded_windows": prec["timing"]["excluded"],
            "magnitude": prec["magnitude"]["label"],
            "ithasala": prec["fast_triggers"]["ithasala"],
            "eclipse_watch_months": prec["fast_triggers"]["watch_months"],
            "layer_verdicts": prec["layer_verdicts"],
        }
        analysis["sensitivity"] = sensitivity.evaluate(facts, birth, domain, start, end, _calibrated(profile), base=prec)
        if not analysis["sensitivity"]["timing_stable"]:
            analysis["precision"]["timing_windows"] = []
        classical.apply(analysis, facts, birth, domain, start, end, _calibrated(profile), prec, natal)
    analysis["engine"] = "convergence_v2" if prec is None else "pillars"
    analysis["requested_window"] = requested
    analysis["book_conditions"] = book_library.chart_conditions(facts)
    analysis["calibration_state"] = getattr(profile, "calibration_state", None)
    audit = analysis["classical"]
    spec = event or prediction.event_spec(question, domain) or {}
    event_type = spec.get("event_type")
    if event_type in career_events.RULES:
        method = career_events.qualify_windows(facts, birth, event_type, analysis["precision"]["timing_windows"],
                                               start + (end - start) // 2)
        analysis["career_event_method"] = method
        for item in [method["background_sample"], *method["windows"]]:
            rows = [[c["planet"], c["chart"], str(c["house"]), ", ".join(c["relations"])]
                    for c in item["contacts"]]
            rows += [["", "", "", "Missing " + missing] for missing in item["missing"]]
            audit["tables"].append(classical.table(
                f"{event_type.replace('_', ' ').capitalize()} checks at {item['sample']}",
                ["Active lord", "Chart", "House", "Contact"], rows))
    opening_checks = [e for e in profile.calibrations if e.calc_fingerprint == profile.calc_fingerprint]
    classical.birth_checks(audit, facts, birth, opening_checks[:3])
    if profile.milestone_search_done:
        rows = [[m.domain, str(m.year) + (f"-{m.month:02d}" if m.month else "")]
                for m in profile.milestones if m.domain and m.year]
        if rows:
            audit["tables"].append(classical.table("Reported milestones used in the birth-time search",
                                                  ["Life area", "Reported period"], rows))
    analysis["decision"] = prediction.decide(question, analysis, event, as_of=today)
    from ..astro import event_guidance
    resolved = (analysis["decision"].get("event") or {}).get("event_type")
    if resolved:
        analysis["milestone"] = {"target": event_guidance.target(resolved, question or "")}
    stopped = next((g for g in analysis.get("gates", []) if g["status"] == "stopped"), None)
    if stopped and stopped["detail"] not in analysis["decision"].get("reasons", []):
        analysis["decision"].setdefault("reasons", []).append(stopped["detail"])
    intent = registry.forecast_intent((analysis["decision"].get("event") or {}).get("event_type"))
    if intent:
        analysis["intent"] = {"id": intent["intent_id"], "version": intent["version"],
                              "specificity": intent["specificity"]["status"]}
        for finding in analysis["evidence"]:
            finding["intent_id"] = intent["intent_id"]
    return analysis, prec


def _convergence_analysis(facts, birth, domain, start, end, profile, question, event):
    """The gated 61-topic timing engine (CONVERGENCE_V2). Returns None when the
    question maps to no spec intent or the run fails — the legacy path then
    takes over."""
    from ..astro.convergence import backtest, runner, select
    cfg = select.for_event((event or {}).get("event_type")) or select.for_domain(domain, question)
    if cfg is None or cfg.template == "special":
        return None
    try:
        if cfg.template == "N":
            run = runner.natal_run(facts, birth, cfg)
        else:
            events = [{"year": m.year, "month": m.month, "label": m.description}
                      for m in profile.milestones if m.domain == domain and m.year]
            run = runner.timing_run(facts, birth, cfg, start, end,
                                    rule_weights=backtest.rule_weights(profile.predictions),
                                    lookback_events=events)
            from dataclasses import replace as _replace
            run = _replace(run, track_record=backtest.track_record(
                profile.predictions, domain, cfg.intent_id))
    except Exception:
        log.exception("convergence v2 run failed for %s", cfg.intent_id)
        return None
    analysis = runner.analysis_from_run(run, domain, start, end,
                                        calibrated=_calibrated(profile))
    if cfg.template != "N":
        # Finite birth-time perturbation check, kept identical to the legacy
        # path; its stability verdicts are AND-ed with the varga reliability
        # the V2 engine already computed.
        try:
            sens = sensitivity.evaluate(facts, birth, domain, start, end,
                                        _calibrated(profile))
            sens["verdict_stable"] = (sens["verdict_stable"]
                                      and analysis["sensitivity"]["verdict_stable"])
            sens["timing_stable"] = (sens["timing_stable"]
                                     and analysis["sensitivity"]["timing_stable"])
            if not sens["timing_stable"]:
                analysis["precision"]["timing_windows"] = []
            analysis["sensitivity"] = sens
        except Exception:
            log.exception("sensitivity check failed")
    return analysis


def _save_prediction(db, profile, question, analysis, reply):
    decision = analysis["decision"]
    event = decision.get("event") or {}
    birth = birth_input(profile)
    registered_at = _utcnow()
    rec = PredictionRecord(
        created_at=registered_at, profile_id=profile.id, domain=analysis["domain"], question=question,
        window_start=date.fromisoformat(decision["window"]["start"]),
        window_end=date.fromisoformat(decision["window"]["end"]),
        convergence=analysis["convergence"], layer_verdicts=json.dumps(analysis["precision"]["layer_verdicts"]),
        protocol=prediction.VERSION, forecast=decision["disposition"], event_type=event.get("event_type"),
        success_criteria=decision["success_criteria"],
        snapshot_json=json.dumps({"analysis": analysis, "reply": reply, "fingerprint": profile.calc_fingerprint,
                                  "birth_input": asdict(birth)}))
    rec.registration = preregistration.make_registration(preregistration.build(
        analysis, question=question, reply=reply, settings_dict=birth.settings.fingerprint_dict(),
        calc_fingerprint=profile.calc_fingerprint, protocol=prediction.VERSION, now=registered_at))
    if rec.event_type:
        locked = db.query(BirthProfile.calc_fingerprint).filter_by(id=profile.id).with_for_update().scalar()
        if locked != profile.calc_fingerprint:
            return
        for prev in db.query(PredictionRecord).filter_by(
                profile_id=rec.profile_id, protocol=rec.protocol, forecast=rec.forecast,
                event_type=rec.event_type, window_start=rec.window_start, window_end=rec.window_end,
                success_criteria=rec.success_criteria):
            if (prev.registration and preregistration.verify(prev.registration, prev)
                    and json.loads(prev.registration.payload_json).get("calc_fingerprint") == locked):
                return prev.registration.payload_sha256
    db.add(rec)
    return rec.registration.payload_sha256


def reading_facts(profile: BirthProfile) -> dict:
    """Chart facts for reading and display: the Moon chart (Chandra Lagna) when the birth time is unknown."""
    facts = chart_facts(profile)
    if moonmode.is_unknown(profile):
        return moonmode.chandra_facts(facts, birth_input(profile), _today_at(residence_birth(profile)))
    return facts


def chart_facts(profile: BirthProfile) -> dict:
    if profile.chart_json and profile.calc_fingerprint == birth_fingerprint(birth_input(profile)):
        facts = json.loads(profile.chart_json)
        facts["houses"] = {int(k): v for k, v in facts["houses"].items()}
        return facts
    facts = engine.compute(birth_input(profile))
    profile.chart_json = json.dumps(facts)
    profile.calc_fingerprint = birth_fingerprint(birth_input(profile))
    return facts


def _add_msg(db: Session, conv: Conversation, role: str, content: str,
             kind="text", meta=None) -> Message:
    m = Message(role=role, content=content, kind=kind,
                meta_json=json.dumps(meta or {}))
    m.conversation = conv          # appends to conv.messages collection
    db.add(m)
    return m


DOMAIN_KEYWORDS = {
    "career": ["teaching", "mentoring", "teacher", "mentor", "पदोन्नति", "job", "career", "promotion", "promoted", "promoting", "work", "business", "profession", "salary", "boss", "interview", "transfer", "transferred", "employer", "leadership", "manager", "colleague", "naukri", "नौकरी", "काम", "company", "companies", "lead a team", "manage a team", "managing people", "line of work", "role at work", "startup", "entrepreneur", "self-employed", "office", "vyapar", "व्यापार", "hired", "fired", "resigned", "sacked", "laid off", "laid-off", "jobless"],
    "education": ["परीक्षा", "दाखिला", "study", "studies", "studied", "exam", "education", "degree", "college", "university", "course", "admission", "graduate", "graduation", "graduating", "stream", "subject", "field of study", "padhai", "पढ़ाई", "engineering", "commerce", "science stream", "arts stream", "humanities", "mba", "phd", "masters", "bachelors", "b.tech", "btech", "neet", "jee", "upsc", "entrance"],
    "relationship": ["सगाई", "sagai", "जीवनसाथी", "marriage", "marry", "married", "wedding", "relationship", "partner", "wife", "husband", "love life", "love marriage", "in love", "spouse", "engagement", "engaged", "tie the knot", "dating", "girlfriend", "boyfriend", "shaadi", "shadi", "vivah", "शादी", "विवाह", "divorce", "divorced", "separated", "separation", "breakup", "broke up", "remarried"],
    "relocation": ["move", "moved", "city", "settle", "settled", "relocate", "relocated", "relocating", "abroad", "foreign", "house shift", "shift house", "shifted", "settle abroad", "settle in", "travel", "travelled", "traveled", "videsh", "विदेश", "buy a house", "buy a home", "buy a flat", "buy property", "bought a house", "bought a home", "bought a flat", "bought property", "house purchase", "own house", "own home", "new house", "new home", "property", "moving to", "move to", "move abroad", "move out"],
    "children": ["children", "child", "childbirth", "baby", "kids", "son", "daughter", "parenthood", "creative legacy", "santan", "संतान", "pregnant", "pregnancy", "expecting", "conceive", "conception"],
    "parents": ["my parents", "my father", "my mother", "my lineage"],
    "debt": ["debt", "debts", "repay a loan", "borrowed", "lent"],
    "litigation": ["litigation", "lawsuit", "court case"],
    "finance": ["money", "wealth", "finance", "financial", "income", "loan", "debt", "invest", "investment", "savings", "stock market", "shares", "borrowed", "lent"],
    "direction": ["direction", "purpose", "path in life", "meaning of life", "meaning in life", "life purpose"],
    "health": ["health", "illness", "sick", "disease", "hospital", "hospitalised", "hospitalized", "diagnosed", "fracture", "surgery", "recovery", "wellbeing", "wellness", "medical", "accident", "injury", "injur"],
    "property": ["property", "real estate", "buy a house", "buy a home", "buy a flat", "buy a plot", "bought a house", "bought a home", "bought a flat", "bought a plot", "bought a car", "makaan", "vehicle", "a car"],
}
# Figures of speech that contain a topic keyword but are not about that topic.
_IDIOMS = re.compile(
    r"\bof course\b|\bhow does (?:this|it|that) work\b|\b(?:does|will|would|did) (?:this|it|that) work\b|"
    r"\bwork(?:s|ed)? out\b|\bmov(?:e|ing) on\b|\blet'?s move\b|\blearn about\b|\bthe meaning of\b|"
    r"\bwhat does .{0,30} mean\b|\bmeaning of (?:rahu|ketu|sun|moon|mars|mercury|jupiter|venus|saturn)\b|"
    r"\bmoved (?:me|us|him|her|them|you)\b|\bmoved by\b|\b(?:deeply|really|very|so) moved\b|"
    r"\bsettle (?:the |your |my )?(?:bill|bills|tab|account|dues|score|scores)\b|"
    r"\bfired? (?:up|questions?)\b|\bfire (?:a |the )?(?:gun|shot|missile)\b", re.I)

# panchang: the day's limbs — factual almanac, not a prediction
PANCHANG_PAT = re.compile(
    r"\b(panchang|panchanga|"
    r"(today|tomorrow|day after)'?s?\s+(tithi|nakshatra|yoga|karana|vaara)|"
    r"(tithi|nakshatra|yoga|karana)\s+(today|tomorrow|of today|of tomorrow|on)\b|"
    r"what('?s| is)( the)? (tithi|nakshatra|yoga|karana))\b", re.I)
# electional timing: a ranked list of DAYS is given only when the user asks
# for a day, a date or a muhurat ("best day to", "auspicious date for").
# "When should I marry" / "is it a good time to invest" are life-timing
# questions and go to a reading. The trailing connector keeps "have a good
# day" out.
TIMING_PAT = re.compile(
    r"(best|suitable|good|right|auspicious|favou?rable|ideal|lucky)\s+"
    r"(day|date|days|dates|muhurt\w*|muhurat\w*|mahurat\w*)\s+(to|for|of|in)\b|"
    r"muhurt|muhurat|mahurat|shubh\s+(din|tithi|date|day|samay)|auspicious\s+(day|date|time)|"
    r"which\s+(day|date)\s+(is\s+)?(best|suitable|good|right|auspicious|favou?rable)\b|"
    r"\b(on which|what|which)\s+(day|date)\s+(should|shall|can)\s+i\b", re.I)
REPORT_PAT = re.compile(
    r"\b((my|full|detailed|complete|chart|birth|astro\w*|jyotish)\s+report|"
    r"report\s+(on|of|about)\s+(my|the|this)\s+(chart|kundli|horoscope)|"
    r"full reading|complete reading|whole chart|chart summary|"
    r"summary of (my |the )?(chart|kundli))\b", re.I)
# "how is today for me" — the daily view is the personalised panchang
DAILY_PAT = re.compile(
    r"\bhow('?s| is| will be| was)\b[^?]{0,25}\b(today|tomorrow|the day|my day)\b|"
    r"\b(daily|today'?s|tomorrow'?s)\s+(reading|forecast|rashifal|horoscope)\b|"
    r"\baaj ka\b", re.I)

ANSWER_MAP = {"yes": "yes", "confirmed": "yes", "that happened": "yes",
              "partial": "partial", "similar": "partial", "close": "partial",
              "something similar": "partial", "yes but different time": "partial",
              "no": "no", "didn't": "no", "not really": "no", "doesn't match": "no", "didn't happen": "no", "nope": "no",
              "not sure": "unknown", "unknown": "unknown", "don't know": "unknown",
              "don't remember": "unknown", "n/a": "unknown"}


_DOMAIN_RES = {
    dom: re.compile(r"(?<![\w\u0900-\u097f])(?:" + "|".join(re.escape(k) for k in kws)
                    + r")(?:s|es|ing|ed)?(?![\w\u0900-\u097f])")
    for dom, kws in DOMAIN_KEYWORDS.items()
}


def _domain_note(domain):
    note = DOMAINS.get(domain or "", {}).get("disclaimer")
    if domain == "health":
        return reply_language.choose(note, "यह पारंपरिक ज्योतिषीय व्याख्या है। सेहत के लिए अपने डॉक्टर की सलाह मानें।",
                                     "Yeh ek traditional Jyotish reading hai. Sehat ke liye apne doctor ki salah maaniye.")
    return note


def _disclaimer_shown(conv, domain) -> bool:
    note = _domain_note(domain)
    return bool(note) and any(m.role == "assistant" and note in (m.content or "") for m in conv.messages)


def _apply_disclaimer(reply: str, domain: str | None, already_shown: bool = False) -> str:
    """Strip generated boilerplate and append the domain note — once per
    conversation when `already_shown` reports an earlier reply carried it."""
    note = _domain_note(domain)
    if note:
        reply = reply.replace(note, "").strip()
        boilerplate = re.compile(
            r"preventive traditional|not (?:a substitute|medical diagnos)|"
            r"continue (?:any )?treatment prescribed", re.I)
        paragraphs = []
        for paragraph in re.split(r"\n\s*\n", reply):
            sentences = re.split(r"(?<=[.!?])\s+", paragraph)
            cleaned = " ".join(s for s in sentences if not boilerplate.search(s)).strip()
            if cleaned:
                paragraphs.append(cleaned)
        reply = "\n\n".join(paragraphs)
        if already_shown:
            return reply
        return (reply + "\n\n" if reply else "") + note
    return reply


def detect_domain(text: str) -> str | None:
    """Keyword fallback for topic routing (used when the model router is
    unavailable). Figures of speech are removed first: "of course" is not the
    education keyword "course", "how does this work" is not about a job,
    "let's move on" is not a relocation."""
    t = _IDIOMS.sub(" ", text.lower().replace("’", "'"))
    # a pregnancy mention is about children even when a relative is named first
    # ("my wife is pregnant") — unless a medical anchor makes it a health
    # question, which stays out of astrological verdicts entirely
    if re.search(r"\bpregnan\w*|\bconceiv\w*|\bexpecting (?:a |our )?(?:baby|child)\b", t):
        if re.search(
                r"\b(?:surger\w+|operation|hospital\w*|diagnos\w+|disease|illness|treatment|"
                r"tumou?r|cancer|fracture|injur\w*|accident|medicin\w*|medical|complication\w*)\b", t):
            return "health"
        return "children"
    # a legal matter being transferred is litigation — either the matter is
    # the subject ("the hearing was transferred") or the object ("transferred
    # the case to another court"). A person posted somewhere ("I was
    # transferred to the district court", "transferred to the hearing team",
    # "during my trial shift") is a job change.
    obj = r"(?:case|suit|petition|hearing|matter|lawsuit)s?"
    dest = r"(?:court|bench|tribunal)"
    if (re.search(r"\b(?:suit|petition|hearing|court case|lawsuit)s?\s+"
                  r"(?:was|were|got|is|has been|had been|being)?\s*transfers?\w*\b", t)
            or re.search(rf"\b{obj}\s+(?:was|were|got|is|has been|had been|being)?\s*"
                         rf"transfers?\w*.{{0,20}}?\b{dest}\b", t)
            or re.search(rf"\btransfers?\w*.{{0,20}}?\b{obj}\b.{{0,20}}?\b{dest}\b", t)):
        return "litigation"
    for dom, rx in _DOMAIN_RES.items():
        if rx.search(t):
            return dom
    return None


def detect_varga(text: str) -> str | None:
    t = text.lower()
    explicit = re.search(r"\bd-?(\d{1,2})\b", t)
    if explicit:
        return f"D{int(explicit.group(1))}"
    for v, keys in {"D9": ["navamsa", "navamsha"],
                    "D10": ["dasamsa", "dashamsha"],
                    "D1": ["rasi", "birth chart", "kundli", "kundali", "natal chart"],
                    "D6": ["shashthamsa", "shashthamsha"], "D7": ["saptamsa"], "D2": ["hora"],
                    "D24": ["chaturvimshamsa"], "D60": ["shashtiamsa"]}.items():
        if any(re.search(r"\b" + re.escape(k) + r"\b", t) for k in keys):
            return v
    return None


def _conversation_history(conv: Conversation) -> list[dict]:
    # Structured replies still contain conversational text. Dropping them left
    # the model unable to understand follow-ups to charts, timing and reports.
    # A turn can add a timing notice before generating its answer. The provider
    # (including the offline responder) must still receive the actual question last.
    end = next((i for i in range(len(conv.messages), 0, -1)
                if conv.messages[i - 1].role == "user"), 0)
    out = []
    for m in conv.messages[max(0, end - 16):end]:
        if m.role not in ("user", "assistant"):
            continue
        meta = json.loads(m.meta_json or "{}")
        if meta.get("service") == "match" and not meta.get("matching"):
            continue
        if m.kind == "private":
            # Safety replies stay in context so "yes, I'm safe now" makes sense;
            # the user's sensitive words themselves are not forwarded.
            out.append({"role": m.role, "content": m.content if m.role == "assistant" else
                        "[The user shared something sensitive; the safety response below was given.]"})
            continue
        if m.kind == "palm" or meta.get("palm_upload") or meta.get("palm_match"):
            # Send current profile-scoped observations through the palm context only.
            continue
        content = m.content or ""
        if m.role == "assistant" and _COMPARISON_METHODS["palm"].search(content):
            # Reuse the frozen chart answer without carrying stale scan text into
            # the next turn. Re-read current palm observations with current consent.
            if (meta.get("interpretation") or {}).get("personal_link_rendered"):
                content = content.partition("\n\n")[0]
            if _COMPARISON_METHODS["palm"].search(content):
                continue
        if m.kind == "analysis" and not meta.get("explained"):
            continue                      # raw calculation tables from older replies
        out.append({"role": m.role, "content": number_requests.redact(content)})
    return out


def _previous_reading(conv, profile):
    # A structured explanation or an outcome prompt can follow the reading.
    # Other intervening replies start their own conversational context.
    for m in reversed(conv.messages):
        if m.role != "assistant":
            continue
        meta = json.loads(m.meta_json or "{}")
        if m.kind in ("analysis", "private") or meta.get("followup_id"):
            continue
        if meta.get("fingerprint", profile.calc_fingerprint) != profile.calc_fingerprint:
            break
        return meta
    return {}


def timing_followup(conv, profile, text):
    """Reuse the same chart and dates for short clarifications, even at zero credits."""
    intent = pillar_timing.clarification(text, allow_stage=not _is_other(profile))
    if conv.state != "open" or not intent:
        return ""
    prior = _previous_reading(conv, profile)
    saved = prior.get("analysis") or {}
    if (not saved.get("classical") or not saved.get("sensitivity")
            or prior.get("fingerprint") != profile.calc_fingerprint or is_minor(profile)):
        return ""
    today = _today_at(residence_birth(profile)).isoformat()
    decision = saved.get("decision") or {}
    if (decision.get("window") or {}).get("end", "") < today:
        return ""
    if (prior.get("requested_window") and not decision.get("event")
            and intent != "odds" and not prior.get("chart_phase")):
        return ""
    return pillar_timing.reading(saved, text, phase=prior.get("chart_phase"), followup=True)


def _today_at(birth: BirthInput) -> date:
    """'Today' in the chart's own timezone (DST-aware)."""
    return geo.forecast_day(_utcnow(), geo.forecast_calendar(birth))


def _panchang_day(t: str, today: date) -> date:
    if "day after" in t:
        return today + timedelta(days=2)
    if "tomorrow" in t:
        return today + timedelta(days=1)
    m = re.search(r"\b(20\d\d-\d\d-\d\d)\b", t)
    if m:
        return date.fromisoformat(m.group(1))
    return today


def _timing_horizon(t: str) -> tuple[int, int]:
    """(start offset, days to scan) for a timing question."""
    m = re.search(r"next (\d{1,3}) days", t)
    if m:
        return 0, max(1, min(180, int(m.group(1))))
    if "next week" in t:
        return 7, 7
    if "this week" in t:
        return 0, 7
    if "this month" in t:
        return 0, 30
    if "next month" in t:
        return 30, 30
    return 0, 60


def _format_panchang(pan: dict, place_label: str) -> str:
    t, n, y, k, v = (pan["tithi"], pan["nakshatra"], pan["yoga"],
                     pan["karana"], pan["vaara"])
    lines = [
        f"Here is the panchang for {pan['date']} ({place_label}):",
        f"{v['name']} ({v['lord']}'s day) · {t['name']} tithi, {t['paksha']} "
        f"paksha · {n['name']} nakshatra pada {n['pada']} · {y['name']} yoga · "
        f"{k['name']} karana.",
        f"Sunrise {pan['sunrise']['time']}, sunset {pan['sunset']['time']}.",
    ]
    per = pan.get("personal")
    if per:
        day = f"Your day: {per['tara']['name']} tara"
        if per["tara"]["adverse"]:
            day += " (a tara to be careful with)"
        if per["chandrashtama"]:
            day += " · chandrashtama — the Moon is 8th from your natal Moon"
        elif per.get("moon_house_from_janma"):
            day += (f" · Moon in the {_ordinal(per['moon_house_from_janma'])} "
                    "from your natal Moon")
        sfm = per.get("saturn_from_moon") or {}
        if sfm.get("sade_sati"):
            day += (f" · Saturn in the {_ordinal(sfm['house'])} from your Moon "
                    "— sade sati period")
        elif sfm.get("ashtama"):
            day += " · ashtama shani"
        elif sfm.get("kantaka"):
            day += " · kantaka shani"
        lines.append(day + ".")
    w = pan["windows"]
    avoid = [f"Rahu Kaalam {w['rahu_kaalam'][0][:5]}–{w['rahu_kaalam'][1][:5]}",
             f"Yamaganda {w['yamaganda'][0][:5]}–{w['yamaganda'][1][:5]}",
             f"Gulika {w['gulika'][0][:5]}–{w['gulika'][1][:5]}"]
    dm = w["durmuhurta"]
    for i in range(0, len(dm) - 1, 2):
        avoid.append(f"Durmuhurta {dm[i][:5]}–{dm[i + 1][:5]}")
    lines.append("Avoid: " + "; ".join(avoid) + ".")
    lines.append(f"Abhijit muhurta {w['abhijit'][0][:5]}–{w['abhijit'][1][:5]} — "
                 "the day's clean midday window.")
    good = [c for c in (pan.get("choghadiya") or {}).get("day", [])
            if c["good"]]
    if good:
        lines.append("Good choghadiya (day): " + "; ".join(
            f"{c['name']} {c['start']}–{c['end']}" for c in good) + ".")
    return "\n".join(lines)


def _ordinal(n: int) -> str:
    return f"{n}{'st' if n == 1 else 'nd' if n == 2 else 'rd' if n == 3 else 'th'}"


def _panchang_reply(db, conv, profile, facts, birth, t) -> Message:
    try:
        birth = residence_birth(profile)     # today's panchang is for where the person lives
        pan = panchang.daily_panchang(_panchang_day(t, _today_at(birth)),
                                      panchang.place_of(birth), facts)
    except Exception:
        return _add_msg(db, conv, "assistant",
                        "I couldn't compute the panchang for that day — "
                        "try a nearby date.")
    return _add_msg(db, conv, "assistant",
                    _format_panchang(pan, birth.place_label),
                    kind="panchang", meta={"panchang": pan})


def _format_timing(sug: dict, horizon: int, who: str = "you") -> str:
    act = sug["activity"].replace("_", " ")
    head = (f"For {('your' if who == 'you' else who + chr(0x2019) + 's')} "
            f"{act}, I scanned the next {horizon} days — these are the "
            "dates where the traditional indications gather best. Days carrying "
            "a classical exclusion — adverse tara, chandrashtama, Vishti karana, "
            f"a harsh yoga, Amavasya or a Rikta tithi — were screened out "
            f"({sug['excluded_days']} dropped"
            + (f", {sug['failed_days']} couldn't be computed"
               if sug.get("failed_days") else "") + ").")
    if not sug["days"]:
        return (head + "\n\nEvery day in that span carries an exclusion — "
                "widen the range (try 'best time in the next 90 days') or treat "
                "it as a stretch for extra care rather than new beginnings.")
    lines = [head]
    for d in sug["days"]:
        limb = d["limbs"]
        line = (f"- {d['date']} — {limb['vaara']}, "
                f"{limb['tithi']} tithi, {limb['nakshatra']} nakshatra: "
                + "; ".join(d["reasons"]))
        win = d.get("suggested_window")
        if win:
            line += f". Suggested window ~{win['start']}–{win['end']}"
            if win["kind"] == "abhijit":
                line += " (abhijit)"
            elif win["kind"].startswith("choghadiya"):
                line += f" ({win['kind'].split(':')[1]} choghadiya)"
            else:
                line += " (open daylight)"
        rk = d["avoid"]["rahu_kaalam"]
        line += f". Keep clear of Rahu Kaalam {rk[0][:5]}–{rk[1][:5]}."
        lines.append(line)
    return "\n".join(lines)


def _next_pending_event(db: Session, conv: Conversation, profile: BirthProfile) -> CalibrationEvent | None:
    evs = (db.query(CalibrationEvent)
           .filter(CalibrationEvent.profile_id == profile.id)
           .order_by(CalibrationEvent.id).all())
    for e in evs:
        if not e.user_feedback:
            return e
    return None


def _ask_event(db: Session, conv: Conversation, ev: CalibrationEvent, first=False):
    conv.pending_event_id = ev.event_id
    conv.state = "cal_ask"
    # Factual lookups and repeated initialization must not append the same
    # question again. The original question remains available in history.
    for message in reversed(conv.messages):
        meta = json.loads(message.meta_json or "{}")
        if (message.role == "assistant" and meta.get("event_id") == ev.event_id
                and meta.get("fingerprint", ev.calc_fingerprint) == ev.calc_fingerprint):
            return
    prefix = ""
    if first:
        poss = _words(ev.profile)["poss"]
        prefix = (f"I’ll start with a few broad indications from {poss} chart and see what fits. "
                  "You can answer the checks or ask your own question at any point.\n\n")
    _add_msg(db, conv, "assistant", prefix + ev.chat_text,
             kind="options",
             meta={"options": CHECK_OPTIONS,
                   "event_id": ev.event_id, "fingerprint": ev.calc_fingerprint})
    ev.asked = True
    conv.pending_event_id = ev.event_id
    conv.state = "cal_ask"


# ------------------------------------------------------------------ entry

CONTINUE = "Continue with the reading"
CHECK_OPTIONS = ["Yes, that happened", "Something similar, different time",
                 "No, that didn't happen", "Not sure / doesn't apply", CONTINUE]


def reading_note(profile: BirthProfile) -> str:
    poss = _words(profile)["poss"]
    reason = {
        "uncalibrated": "The past-event checks didn't establish a consistent match.",
        "insufficient_history": "There isn't enough past history to check the birth time.",
        "skipped": "We've left the birth-time checks incomplete.",
    }[profile.calibration_state]
    return (f"{reason} I'll use {poss} recorded birth time. "
            "If that time is off, predictions may be less accurate, especially dates.")


def _notice_meta(profile):
    return {"birth_time_notice": profile.calc_fingerprint}


def invite_reading(db, conv, profile):
    """Return the conversation to ordinary open chat.

    Pilot bypass: the birth-time reading notice and rectification invite are
    disabled. The calibration machinery below remains intact so the flow can
    be re-enabled later, but this entry point must not surface it.
    """
    conv.state = "open"
    conv.pending_event_id = ""


def needs_reading_notice(conv, profile):
    # Pilot bypass: never inject or attach the unverified-birth-time notice.
    return False


def _mark_insufficient(db: Session, conv: Conversation, profile: BirthProfile):
    profile.calibration_state = "insufficient_history"
    profile.predictions_allowed = True
    invite_reading(db, conv, profile)


def _ensure_events(db: Session, profile: BirthProfile, facts: dict) -> int:
    """Seed calibration events when none exist or the fingerprint changed
    (e.g. after the birth details were edited mid-conversation).
    Returns the number of events available; fewer than 2 means the chart
    cannot be calibrated (no events are stored in that case)."""
    if profile.birth_time_precision == "unknown":
        # Generated checks would be computed from a placeholder time; an
        # unknown-time chart is read from the Moon instead (moonmode).
        return 0
    existing = (db.query(CalibrationEvent)
                .filter(CalibrationEvent.profile_id == profile.id).all())
    if existing and existing[0].calc_fingerprint == profile.calc_fingerprint:
        if any(e.user_feedback for e in existing) or all(
                e.event_id.startswith(calibration.OPENING_EVENT_PREFIX) for e in existing):
            return len(existing)
    for e in existing:
        db.delete(e)
    db.flush()
    birth = birth_input(profile)
    stmts = calibration.generate_statements(facts, birth, profile.calc_fingerprint,
                                            subject=_subject(profile), today=_today_at(birth))
    if sum(1 for s in stmts if not s.get("control")) < 2:
        return 0
    for s in stmts:
        db.add(CalibrationEvent(
            profile_id=profile.id, event_id=s["event_id"], domain=s["domain"],
            predicted_event=s["predicted_event"],
            predicted_window_start=s["predicted_window"]["start"],
            predicted_window_end=s["predicted_window"]["end"],
            rules_evaluated=json.dumps(s["rules_evaluated"]),
            pillars_json=json.dumps(s["pillars"]),
            chat_text=s["chat_text"],
            calc_fingerprint=s["calculation_fingerprint"]))
    db.flush()
    return len(stmts)


def refresh_initial_checks(db, conv, profile):
    """Refresh an untouched opening questionnaire after the date policy changes.

    Pilot bypass: never resurrect a dormant calibration question while loading
    a conversation. The implementation remains below for re-enablement.
    """
    return
    if conv.state != "cal_ask" or conv.pending_event_id.startswith(calibration.OPENING_EVENT_PREFIX):
        return
    events = db.query(CalibrationEvent).filter(CalibrationEvent.profile_id == profile.id).all()
    if not events or any(e.user_feedback for e in events):
        return
    if _ensure_events(db, profile, chart_facts(profile)) < 2:
        _mark_insufficient(db, conv, profile)
    else:
        _ask_event(db, conv, _next_pending_event(db, conv, profile), first=True)
    db.commit()


def refresh_event_wording(db: Session, profile: BirthProfile):
    """After the name/relation changed without a material birth edit, re-word
    the not-yet-answered calibration questions for the new subject."""
    pending = [e for e in db.query(CalibrationEvent)
               .filter(CalibrationEvent.profile_id == profile.id).all()
               if not e.user_feedback]
    if not pending:
        return
    birth = birth_input(profile)
    stmts = {s["event_id"]: s for s in calibration.generate_statements(
        chart_facts(profile), birth, profile.calc_fingerprint,
        subject=_subject(profile), today=_today_at(birth))}
    for e in pending:
        s = stmts.get(e.event_id)
        if s and s["domain"] == e.domain:
            e.chat_text = s["chat_text"]
            e.predicted_event = s["predicted_event"]


QUESTIONS_INSTEAD = "Ask me a few questions instead"
_NO_EVENTS = {"none", "no", "no events", "nothing", "i don't have any", "i dont have any", "don't remember",
              "dont remember", "i don't remember", "i dont remember", "not sure", "no dates", "no idea"}


def _offer_own_events(db: Session, profile: BirthProfile) -> bool:
    """The client's own dated events are the primary opening check; offered
    once, before any generated question was answered or any event reported."""
    if profile.milestone_search_done or _complete_milestones(db, profile):
        return False
    answered = (db.query(CalibrationEvent)
                .filter(CalibrationEvent.profile_id == profile.id,
                        CalibrationEvent.user_feedback.isnot(None),
                        CalibrationEvent.user_feedback != "").count())
    return answered == 0


def _ask_own_events(db: Session, conv: Conversation, profile: BirthProfile):
    conv.state = "cal_events"
    conv.pending_event_id = ""
    poss = _words(profile)["poss"]
    _add_msg(db, conv, "assistant",
             f"To check {poss} birth time, the best way is {poss} own life events. Could you share 3–5 major "
             "events with the month and year, such as a marriage, a first job, a child's birth, a move abroad "
             "or a major education milestone? You can send them together or one at a time. "
             "If you don't have dates handy, I'll ask a few short questions instead.",
             kind="options", meta={"options": [QUESTIONS_INSTEAD, CONTINUE], "actions": _ACTIONS})


def _start_generated_checks(db: Session, conv: Conversation, profile: BirthProfile, facts: dict):
    """Fall back to the generated single-event questions, one at a time."""
    if _ensure_events(db, profile, facts) < 2:
        _mark_insufficient(db, conv, profile)
        return
    ev = _next_pending_event(db, conv, profile)
    if ev is None:
        conv.state = "open"
        _add_msg(db, conv, "assistant", "What would you like to explore?")
        return
    _ask_event(db, conv, ev, first=True)


def _settle_pending(profile: BirthProfile):
    """The opening ended without calibrating the chart."""
    if profile.calibration_state == "pending":
        profile.calibration_state = "skipped"
        profile.predictions_allowed = True


def _collect_milestones(db, conv, profile, text) -> bool:
    """Record dated events from `text`; True when the message was handled."""
    born = date(profile.year, profile.month, profile.day)
    events, problems = parse_milestones(text, born, date.today())
    room = MAX_MILESTONES - len(profile.milestones)
    added = []
    for e in events[:max(room, 0)]:
        m = UserMilestone(profile_id=profile.id, **e)
        profile.milestones.append(m)
        added.append(m)
    db.flush()
    if added:
        calibration.update_personal_fit(db, profile, chart_facts(profile), birth_input(profile))
    if added or problems:
        _ack_milestones(db, conv, profile, [m for m in added if m.domain], problems)
        return True
    return False


def _own_events_turn(db, conv, profile, facts, text, on_delta):
    """Opening state: waiting for the client's own dated events."""
    norm = _norm_reply(text)
    birth = birth_input(profile)
    if norm == _norm_reply(QUESTIONS_INSTEAD) or norm in _NO_EVENTS:
        _start_generated_checks(db, conv, profile, facts)
        return
    if norm in (_norm_reply(CONTINUE), "continue", "skip", "skip for now"):
        _settle_pending(profile)
        invite_reading(db, conv, profile)
        return
    if PANCHANG_PAT.search(text.lower()) or DAILY_PAT.search(text.lower()):
        _panchang_reply(db, conv, profile, facts, birth, text.lower())
        return
    if norm == _norm_reply(EDIT_BIRTH):
        _add_msg(db, conv, "assistant", f"Open the menu (top right) and choose \"{EDIT_BIRTH}\".")
        return
    year = _YEAR_RE.search(text)
    if (looks_like_event(text) or (year and int(year[1]) <= date.today().year
                                   and not _QUESTIONISH.search(text))) and _collect_milestones(db, conv, profile, text):
        return
    # anything else is the client's own question
    _settle_pending(profile)
    conv.state = "open"
    conv.pending_event_id = ""
    _open_turn(db, conv, profile, facts, birth, text, on_delta)


def start_conversation(db: Session, conv: Conversation, profile: BirthProfile) -> list[Message]:
    """Called once when the chat opens for a fresh profile.

    The client shows a short greeting only when the conversation is empty. Keeping server history empty
    here lets the first stored message be the user's own first turn.
    """
    # Pilot bypass: opening checks are permanently off, regardless of
    # settings.OPENING_CHECKS. Settle the dormant calibration state and open
    # clean; the bypassed questionnaire machinery remains elsewhere in this
    # module so the pre-pilot flow can be restored later.
    _settle_pending(profile)
    conv.state = "open"
    conv.pending_event_id = ""
    db.commit()
    return conv.messages


# ------------------------------------------------------------------ main turn

def _vimshottari_lookup(db, conv, profile, facts, birth, text):
    focus = language.focus_text(text)
    lord = language.named_mahadasha(focus)
    accident = language.specific_accident(focus)
    dates_requested = language.asks_dasha_dates(focus)
    sequence = not lord and language.asks_mahadasha_sequence(focus)
    reported = None
    continued = False
    if not (lord or sequence):
        previous = _previous_reading(conv, profile)
        prior = previous.get("vimshottari_lookup", {})
        followup = language.follows_dasha_lookup(focus)
        if not prior and followup and previous.get("fingerprint") == profile.calc_fingerprint:
            # Conversations from before this lookup used the model for the
            # same question. Recover the named period from that exchange.
            exchange = _conversation_history(conv)[-3:-1]
            if [m["role"] for m in exchange] == ["user", "assistant"]:
                question = exchange[0]["content"]
                if language.specific_accident(question) and (previous_lord := language.named_mahadasha(question)):
                    prior = {"lord": previous_lord, "accident": True}
        if prior.get("accident") and not followup:
            reported = language.reported_accident_window(focus, _today_at(birth))
        if (prior.get("lord") or prior.get("accident")) and (reported or followup):
            lord, accident = prior["lord"], prior["accident"]
            continued = True
    if not (sequence or continued or dates_requested and (lord or accident) or lord and accident):
        return False

    periods = inspection.vimshottari_mahadashas(facts)
    matching = [p for p in periods if p["lord"] == lord] if lord else periods
    if sequence and periods:
        rows = "\n".join(f"- {p['lord']} from {p['start']} to {p['end']}" for p in periods)
        heading = reply_language.choose("Here are the Vimshottari mahādashas for the saved chart.",
                                        "आपकी कुंडली की विंशोत्तरी महादशाएँ", "Aapki kundli ki Vimshottari mahadashayein")
        if reply_language.selected.get() in ("hi", "hinglish"):
            rows = "\n".join(f"- {p['lord']} · {p['start']} – {p['end']}" for p in periods)
        lines = [f"{heading}\n\n{rows}"]
    elif lord and matching:
        lines = [reply_language.choose(
            f"The saved chart places the {lord} mahādasha from {p['start']} to {p['end']}.",
            f"आपकी कुंडली में {lord} की महादशा {p['start']} से {p['end']} तक है।",
            f"Aapki kundli mein {lord} ki mahadasha {p['start']} se {p['end']} tak hai.") for p in matching]
    elif lord or sequence:
        lines = ["I couldn’t find that period in the saved Vimshottari timeline."]
    else:
        lines = []
    if accident:
        if reported is None and not continued:
            reported = language.reported_accident_window(focus, _today_at(birth))
        if reported:
            start, end = (day.isoformat() for day in reported)
            rows = [p for p in facts.get("vimshottari", {}).get("periods", [])
                    if p["start"] <= end and start <= p["end"]]
            label = language.window_label(reported)
            if rows:
                clocks = ", ".join(f"{p['maha']}–{p['antar']}" for p in rows)
                lines.append(f"During {label}, the saved timeline shows {clocks} at the mahādasha and antardasha levels.")
            else:
                lines.append(f"{label} falls outside the saved Vimshottari timeline.")
            # Retrospective causation: a pandit also weighs what Saturn, Rahu
            # and Mars were transiting at the time.
            transit_bits = []
            moon_sign = facts["planets"]["Moon"]["sign"]
            for name in ("Saturn", "Mars", "Rahu"):
                try:
                    signs = {s for s, _, _ in transits.sign_intervals(birth, name, *reported)}
                except Exception:
                    continue
                for s in sorted(signs):
                    if s == moon_sign:
                        transit_bits.append(f"{name} was transiting the natal Moon sign ({SIGN_NAMES[s]})")
                    elif s == facts["lagna"]["sign"]:
                        transit_bits.append(f"{name} was transiting the lagna sign ({SIGN_NAMES[s]})")
                    elif (s - moon_sign) % 12 + 1 in (8, 12):
                        transit_bits.append(
                            f"{name} was in the {(s - moon_sign) % 12 + 1}th from the Moon ({SIGN_NAMES[s]})")
            if transit_bits:
                lines.append("Transits then: " + "; ".join(transit_bits) + ".")
        else:
            lines.append("The chart can’t establish the month of an accident. If you remember the approximate year or month and year, I can check which dasha was active.")
    _add_msg(db, conv, "assistant", "\n\n".join(lines),
             meta={"fingerprint": profile.calc_fingerprint,
                   "vimshottari_lookup": {"lord": lord, "accident": accident}})
    return True


def handle_message(db: Session, conv: Conversation, profile: BirthProfile,
                   text: str, on_delta=None, *, number_request=None) -> list[Message]:
    """Stage one turn. The endpoint commits its messages and credit debit together."""
    start_len = len(conv.messages)
    number_request = number_request or number_requests.classify(text)
    msg = _add_msg(db, conv, "user", number_request.safe_text)
    if private := safety.private_reply(text, minor=is_minor(profile)):
        msg.kind = "private"
        _add_msg(db, conv, "assistant", private, kind="private")
        db.flush()
        return conv.messages[start_len:]
    if palm_controls.is_capture_request(text):
        reply, meta = palm_controls.capture_reply(profile)
        _add_msg(db, conv, "assistant", reply, meta=meta)
        db.flush()
        return conv.messages[start_len:]
    text = number_request.safe_text
    if number_request.route != "ordinary" and not number_request.combined:
        result = number_requests.resolve(number_request, profile, _today_at(residence_birth(profile)))
        if result is not None:
            _add_msg(db, conv, "assistant", result.text,
                     meta={"service": "numerology", "service_free": result.free, "resolved": bool(result.facts)})
            db.flush()
            return conv.messages[start_len:]
    with db.no_autoflush:
        handled = services.Turn(db, conv, profile, msg, text).run()
    if handled:
        db.flush()
        return conv.messages[start_len:]
    facts = reading_facts(profile)
    birth = birth_input(profile)

    if memory.is_recall(text):
        entries = memory.saved(conv.messages, profile.calc_fingerprint)
        subject = _subject(profile)
        label = f"the consultation for {subject}" if subject else "your consultation"
        lines = []
        for entry in entries[:12]:
            if entry["kind"] == "feedback":
                topic = (entry["event"] or entry["domain"]).replace("_", " ")
                status = {"agreed": "matched what you experienced", "disagreed": "didn't match your experience",
                          "mixed": "only partly matched your experience"}[entry["status"]]
                lines.append(f"- You said the reading about {topic} {status}.")
            else:
                lines.append(f"- {entry['quote']}")
        reply = (reply_language.choose(f"Here's what you've shared in {label}.",
                                       "इस बातचीत में आपने ये बातें बताई थीं।", "Is chat mein aapne ye baatein batayi thi.")
                 + "\n\n" + "\n".join(lines) if lines else reply_language.choose(
                     f"I haven't picked up any key personal details in {label} yet.",
                     "इस बातचीत में अभी कोई निजी जानकारी याद नहीं रखी गई है।", "Is chat mein abhi koi personal detail save nahi hui hai."))
        _add_msg(db, conv, "assistant", reply, meta={"conversation_only": True})
        db.flush()
        return conv.messages[start_len:]

    # ---------- reply to a pending "did it happen?" follow-up ----------
    if conv.state == "open" and _record_followup_reply(db, conv, profile, text):
        db.flush()
        return conv.messages[start_len:]

    if followup := timing_followup(conv, profile, text):
        # A short answer to our question can also be a new user-reported
        # milestone in an application. Keep only explicit first-person facts.
        if not _is_other(profile) and circumstances.fact(text):
            local = memory.capture(text, relation="self", allow_external=False)
            if local:
                msg.meta_json = json.dumps({memory.KEY: [dict(e, fingerprint=profile.calc_fingerprint)
                                                        for e in local]}, ensure_ascii=False)
        link = (_previous_reading(conv, profile).get("forecast_receipt") or {}).get("registration")
        receipt = {"registration": link, "reply_hash": preregistration.sha256(followup),
                   "verification": "clarification", "sources": {"reused_decision": True}}
        _add_msg(db, conv, "assistant", followup, kind="analysis",
                 meta={"provider": "computed", "explained": True, "service_free": True,
                       "forecast_receipt": receipt, "fingerprint": profile.calc_fingerprint})
        db.flush()
        return conv.messages[start_len:]

    entries = memory.capture(text, relation=profile.relation or "self", allow_external=_external_ok(profile))
    for entry in entries:
        if entry["kind"] == "personal" and (entry["slot"] == "location" or circumstances.fact(entry["quote"])):
            entry["fingerprint"] = profile.calc_fingerprint
    feedback = _consultation_feedback(conv, profile, text) if conv.state == "open" else None
    if feedback:
        entries.append(feedback)
    if entries:
        msg.meta_json = json.dumps({memory.KEY: entries}, ensure_ascii=False)
        if conv.state == "open":
            added_ms = list(_milestones_from_entries(db, profile, entries))
            for milestone in added_ms:
                db.add(milestone)
            if added_ms:
                db.flush()
                calibration.update_personal_fit(db, profile, facts, birth)
    if _vimshottari_lookup(db, conv, profile, facts, birth, text):
        db.flush()
        return conv.messages[start_len:]
    # Feedback on a reading is recorded above; the model still answers it,
    # with the correction in context (see _answer_reading).

    # ---------- calibration phase (pilot bypass) ----------
    # The calibration and rectification turn handlers below are dormant. In
    # particular, typing "check my birth time" must not re-enter them. If an
    # older conversation carries one of their states, recover it into ordinary
    # open chat instead of surfacing the retired flow.
    if conv.state in ("cal_intro", "cal_events", "cal_ask", "cal_followup", *RECTIFY_STATES):
        conv.state = "open"
        conv.pending_event_id = ""

    # ---------- open chat ----------
    _open_turn(db, conv, profile, facts, birth, text, on_delta)
    if conv.state == "open":
        _maybe_ask_followup(db, conv, profile, conv.messages[start_len:])
    db.flush()
    return conv.messages[start_len:]


# anything question- or intent-shaped is never a calibration answer
_QUESTIONISH = re.compile(
    r"(tell me|what|when|why|how|show|will|would|future|chart|kundli|ignore|"
    r"predict|read my|\?)", re.I)


def _classify_answer(text: str) -> str | None:
    t = _norm_reply(text)
    if t in ANSWER_MAP:
        return ANSWER_MAP[t]
    if _QUESTIONISH.search(t) or len(t) >= 60 or (
            detect_domain(t) and re.search(r"\b(?:actually|instead|let.s discuss|i meant|talk about)\b", t)):
        return None
    # word-boundary matching, longest keys first — substring matching once
    # misread "...future now" as the answer "no"
    for k in sorted(ANSWER_MAP, key=len, reverse=True):
        if re.search(rf"\b{re.escape(k)}\b", t):
            return ANSWER_MAP[k]
    return None


_ANSWER_LEAD = re.compile(
    r"^\s*(yes|yeah|yep|haan|ha|no|nope|nahi|nahin|not really|partly|partially|not sure|"
    r"i don'?t know|don'?t remember)\b[\s,.;:!—–-]*(?:(?:but|and|though|also|actually)\b[\s,]*)?(.*)$",
    re.I | re.S)
_LEAD_MAP = {"yeah": "yes", "yep": "yes", "haan": "yes", "ha": "yes", "nope": "no", "nahi": "no",
             "nahin": "no", "not really": "no", "partly": "partial", "partially": "partial",
             "i don't know": "unknown", "i dont know": "unknown", "don't remember": "unknown",
             "dont remember": "unknown", "not sure": "unknown"}


def _split_answer(text: str) -> tuple[str | None, str]:
    """A check answer followed by free text ("yes but I want to ask about my
    marriage", "no, I was in college then") -> (answer, remainder). The
    remainder is '' when the message is only an answer (including the button
    labels and their usual wording)."""
    norm = _norm_reply(text)
    if norm in ANSWER_MAP or norm in {_norm_reply(o) for o in CHECK_OPTIONS}:
        return _classify_answer(text), ""
    m = _ANSWER_LEAD.match(text.strip().replace("’", "'"))
    if not m:
        return None, ""
    rest = m.group(2).strip()
    # what is left after removing answer phrases ("that happened", "different time")
    residue = re.sub(r"\b(?:that|it|this)?\s*(?:" + "|".join(
        re.escape(k) for k in sorted(ANSWER_MAP, key=len, reverse=True)) + r"|different time|happened)\b",
        " ", rest.lower())
    if len(re.findall(r"\w+", residue)) < 3:
        return None, ""
    word = m.group(1).lower()
    return _LEAD_MAP.get(word, ANSWER_MAP.get(word, "yes" if word == "yes" else "no")), rest


def _finish_checks_quietly(db, conv, profile):
    """Settle the calibration state without posting the outcome message
    (the user moved on to their own question)."""
    evs = db.query(CalibrationEvent).filter(CalibrationEvent.profile_id == profile.id).all()
    outcome = calibration.calibration_outcome([
        {"user_feedback": e.user_feedback, "matched": e.matched, "event_id": e.event_id} for e in evs])
    if outcome["state"] == "uncalibrated" and profile.rectified_from:
        _restore_original_time(db, profile)
        return
    profile.calibration_state = outcome["state"]
    profile.predictions_allowed = outcome["predictions_allowed"]


_MILESTONE_YEAR = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")
_MONTH_WORDS = {m: i for i, m in enumerate(
    ("january february march april may june july august september "
     "october november december").split(), 1)}


def _milestones_from_entries(db, profile, entries) -> list:
    """Confirmed life events the user mentions become structured facts
    (UserMilestone): they feed the look-back bundle and the birth-time check,
    and are never re-asked. A correction ("actually, it was 2018") replaces the
    earlier date for that domain instead of adding a second event."""
    existing = db.query(UserMilestone).filter_by(profile_id=profile.id).all()
    # only persisted rows may be deleted — rows created in this same call are
    # still transient and db.delete() would raise InvalidRequestError
    persisted = list(existing)
    known = {(m.domain, m.year, m.month) for m in existing}
    out = []
    for e in entries:
        if e.get("kind") != "milestone" or not e.get("domain"):
            continue
        quote = e.get("quote") or ""
        ym = _MILESTONE_YEAR.search(quote)
        if not ym:
            continue
        month = next((n for name, n in _MONTH_WORDS.items() if name in quote.lower()), None)
        key = (e["domain"], int(ym.group(1)), month)
        if e.get("correction"):
            # a correction replaces the latest stated date for that domain —
            # other confirmed events there (an earlier job change, a promotion)
            # are real history and stay
            target = next((m for m in reversed(persisted)
                           if m.domain == e["domain"] and (m.year, m.month) != (key[1], key[2])),
                          None)
            if target is not None:
                db.delete(target)
                persisted.remove(target)
                existing.remove(target)
                known.discard((target.domain, target.year, target.month))
            # rows added earlier in this same call are still transient — drop
            # the latest pending one rather than db.delete()ing it
            pending = next((r for r in reversed(out)
                            if r.domain == e["domain"] and (r.year, r.month) != (key[1], key[2])),
                           None)
            if pending is not None:
                out.remove(pending)
                existing.remove(pending)
                known.discard((pending.domain, pending.year, pending.month))
        if key in known or (e["domain"], key[1], None) in known:
            continue
        known.add(key)
        row = UserMilestone(profile_id=profile.id, domain=e["domain"],
                            description=quote[:200], year=key[1], month=month)
        existing.append(row)
        out.append(row)
    return out


def _reply_chunks(reply, size=140):
    """Emit the verified reply in sentence-sized pieces so the stream reads live
    without ever showing unchecked text."""
    start = 0
    for m in re.finditer(r"(?<=[.!?।])\s+|\n+", reply):
        if m.end() - start >= size:
            yield reply[start:m.end()]
            start = m.end()
    if start < len(reply):
        yield reply[start:]


def _calibration_turn(db, conv, profile, facts, text, on_delta):
    if conv.state == "cal_events":
        _own_events_turn(db, conv, profile, facts, text, on_delta)
        return
    ev = (db.query(CalibrationEvent)
          .filter(CalibrationEvent.event_id == conv.pending_event_id,
                  CalibrationEvent.profile_id == profile.id).first())

    # An answer that carries a question or a remark: record the answer word,
    # then let the conversation handle the rest of the message.
    if ev and conv.state == "cal_ask":
        answer, remainder = _split_answer(text)
        if answer and remainder:
            ev.user_feedback = {"yes": "confirmed", "partial": "partial",
                                "no": "rejected", "unknown": "unknown"}[answer]
            ev.matched = answer == "yes"
            db.flush()
            if _next_pending_event(db, conv, profile) is None:
                _finish_checks_quietly(db, conv, profile)
            else:
                profile.calibration_state = "skipped"
                profile.predictions_allowed = True
            conv.state = "open"
            conv.pending_event_id = ""
            _open_turn(db, conv, profile, reading_facts(profile), birth_input(profile), remainder, on_delta)
            return

    norm = _norm_reply(text)
    skip = norm in (_norm_reply(CONTINUE), "skip checks", "skip the checks", "skip calibration",
                    "continue", "skip for now") or (norm == "skip" and conv.state != "cal_followup")
    asks_about_check = re.fullmatch(r"(why|why (?:this question|are you asking(?: this)?)|"
                                    r"how do you know|show me the calculation)[?!. ]*", norm)
    if ev and asks_about_check:
        _add_msg(db, conv, "assistant",
                 f"The chart points to {ev.domain} between {ev.predicted_window_start} and "
                 f"{ev.predicted_window_end}. Does that period fit what you remember?",
                 kind="options", meta={"options": CHECK_OPTIONS, "event_id": ev.event_id})
        return

    # Keep factual lookups available without interrupting the check (or its date follow-up).
    if ev and (PANCHANG_PAT.search(text) or DAILY_PAT.search(text)):
        _panchang_reply(db, conv, profile, facts, birth_input(profile), text.lower())
        if conv.state == "cal_ask":
            _ask_event(db, conv, ev)
        return

    # chart requests are factual — answer them without losing the pending check
    if ev and conv.state == "cal_ask" and language.show_chart(text, detect_varga(text)):
        varga = detect_varga(text.lower()) or "D1"
        data = facts["vargas"].get(varga)
        if data:
            _add_msg(db, conv, "assistant",
                     f"Here's {_words(profile)['poss']} {varga} chart.",
                     kind="chart", meta={"varga": varga, "chart": moonmode.merge_markers(facts, data, varga),
                                         **({"chandra_lagna": True} if moonmode.is_unknown(profile) else {})})
            _ask_event(db, conv, ev, first=False)
            return

    feedback = _classify_answer(text)
    year_match = _YEAR_RE.search(text)
    date_reply = conv.state == "cal_followup" and (
        norm in ("not sure", "don't know", "skip", "don't remember")
        or (year_match and not _QUESTIONISH.search(text)
            and (int(year_match[1]) <= date.today().year or norm == year_match[1])))
    if skip or (feedback is None and not date_reply):
        profile.calibration_state = "skipped"
        profile.predictions_allowed = True
        conv.state = "open"
        conv.pending_event_id = ""
        if skip:
            invite_reading(db, conv, profile)
        else:
            _open_turn(db, conv, profile, facts, birth_input(profile), text, on_delta)
        return

    if conv.state == "cal_followup" and ev:
        # expect a month/year
        m = re.search(r"(20\d\d|19\d\d)", text)
        mon = _MONTH_RE.search(text)
        if not m:
            if _norm_reply(text) in ("not sure", "don't know", "skip", "don't remember"):
                _advance_calibration(db, conv, profile,
                                     note="That's okay — I'll leave the actual date unknown.")
                return
            _add_msg(db, conv, "assistant",
                     "Roughly which year did it happen? You can also say 'not sure'.")
            return
        year = int(m.group(1))
        if year < profile.year or year > date.today().year:
            _add_msg(db, conv, "assistant", "Please give a year between the birth year and today.")
            return
        ev.actual_date = f"{year}-{mon.group(1)[:3] if mon else ''}".strip("-")
        _advance_calibration(db, conv, profile,
                             note="Noted — the timing was different. I'll remember the actual period.")
        return

    if conv.state == "cal_intro":
        if _ensure_events(db, profile, facts) < 2:
            _mark_insufficient(db, conv, profile)
            return
        ev = _next_pending_event(db, conv, profile)
        if ev:
            _ask_event(db, conv, ev, first=True)
            return

    if ev is None:
        conv.state = "open"
        _add_msg(db, conv, "assistant", "What would you like to explore?")
        return

    if feedback == "partial":
        ev.user_feedback = "partial"
        ev.matched = False
        conv.state = "cal_followup"
        _add_msg(db, conv, "assistant",
                 "When do you remember it happening? "
                 "A month and year is enough, or just the year.")
        return

    _CANON = {"yes": "confirmed", "partial": "partial",
              "no": "rejected", "unknown": "unknown"}
    ev.user_feedback = _CANON[feedback]
    ev.matched = (feedback == "yes")
    _advance_calibration(db, conv, profile)


def _advance_calibration(db, conv, profile, note=None):
    if note:
        _add_msg(db, conv, "assistant", note)
    ev = _next_pending_event(db, conv, profile)
    if ev is not None:
        _ask_event(db, conv, ev, first=False)
        return
    # done — outcome
    evs = (db.query(CalibrationEvent)
           .filter(CalibrationEvent.profile_id == profile.id).all())
    outcome = calibration.calibration_outcome([
        {"user_feedback": e.user_feedback, "matched": e.matched, "event_id": e.event_id} for e in evs])
    profile.calibration_state = outcome["state"]
    profile.predictions_allowed = outcome["predictions_allowed"]
    if outcome["state"] == "uncalibrated":
        if profile.rectified_from:
            # the checks at an ADJUSTED time failed too — never leave the user
            # on a time that matched neither their input nor their history
            _restore_original_time(db, profile)
            _add_msg(
                db, conv, "assistant",
                f"The adjusted time didn't match {_words(profile)['poss']} past either, so I've "
                "gone back to the time you entered.")
        _enter_rectify(db, conv, profile)
        return
    conv.state = "open"
    conv.pending_event_id = ""
    _add_msg(db, conv, "assistant", outcome["label"] + " What would you like to explore?")


# ------------------------------------------------------------------ rectification

EDIT_BIRTH = "Edit birth details"
SHARE_EVENTS = "Share life events"
CHECK_NOW = "That's all, check my time"
_ACTIONS = {EDIT_BIRTH: "edit_birth"}
MAX_MILESTONES = 5


def _stamp(profile: BirthProfile) -> str:
    return (f"{profile.year:04d}-{profile.month:02d}-{profile.day:02d} "
            f"{profile.hour:02d}:{profile.minute:02d}:{(profile.second or 0):02d}")


def _refresh_offset(profile: BirthProfile, dt: datetime):
    """Re-derive the UTC offset for `dt` using the profile's stored time basis."""
    basis = profile.time_basis or "zone"
    if basis == "manual" and profile.utc_offset_manual is not None:
        profile.utc_offset_hours = profile.utc_offset_manual
        return
    try:
        r = geo.resolve_offset(
            profile.latitude, profile.longitude, dt, country=profile.place_country,
            state=profile.place_state, basis=basis, manual_offset=profile.utc_offset_manual,
            fold=profile.dst_fold if profile.dst_fold is not None else 0)
    except geo.NonexistentTime:
        return                      # a rectified time inside a DST gap keeps the old offset
    profile.utc_offset_hours = r["offset_hours"]
    profile.offset_source = r["source"]
    profile.tz_warnings = json.dumps(r["warnings"])
    profile.tzdb_version = r["tzdb_version"]


def _set_time(profile: BirthProfile, dt: datetime):
    profile.year, profile.month, profile.day = dt.year, dt.month, dt.day
    profile.hour, profile.minute, profile.second = dt.hour, dt.minute, dt.second
    # the date may have shifted, so re-derive the UTC offset on the stored time basis
    _refresh_offset(profile, dt)
    profile.chart_json = None
    profile.calc_fingerprint = birth_fingerprint(birth_input(profile))


def _apply_birth_time(db: Session, profile: BirthProfile, nb: BirthInput):
    """Adopt a rectified time, remembering the user's original once."""
    if not profile.rectified_from:
        profile.rectified_from = _stamp(profile)
    _set_time(profile, datetime(nb.year, nb.month, nb.day, nb.hour, nb.minute, nb.second))


def _restore_original_time(db: Session, profile: BirthProfile):
    _set_time(profile, datetime.strptime(profile.rectified_from, "%Y-%m-%d %H:%M:%S"))
    profile.rectified_from = None
    profile.rectification_attempted = True
    profile.calibration_state = "uncalibrated"
    profile.predictions_allowed = True
    # the rejected checks belonged to the adjusted chart
    db.query(CalibrationEvent).filter(CalibrationEvent.profile_id == profile.id).delete()
    db.flush()


def _start_fresh_checks(db: Session, conv: Conversation, profile: BirthProfile):
    """Three NEW checks for the (re)timed chart."""
    conv.state = "cal_intro"
    conv.pending_event_id = ""
    profile.calibration_state = "pending"
    profile.predictions_allowed = False
    if _ensure_events(db, profile, chart_facts(profile)) < 2:
        _mark_insufficient(db, conv, profile)
        return
    ev = _next_pending_event(db, conv, profile)
    if ev:
        _ask_event(db, conv, ev, first=False)


def _complete_milestones(db: Session, profile: BirthProfile) -> list:
    return [m for m in profile.milestones if m.domain]


def rectify_invite(profile: BirthProfile) -> tuple[str, list[str]]:
    options = [CONTINUE]
    if not profile.milestone_search_done:
        options.append(SHARE_EVENTS)
    options.append(EDIT_BIRTH)
    text = reading_note(profile)
    if not profile.milestone_search_done:
        text += (f" Could you share two or three significant events from {_words(profile)['poss']} life "
                 "with an approximate year? A month helps if you remember it. "
                 "You can send them together or one at a time, or continue with the reading.")
    else:
        text += " What would you like to explore?"
    return text, options


def _enter_rectify(db: Session, conv: Conversation, profile: BirthProfile):
    conv.state = "rectify" if profile.milestone_search_done else "rectify_collect"
    conv.pending_event_id = ""
    text, options = rectify_invite(profile)
    _add_msg(db, conv, "assistant", text, kind="options",
             meta={"options": options, "actions": _ACTIONS, **_notice_meta(profile)})


_MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
_MONTH_NAME = (r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
               r"aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?")
_MONTH_RE = re.compile(r"\b(" + _MONTH_NAME + r")\b", re.I)
_YEAR_RE = re.compile(r"\b(19\d\d|20\d\d)\b")
_NUM_MONTH_RE = re.compile(r"\b(\d{1,2})[/-](?:19|20)\d\d\b|\b(?:19|20)\d\d[/-](\d{1,2})\b")
# a first-person past event, not a question about a year
_EVENT_CUE = re.compile(
    r"\b(started|start|joined|married|marriage|wedding|engaged|divorced|separated|moved|"
    r"relocated|shifted|graduated|graduation|passed|cleared|enrolled|admitted|finished|"
    r"completed|began|got|had|lost|left|quit|resigned|promoted|hired|fired|retired|"
    r"bought|sold|inherited|became|born|died|passed away|surgery|accident|launched|founded)\b",
    re.I)
_EVENT_DOMAIN = [
    ("relationship", r"marri|wedding|engag|divorc|separated|spouse|\bwife\b|husband|"
                     r"\bchild\b|\bbaby\b|\bson\b|daughter"),
    ("education", r"graduat|degree|college|school|universit|\bexams?\b|\bcourse\b|enrol|"
                  r"admitted|studies|\bstudy|\bmba\b|\bphd\b|masters|bachelor"),
    ("career", r"\bjobs?\b|joined|hired|fired|promot|resign|\bquit\b|retire|career|"
               r"business|company|\bwork|office|launched|founded"),
    ("relocation", r"\bmoved\b|\bmove\b|relocat|shifted|abroad|new city|emigrat|immigrat|settled"),
    ("finance", r"bought|\bsold\b|\bloan\b|\bdebt\b|inherit|invest|\bhouse\b|\bflat\b|"
                r"property|money|salary"),
    ("health", r"surgery|hospital|\bill\b|illness|\bsick\b|accident|diagnos|injur|health"),
]
_DOMAIN_WORDS = {"career": "career", "job": "career", "work": "career",
                 "education": "education", "study": "education", "studies": "education",
                 "relationship": "relationship", "marriage": "relationship", "family": "relationship",
                 "relocation": "relocation", "move": "relocation", "moving": "relocation",
                 "finance": "finance", "money": "finance", "health": "health"}


def _event_domain(text: str) -> str | None:
    t = text.lower()
    for dom, pat in _EVENT_DOMAIN:
        if re.search(pat, t):
            return dom
    return detect_domain(text)


def looks_like_event(text: str) -> bool:
    t = text.lower()
    if "?" in t or re.search(r"\b(will|would|when|what|which|how|should|shall|want|wish|hope|plan|planning|"
                             r"thinking|tell|ask|know|help|suggest|advice|advise|explain)\b", t):
        return False
    return bool(_YEAR_RE.search(t) and _EVENT_CUE.search(t))


def parse_milestones(text: str, born: date, today: date) -> tuple[list[dict], list[str]]:
    """Split a message into dated events. Returns (events, problems); each
    event is {year, month, domain, description}."""
    events, problems = [], []
    clauses = re.split(r"[;\n]|\.\s+|\.$|,\s*(?=[a-z])|\band then\b|\band\b(?=[^0-9]*\b(?:19|20)\d\d)",
                       text, flags=re.I)
    # a clause without a year belongs with its neighbour ("In 2012, I joined X")
    merged, carry = [], ""
    for raw in clauses:
        c = (raw or "").strip()
        if not c:
            continue
        if _YEAR_RE.search(c):
            merged.append((carry + " " + c).strip())
            carry = ""
        elif merged:
            merged[-1] += " " + c
        else:
            carry = (carry + " " + c).strip()
    for c in merged:
        ym = _YEAR_RE.search(c)
        year = int(ym.group(1))
        month = None
        nm = _NUM_MONTH_RE.search(c)
        if nm:
            month = int(nm.group(1) or nm.group(2))
        else:
            mm = _MONTH_RE.search(c)
            if mm:
                month = _MONTHS[mm.group(1).lower()[:3]]
        if month is not None and not 1 <= month <= 12:
            month = None
        when = f"{date(2000, month, 1):%B} {year}" if month else str(year)
        if (year, month or 12) < (born.year, born.month):
            problems.append(f"{when} is before you were born, so I've left it out.")
            continue
        if (year, month or 1) > (today.year, today.month):
            problems.append(f"{when} is in the future, so I can't use it as a past event.")
            continue
        events.append({"year": year, "month": month, "domain": _event_domain(c),
                       "description": c[:300]})
    return events, problems


def _describe(m) -> str:
    when = f"{date(2000, m.month, 1):%B} {m.year}" if m.month else str(m.year)
    return f"{m.domain}, {when}" if m.domain else when


def _rectify_options(profile: BirthProfile) -> list[str]:
    done = len(_complete_milestones(None, profile))
    options = [CHECK_NOW, CONTINUE, EDIT_BIRTH] if done >= 2 else [CONTINUE, EDIT_BIRTH]
    if profile.calibration_state == "pending":
        options.insert(0, QUESTIONS_INSTEAD)
    return options


def _ack_milestones(db, conv, profile, added: list, problems: list[str]):
    parts = []
    if added:
        parts.append("Got it — " + "; ".join(_describe(m) for m in added) + ".")
    parts.extend(problems)
    pending = [m for m in profile.milestones if not m.domain]
    if pending:
        conv.state = "rectify_domain"
        conv.pending_event_id = f"m:{pending[0].id}"
        parts.append(f"What kind of event was \"{pending[0].description[:80]}\" — career, "
                     "education, relationship, relocation, finance or health?")
        _add_msg(db, conv, "assistant", " ".join(parts), kind="options",
                 meta={"options": ["Career", "Education", "Relationship", "Relocation",
                                   "Finance", "Health"]})
        return
    done = len(_complete_milestones(db, profile))
    if done >= 3 or done >= MAX_MILESTONES:
        _add_msg(db, conv, "assistant", " ".join(parts) if parts else "Thanks.")
        _run_milestone_search(db, conv, profile)
        return
    conv.state = "rectify_collect"
    if done == 2:
        parts.append(f"One more would make the check stronger — or choose \"{CHECK_NOW}\".")
    elif done == 1:
        parts.append("One or two more, please — each with a month and year if you can.")
    else:
        parts.append("Please include the month and year, e.g. \"joined my first job in July 2012\".")
    _add_msg(db, conv, "assistant", " ".join(parts), kind="options",
             meta={"options": _rectify_options(profile), "actions": _ACTIONS})


def _run_milestone_search(db, conv, profile):
    ms = _complete_milestones(db, profile)
    profile.milestone_search_done = True
    res = calibration.search_with_milestones(birth_input(profile), chart_facts(profile),
                                             ms, engine)
    if res is None:
        conv.state = "rectify"
        conv.pending_event_id = ""
        _settle_pending(profile)
        _add_msg(db, conv, "assistant",
                 "The nearby times I checked didn't fit those events more closely. "
                 "I'll keep the recorded time and treat dates as approximate. What would you like to explore?",
                 kind="options", meta={"options": [CONTINUE, EDIT_BIRTH], "actions": _ACTIONS})
        return
    nb = res["birth"]
    sign = "+" if res["delta_minutes"] > 0 else ""
    hhmm = f"{nb.hour:02d}:{nb.minute:02d}"
    conv.state = "rectify_confirm"
    conv.pending_event_id = (f"t:{nb.year:04d}-{nb.month:02d}-{nb.day:02d} "
                             f"{nb.hour:02d}:{nb.minute:02d}:{nb.second:02d}")
    _add_msg(db, conv, "assistant",
             f"Your events line up noticeably better with a birth time of {hhmm} "
             f"({sign}{res['delta_minutes']} min from what you entered). If you'd like, I'll "
             "use that time for the chart and offer three new checks.",
             kind="options", meta={"options": [f"Yes, use {hhmm}", "No, keep my time"]})


def _asked_for_events(conv) -> bool:
    """True when the latest assistant message explicitly asked for dated
    events (after "Share life events", or a follow-up asking for more)."""
    last = next((m for m in reversed(conv.messages[:-1]) if m.role == "assistant"), None)
    return bool(last and re.search(r"Tell me 2–3 significant events|3–5 major events|One or two more|One more would make|"
                                   r"Please include the month and year|What kind of event", last.content or ""))


def _rectify_turn(db, conv, profile, facts, birth, text, on_delta=None):
    """Turn handler for a chart that failed calibration. Collects dated
    milestones for an optional birth-time check."""
    norm = _norm_reply(text)

    if norm == _norm_reply(QUESTIONS_INSTEAD) and profile.calibration_state == "pending":
        _start_generated_checks(db, conv, profile, facts)
        return

    if norm in (_norm_reply(CONTINUE), "continue", "skip", "skip for now"):
        conv.state = "open"
        conv.pending_event_id = ""
        _settle_pending(profile)
        _add_msg(db, conv, "assistant", "What would you like to explore in the chart?")
        return

    if conv.state == "rectify_confirm":
        proposed_time = conv.pending_event_id.split(" ")[-1][:5]
        if norm in ("yes", f"yes, use {proposed_time}"):
            stamp = conv.pending_event_id[2:]
            nb = datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S")
            _apply_birth_time(db, profile, BirthInput(
                name="", year=nb.year, month=nb.month, day=nb.day, hour=nb.hour,
                minute=nb.minute, second=nb.second, lat=0, lon=0, tz_offset=0,
                place_label=""))
            db.query(CalibrationEvent).filter(
                CalibrationEvent.profile_id == profile.id).delete()
            db.flush()
            _add_msg(db, conv, "assistant", f"The chart now uses {nb:%H:%M}.")
            _start_fresh_checks(db, conv, profile)
            return
        if norm in ("no", "no, keep my time"):
            conv.state = "rectify"
            conv.pending_event_id = ""
            _settle_pending(profile)
            _add_msg(db, conv, "assistant",
                     "I'll keep the time you entered. What would you like to explore?",
                     kind="options", meta={"options": [EDIT_BIRTH], "actions": _ACTIONS})
            return
        # Other questions continue with the current birth time.

    if norm == _norm_reply(EDIT_BIRTH):
        _add_msg(db, conv, "assistant",
                 f"Open the menu (top right) and choose \"{EDIT_BIRTH}\".")
        return

    if norm == _norm_reply(SHARE_EVENTS) and not profile.milestone_search_done:
        conv.state = "rectify_collect"
        _add_msg(db, conv, "assistant",
                 f"Tell me 2–3 significant events from {_words(profile)['poss']} life with the "
                 "month and year — for example "
                 "\"started my first job in July 2012\", \"got married March 2016\", "
                 "\"moved to Pune in 2019\". You can send them together or one at a time.")
        return

    if norm == _norm_reply(CHECK_NOW) and not profile.milestone_search_done:
        if len(_complete_milestones(db, profile)) >= 2:
            _run_milestone_search(db, conv, profile)
        else:
            _add_msg(db, conv, "assistant", "I need at least two dated events first.")
        return

    # panchang is factual — answer before the milestone parse so a dated
    # panchang question can't be swallowed as a life-event entry
    if PANCHANG_PAT.search(text.lower()) or DAILY_PAT.search(text.lower()):
        _panchang_reply(db, conv, profile, facts, birth, text.lower())
        return

    if conv.state == "rectify_domain":
        mid = conv.pending_event_id[2:] if conv.pending_event_id.startswith("m:") else ""
        m = next((x for x in profile.milestones if str(x.id) == mid), None)
        dom = _DOMAIN_WORDS.get(norm)
        if m is not None and dom:
            m.domain = dom
            conv.pending_event_id = ""
            _ack_milestones(db, conv, profile, [m], [])
            return
        conv.state = "rectify_collect"   # they moved on to a new event

    # Parse life events only when the user is clearly answering the request
    # for them: a first-person dated event, or any dated line right after the
    # explicit "tell me 2-3 events" / "one more, please" prompt. Other free
    # text (including dated statements made in passing) goes to the
    # conversation.
    year = _YEAR_RE.search(text)
    dated_reply = (conv.state == "rectify_collect" and year and int(year[1]) <= date.today().year
                   and not _QUESTIONISH.search(text) and _asked_for_events(conv))
    if not profile.milestone_search_done and (looks_like_event(text) or dated_reply):
        if _collect_milestones(db, conv, profile, text):
            return

    conv.state = "open"
    conv.pending_event_id = ""
    _open_turn(db, conv, profile, facts, birth, text, on_delta)


def _grounding(facts, analysis, history, context_note, remembered, domain=None, birth=None, today=None):
    # Newer providers accept the user's own messages and the context note so
    # that dates the user stated are not treated as inventions.
    try:
        return providers.grounding_text(facts, analysis, messages=history,
                                        context_note=context_note, memory=list(remembered or ()),
                                        domain=domain, birth=birth, today=today)
    except TypeError:
        return providers.grounding_text(facts, analysis)


def _stated_facts(conv, profile, *, include_family=True) -> list[str]:
    return [e["quote"] for e in memory.saved(conv.messages, profile.calc_fingerprint)
            if (e.get("kind") in ("personal", "milestone") or (include_family and e.get("kind") == "family"))
            and e.get("slot") != "goal" and e.get("quote")][:5]


def _situation(conv, profile):
    if _is_other(profile) or is_minor(profile):
        return circumstances.Situation()
    return circumstances.resolve(memory.saved(conv.messages, profile.calc_fingerprint))


_WANTS_DETAIL = re.compile(
    r"\b(detail(?:ed|s)?|in[- ]depth|elaborate|explain|reasoning|reason|why|how come|step[- ]by[- ]step|"
    r"full (?:analysis|reading|report)|complete (?:analysis|reading|report)|breakdown|calculations?|evidence|"
    r"thoroughly|everything about|show your work|how did you (?:get|arrive|calculate|compute)|proof)\b", re.I)
# “Why?” asks for a reason, which needn't become a full reading.
_LONG_READING = re.compile(
    r"\b(?:detail(?:ed|s)?|in[- ]depth|elaborate|step[- ]by[- ]step|breakdown|thoroughly|"
    r"(?:full|complete|comprehensive|deep) (?:analysis|reading|report|interpretation)|"
    r"everything about|show your work|vistaar|vistar|gehra[iy])\b|"
    r"विस्तार|विस्तृत|गहराई|डिटेल|पूरा विश्लेषण", re.I)
MAX_DEFAULT_WORDS = 100


def _last_user_text(history) -> str:
    for m in reversed(history or []):
        if m.get("role") == "user":
            return m.get("content", "") or ""
    return ""


def _shorten_if_needed(reply, provider, history, facts, analysis, context_note, remembered, allow_external,
                       book_context="", palm_context="", number_context=""):
    """Replies are concise unless the user asked for detail: one rewrite pass
    when the model ran long anyway."""
    if provider == "offline" or _LONG_READING.search(_last_user_text(history)):
        return reply
    if len(reply.split()) <= MAX_DEFAULT_WORDS:
        return reply
    try:
        shorter, prov = providers.regenerate_with_issues(
            history, facts, analysis, reply,
            ["Rewrite in 30–100 words in the client's language. Preserve the answer, dates, uncertainty, "
             "source attribution and one relevant chart clue. Keep the personal detail that matters. "
             "Remove repetition and unnecessary terminology."],
            allow_external=allow_external, context_note=context_note, consultation_memory=remembered,
            **_generate_extras(book_context=book_context or None, palm_context=palm_context or None,
                               number_context=number_context or None))
    except Exception:
        log.exception("shorten pass failed")
        return reply
    if prov != "offline" and shorter and 0 < len(shorter.split()) < len(reply.split()):
        return shorter
    return reply


# Mechanical detail a gist reply should never show: counts, degrees, internal
# method/check names and karaka titles. Calculation stays in the backend; the
# client hears only the conclusion unless they ask for the reasoning.
_JARGON_SEARCH = re.compile(
    r"\b\d+\s*(?:bindus?|points?)\b|\b\d+(?:\.\d+)?\s*(?:°|degrees?)\b|"
    r"\b(?:yogakaraka|atmakaraka|amatyakaraka|darakaraka|gnatikaraka|putrakaraka|"
    r"matrukaraka|pitrukaraka|bhratrukaraka)\b|"
    r"\b(?:shadbala|ashtakavarga|sarvashtakavarga|kakshya)\b|"
    r"\b(?:vimshottari|yogini|sudarshana|ashtottari|jaimini|parashari?|varshaphal\w*)\b|"
    r"\b(?:P[1-4]|gate\s*\d+)\b", re.I)
_ORDINAL_WORDS = {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth", 6: "sixth",
                  7: "seventh", 8: "eighth", 9: "ninth", 10: "tenth", 11: "eleventh",
                  12: "twelfth"}
# A reply declining or hedging a forecast must keep that stance word for word;
# a paraphrase can flip it into a promise.
_ABSTENTION = re.compile(
    r"\bdoesn'?t (?:strongly |clearly )?promise\b|\bdoes not (?:strongly |clearly )?promise\b|"
    r"\bnot (?:clearly )?indicated\b|\bno (?:clear |strong )?indication\b|\bcannot promise\b|"
    r"\bnot (?:favou?rable|supported|promised)\b|\bunlikely\b|\bdon'?t see\b|\bdoes not see\b", re.I)


def _scrub_calc_detail(reply: str) -> str:
    """Deterministic jargon fallback when no model can rewrite: drop the
    sentences carrying counts/degrees/system names and write remaining
    ordinals as words ("10th house" -> "tenth house")."""
    paragraphs = []
    for paragraph in re.split(r"\n\s*\n", reply):
        sentences = re.split(r"(?<=[.!?])\s+", paragraph)
        cleaned = " ".join(s for s in sentences if not _JARGON_SEARCH.search(s)).strip()
        if cleaned:
            paragraphs.append(cleaned)
    text = "\n\n".join(paragraphs)
    return re.sub(r"\b(\d{1,2})(st|nd|rd|th)\b",
                  lambda m: _ORDINAL_WORDS.get(int(m.group(1)), m.group(0)), text)


# Strip only an unrequested method label/preamble. Keep the substantive answer,
# any attribution and its uncertainty intact, even on a detailed astrology question.
_METHOD = (r"active listening|emotional mirroring|reflective questioning|psychological observation|"
           r"contextual inference|linguistic analysis|cold reading|hot reading|rainbow ruse|"
           r"barnum(?:[- ]style)? (?:effect|reflection)|character reflections|"
           r"मनोवैज्ञानिक अवलोकन|सक्रिय श्रवण")
_METHOD_PREFIX = re.compile(
    rf"^(?:(?:using|through|based on|applying) (?:my )?(?:{_METHOD})[,，]|"
    rf"(?:{_METHOD})\s*[:—-])\s*", re.I)


def _consultation_prose(reply, question):
    if re.search(_METHOD, question, re.I):
        return reply
    result = []
    for line in reply.splitlines():
        if re.match(r"^(?:sources?|स्रोत)\s*:", line.strip(), re.I) and result:
            continue
        trimmed = _METHOD_PREFIX.sub("", line)
        if trimmed and trimmed != line:
            trimmed = trimmed[0].upper() + trimmed[1:]
        result.append(trimmed)
    return "\n".join(result).strip() or reply


def _dejargon_if_needed(reply, provider, history, facts, analysis, context_note, remembered,
                        allow_external, book_context="", palm_context="", number_context=""):
    """A gist reply shows no calculation detail. One rewrite pass when the
    model leaks it anyway; sentence-drop scrub when no model is reachable."""
    question = _last_user_text(history)
    if provider == "offline" or _WANTS_DETAIL.search(question) or _LONG_READING.search(question):
        return reply
    if not _JARGON_SEARCH.search(reply):
        return reply
    if _ABSTENTION.search(reply):
        # a rewrite could turn "the chart doesn't promise this" into a promise;
        # scrub verbatim instead so the refusal survives word for word —
        # and if the refusal itself carried jargon, keep it rather than blank
        return _scrub_calc_detail(reply) or reply
    try:
        cleaner, prov = providers.regenerate_with_issues(
            history, facts, analysis, reply,
            ["The reply shows backend calculation detail the user never asked for. Rewrite keeping the "
             "same answer in everyday words: no bindu or point counts, no degrees, no house numbers, no "
             "method names (Vimshottari, Ashtakavarga, Sudarshana), no karaka titles (yogakaraka and the "
             "rest), no gate or pillar labels. A human astrologer would say 'Saturn is strong in your "
             "chart', not cite the measurement."],
            allow_external=allow_external, context_note=context_note,
            consultation_memory=remembered, **_generate_extras(book_context=book_context or None, palm_context=palm_context or None,
                               number_context=number_context or None))
        if prov != "offline" and cleaner and cleaner.strip():
            return cleaner
    except Exception:
        log.exception("dejargon pass failed")
    # never blank the reply: if every sentence carried jargon, keep the original
    return _scrub_calc_detail(reply) or reply


def _generate_extras(**wanted) -> dict:
    """Optional kwargs (domain/birth/today) passed only when providers.generate accepts them."""
    try:
        params = inspect.signature(providers.generate).parameters
    except (TypeError, ValueError):
        return {}
    accepts_kwargs = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    return {k: v for k, v in wanted.items() if (accepts_kwargs or k in params) and v is not None}


def palm_chart_context(profile, focus: str) -> dict:
    """Only the active profile's cached natal placements, without birth or identity data."""
    if (not profile.chart_json or is_minor(profile) or detect_domain(focus) == "health"
            or providers._health_relevant([{"role": "user", "content": focus}], None)):
        return {}
    try:
        if profile.calc_fingerprint != birth_fingerprint(birth_input(profile)):
            return {}
        facts = json.loads(profile.chart_json)
        exact = profile.birth_time_precision == "exact"
        # A placeholder birth time cannot support houses or a fast-moving Moon.
        placements = {}
        for name, planet in facts["planets"].items():
            if not exact and name == "Moon":
                continue
            placements[name] = {"sign": planet["sign_name"]}
            if exact:
                placements[name]["house"] = planet["house"]
        return {"placements": placements, "time_precision": profile.birth_time_precision} if placements else {}
    except (KeyError, TypeError, ValueError, AttributeError):
        return {}


_THREE_METHODS = re.compile(
    r"(?:all three|three methods|तीनों).{0,50}(?:agree|point|support|confirm|सहमत|संकेत)|"
    r"(?:agree|concur|अंक).{0,30}(?:all three|तीनों)", re.I)


_AGREEMENT = re.compile(r"\b(?:agree|agrees|concur|converge|(?:both|all|together)\s+(?:suggest|point|indicate|show|highlight|confirm|support|reflect)|shared theme|"
                        r"same conclusion|corroborate|(?:point(?:s|ed)? to|suggest(?:s|ed)?|show(?:s|ed)?|"
                        r"highlight(?:s|ed)?) (?:the )?same|(?:are |is )?aligned|align(?:s|ed)?)\b|सहमत|साझा संकेत", re.I)
_COMPARISON_METHODS = {
    "chart": re.compile(r"kund[al]+i|(?:birth |natal )?chart|कुंडली", re.I),
    "palm": re.compile(r"palm|(?:head|heart|life|fate|sun|marriage|money) line|हस्तरेखा|हथेली|भाग्य रेखा|हृदय रेखा|मस्तिष्क रेखा", re.I),
    "numbers": re.compile(r"numerolog|birth numbers?|mulank|bhagyank|personal year|lo shu|मूलांक|भाग्यांक|जन्म अंक|व्यक्तिगत वर्ष|अंक ज्योतिष|लो शू", re.I),
}


_MISSING_PALM = re.compile(
    r"(?:no |without |don.t have |cannot see |can.t see |need |upload |share |missing |no clear ).{0,45}"
    r"(?:palm|hand|photo)|(?:palm|photo|हथेली|हस्तरेखा).{0,42}(?:missing|unavailable|not available|नहीं|nahi)", re.I)


def _unverified_source(reply, sources, *, detail=False):
    """Validate writer prose before appending computed evidence, including cross-sentence claims."""
    for sentence, _ in verify.split_sentences(reply):
        if _COMPARISON_METHODS["palm"].search(sentence) and not _MISSING_PALM.search(sentence):
            if not sources.palm:
                return True
            for match in re.finditer(r"\b(head|heart|life|fate|sun|money|marriage) line\b", sentence, re.I):
                if match[1].lower() + "_line" not in sources.palm:
                    return True
        if _COMPARISON_METHODS["numbers"].search(sentence) or re.search(
                r"personal (?:year|month|day)|name number|life path|birth number|व्यक्तिगत (?:वर्ष|दिन|माह)", sentence, re.I):
            if detail or re.search(r"\d|\b(?:one|two|three|four|five|six|seven|eight|nine)\b|एक|दो|तीन|चार|पाँच|छह|सात|आठ|नौ", sentence, re.I):
                return True
        if re.search(r"(?:palm|numbers?|numerology|हथेली|अंक ज्योतिष).{0,22}"
                     r"(?:confirms? (?:it|this|the same)|agrees? with this|भी यही)", sentence, re.I):
            return True
    return False


def _comparison_issues(reply, result):
    available = [(numerology.THEMES[theme], {item.method for item in rows})
                 for theme, rows in result.agreement.items()]
    for sentence, _ in verify.split_sentences(reply):
        if re.search(r"\b(?:do not agree|does not agree|cannot agree|no shared theme)\b", sentence, re.I):
            continue
        methods = {method for method, pattern in _COMPARISON_METHODS.items() if pattern.search(sentence)}
        if _THREE_METHODS.search(sentence):
            methods = set(_COMPARISON_METHODS)
        elif len(methods) < 2 or not _AGREEMENT.search(sentence):
            continue
        if not any(methods <= shared and any(label.casefold() in sentence.casefold() for label in labels)
                   for labels, shared in available):
            return ["Use only the supported shared theme and name its contributing methods."]
    return []


def _is_grid_comparison(text):
    request = number_requests.classify(text)
    return request.combined and request.fields == ("grid",)


def _requested_grid(text, profile, today):
    if _is_grid_comparison(text):
        request = number_requests.classify(text)
        return number_requests.resolve(request, profile, today)
    return None


def _number_context(profile, today, domain, history, analysis, palm, *, bounds=None):
    if (domain == "health" or is_minor(profile) or not _external_ok(profile)
            or providers._health_relevant(history, analysis)):
        return ""
    question = _last_user_text(history)
    explicit = number_requests.classify(question).combined
    if not (domain or analysis or explicit):
        return ""
    # Prefer the resolved forecast window over a year mentioned in passing.
    years = set(re.findall(r"\b(?:19|20)\d{2}\b", question))
    window = ((analysis or {}).get("decision") or {}).get("window") or {}
    if window.get("start") and window.get("end"):
        years = {str(window[k])[:4] for k in ("start", "end")}
    year = next(iter(years)) if len(years) == 1 else ""
    on = date(int(year), 1, 1) if year.isdigit() and int(year) else today
    if grid := _requested_grid(question, profile, today):
        return ("\nRequested Lo Shu facts " + json.dumps(grid.facts, ensure_ascii=False)
                + ". Explain these grid facts alongside the relevant chart evidence. "
                  "The application shows the calculated grid. Do not switch to other numerology methods.")
    if window.get("start") and window.get("end"):
        bounds = tuple(date.fromisoformat(window[k]) for k in ("start", "end"))
    return number_library.context(profile, on, domain, palm=bool(palm),
                                  include_cycle=len(years) == 1, window=bounds)


def _palm_context(profile, domain=None, hand=None, *, structured=False) -> str:
    """Assembled palmistry prompt block when this profile has a stored palm scan."""
    if is_minor(profile) or domain == "health":
        return ""
    if hand == "both":
        pair = [_palm_context(profile, domain, side) for side in ("left", "right")]
        return "\n".join(pair) if all(pair) else ""
    data = palm_library.evidence_record(profile, hand=hand) if hand or structured else palm_library.saved(profile)
    context = providers.palm_prompt_block(data)
    if context:
        context += palm_library.prompt_context(data["sections"], domain)
    return context


@dataclass(frozen=True)
class _ReadingSources:
    palm: str = ""
    numbers: str = ""
    comparison: concurrence.Comparison | None = None


def _reading_sources(profile, today, domain, history, analysis, facts, *, bounds=None):
    if (domain == "health" or is_minor(profile) or not _external_ok(profile)
            or providers._health_relevant(history, analysis)):
        return _ReadingSources()
    question = _last_user_text(history)
    grid = _is_grid_comparison(question)
    event = ((analysis or {}).get("decision") or {}).get("event") or {}
    topic = "business" if event.get("event_type") == "business_launch" else domain
    side = re.search(r"\b(left|right|both) (?:my )?(?:hands?|palms?)\b", question, re.I)
    hand = side[1].lower() if side else None
    if re.search(r"दोनों (?:हाथ|हथेल)|dono(?:n)? (?:haath|palm)", question, re.I):
        hand = "both"
    palm = ""
    if not grid or _COMPARISON_METHODS["palm"].search(question):
        palm = _palm_context(profile, topic, hand, structured=bool(analysis and analysis.get("decision")))
    numbers = _number_context(profile, today, topic, history, analysis, palm, bounds=bounds)
    comparison = None
    if numbers and not grid:
        period = (analysis or {}).get("analysis_window") or {}
        if not bounds and period.get("start") and period.get("end"):
            bounds = tuple(date.fromisoformat(period[k]) for k in ("start", "end"))
        comparison = concurrence.for_profile(profile, facts, topic, include_palm=bool(palm), window=bounds, hand=hand)
        numbers += concurrence.prompt(comparison)
    return _ReadingSources(palm, numbers, comparison)


def _background_books(profile, history, facts, domain, window=None, *, focus=()):
    if (settings.LLM_PROVIDER == "offline" or not _external_ok(profile) or is_minor(profile)
            or profile.birth_time_precision != "exact" or providers._health_relevant(history, None)):
        return ""
    return book_library.background_context(facts, domain, window, focus=focus)


def _generate_reply(conv, profile, facts, birth, today, history, *, analysis=None, note="",
                    routing_seconds=0, remembered=(), constrain=True, domain=None, book_context="", system_suffix="",
                    sources=None, bounds=None, historical=False, focus_check=None):
    """The model writes the reply; deterministic code supplies the computed
    facts and analysis and checks the result. Returns (reply, provider)."""
    if "current_vimshottari" not in facts:
        facts = {**facts, "current_vimshottari": engine.running_vimshottari(
            birth, (today.year, today.month, today.day))}
    if moonmode.is_unknown(profile):
        # Lagna, Lagna houses, Lagna vargas, arudhas, KP and bhava never reach the model.
        facts = moonmode.chandra_facts(facts, birth, today, strict=True)
        analysis, constrain = None, False
    # The user's own profession, partner or personality must not become
    # evidence about a parent merely because they were discussed earlier.
    relative = bool(focus_check and focus_check.subject)
    situation = circumstances.Situation() if historical or relative else _situation(conv, profile)
    reports = retrospective.reported_events(profile, remembered, domain=domain, bounds=bounds) if historical else ()
    context_note = (_context_prefix(profile)
                    + dkp_context.build(profile, today, facts, () if relative else profile.milestones,
                                        stated_facts=() if historical or relative else _stated_facts(
                                            conv, profile, include_family=not focus_check),
                                        bounds=bounds, situation=situation, historical=historical) + "\n"
                    + "Use the supplied Vimshottari dates for period boundaries. Use the resolved event and "
                    "analysis window when supplied. Answer using the selected divisional chart when present. "
                    + note + " " + safety.context_note(_last_user_text(history), minor=is_minor(profile)))
    if _LONG_READING.search(_last_user_text(history)):
        context_note += "\nThe client requested detail. Expand the relevant chart connections in plain language."
    if observation := memory.listening_note(providers._prompt_history(history)):
        context_note += "\n" + observation
    question = _last_user_text(history)
    context_note += (" Answer each distinct part directly. Never reinterpret a user correction as a hit. "
                     "Keep an earlier decision and timing unchanged when explaining it.")
    if quality.EXCEPTIONAL.search(question):
        context_note += (" Separate aptitude from actual selection, extreme wealth or high office. "
                         "State that the specific achievement cannot be established. Give one supporting "
                         "factor and the strongest actual limitation. Avoid flattery.")
    sources = sources or _reading_sources(profile, today, domain, history, analysis, facts)
    palm_context, numbers, comparison = sources.palm, sources.numbers, sources.comparison
    extra = _generate_extras(domain=domain, birth=birth, today=today, book_context=book_context or None,
                             system_suffix=system_suffix or None,
                             palm_context=palm_context or None, number_context=numbers or None)
    reply, provider = providers.generate(
        history, facts=facts, analysis=analysis, context_note=context_note,
        # Wait for verification before sending any part of a reading to the client.
        allow_external=_external_ok(profile), on_delta=None,
        routing_seconds=routing_seconds, consultation_memory=remembered, **extra)
    if constrain and analysis and analysis.get("decision") and provider != "offline":
        reply = prediction.constrain_reply(reply, analysis, facts, history)

    if provider != "offline":
        reply = _consultation_prose(reply, _last_user_text(history))
        grounding = _grounding(facts, analysis, history, context_note, remembered, domain, birth, today)
        for attempt in range(2):
            if constrain and analysis and analysis.get("decision"):
                reply = prediction.constrain_reply(reply, analysis, facts, history)
            check = verify.verify_response(reply, facts, {"grounding_text": grounding, "citations_provided": False})
            errors = [issue["message"] for issue in quality.final_issues(
                question, reply, completion=providers.last_completion())]
            if focus_check:
                if issues := quality.interpretation_issues(reply, focus_check.recent, focus_check):
                    providers.trace_quality("interpretation_review")
                    errors.extend(issues)
            elif not (analysis or system_suffix or historical or comparison) and domain != "health":
                if issues := quality.interpretation_issues(reply, [m["content"] for m in history if m["role"] == "assistant"]):
                    providers.trace_quality("interpretation_review")
                    errors.extend(issues)
            if not system_suffix and (conflict := situation.conflict(reply)):
                errors.append(conflict)
            if reports and quality.claims_discovery(reply, reports):
                errors.append("Attribute the reported event to the user. Do not claim to have predicted it.")
            if _unverified_source(reply, sources, detail=bool(system_suffix)):
                errors.append("Omit unverified palm claims and numerical values. The app renders verified facts.")
            if comparison:
                errors.extend(_comparison_issues(reply, comparison))
            if not check["ok"]:
                providers.trace_quality("verification")
                errors.extend(check["issues"])
            if not errors:
                break
            providers.trace_quality("incomplete")
            if not attempt:
                try:
                    revised, source = providers.generate(
                        history, facts=facts, analysis=analysis, context_note=context_note +
                        " Rewrite the entire response using only the supplied evidence. " + " ".join(errors),
                        allow_external=_external_ok(profile), on_delta=None, routing_seconds=routing_seconds,
                        consultation_memory=remembered, **extra)
                    if source != "offline":
                        reply, provider = _consultation_prose(revised, question), source
                        continue
                except Exception:
                    log.exception("Reply repair failed")
            reply, provider = (quality.comparison_fallback(question) or
                               reply_language.choose("I couldn’t verify a complete answer. Please try again.",
                                                     "पूरा उत्तर जाँच नहीं पाया। फिर कोशिश करें।",
                                                     "Poora jawab verify nahi hua. Phir try karein.")), "offline"
            providers.trace_quality("incomplete_fallback")
            break
    if comparison and provider != "offline" and not system_suffix and number_requests.classify(question).combined:
        spoken = {name for name, pattern in _COMPARISON_METHODS.items() if pattern.search(reply)}
        available = {item.method for item in comparison.evidence}
        if available - spoken or not spoken:
            supplement = concurrence.personal_detail(comparison, forecast_reply.language_index(question))
            if not supplement:
                supplement = concurrence.line(comparison, include_timing=bool(analysis), explain_limits=True)
            if supplement:
                reply += "\n\n" + supplement
    return reply, provider


def _period_outlook(db, conv, profile, facts, birth, window, *, domain=None, event=None, for_report=False,
                    narrate=True, history=None, routing_seconds=0):
    """Dasha-period outlook over a window. The computed overview always runs;
    the model narrates it as a natural gist when available, otherwise the
    computed reading is shown directly (offline mode or explicit report)."""
    result = report.period_outlook(facts, window, born=date(birth.year, birth.month, birth.day), domain=domain)
    audit = result["audit"]
    reply = result["reading"]
    # Pilot bypass: do not append the retired birth-time-check warning. The
    # calibrated flag still informs the internal calculation audit above.
    if narrate and not for_report:
        today = _today_at(birth)
        label = language.window_label(window)
        long_span = language.is_long_window(window)
        gist = ("Unless detail was requested, give the gist of the whole span without a period-by-period "
                "list. Contrast two dated phases from the supplied timeline if their themes differ." if long_span else
                "Name the period. Tie a concrete example to the most relevant supplied subperiod, "
                "including its month or months within the requested range. Explain what shifts when the "
                "period changes. Keep these as themes, never event dates.")
        note = (f"The user asked about {label} ({window[0].isoformat()} to {window[1].isoformat()}). "
                f"COMPUTED OUTLOOK (the dasha periods running in that window): {result['reading']} "
                f"{gist} Do not ask the user for a time frame or what they want to explore.")
        turns = history if history is not None else _conversation_history(conv)
        books = _background_books(profile, turns, facts, domain or "direction", window,
                                  focus=_situation(conv, profile).focus(domain) if window[1] >= today else ())
        sources = _reading_sources(profile, today, domain or "direction", turns, None, facts, bounds=window)
        written, provider = _generate_reply(conv, profile, facts, birth, today, turns,
                                            note=note, routing_seconds=routing_seconds, constrain=False,
                                            domain=domain, book_context=books, sources=sources,
                                            bounds=window, historical=window[1] < today)
        if provider != "offline" and written.strip():
            reply = written
    reply = _apply_disclaimer(reply, domain, _disclaimer_shown(conv, domain))
    meta = {
        "fingerprint": profile.calc_fingerprint,
        "requested_window": [day.isoformat() for day in window],
        **({"classical": audit} if audit else {}),
    }
    if for_report:
        meta["pending_report"] = True
    elif domain:
        meta.update(pending_domain=domain, pending_event=event)
    else:
        meta["pending_outlook"] = True
    _add_msg(db, conv, "assistant", reply, meta=meta)
    return conv.messages[-2:]


_SADE_SATI = re.compile(r"\bsa{1,2}dh?e\s+sati\b|साढ़े साती|साढ़े साती", re.I)
_DETAIL = re.compile(r"\s*(why|why is that|tell me why|explain( that)?|how do you know|"
                     r"(?:aisa )?kyu[nm]?|(?:ऐसा )?क्यों|"
                     r"((show|give) me( the)? |more )?(details|reasoning|evidence|calculations?))[?।.! ]*", re.I)
_EXPAND = re.compile(r"\b(details|reasoning|evidence|calculations?|workings?|proof|math)\b", re.I)
_EXPLAIN_NOTE = (
    "The user is asking why, or for the reasoning behind your previous answer. The ANALYSIS holds the stored "
    "computation for that answer. Explain in plain words which chart factors and checks drove the answer, "
    "what supports it and what pulls against it, and how confident the reading is. Keep it conversational — "
    "name life areas and periods, not method names or point scores. No tables, no internal "
    "IDs, no new predictions. For an abstention, explain the specific missing condition from the "
    "decision reasons. For a short 'why', give the one reason they haven't heard yet in one or two "
    "sentences. Avoid repeating the verdict, dates, prior advice or closing question. Expand if asked.")


def _open_turn(db, conv, profile, facts, birth, text, on_delta=None) -> list[Message]:
    # Conversations created before advisory checks may end in an old refusal.
    if profile.calibration_state == "pending":
        profile.calibration_state = "skipped"
        profile.predictions_allowed = True
    # The unverified-birth-time notice travels as message metadata (for a UI
    # banner), never as a reply of its own in front of the user's answer.
    notice = reading_note(profile) if needs_reading_notice(conv, profile) else None
    before = len(conv.messages)
    result = _open_turn_body(db, conv, profile, facts, birth, text, on_delta)
    if notice:
        reply = next((m for m in reversed(conv.messages[before:]) if m.role == "assistant"), None)
        if reply is not None:
            meta = json.loads(reply.meta_json or "{}")
            meta.update(notice=notice, **_notice_meta(profile))
            reply.meta_json = json.dumps(meta)
    return result


def _repeats_reading(reply, original):
    """A short 'why' needs a reason, even if the writer adds a new sign-off."""
    def lines(text):
        return {" ".join(s.casefold().split()) for s in re.split(r"[.।!?]\s*|\n+", text)
                if len(s.split()) >= 6}
    return " ".join(reply.split()) == " ".join(original.split()) or bool(lines(reply) & lines(original))


def _explain_previous(db, conv, profile, facts, birth, text, history, routing_seconds=0) -> bool:
    """Explain the stored computation behind the previous answer. The model
    writes the explanation; tables stay in meta.classical (shown by the UI
    only when meta.expanded, which is set for explicit detail requests)."""
    expanded = bool(_EXPAND.search(text))
    timing_explanation = False
    for m in reversed(conv.messages[:-1]):
        if m.role != "assistant" or not m.meta_json:
            continue
        meta = json.loads(m.meta_json)
        if m.kind == "analysis" or meta.get("followup_id"):
            continue
        if meta.get("fingerprint", profile.calc_fingerprint) != profile.calc_fingerprint:
            return False
        if meta.get("classical") and "analysis" not in meta:
            audit = meta["classical"]
            fallback = classical.markdown(audit)
            model_analysis = {"classical": audit}
            out_meta = {"classical": audit}
        elif "analysis" in meta:
            a = meta["analysis"]
            model_analysis = a
            if a.get("classical"):
                # Keep raw check totals in the explicitly requested calculation table.
                # A failed explanation should still describe the same indication.
                fallback = ""
                if a.get("sensitivity") and a.get("precision") and a.get("decision"):
                    fallback = pillar_timing.reading(a, text, phase=meta.get("chart_phase"), followup=not expanded)
                    timing_explanation = bool(fallback) and not expanded
                if not fallback:
                    fallback = (classical.markdown(a["classical"]) +
                                f"\n\nConfirmation: {a['precision']['confirmation']}.")
                out_meta = {"classical": a["classical"]}
            else:
                pillar_line = ", ".join(
                    f"{k.replace('_', ' ')}: {v}" for k, v in a["pillars"].items())
                ev = list(dict.fromkeys(a["calculation_evidence_ids"]))
                fallback = (f"Pillars — {pillar_line}.\n{a['convergence']}.\n"
                            f"{a.get('convergence_disclaimer') or pillars.CONVERGENCE_DISCLAIMER}\n\n"
                            "Evidence:\n- " + "\n- ".join(ev[:12]))
                settings_text = providers.settings_summary(facts)
                if settings_text:
                    fallback += "\n\n" + settings_text
                prec = a.get("precision")
                if prec:
                    extra = [f"Confirmation: {prec['confirmation']}"]
                    if prec.get("timing_windows"):
                        extra.append("Strongest weeks: " + "; ".join(
                            f"{w['start']} → {w['end']}" for w in prec["timing_windows"]))
                    if prec.get("magnitude"):
                        extra.append(f"Indicated magnitude: {prec['magnitude']}")
                    if prec.get("eclipse_watch_months"):
                        extra.append("Watch months (eclipse near a natal planet): "
                                     + ", ".join(prec["eclipse_watch_months"]))
                    fallback += "\n\n" + "\n".join(extra)
                out_meta = dict(a)
        elif "timing" in meta:
            sug = meta["timing"]
            parts = [
                f"How the days were ranked for "
                f"{sug['activity'].replace('_', ' ')} — the tara is "
                "personal; the rest are classical day-quality rules.",
                "Scored: favourable tara +2, favourable tithi class +1, "
                "preferred weekday +1, preferred nakshatra +1. Excluded "
                "outright: adverse tara, chandrashtama, Vishti karana, "
                "a harsh yoga, Amavasya, Rikta tithi.",
            ]
            for d in sug["days"]:
                parts.append(f"- {d['date']} (score {d['score']}): " + "; ".join(d["reasons"]))
            fallback = "\n".join(parts)
            model_analysis = {"timing": sug}
            out_meta = dict(meta)
        else:
            return False  # Evidence from an older, unrelated reading does not answer this question.
        context = _pillar_books(profile, model_analysis, history,
                                focus=_situation(conv, profile).focus(model_analysis.get("domain")))
        reply, provider = _generate_reply(conv, profile, facts, birth, _today_at(birth), history,
                                          analysis=model_analysis, note=_EXPLAIN_NOTE,
                                          routing_seconds=routing_seconds, book_context=context)
        if timing_explanation and (provider == "offline" or not reply.strip() or _repeats_reading(reply, m.content)):
            reply, provider = fallback, "computed"
            out_meta["explained"] = True
        elif provider == "offline" or not reply.strip():
            reply = fallback          # no model: the computed trail itself
        else:
            out_meta["explained"] = True
            if context:
                out_meta["book_context_used"] = True
        out_meta["provider"] = provider
        if expanded:
            out_meta["expanded"] = True
        _add_msg(db, conv, "assistant", reply, kind="analysis", meta=out_meta)
        return True
    return False


_MARRIED_LIFE = re.compile(
    r"\b(?:married life|marital (?:life|relationship)|shaadi ke baad ki life)\b"
    r"|वैवाहिक जीवन|शादीशुदा (?:ज़िंदगी|जिंदगी|जीवन)", re.I)
_MARRIED_CORRECTION = re.compile(
    r"(?:but |actually,? )?(?:i am|i['’]m) (?:already )?married|"
    r"meri shaadi (?:pehle se )?ho (?:gayi|chuki) hai|main (?:already )?married h(?:oo|u)n|"
    r"मेरी शादी (?:पहले ही )?हो (?:गई|चुकी) है|मैं शादीशुदा हूँ", re.I)


def _relationship_turn(db, conv, profile, facts, birth, today, text):
    history = _conversation_history(conv)
    recent = [m["content"] for m in history if m["role"] == "user"]
    remembered = memory.relevant(memory.saved(conv.messages, profile.calc_fingerprint),
                                 "relationship", text, recent)
    subject = re.sub(r"^(?:my|meri|mera|मेरा|मेरी)\s+", "", text.strip(), flags=re.I)
    bare = _MARRIED_LIFE.fullmatch(subject.rstrip("?.!। "))
    lang = reply_language.selected.get() or services._lang(text.lower(), None)
    question = {
        "hi": "अपने वैवाहिक जीवन के बारे में आप क्या समझना चाहेंगे?",
        "hinglish": "Aap apni married life ke baare mein kya samajhna chahte hain?",
        "en": "What’s on your mind about your married life?",
    }[lang]
    if bare and not remembered and not any(detect_domain(m) == "relationship" for m in recent[:-1]):
        reply, provider = question, "clarification"
    else:
        reply, provider = _generate_reply(
            conv, profile, facts, birth, today, history, domain="relationship", remembered=remembered,
            note="Focus on life within marriage. Do not predict a wedding or assume marital status. "
                 "Answer the specific concern in context. If unclear, ask one question before reading.")
        if (provider == "offline" or re.search(
                r"\bwedding\b|\bget(?:ting)? married\b|\bmarriage (?:date|timing)|शादी की तारीख|shaadi kab", reply, re.I)
                or ("improve" in text.lower() and not re.search(
                    r"marri|partner|spouse|together|relationship|you both|रिश्त|साथी|risht|shaadi", reply, re.I))):
            reply = question if bare else reply_language.choose(
                "What would you most like to improve between you and your partner, communication, trust or time together?",
                "आप दोनों के बीच किस चीज़ में सबसे ज़्यादा सुधार चाहते हैं, बातचीत, भरोसा या साथ बिताया समय?",
                "Aap dono ke beech kya behtar karna chahte hain, baatcheet, bharosa ya saath bitaya waqt?")
            provider = "clarification"
    _add_msg(db, conv, "assistant", reply, meta={"provider": provider, "reading_domain": "relationship",
             "domain": "relationship", "fingerprint": profile.calc_fingerprint, "clarifying": provider == "clarification" or reply == question})
    return conv.messages[-2:]


def _focused_reading(db, conv, profile, facts, birth, today, text, request, on_delta):
    """Keep a descriptive question separate from the dated forecast machinery."""
    lang = forecast_reply.language_index(text)
    minor, other = is_minor(profile), _is_other(profile)
    precision = profile.birth_time_precision
    data = reading_evidence.derive(facts, request.topic, request.subject, precision=precision)
    focus = asdict(request)
    meta = {"provider": "computed", "reading_focus": focus, "reading_domain": request.domain,
            "fingerprint": profile.calc_fingerprint, "service_free": bool(request.followup)}
    if minor and (request.subject == "spouse" or request.topic == "relationship"):
        msg = safety.private_reply("relationship", minor=True)
        _add_msg(db, conv, "assistant", msg, kind="private", meta={"service_free": True})
        return conv.messages[-2:]
    if not data:
        _add_msg(db, conv, "assistant", reading_text.unavailable(lang), meta={**meta, "service_free": True})
        return conv.messages[-2:]
    focus["basis"] = data.record()
    history = _conversation_history(conv)
    current = _situation(conv, profile)
    references = ""
    can_write = _external_ok(profile) and not providers._health_relevant(history, None)
    if can_write and settings.LLM_PROVIDER != "offline" and not minor and precision == "exact" and not request.followup:
        references = book_library.reading_context(request, data)
    refs = getattr(references, "refs", ())
    if refs:
        focus["references"] = [item["rule"] for item in refs]
    draft = reading_text.render(request, data, lang, minor=minor, student=current.study == "student",
                                other=other, approximate=precision == "approximate", references=refs)
    reply = draft
    # The symbolic past-life images stay local. Never let the writer turn
    # them into a biographical claim or invent a historical identity.
    if (can_write and precision == "exact" and not minor and not other and not request.followup
            and request.topic != "past_life"):
        recent = tuple(m["content"] for m in history if m["role"] == "assistant")[-5:]
        ruler = reading_text.planet_name(data.lord, lang)
        subject = reading_text.subject_name(request.subject, lang) if request.subject else ""
        note = (
            f"Give a natural, concise {request.topic} interpretation of the active chart. "
            "Here is a verified outline. Retain the specific house ruler, scope and uncertainty. "
            "Write in the chosen language. Lead with a concrete observation. Give a fresh example in a "
            "familiar situation. Include a genuine trade-off for personality or an activity for strengths. "
            "Never use earlier answers as evidence about another person. No new predictions or dates. "
            f"Outline: {draft}\nSupporting clues (internal): {json.dumps(data.clues)}")
        if subject:
            note += (f" The subject is the {subject}. Interpret the relationship through this chart. "
                     "Do not infer their identity or claim a fact about them. For work keep the exact two "
                     "field names from the outline. Do not introduce any other occupations.")
        options = reading_text.work_options(data, lang) if request.topic == "profession" else ()
        # Each focused question gets the user's own reported context. Recent
        # answers are used for local repetition checks, never as evidence.
        written, provider = _generate_reply(
            conv, profile, facts, birth, today, history[-1:],
            note=note, domain=request.domain, book_context=references, sources=_ReadingSources(),
            focus_check=quality.ReadingCheck(request.topic, ruler, subject, options, recent))
        if provider != "offline" and written.strip():
            reply, meta["provider"] = written, provider
            if refs:
                meta["book_context_used"] = True
        elif (settings.LLM_PROVIDER != "offline"
              or "incomplete_fallback" in (providers.turn_trace.get() or {}).get("checks", [])):
            # A failed rewrite never consumes the user's last reading.
            meta["service_free"] = True
    if request.topic == "past_life" and "agency" in focus.get("references", ()):
        meta["book_context_used"] = True
    if on_delta and meta["provider"] != "computed":
        for chunk in _reply_chunks(reply):
            on_delta(chunk)
    _add_msg(db, conv, "assistant", reply, meta=meta)
    return conv.messages[-2:]


def _open_turn_body(db, conv, profile, facts, birth, text, on_delta=None) -> list[Message]:
    t = text.lower()
    today = _today_at(residence_birth(profile, birth))
    prior = _previous_reading(conv, profile)

    if request := reading_intent.resolve(conv, profile, text):
        return _focused_reading(db, conv, profile, facts, birth, today, text, request, on_delta)

    # "OK" can accept a pending tool request. Once a forecast is complete it's
    # an acknowledgement, not permission to run and charge for it again.
    if prior.get("forecast_receipt") and (line := providers.social_reply(text)):
        _add_msg(db, conv, "assistant", line, meta={"provider": "computed", "conversation_only": True})
        return conv.messages[-2:]

    previous_event = ((prior.get("analysis") or {}).get("decision") or {}).get("event") or {}
    if (previous_event.get("event_type") == "marriage" and not _is_other(profile)
            and _MARRIED_CORRECTION.fullmatch(t.strip().rstrip(".!। "))):
        line = ("I misunderstood. What would you like to know about your marriage?",
                "मुझसे समझने में गलती हुई। आप अपनी शादीशुदा ज़िंदगी के बारे में क्या जानना चाहेंगे?",
                "Maine galat samjha. Aap apni married life ke baare mein kya jaanna chahenge?")[
                    forecast_reply.language_index(text)]
        _add_msg(db, conv, "assistant", line,
                 meta={"reading_domain": "relationship", "service_free": True, "married": True})
        return conv.messages[-2:]

    if re.fullmatch(r"compare my past milestones[.!? ]*", t.strip()) and not is_minor(profile):
        result = calibration.chart_check(facts, birth,
            [dict(domain=m.domain, year=m.year, month=m.month) for m in profile.milestones], today)
        rows = result["events"]
        msg = (f"Your chart had overlapping signals in {result['explained']} of {len(rows)} reported months "
               f"and {sum(r['control_matches'] for r in rows)} of {sum(r['controls'] for r in rows)} comparison months. "
               "This check can’t verify your birth time or establish future accuracy." if rows else
               "I need past events with a month and year to compare. Your birth time stays unchanged.")
        _add_msg(db, conv, "assistant", msg, meta={"provider": "computed", "service_free": True})
        return conv.messages[-2:]

    comparisons = [key for key, pattern in quality.COMPARISONS.items() if pattern.search(text)]
    if comparisons and not is_minor(profile) and not REPORT_PAT.search(t):
        history = _conversation_history(conv)
        note = ("This asks for a comparison. Address every alternative and all parts of the question. "
                "For job versus business, weigh the existing service, partnership and career indicators. "
                "For love versus arranged marriage, address choice and family involvement. "
                "Explain conflicts. Do not predict dates or force a winner.")
        reply, provider = _generate_reply(conv, profile, facts, birth, today, history,
                                          note=note, domain=comparisons[0], routing_seconds=0)
        if provider == "offline":
            reply = quality.comparison_fallback(text)
        _add_msg(db, conv, "assistant", reply, meta={"provider": provider, "comparison": comparisons,
                 "service_free": provider == "offline", "reading_domain": comparisons[0],
                 "fingerprint": profile.calc_fingerprint})
        return conv.messages[-2:]

    if (_MARRIED_LIFE.search(text) or re.search(
            r"\b(?:my|our|this) marriage (?:improve|last|work|get|change|survive)\b", t)
            ) and not (REPORT_PAT.search(t) or is_minor(profile)):
        return _relationship_turn(db, conv, profile, facts, birth, today, text)

    # Sade Sati is a transit lookup. A pending "which dates?" applies only to a
    # bare date reply or a message without another topic.
    named_sade_sati = bool(_SADE_SATI.search(t))
    pending_sade_sati = bool(prior.get("pending_sade_sati")) and not (
        detect_domain(language.focus_text(text)) or REPORT_PAT.search(t) or TIMING_PAT.search(t)
        or re.search(r"\b(?:forget|never ?mind|instead|something else|skip|leave it)\b", t))
    if named_sade_sati or pending_sade_sati:
        try:
            period = language.requested_window(t, today)
        except ValueError:
            period = None
        if not period and re.search(r"\b(?:currently|now|today|am i in|abhi)\b|अभी", t):
            period = (today, today)
        if not period and named_sade_sati:
            period = language.default_window(today)
        if period and language.is_long_window(period):
            _add_msg(db, conv, "assistant",
                     "For Sade Sati, I can check up to one year at a time. Which year should I check first?",
                     meta={"pending_sade_sati": True, "clarifying": True})
            return conv.messages[-2:]
        if period:
            start, end = period
            result = transits.scan(birth, start, end + timedelta(days=1), "Saturn")
            phases = transits.sade_sati(result, facts["planets"]["Moon"]["sign"])
            if phases:
                lines = [f"Saturn is in a traditional Sade Sati phase during {language.window_label(period)}."]
                if end != start:
                    lines.extend(f"- {row['phase'].capitalize()} phase in {row['sign']}, "
                                 f"{row['start'][:10]} to {row['end'][:10]} UTC." for row in phases)
                lines.append("This describes Saturn’s transit relative to the natal Moon.")
            else:
                lines = [f"Saturn is outside the three traditional Sade Sati signs during {language.window_label(period)}."]
            _add_msg(db, conv, "assistant", "\n\n".join(lines), meta={"sade_sati": phases, "settings": result["settings"]})
            return conv.messages[-2:]
        # a pending question without a usable date: continue as conversation

    # prashna — a yes/no question ("will i …", "kya hoga") cast for the moment
    # of asking, the classical horary instrument for questions the natal chart
    # cannot time.
    prashna = bool(re.search(
        r"\b(will i|will it|is it (?:going|possible)|kya hoga|hoga kya|kabhi hoga|"
        r"shall i|should i go|will my)\b", t))
    # "What will my partner be like?" is descriptive even though it
    # contains "will my". Never turn an open question into a binary verdict.
    open_question = re.search(r"\b(?:what|which|who|where|why|how|when|kab|kaise|kaisa|kaisi|kahan)\b", t)
    if prashna and not open_question and not language.asks_for_interpretation(t) and detect_domain(t):
        domain = detect_domain(t)
        spec = DOMAINS.get(domain)
        # A timed question or a forecastable event still goes through the
        # normal flow; prashna covers the untimed yes/no ask.
        has_period = bool(re.search(
            r"\b(?:19|20)\d{2}\b|this (?:year|month|week)|next (?:year|month|week)|"
            r"in \d+ (?:years?|months?)|january|february|march|april|may|june|july|"
            r"august|september|october|november|december|kab\b", t))
        # Medical outcomes are never given an astrological verdict.
        if (spec and domain != "health" and not has_period
                and not prediction.event_spec(language.focus_text(text), domain)):
            now = _utcnow()
            tz = birth.tz_offset
            local = now + timedelta(hours=tz)
            pb = BirthInput(name="prashna", year=local.year, month=local.month,
                            day=local.day, hour=local.hour, minute=local.minute,
                            second=local.second, lat=birth.lat, lon=birth.lon,
                            tz_offset=tz, place_label=birth.place_label,
                            settings=birth.settings)
            pf = engine.compute(pb)
            lagna = pf["lagna"]["sign"]
            lagna_lord = pf["houses"]["1"]["lord"] if "1" in pf["houses"] else pf["houses"][1]["lord"]
            moon = pf["planets"]["Moon"]
            house = spec["houses"][0]
            lord = pf["houses"][house]["lord"]
            lord_rec = pf["planets"][lord]
            lord_house = lord_rec["house"]
            kendra = {1, 4, 7, 10}
            trikona = {1, 5, 9}
            score = 0
            notes = []
            if lord_house in kendra | trikona:
                score += 1
                notes.append(f"{lord} (lord of your {domain} house) sits in a strong "
                             f"{lord_house}th prashna house")
            elif lord_house in (6, 8, 12):
                score -= 1
                notes.append(f"{lord} (lord of your {domain} house) sits in the "
                             f"{lord_house}th prashna house, a dusthana")
            tags = lord_rec.get("dignity") or []
            if any(d in ("exalted", "own sign", "moolatrikona") for d in tags):
                score += 1
                notes.append(f"{lord} is {tags[0]} in {lord_rec['sign_name']}")
            elif "debilitated" in tags:
                score -= 1
                notes.append(f"{lord} is debilitated in {lord_rec['sign_name']}")
            if moon["house"] in kendra | trikona | {11}:
                score += 1
                notes.append(f"the prashna Moon is in the {moon['house']}th, a favourable house")
            elif moon["house"] in (6, 8, 12):
                score -= 1
                notes.append(f"the prashna Moon is in the {moon['house']}th")
            lagna_lord_rec = pf["planets"][lagna_lord]
            if lagna_lord_rec["house"] in kendra | trikona:
                score += 1
            verdict = ("leans favourable" if score >= 2
                       else "looks less supportive at the moment" if score <= -1
                       else "is mixed — the outcome depends on effort and timing")
            lines = [f"Prashna cast for {local:%Y-%m-%d %H:%M} local ({birth.place_label}) — "
                     f"lagna {pf['lagna']['sign_name']}, Moon in {moon['sign_name']} "
                     f"(house {moon['house']}).",
                     f"The chart for this moment {verdict} on the {domain} question."]
            if notes:
                lines.append("- " + "\n- ".join(n.capitalize() for n in notes))
            lines.append("Prashna is a snapshot of the moment of asking, not a guarantee; "
                         "for a timed forecast, name a period.")
            if not _WANTS_DETAIL.search(text):
                lines = [f"The Prashna reading for this question {verdict}. "
                         "I’d take that as a possibility, not a certainty."]
            _add_msg(db, conv, "assistant", "\n\n".join(lines),
                     meta={"prashna": {"domain": domain, "score": score,
                                       "lagna": pf["lagna"]["sign_name"]}})
            return conv.messages[-2:]

    # transit lookup — "when does Jupiter enter my 7th", "Jupiter gochar kab"
    tm = re.search(
        r"when (?:does|will|is|do)\s+(\w+)\s+(?:enter|come|move|transit|reach|go\s+into)|"
        r"(\w+)\s+(?:gochar|transit)\s+(?:kab|kab hoga|when)",
        t)
    if tm:
        pname = (tm.group(1) or tm.group(2)).title()
        if pname in ("Jupiter", "Saturn", "Rahu", "Ketu", "Mars", "Venus"):
            house_m = re.search(r"(\d+)(?:st|nd|rd|th)?\s*(?:house|bhav|bhava|from (?:the )?lagna|from (?:the )?moon)", t)
            sign_m = re.search(
                rf"\b({'|'.join(k.lower() for k in SIGN_NAMES)})\b", t)
            today = _today_at(birth)
            horizon = today + timedelta(days=366 * 15)
            rows = transits.sign_intervals(birth, pname, today, horizon)
            lines = []
            if house_m:
                h = int(house_m.group(1))
                base = facts["planets"]["Moon"]["sign"] if "moon" in house_m.group(0) else facts["lagna"]["sign"]
                wanted = (base + h - 1) % 12
                hits = [r for r in rows if r[0] == wanted]
                src = "Moon" if "moon" in house_m.group(0) else "lagna"
                for s, first, last in hits[:3]:
                    lines.append(f"{pname} is in {SIGN_NAMES[s]} (your {h}th from {src}) "
                                 f"from {first} to {last}.")
                if not lines:
                    lines.append(f"{pname} does not reach your {h}th house from {src} before {horizon}.")
            elif sign_m:
                wanted = [i for i, n in enumerate(SIGN_NAMES) if n.lower() == sign_m.group(1)]
                hits = [r for r in rows if r[0] in wanted]
                for s, first, last in hits[:3]:
                    lines.append(f"{pname} enters {SIGN_NAMES[s]} on {first} and stays until {last}.")
                if not lines:
                    lines.append(f"{pname} does not reach {sign_m.group(1).title()} before {horizon}.")
            else:
                for s, first, last in rows[:4]:
                    lines.append(f"{pname} is in {SIGN_NAMES[s]} (house "
                                 f"{(s - facts['lagna']['sign']) % 12 + 1} from lagna) "
                                 f"from {first} to {last}.")
            _add_msg(db, conv, "assistant", "\n".join(lines),
                     meta={"transit_lookup": pname})
            return conv.messages[-2:]

    if re.search(r"\b(?:current dasha|(?:which|what) dasha (?:am i in|is running)|dasha (?:am i in|kya hai)|"
                 r"meri (?:kaunsi )?dasha)\b|वर्तमान दशा|कौन सी दशा", t):
        when = today
        clock = inspection.active_dashas(birth, when)
        lines = []
        for system in ("vimshottari", "yogini", "chara"):
            rows = clock[system]
            if rows:
                latest = rows[-1]
                lords = " → ".join(latest.get("lords") or latest.get("signs") or [])
                lines.append(reply_language.choose(
                    f"{system.capitalize()} is {lords}, from {latest['start']} to {latest['end']}.",
                    f"{system.capitalize()} में {lords} की अवधि {latest['start']} से {latest['end']} तक है।",
                    f"{system.capitalize()} mein {lords} ka samay {latest['start']} se {latest['end']} tak hai."))
        reply = "\n\n".join(lines) or "The active dasha periods could not be determined for this date."
        _add_msg(db, conv, "assistant", reply, meta={"dashas": clock, "settings": birth.settings.to_dict()})
        return conv.messages[-2:]

    # chart request — always allowed
    varga = detect_varga(t)
    if language.show_chart(text, varga):
        return _show_chart(db, conv, profile, facts, varga or "D1")

    # panchang — the day's limbs; factual almanac, allowed at any gate
    if PANCHANG_PAT.search(t) or DAILY_PAT.search(t):
        _panchang_reply(db, conv, profile, facts, birth, t)
        return conv.messages[-2:]

    # One structured routing call reads the turn in context; keyword rules
    # are the fallback when no model is available.
    history = _conversation_history(conv)
    route, routing_seconds = None, 0.0
    if (not providers.social_reply(t) and not _DETAIL.fullmatch(t)
            and not circumstances.followup_target(prior.get("context_choice"), text)):
        started = time.monotonic()
        route = decider.route_turn(history, allow_external=_external_ok(profile), today=today,
                                   profile_context=_profile_brief(conv, profile, today))
        routing_seconds = time.monotonic() - started
    if route is not None and not route.understood and route.clarifying_question:
        return _clarify(db, conv, profile, facts, birth, today, history, route, routing_seconds)
    if route is not None and route.needs_chart_image and (varga or re.search(r"\b(?:chart|kundli)\b", t)):
        return _show_chart(db, conv, profile, facts, varga or "D1")

    wants_detail = bool(_DETAIL.fullmatch(t)) or bool(route is not None and route.wants_detail and len(t) <= 80)
    if wants_detail and len(conv.messages) >= 2:
        if _explain_previous(db, conv, profile, facts, birth, text, history, routing_seconds):
            return conv.messages[-2:]
        # Without a computed trail, answer conversationally using the history.

    # report — computed chart and outlook for the period selected in chat
    # (the coming twelve months when none is named). Domain outlooks are
    # abstaining "general outlook" verdicts, not predictions made to the
    # user — they stay in meta, not PredictionRecord.
    wants_report = bool(REPORT_PAT.search(t))
    pending_report = prior.get("pending_report") and not detect_domain(t)
    report_window = None
    if wants_report or pending_report:
        report_window, _note = language.resolve_window(text, today)
    if wants_report or (pending_report and report_window):
        report_window = report_window or language.default_window(today)
        if language.is_long_window(report_window):
            return _period_outlook(db, conv, profile, facts, birth, report_window, for_report=True)
        rep = report.build_report(facts, birth, calibrated=_calibrated(profile),
                                  predictions_allowed=True,
                                  subject=_subject(profile),
                                  today=today, window=report_window)
        reply = "\n\n".join(rep["reading"])
        if any(d["domain"] == "health" for d in rep["domains"]):
            reply = _apply_disclaimer(reply, "health", _disclaimer_shown(conv, "health"))
        _add_msg(db, conv, "assistant", reply, kind="report",
                 meta={"report": rep})
        return conv.messages[-2:]

    # electional timing — rank upcoming days only when a day/date/muhurat is asked for
    wants_timing = bool(TIMING_PAT.search(t)) or bool(route is not None and route.needs_muhurta)
    if wants_timing:
        offset, horizon = _timing_horizon(t)
        activity = panchang.detect_activity(t)
        try:
            sug = panchang.suggest_days(facts, birth,
                                        today + timedelta(days=offset),
                                        days=horizon, activity=activity)
        except Exception:
            _add_msg(db, conv, "assistant",
                     "I couldn't compute the day ranking — try a shorter range.")
            return conv.messages[-2:]
        body = _format_timing(sug, horizon, _subject(profile) or "you")
        # Auspicious-day suggestions for medical events still need the
        # disclaimer — the chart ranks days, it cannot judge the outcome.
        if activity == "health" or detect_domain(t) == "health":
            note = DOMAINS["health"].get("disclaimer")
            if note:
                body += "\n\n" + note
        _add_msg(db, conv, "assistant", body,
                 kind="timing", meta={"timing": sug})
        return conv.messages[-2:]

    domain = detect_domain(t)
    if route is not None and route.topic in DOMAINS:
        domain = route.topic
    # The role matcher runs only for explicitly listed roles or offers, or
    # while a comparison it started is waiting for an answer.
    # Comparing interpretive traditions isn't a shortlist of occupations.
    comparing_methods = number_requests.classify(text).combined
    career_reply = not comparing_methods and career.starts_match(text)
    career_data = prior.get("career_match")
    if career_reply and "career_match" not in prior:
        # Explicitly returning to career matching can resume a shortlist
        # after an unrelated topic, within this profile's conversation.
        for message in reversed(conv.messages):
            if message.role != "assistant":
                continue
            meta = json.loads(message.meta_json or "{}")
            if meta.get("fingerprint", profile.calc_fingerprint) != profile.calc_fingerprint:
                break
            if "career_match" in meta:
                career_data = meta["career_match"]
                break
    career_state = career.CareerState.restore(career_data) if career_data else None
    if not comparing_methods and career_state and not career.TIMING.search(text) and not career.fit_question(text):
        if domain in (None, "career") or (career_state.asked and "?" not in text and career.ATTEST.search(text)):
            career_reply |= career.continues_match(text, career_state)
            career_reply |= career.CHART.search(text) is not None and not varga
    if career_reply:
        context = []
        if not career_state:
            notes = memory.saved(conv.messages, profile.calc_fingerprint)
            context = [entry["quote"] for entry in notes if entry["kind"] == "personal"
                       and entry.get("slot") != "goal" and entry["domain"] == "career" and entry["quote"] not in text][:4]
        reply, meta = career.turn(text, career_state, facts, birth, _calibrated(profile), remembered=context)
        _add_msg(db, conv, "assistant", reply, meta={**meta, "fingerprint": profile.calc_fingerprint})
        if meta.get("career_match") and career.TIMING.search(text) and prediction.event_spec(text, "career"):
            return _answer_reading(db, conv, profile, facts, birth, text, varga, None)
        return conv.messages[-2:]

    return _answer_reading(db, conv, profile, facts, birth, text, varga, on_delta,
                           route=route, routing_seconds=routing_seconds)


def _show_chart(db, conv, profile, facts, varga, lang="en"):
    lang = reply_language.selected.get() or lang
    data = facts["vargas"].get(varga)
    if not data:
        if moonmode.is_unknown(profile):
            _add_msg(db, conv, "assistant", f"The {varga} chart needs a birth time, which isn't recorded. "
                     "I can show the Moon chart (D1 read from the Moon sign) instead.")
        else:
            _add_msg(db, conv, "assistant", f"I couldn't compute the {varga} chart for this birth data.")
        return conv.messages[-2:]
    if moonmode.is_unknown(profile):
        text = f"Here's {_words(profile)['poss']} Moon chart (Chandra Lagna {facts['lagna']['sign_name']}); the birth time is unknown."
        moon = facts.get("moon_mode", {})
        if moon.get("sign_changes"):
            signs = " or ".join(x["sign_name"] for x in moon["possibilities"])
            text = f"The Moon could be in {signs} on this birth date. This chart shows one possibility because the time is unknown."
    else:
        sign = SIGN_NAMES[data["Lagna"]["sign"]]
        text = f"Here's {_words(profile)['poss']} {varga} chart with {sign} rising."
        if lang == "hi":
            text = f"यह रही {varga} कुंडली। इसमें {sign} लग्न है।"
        elif lang == "hinglish":
            text = f"Ye rahi {varga} kundli. Isme {sign} lagna hai."
    _add_msg(db, conv, "assistant", text,
             kind="chart", meta={"varga": varga, "chart": moonmode.merge_markers(facts, data, varga),
                                 **({"chandra_lagna": True} if moonmode.is_unknown(profile) else {})})
    return conv.messages[-2:]


def _profile_brief(conv, profile, today) -> str:
    age = dkp_context.age_on(profile, today)
    parts = [f"age {age} ({dkp_context.life_stage(age)})" if age is not None else "age unknown",
             f"born in {profile.place_name or 'an unknown place'}"]
    if _is_other(profile):
        parts.append(f"the chart is the user's {profile.relation}'s, not the user's")
    situation = _situation(conv, profile)
    if not situation.location and (residence := dkp_context.residence_label(profile)):
        parts.append(f"current residence on file: {residence}")
    if current := situation.note():
        parts.append(current)
    stated = _stated_facts(conv, profile)
    if stated:
        parts.append("stated facts: " + "; ".join(s[:120] for s in stated))
    return ", ".join(parts)


def _clarify(db, conv, profile, facts, birth, today, history, route, routing_seconds):
    """The router could not tell what the user means. The model asks one
    short question (with its best guess); no canned menu."""
    note = ("You could not tell what the user means by their latest message. Ask ONE short, natural "
            "clarifying question that names exactly what is unclear and offers your best guess when you have "
            f"one. A suggested question: \"{route.clarifying_question}\". Do not give a reading yet and do not "
            "offer a menu of topics.")
    reply, provider = _generate_reply(conv, profile, facts, birth, today, history, note=note,
                                      routing_seconds=routing_seconds, constrain=False)
    if provider == "offline" or not reply.strip():
        reply = route.clarifying_question      # written by the routing model
    _add_msg(db, conv, "assistant", reply,
             meta={"provider": provider, "fingerprint": profile.calc_fingerprint, "clarifying": True})
    return conv.messages[-2:]


_INTEREST = re.compile(r"\b(?:love|like|enjoy|passion\w*|hobby|hobbies|good at|interested in)\b", re.I)


def _turn_feedback(conv) -> list[dict]:
    last = next((m for m in reversed(conv.messages) if m.role == "user"), None)
    if last is None:
        return []
    return [e for e in json.loads(last.meta_json or "{}").get(memory.KEY, []) if e.get("kind") == "feedback"]


def _pillar_books(profile, analysis, history, *, focus=()):
    if (analysis and analysis.get("pillars") and settings.LLM_PROVIDER != "offline"
            and _external_ok(profile) and not is_minor(profile) and not providers._health_relevant(history, analysis)):
        return book_library.prompt_context(analysis, focus=focus) if focus else book_library.prompt_context(analysis)
    return ""


def _pillar_detail(profile, history, analysis, book_context, routing_seconds, sources, question, context):
    """Choose from registered, local explanations. Free prose never overrides timing."""
    choices = pillar_timing.detail_options(analysis, question, sources.palm,
                                           references=getattr(book_context, "refs", ()))
    if not choices:
        return ""
    note = ("The forecast has already been rendered. Use the situation, chart and relevant reference "
            "material to select the single most helpful additional practical observation. "
            "Prefer event_context when it clarifies the exact milestone asked about. "
            "Avoid repeating an observation or suggesting a stage the person has already passed. "
            "Reply with its key alone or SKIP. Do not write any other text. Available options "
            + json.dumps(choices, ensure_ascii=False))
    try:
        raw, provider = providers.generate(
            history, analysis=analysis, context_note=_context_prefix(profile) + context, book_context=book_context,
            allow_external=_external_ok(profile), routing_seconds=routing_seconds,
            **_generate_extras(palm_context=sources.palm or None, number_context=sources.numbers or None,
                               system_suffix=note))
        if provider == "offline":
            if settings.LLM_PROVIDER != "offline" and _external_ok(profile):
                providers.trace_quality("unsafe_detail")
            return ""
        if raw.strip().upper() == "SKIP":
            return ""
        selected = pillar_timing.select_detail(raw, choices)
        if selected:
            return selected
    except Exception:
        log.exception("Optional four-pillar interpretation unavailable")
    providers.trace_quality("unsafe_detail")
    return ""


def _answer_reading(db, conv, profile, facts, birth, text, varga, on_delta, route=None, routing_seconds=0.0):
    t = text.lower()
    history = _conversation_history(conv)
    prior = _previous_reading(conv, profile)
    previous = prior.get("analysis") or {
        k: prior[k] for k in ("domain", "decision", "analysis_window", "period_requested")
        if k in prior}
    old_window = previous.get("analysis_window", {})
    dates = prior.get("requested_window") or ([old_window["start"], old_window["end"]] if old_window else None)
    prior_window = tuple(date.fromisoformat(d) for d in dates) if dates else None
    selected_prior_window = bool(prior_window and (
        previous.get("period_requested") or (not previous and prior.get("requested_window"))))
    today = _today_at(residence_birth(profile, birth))
    situation = _situation(conv, profile)
    selection = circumstances.followup_target(prior.get("context_choice"), text)
    focus = selection or language.focus_text(text)
    # A past year inside a statement ("I married in 2015 and moved in 2019")
    # is a fact, not the period asked about.
    target = language.target_question(memory.after_current_facts(focus))
    question = language.strip_past_statements(target, today)
    statement_only = not question or bool(circumstances.fact(text))
    topic_text = question or target
    domain = detect_domain(topic_text)
    if route is not None:
        domain = route.topic if route.topic in DOMAINS else (domain if route.topic == "continue" else None)
    if (not domain and re.search(r"\bwhen (?:do|can|will|should) i join\b", topic_text, re.I)
            and (situation.search == "offer_received"
                 or career_events.reported_stage("job_change", [focus]) == "offer_received")):
        domain = "career"
    descriptive = (not statement_only and not (route and (route.is_feedback or route.is_statement))
                   and language.asks_for_interpretation(topic_text))
    general = not descriptive and not (domain or varga) and language.general_outlook(topic_text)
    period, window_note = (language.resolve_window(question, today, prior_window) if question else (None, None))
    if selection:
        period = period or prior_window
    if (period is None and route is not None and route.window and not statement_only and not descriptive
            and not (target != focus and language.resolve_window(focus, today)[0] == route.window)):
        period, window_note = route.window, None
    if general:
        window = period or language.default_window(today)
        return _period_outlook(db, conv, profile, facts, birth, window,
                               history=history, routing_seconds=routing_seconds)

    event = prediction.event_spec(topic_text, domain)
    if route is not None and route.event and domain and not event:
        event = next(({"event_type": name, "definition": definition}
                      for dom, _, name, definition in prediction.EVENTS
                      if name == route.event and dom == domain), event)
    # A bare event label can answer a previous question, e.g. "an offer".
    if not domain and previous.get("domain"):
        event = prediction.event_spec(topic_text, previous["domain"])
        if event and not re.search(r"\b(?:can you offer|move on|offer advice)\b", focus, re.I):
            domain = previous["domain"]
        else:
            event = None

    references_reading = bool(re.search(
        r"\b(and if|in that case|what does (?:this|that|it)|tell me more|go on|and my|"
        r"elaborate|same (?:period|time)|what then|what do you mean|my current (?:role|company)|please continue|"
        r"explain (?:it|that|this)|how so|aur batao|(?:it|that|this) (?:happen|happening|likely)|"
        r"likely is (?:it|that)|within (?:my|the) same (?:team|company))\b", t))
    references_reading = references_reading or bool(re.fullmatch(
        r"(why|explain|yes please|go ahead|and then|and me|and why|yes|yeah|yep|sure|"
        r"ok(?:ay)?|please|please do|go for it|assess it|do it|start|"
        r"(?:the )?(?:first|earliest|next) (?:year|one)|haan(?: ji)?|ha)[.?! ]*", t))
    if route is not None and route.topic == "continue":
        references_reading = True
    explicit_reuse = language.prior_period_request(t)
    references_reading |= explicit_reuse is True
    factual = bool(re.search(r"\b(moon|sun|mars|mercury|venus|jupiter|saturn|rahu|ketu|lagna|"
                             r"ascendant|dasha|nakshatra|rashi|chart|kundli)\b", t))
    social = providers.social_reply(t)
    unclear_topic = not domain and not ((previous or prior.get("pending_domain")) and (period or references_reading))
    possible_event = domain and not event and re.search(r"\b(will|might|chance|likely|could i)\b", t)
    active_domain = previous.get("domain") or prior.get("pending_domain") or prior.get("reading_domain")
    if period and not (domain or varga or factual) and (
            prior.get("pending_outlook") or language.is_long_window(period) and not active_domain):
        return _period_outlook(db, conv, profile, facts, birth, period,
                               history=history, routing_seconds=routing_seconds)
    active_event = previous.get("decision", {}).get("event") or prior.get("pending_event") or {}
    correction = bool(settings.DECIDER_ENABLED and active_domain and language.topic_correction(t))
    reuse_period = None
    domain_only = False
    # Older two-stage router, used only when the structured turn router
    # was unavailable.
    if route is None and (unclear_topic or possible_event or correction) and not (
            varga or social or statement_only or (factual and not correction)):
        routing_started = time.monotonic()
        legacy = providers.route_topic(history, allow_external=_external_ok(profile),
                                       prior_domain=active_domain, prior_event=active_event.get("event_type"),
                                       has_period=selected_prior_window, use_fallback=bool(unclear_topic or possible_event))
        routing_seconds += time.monotonic() - routing_started
        structured = isinstance(legacy, decider.Route)
        topic = legacy.topic if structured else legacy
        if structured:
            reuse_period = legacy.reuse_period
            references_reading |= reuse_period is True
        if topic == "continue":
            references_reading = True
        elif topic in DOMAIN_KEYWORDS:
            if structured and correction:
                domain, event = topic, None
                domain_only = True
            else:
                domain = domain or topic
        else:
            for candidate, _, event_type, definition in prediction.EVENTS:
                if topic == event_type and (domain in (None, candidate) or (structured and correction)):
                    domain = candidate
                    event = {"event_type": event_type, "definition": definition}
                    break

    # The topic router or a carried-over pending event may still have attached a
    # timing event (e.g. "graduation") to a "which stream/field suits me" question.
    if event and domain == "education" and prediction.is_field_question(focus):
        event = None
        prior = {**prior, "pending_event": None}
    # "Which career suits me" is a natal what-fits question: 10th house, its
    # lord, D10 and the Amatyakaraka — answered by the model, not the matcher.
    career_fit = (career.fit_question(topic_text) and not career.TIMING.search(text)
                  and (domain == "career" or (not domain and _INTEREST.search(t))))
    if career_fit:
        domain, event = "career", None
        varga = varga or "D10"

    continuing = bool(period or references_reading)
    past_topic = (prior.get("retrospective") or {}).get("domain")
    if not domain and continuing and not factual and not varga:
        domain = previous.get("domain") or prior.get("pending_domain") or past_topic
        if not event and domain == prior.get("pending_domain"):
            event = prior.get("pending_event")
    prior_chart = prior.get("varga")
    chart_domain = {"D10": "career", "D9": "relationship", "D24": "education"}.get(prior_chart)
    if not varga and (continuing or t.startswith("what about")) and (not domain or domain == chart_domain):
        varga = prior_chart
        if varga and period and not domain:
            domain = chart_domain
    selected = language.chart_details(facts, varga, text) if varga else None
    if varga and not selected:
        _add_msg(db, conv, "assistant", f"The {varga} chart is unavailable for these birth details.")
        return conv.messages[-2:]
    if period and not domain and not selected and not factual and period[1] >= today:
        # A future period with no topic: an outlook of that period.
        return _period_outlook(db, conv, profile, facts, birth, period,
                               history=history, routing_seconds=routing_seconds)
    same_topic = domain and domain == previous.get("domain")
    if not event and not domain_only and same_topic and continuing and not prediction.is_field_question(focus) and not re.search(r"\b(?:instead|actually|not|generally)\b", t):
        event = previous.get("decision", {}).get("event")
    # A prior year attached to a clarification or a past check does not
    # silently become the period for a new, unrelated question.
    keep_period = same_topic or references_reading or (
        not previous and not past_topic and not prior.get("context_choice") and prior.get("requested_window"))
    if explicit_reuse is not None:
        keep_period = explicit_reuse
    elif reuse_period is False:
        keep_period = False
    inherited_period = prior_window if keep_period and selected_prior_window else None
    # Descriptions can mention a future person or a past event without asking
    # for a date. Discard stale event and window hints from earlier readings.
    interpret = period is None and not explicit_reuse and (
        descriptive or (route and route.tense == "natal" and not route.event and not references_reading))
    if (domain == "relationship" and re.search(r"\b(?:i am|i'm|i’m) (?:already )?married\b", topic_text, re.I)
            and not re.search(r"\b(?:how|when|why|what|will|can|could)\b|\?", topic_text, re.I)):
        _add_msg(db, conv, "assistant", reply_language.choose(
            "I understand you’re already married. What would you like to explore about your relationship?",
            "समझ गया, आपकी शादी हो चुकी है। अपने रिश्ते के बारे में क्या जानना चाहेंगे?",
            "Samajh gaya, aapki shaadi ho chuki hai. Apne rishte mein kya samajhna chahenge?"),
            meta={"reading_domain": "relationship", "service_free": True, "married": True})
        return conv.messages[-2:]
    if domain == "relationship" and prediction.MARRIED_LIFE.search(topic_text):
        event = None
        if period is None:
            interpret = True
    if interpret:
        event = inherited_period = None
    window = period or inherited_period
    analysis = None
    wants_forecast = bool(re.search(
        r"\b(will|when|predict|prediction|forecast|outlook|future|coming|next|likely|soon|timing|kab)\b",
        topic_text, re.I) or pillar_timing.ODDS.search(topic_text)
        or (domain and re.search("कब|होगी|होगा|होंगे|मिलेगी|मिलेगा", topic_text))
        or (event and not re.search(r"\b(considering|thinking about|discuss|explore)\b", focus, re.I)))
    if statement_only or (route is not None and route.is_statement and not event):
        wants_forecast = False
    if career_fit or (domain == "education" and prediction.is_field_question(focus)):
        wants_forecast = False
    tense = (route.tense if route is not None and route.tense else decider.detect_tense(topic_text))
    if interpret:
        tense = "natal"
    historical = (tense == "past" or bool(window and window[1] < today)
                  or bool(past_topic and past_topic == domain and references_reading and not period
                          and explicit_reuse is not False))
    if historical:
        # An occupation, address or partner reported today is not a fact
        # about a past period. Only use events dated to the relevant era.
        situation = circumstances.Situation()
        wants_forecast = False
    if window and window[1] < date(birth.year, birth.month, birth.day):
        _add_msg(db, conv, "assistant", reply_language.choose(
            "That period is before the birth date on this profile. Which year did you mean?",
            "यह समय इस प्रोफ़ाइल की जन्मतिथि से पहले का है। आपका मतलब किस साल से था?",
            "Ye waqt is profile ki birth date se pehle ka hai. Aap kis saal ki baat kar rahe hain?"),
            meta={"clarifying": True, "service_free": True})
        return conv.messages[-2:]
    if (event and not historical and wants_forecast and not statement_only and not _turn_feedback(conv)
            and not (route and (route.is_statement or route.is_feedback))):
        event_key = event.get("event_type")
        obstacle = circumstances.clarify(situation, event_key, topic_text, window or language.default_window(today))
        if obstacle:
            _add_msg(db, conv, "assistant", obstacle, meta={
                "context_choice": event_key, "clarifying": True, "service_free": True,
                "fingerprint": profile.calc_fingerprint,
                **({"requested_window": [day.isoformat() for day in window]} if window else {})})
            return conv.messages[-2:]
    if event and wants_forecast and not statement_only:
        limit = situation.limit(event.get("event_type"), topic_text)
        candidate = window or language.default_window(today)
        if limit and candidate[0].year < limit <= candidate[1].year:
            window = (date(limit, 1, 1), candidate[1])
            window_note = f"The user cannot make this move before {limit}. Only assess the eligible part of the period."
    if domain and window and language.is_long_window(window):
        return _period_outlook(db, conv, profile, facts, birth, window, domain=domain, event=event)
    # A past question is matched to periods already lived; an untimed one is
    # a natal reading. Neither gets a forecast window.
    if tense == "past" and domain and period is None:
        wants_forecast = False
    elif tense == "natal" and period is None and not event:
        wants_forecast = False
    # A past statement or question can still name when it happened — that date
    # is grounding for the reading, not a forecast window.
    ground_window_only = False
    if domain and period is None and (tense == "past" or statement_only):
        ground_window_only = True
        window = language.resolve_window(focus, today, prior_window)[0] or window
    # No period named: read the coming twelve months and say so, instead of
    # asking the user for a time frame.
    default_used = bool(domain and window is None and wants_forecast)
    if default_used:
        window = language.default_window(today)
    moon_mode = moonmode.is_unknown(profile)
    # The core engine answers fresh forecast questions with a card. Follow-ups
    # ("why", clarifications, feedback, statements) and "second opinion" stay on
    # the legacy path. Moon mode is fine: core reads from the Moon sign itself.
    feedback = _turn_feedback(conv)
    if (settings.ENGINE == "core" and domain and not is_minor(profile) and not feedback and not historical
            and (wants_forecast or (event and tense == "future"))
            and not references_reading and not statement_only
            and not (route and (route.is_feedback or route.clarifying_question))
            and not re.search(r"second opinion", t)):
        card_msgs = _core_card_turn(db, conv, profile, facts, birth, domain, event,
                                    window, tense, focus, history, today, on_delta,
                                    routing_seconds=routing_seconds, asked_window=period)
        if card_msgs is not None:
            return card_msgs
    if (domain and window is not None and not moon_mode and not ground_window_only and not historical
            and (not selected or event or period or default_used)):
        # An accepted domain-only correction must survive the engine's event
        # inference even if the original message names the rejected event.
        question_text = f"{domain} outlook" if domain_only else topic_text
        # Wait for the resolved event and window. A speculative run for a guessed
        # topic could duplicate this work or compute an entirely different forecast.
        analysis, _prec = _precision_analysis(facts, birth, domain, *window, profile,
                                              question=question_text, event=event)
        analysis["period_requested"] = not default_used
        if default_used:
            analysis["default_window"] = True
        career_event = (analysis["decision"].get("event") or {}).get("event_type")
        if career_event in career_events.RULES and not _is_other(profile) and not historical:
            user_messages = [m["content"] for m in history if m["role"] == "user"]
            stage = (career_events.reported_stage(career_event, [text]) or situation.stage(career_event)
                     or career_events.reported_stage(career_event, user_messages))
            if stage == "offer_received" and career_event == "job_offer" and circumstances.another_offer(topic_text):
                stage = None
            if stage and stage != "unknown":
                analysis["career_context"] = {"stage": stage, "source": "user_reported"}
                if stage in ("review_scheduled", "interviewing"):
                    for message in reversed(user_messages[-6:]):
                        if career_events.reported_stage(career_event, [message]) != stage:
                            continue
                        fact = re.split(r"(?<=[.!?।])\s+|,\s+(?=when|will i|can i)", message, flags=re.I)
                        for clause in reversed(fact):
                            if career_events.reported_stage(career_event, [clause]) == stage:
                                known = language.resolve_window(clause, today)[0]
                                if known and known[0] == known[1]:
                                    analysis["career_context"]["scheduled"] = known[0].isoformat()
                                break
                        break
    career_audit = None
    notes = []
    if career_fit and not moon_mode:
        reading, career_audit = career._chart_reading(facts, birth, _calibrated(profile))
        notes.append("The user asks which kind of work suits them. COMPUTED CAREER INDICATORS: " + reading +
                     " Give the gist — the top direction or two with a short plain reason each, tied to "
                     "anything they said about their interests or background. "
                     "Do not give a timing window and do not ask which roles they are considering.")
    if selected:
        facts = {**facts, "selected_chart": selected}
    run = engine.running_vimshottari(birth, (today.year, today.month, today.day))
    lord = language.named_mahadasha(focus)
    referenced = [p for p in inspection.vimshottari_mahadashas(facts) if p["lord"] == lord] if lord else []
    # The model must ground dasha claims in the period the user asked about,
    # not in whatever is running today ("my accident in Jan 2014" ≠ current MD).
    window_periods = []
    pratyantar = []
    window_transits = {}
    domain_chart = None
    if window:
        ws, we = (d.isoformat() for d in window)
        window_periods = [p for p in facts.get("vimshottari", {}).get("periods", [])
                          if p["start"] <= we and ws <= p["end"]]
        if window_periods:
            # Pratyantar subdivisions are how a reader narrows a year to months.
            try:
                pds = (child for row in window_periods for child in vimshottari.chart_pd_periods(row, birth))
                pratyantar = [
                    {**r, "start": _ymd(r["start_jd"]),
                     "end": _ymd(r["end_jd"])}
                    for r in pds
                    if _ymd(r["start_jd"]) <= we
                    and ws <= _ymd(r["end_jd"])]
            except Exception:
                log.exception("pratyantar expansion unavailable")
        for planet in ("Jupiter", "Saturn", "Rahu", "Ketu", "Mars"):
            try:
                ivs = transits.sign_intervals(birth, planet, *window)
                window_transits[planet] = list(dict.fromkeys(
                    SIGN_NAMES[s] for s, _, _ in ivs))
            except Exception:
                log.exception("transit intervals unavailable for %s", planet)
    if domain and not selected:
        spec = DOMAINS.get(domain)
        chart = facts["vargas"].get(spec["varga"]) if spec else None
        if chart:
            vlag = chart["Lagna"]["sign"]
            domain_chart = {
                "name": spec["varga"], "lagna": SIGN_NAMES[vlag],
                "placements": {name: {"sign": SIGN_NAMES[p["sign"]],
                                      "house": (p["sign"] - vlag) % 12 + 1}
                               for name, p in chart.items()}}
    facts = {**facts, "current_vimshottari": run, "referenced_mahadashas": referenced,
             "window_vimshottari": window_periods, "window_pratyantar": pratyantar,
             "window_transits": window_transits, "domain_chart": domain_chart,
             "domain_remedy": DOMAIN_REMEDIES.get(domain or ""),
             "window_label": language.window_label(window) if window else None}
    recent_user_text = [m["content"] for m in providers._prompt_history(history) if m["role"] == "user"]
    saved = memory.saved(conv.messages, profile.calc_fingerprint)
    remembered = memory.relevant(saved, domain, focus, recent_user_text)
    if historical:
        remembered = [item for item in saved if item["kind"] == "milestone" and item["domain"] == domain
                      and retrospective.dated_in(item.get("quote", ""), window)][:6]
    # Official outcomes stay attached to their original forecasts and are
    # available for context only when the current question is about that topic.
    if domain and not historical and len(remembered) < 4:
        outcomes = (db.query(PredictionRecord)
                    .filter(PredictionRecord.profile_id == profile.id, PredictionRecord.domain == domain,
                            PredictionRecord.forecast == "event_indicated", PredictionRecord.outcome.isnot(None))
                    .order_by(PredictionRecord.outcome_at.desc()).limit(4).all())
        for rec in outcomes:
            if len(remembered) >= 4:
                break
            snapshot = json.loads(rec.snapshot_json or "{}")
            if snapshot.get("fingerprint") == profile.calc_fingerprint:
                remembered.append({"kind": "reported_forecast_outcome", "domain": domain,
                                   "event": rec.event_type, "status": rec.outcome,
                                   "event_date": rec.event_date.isoformat() if rec.event_date else None})
    about_future = wants_forecast or bool(period and period[1] >= today)
    if default_used:
        notes.append(f"No period was named, so the analysis covers the coming twelve months "
                     f"({window[0].isoformat()} to {window[1].isoformat()}). Name the period and one "
                     "specific chart factor that shapes it. Do not ask the user for a time frame.")
    elif analysis:
        notes.append("Name the period checked. Explain what the strongest chart factor means for this "
                     "specific question and which limitation matters most. Distinguish a change in "
                     "planetary period from an event date. Never date an event when the decision abstains.")
    elif window is None and about_future:
        notes.append("No prediction period was given. Anchor the answer to the running dasha and the coming "
                     "12 months; you may mention the rough timeframe in plain words and never ask the user "
                     "to supply a time frame.")
    elif period and not analysis:
        notes.append(f"The user refers to {language.window_label(period)} "
                     f"({period[0].isoformat()} to {period[1].isoformat()}).")
    retro = None
    if historical and domain and not selected and not statement_only:
        retro = retrospective.build(facts, birth, profile, domain, today, remembered, bounds=window)
        notes.append(retro["note"])
    elif tense == "natal" and not analysis:
        notes.append("The user asks for an untimed interpretation of the chart. Do not give dates, periods or "
                     "forecast windows.")
    if window_note:
        notes.append(window_note)
    if interpret:
        notes.append("Give a grounded interpretation, not an event forecast. Lead with the strongest "
                     "supported possibility. Explain one clue in everyday terms and what it could look "
                     "like in this person's situation. If an exact detail is unknowable, offer a broader "
                     "supported pattern. Keep guesses tentative and respect all safety limits.")
    if route is not None and route.interpretation and not descriptive:
        notes.append(f"Understanding of the latest message (from the routing step): {route.interpretation}")
    if feedback or (route is not None and route.is_feedback):
        status = feedback[0]["status"] if feedback else "reaction"
        notes.append(f"The user is reacting to an earlier reading ({status}). Acknowledge it briefly and honestly, "
                     "accept their correction. If it missed, name the miss without fitting their answer back "
                     "to the chart. Do not defend the earlier reading or reply with a formula like "
                     "'thanks for the feedback'.")
    if social:
        notes.append("This is a social turn. Reply in one short line. Let a closing stand without a new question.")
    elif statement_only or (route is not None and route.is_statement):
        notes.append("Accept the fact they just gave you. If it answers your last question, pick up from there. "
                     "Mention only what changes for them. Skip the previous reading and any question they answered.")
    # Retrieve once for the resolved forecast or a cached career placement.
    # Repairs reuse the same passages.
    book_focus = situation.focus(domain)
    book_context = _pillar_books(profile, analysis, history, focus=book_focus)
    if retro and window:
        book_context = _background_books(profile, history, facts, domain, window)
    elif not analysis and (career_fit or (varga in (None, "D1") and number_requests.classify(text).combined
                                        and not _is_grid_comparison(text))):
        book_context = _background_books(profile, history, facts, domain, focus=book_focus)
    detail = ""
    connection = ""
    phase, timing = None, ""
    if (analysis and analysis.get("pillars") and not is_minor(profile) and tense != "past"
            and not (feedback or statement_only or (route and (route.is_feedback or route.is_statement)))
            and analysis["analysis_window"]["start"] > today.isoformat()
            and analysis["decision"]["disposition"] == "abstain"
            and ((analysis["decision"].get("event") or pillar_timing.ODDS.search(text))
                 or (number_requests.classify(text).combined and wants_forecast))
            and not providers._health_relevant(history, analysis)):
        phase = pillar_timing.chart_phase(analysis, facts)
        timing = pillar_timing.reading(analysis, text, phase=phase)
    issued = analysis and not historical and analysis["decision"]["disposition"] == "event_indicated"
    sources = _reading_sources(profile, today, domain, history, analysis, facts,
                               bounds=window if historical else None)
    combined = number_requests.classify(text).combined
    if timing or issued:
        lang = forecast_reply.language_index(text)
        connection = concurrence.personal_detail(sources.comparison, lang)
        if combined and sources.comparison and not connection:
            connection = concurrence.line(sources.comparison, explain_limits=True)
        if combined and sources.numbers and not _is_grid_comparison(text):
            period = analysis["analysis_window"]
            if (period["start"][:4] == period["end"][:4]
                    and _COMPARISON_METHODS["numbers"].search(text)):
                year = int(period["start"][:4])
                cycle = numerology.cycles(numerology.profile_birth(profile), date(year, 1, 1))["year"]["root"]
                en, hi = numerology.THEMES[cycle]
                context = (f"Personal year {cycle} in {year} highlights {en} as a theme for reflection.",
                           f"{year} में व्यक्तिगत वर्ष {cycle} का विषय {hi} है, इसे आत्मचिंतन के लिए लें।",
                           f"{year} ka personal year {cycle} hai, jiska symbolic theme {en} hai.")[lang]
                connection = (connection + " " + context).strip()
        if (combined and _COMPARISON_METHODS["palm"].search(text) and not sources.palm
                and getattr(profile, "palm_enabled", True) and _external_ok(profile)):
            note = ("To include your palm, use the hand icon to share a clear photo of each hand you want me to read.",
                    "इस प्रोफ़ाइल में हथेली का साफ़ रिकॉर्ड नहीं है। हाथ के आइकन से फ़ोटो भेज सकते हैं।",
                    "Is profile par clear palm reading nahi hai. Hand icon se photo bhej sakte hain.")[lang]
            connection = (connection + " " + note).strip()
    if not timing and not issued:
        reply, provider = _generate_reply(conv, profile, facts, birth, today, history, analysis=analysis,
                                          note=" ".join(notes), routing_seconds=routing_seconds,
                                          remembered=remembered, domain=domain, book_context=book_context,
                                          sources=sources, bounds=window, historical=historical)
        if (book_context and (provider == "offline" or not reply.strip())
                and "incomplete_fallback" not in (providers.turn_trace.get() or {}).get("checks", [])):
            reply = providers.offline_response(history, facts, analysis)
            provider = "computed"
    else:
        reply = prediction.issued_reading(analysis, text) if issued else timing
        provider = "computed"
        if timing or (settings.LLM_PROVIDER != "offline" and (book_context or sources.palm or sources.numbers)):
            timing_context = dkp_context.build(profile, today, facts, bounds=window, situation=situation)
            detail = _pillar_detail(profile, history, analysis, book_context, routing_seconds, sources, text,
                                    timing_context + "\n" + " ".join(notes))
            if situation.conflict(detail):
                detail = ""
        if connection and _COMPARISON_METHODS["palm"].search(detail):
            detail = ""
        if connection:
            reply += "\n\n" + connection
        if detail:
            reply += (" " if connection else "\n\n") + detail
        elif timing:
            hint = "" if _is_other(profile) else pillar_timing.checkpoint(analysis, text)
            if hint and connection and (analysis["decision"].get("event") or {}).get("event_type") == "promotion":
                hint = concurrence.promotion_step(sources.comparison, forecast_reply.language_index(text)) or hint
            if situation.conflict(hint):
                hint = ""
            reply, provider = (reply + "\n\n" + hint).strip(), "computed"
    if social and not analysis and "?" not in social and ("?" in reply or len(reply.split()) > 12):
        reply, provider = social, "computed"
    if domain != "health" and not is_minor(profile) and not providers._health_relevant(history, analysis):
        if grid := _requested_grid(text, profile, today):
            reply = grid.text + "\n\n" + reply
    reply = providers.visible_reply(_apply_disclaimer(reply, domain, _disclaimer_shown(conv, domain)))
    if on_delta and provider != "computed":
        for chunk in _reply_chunks(reply):
            on_delta(chunk)
    checks = (providers.turn_trace.get() or {}).get("checks", [])
    rejected = any(code in checks for code in ("unsafe_detail", "incomplete_fallback"))
    receipt = {}
    if analysis and not historical and (timing or issued or "incomplete_fallback" not in checks):
        supplied = {"books": bool(book_context), "palm": bool(sources.palm), "numbers": bool(sources.numbers)}
        rendered = {k: bool(supplied[k] and _COMPARISON_METHODS[k].search(reply)) for k in ("palm", "numbers")}
        refs = getattr(book_context, "refs", [])
        rendered["books"] = bool(detail and detail in reply and (
            detail == book_detail.milestone(analysis, refs, forecast_reply.language_index(text), question=text)
            or (any(r.get("rule") == "d1_d9_recognition" for r in refs)
                and re.search("navamsha|नवांश", detail, re.I))))
        methods = {e.method for e in sources.comparison.evidence} if sources.comparison else set()
        verified = {"palm": "palm" in methods, "numbers": "numbers" in methods, "books": bool(refs)}
        audit = {**supplied, "supplied": supplied, "verified": verified, "references": refs,
                 "verified_refs": [e.reference for e in sources.comparison.evidence] if sources.comparison else [],
                 "rendered": rendered, "writer_detail_retained": bool(detail)}
        logged = dict(analysis, reported_stage=(analysis.get("career_context") or {}).get("stage"),
                      source_audit=audit, display_label=pillar_timing.display_label(analysis, timing=bool(issued))
                      if timing or issued else None)
        registration = _save_prediction(db, profile, text, logged, reply)
        receipt = {"forecast_receipt": {"registration": registration, "reply_hash": preregistration.sha256(reply),
                                        "sources": audit, "verification": "fallback" if rejected else "accepted"}}
    _add_msg(db, conv, "assistant", reply,
             meta={"provider": provider, "fingerprint": profile.calc_fingerprint, **receipt,
                   **({"service_free": True} if rejected else {}),
                   **({"conversation_only": True} if not (analysis or retro or referenced or selected)
                      and (social or statement_only or feedback or (route and (route.is_statement or route.is_feedback))) else {}),
                   **({"vimshottari_lookup": {"lord": lord, "accident": False}} if referenced else {}),
                   **({"reading_domain": domain} if domain else {}),
                   **({"retrospective": retro["data"]} if retro else {}),
                   **({"requested_window": [d.isoformat() for d in window]} if retro and window else {}),
                   **({"book_context_used": True} if book_context and (detail or provider not in ("computed", "offline")) else {}),
                   **({"interpretation": {"books_retrieved": bool(book_context),
                                          "personal_link_rendered": bool(connection),
                                          "writer_detail_retained": bool(detail)}} if timing or issued else {}),
                   **({"chart_phase": phase} if phase and timing else {}),
                   **({"analysis": analysis, "requested_window": [d.isoformat() for d in window]} if analysis else {}),
                   **({"classical": career_audit} if career_audit else {}),
                   **({"career_match": prior["career_match"], "pending_domain": "career"}
                      if domain == "career" and prior.get("career_match") else {}),
                   **({"varga": varga} if selected else {})})
    return conv.messages[-2:]


_LONG_RANGE_HOUSES = (
    "personal direction", "resources and family responsibilities", "skills and communication",
    "home and family", "learning and creative work", "daily work and practical obligations",
    "partnerships", "shared obligations and change", "higher study and travel",
    "professional responsibility", "networks and longer-term goals", "work behind the scenes and distant ties",
)


# DOMAIN/event -> core topic (backend/data/topics.json). Events that the core
# engine has no opinion on stay unmapped and fall through to the LLM path.
_CORE_EVENT_TOPIC = {
    **{key: key for key in event_topics.VARIANTS},
    "promotion": "promotion", "job_change": "job_change", "business_launch": "business",
    "marriage": "marriage", "property_purchase": "property", "childbirth": "children",
    "debt_clearance": "debt_cleared",
}
_CORE_DOMAIN_TOPIC = {
    "career": "career", "finance": "wealth", "relationship": "relationship",
    "education": "education", "relocation": "foreign", "property": "property",
    "children": "children", "health": "wellbeing",
}


def _core_topic_id(domain: str | None, event) -> str | None:
    etype = (event or {}).get("event_type") if isinstance(event, dict) else event
    return _CORE_EVENT_TOPIC.get(etype or "") or _CORE_DOMAIN_TOPIC.get(domain or "")


def _profile_fit(profile) -> str | None:
    return {"calibrated": "good", "partial": "partial",
                                    "uncalibrated": "poor"}.get(profile.calibration_state or "")


def _card_consistent(reply: str, card, text="") -> bool:
    """The generated portion must be date-free practical guidance."""
    return forecast_reply.practical_line(reply.strip(), forecast_reply.language_index(text))


_UNCLEAR_TIMING = {
    "marriage": (
        "I can’t narrow down a wedding date from your kundli. If you’re already discussing marriage, it may help to talk about what would make the timing right for both of you.",
        "कुंडली से शादी का समय अभी साफ़ नहीं दिखता। अगर रिश्ते की बात चल रही है, तो आप दोनों के लिए सही समय क्या होगा, इस पर खुलकर बात कीजिए।",
        "Kundli se shaadi ka waqt abhi saaf nahi dikh raha. Agar baat chal rahi hai, toh aap dono ke liye sahi waqt kya hoga, is par khulkar baat kijiye."),
    "promotion": (
        "Your chart leaves the timing of a promotion open. At your next review, ask what responsibility you’d need to take on to move up.",
        "कुंडली से पदोन्नति का समय अभी साफ़ नहीं दिखता। अगली बार अपने मैनेजर से पूछिए कि आगे बढ़ने के लिए कौन सी ज़िम्मेदारी संभालना मददगार होगा।",
        "Kundli se promotion ka waqt abhi saaf nahi dikh raha. Agle review mein manager se poochhiye ki aage badhne ke liye kaunsi zimmedari lena achha rahega."),
    "job_change": (
        "Your chart leaves the timing of a new job open. If you’re applying, try tailoring the first few lines of your CV to the role you want.",
        "कुंडली से नई नौकरी का समय अभी साफ़ नहीं दिखता। अगर आप आवेदन कर रहे हैं, तो अपने सीवी की शुरुआत में उसी काम से जुड़ा अनुभव रखिए।",
        "Kundli se nayi job ka waqt abhi clear nahi hai. Agar aap apply kar rahe hain, toh CV ki shuruaat mein us role se juda experience rakhiye."),
}


def _card_summary(card, text, **kwargs):
    return forecast_reply.summary(card, text, _UNCLEAR_TIMING, **kwargs)


def _core_card_turn(db, conv, profile, facts, birth, domain, event, window,
                    tense, focus, history, today, on_delta, routing_seconds=0,
                    asked_window=None):
    topic_id = _core_topic_id(domain, event)
    if not topic_id:
        return None
    try:
        qt = tense if tense in ("future", "past", "natal") else "future"
        # chat windows end on the last day asked for; core.answer takes an
        # exclusive end, so a one-day span ("tomorrow") would otherwise raise
        card = core.answer(facts, birth, topic_id, question_tense=qt,
                           start=window[0] if window else None,
                           end=(window[1] + timedelta(days=1)) if window else None,
                           today=today, personal_fit=_profile_fit(profile))
    except (core.TopicError, ValueError):
        return None
    note = ("The final reading is 2–5 short sentences. The app supplies the event, dates, "
            "chart explanation and uncertainty. Write ONLY one short practical suggestion for the "
            "specific question. Start with an action verb in English or use a respectful imperative "
            "in Hindi or Hinglish. No predictions, chart claims, dates, timing, scores or assurances. "
            "Use only relevant circumstances the client shared, and respect corrections. "
            f"Event: {card.label}.")
    recent = [m["content"] for m in providers._prompt_history(history) if m["role"] == "user"]
    remembered = memory.relevant(memory.saved(conv.messages, profile.calc_fingerprint), domain, focus, recent)
    stage = career_events.reported_stage(topic_id, recent)
    prior_outcome = None
    if event and card.tense == "future":
        prior = (db.query(PredictionRecord).filter_by(profile_id=profile.id, domain=domain,
                 event_type=event["event_type"], forecast="event_indicated")
                 .filter(PredictionRecord.outcome.isnot(None))
                 .order_by(PredictionRecord.outcome_at.desc()).first())
        if prior and json.loads(prior.snapshot_json or "{}").get("fingerprint") == profile.calc_fingerprint:
            prior_outcome = prior.outcome
            remembered = [*remembered[:3], {"kind": "reported_forecast_outcome", "domain": domain,
                                            "event": event["event_type"], "status": prior_outcome}]
    advice, provider = "", "core"
    if card.tense == "future" and not stage:
        try:
            line, source = _generate_reply(conv, profile, facts, birth, today, history, note=note,
                                           remembered=remembered, domain=domain, routing_seconds=routing_seconds)
            if source != "offline" and line and _card_consistent(line, card, focus):
                advice, provider = line.strip(), source
        except Exception:
            log.exception("Unable to personalise computed reading")
    reply = _card_summary(card, focus, advice=advice, stage=stage, prior_outcome=prior_outcome)
    reply = _apply_disclaimer(reply, domain, _disclaimer_shown(conv, domain))
    forecast_log.record(db, profile, birth, facts, card, domain, event, _last_user_text(history), reply, today, stage=stage)
    if on_delta:
        for chunk in _reply_chunks(reply):
            on_delta(chunk)
    notes = card.details.get("notes") if isinstance(card.details, dict) else None
    meta = {"provider": provider, "fingerprint": profile.calc_fingerprint,
            "card": {"topic": card.label, "verdict": card.verdict, "window": card.window,
                     "confidence": card.confidence, "why": card.why, "action": advice or card.action,
                     "sensitivity": card.details.get("sensitivity"),
                     "lords": card.details.get("selected_lords", []),
                     "transit": bool(card.details.get("window_trigger")),
                     "details": "\n".join(notes) if notes else None},
            "reading_domain": domain,
            # keys follow-up turns read via _previous_reading: domain reuse,
            # period inheritance and the previous event
            "domain": domain, "decision": {"event": event}}
    # Only a window the user asked for is reused later; an inherited or
    # default span must not pull an unrelated follow-up into the old dates.
    if asked_window:
        meta["period_requested"] = True
        meta["requested_window"] = [asked_window[0].isoformat(), asked_window[1].isoformat()]
    _add_msg(db, conv, "assistant", reply, meta=meta)
    return conv.messages[-2:]


def _dasha_overview(facts: dict, span: tuple, domain=None) -> list[str]:
    """Describe the themes and show their chart contacts across the requested span."""
    periods = facts.get("vimshottari", {}).get("periods", [])
    ws, we = (d.isoformat() for d in span)
    rows = [p for p in periods if p["start"] <= we and ws <= p["end"]]
    if not rows:
        return []
    spec = DOMAINS.get(domain)
    if len(rows) > 14:
        # Use the major periods to cover the full span in a readable reply.
        rows = [{**p, "lords": [p["lord"]]} for p in inspection.vimshottari_mahadashas(facts)
                if p["start"] <= we and ws <= p["end"]]
    lines = []
    for p in rows:
        lords = p["lords"]
        planet = lords[-1]
        natal_house = facts["planets"][planet]["house"]
        theme = f"{planet} is in natal house {natal_house}, linked to {_LONG_RANGE_HOUSES[natal_house - 1]}."
        if spec:
            varga = spec["varga"]
            natal = career_events.house_contacts(facts, lords, spec["houses"], "D1")
            divisional = career_events.house_contacts(facts, lords, spec["houses"], varga)
            if natal:
                contact = natal[0]
                theme = (f"{contact['planet']} links to natal house {contact['house']}, associated with "
                         f"{_LONG_RANGE_HOUSES[contact['house'] - 1]}.")
            if divisional:
                contact = divisional[0]
                theme += f" {varga} adds a link from {contact['planet']} to house {contact['house']}."
            elif natal:
                theme += f" The corresponding house contacts in {varga} are limited."
        window = tuple(date.fromisoformat(d) for d in (max(ws, p["start"]), min(we, p["end"])))
        lines.append(f"• {'–'.join(lords)} ({language.window_label(window)}). {theme}")
    return lines


# ------------------------------------------------------------ prediction follow-ups

FOLLOWUP_OPTIONS = ["It happened", "Partly", "It didn't happen", "Outside the window", "Not sure"]
_FOLLOWUP_OUTCOME = {"it happened": "happened", "partly": "partly",
                     "it didn't happen": "did_not", "outside the window": "outside_window", "not sure": "unsure"}


def is_prediction_followup_reply(conv: Conversation, text: str) -> bool:
    """True when text is one of the answer buttons/short replies to the app's
    own prediction follow-up prompt. Chat quota uses this before the turn is
    added, so only look at the last assistant message already in history."""
    previous = next((m for m in reversed(conv.messages) if m.role == "assistant"), None)
    if previous is None:
        return False
    meta = json.loads(previous.meta_json or "{}")
    norm = _norm_reply(text)
    followup = meta.get("followup")
    if followup and norm in {_norm_reply(option) for option in followup.get("options", [])}:
        return True
    if followup and norm in _FOLLOWUP_SHORT:
        return True
    # The follow-up flow may ask one extra question for the exact event date.
    return bool(meta.get("followup_date_for") and re.search(r"\b(?:19|20)\d{2}\b", text))


def _norm_reply(text: str) -> str:
    return text.strip().lower().replace("\u2019", "'").strip(".! ")


def _consultation_feedback(conv, profile, text):
    """Associate explicit reactions with the last reading or a named event."""
    for clause, status in memory.reactions(text):
        domain = detect_domain(clause)
        event = prediction.event_spec(clause, domain) if domain else None
        for msg in reversed(conv.messages):
            if msg.role != "assistant" or msg.kind == "analysis":
                continue
            meta = memory.reading_meta(msg)
            if meta.get("fingerprint") not in (None, profile.calc_fingerprint):
                break
            analysis = meta.get("analysis") or {}
            reading_domain = analysis.get("domain") or meta.get("reading_domain")
            reading_event = (analysis.get("decision") or {}).get("event") or {}
            if reading_domain and (not domain or domain == reading_domain) and (
                    not event or event["event_type"] == reading_event.get("event_type")):
                return memory.reading_feedback(status, msg, reading_domain, reading_event.get("event_type"))
            if not event:
                break
    return None


def _session_start(conv) -> bool:
    """The current user message opens a session: no earlier user message, or
    the previous one is more than six hours old."""
    users = [m for m in conv.messages if m.role == "user"]
    if len(users) < 2:
        return True
    previous = users[-2].created_at
    return previous is not None and _utcnow() - previous > timedelta(hours=6)


def _maybe_ask_followup(db: Session, conv: Conversation, profile: BirthProfile, turn_messages=()):
    """Ask about the oldest prediction whose window has passed, once — as
    one short sentence on the reply plus meta.followup (id and answer
    options), and only when the reply is on that topic or a session starts."""
    if not profile.user or not profile.user.prediction_followups:
        return
    reply = next((m for m in reversed(list(turn_messages)) if m.role == "assistant"), None)
    if reply is None or reply.kind != "text":
        return
    rec = (db.query(PredictionRecord)
           .filter(PredictionRecord.profile_id == profile.id,
                   PredictionRecord.outcome.is_(None),
                   PredictionRecord.forecast == "event_indicated",
                   PredictionRecord.followup_asked_at.is_(None),
                   PredictionRecord.window_end < date.today())
           .order_by(PredictionRecord.id).first())
    if rec is None:
        return
    meta = json.loads(reply.meta_json or "{}")
    topic = (meta.get("reading_domain") or (meta.get("analysis") or {}).get("domain")
             or meta.get("pending_domain"))
    if topic != rec.domain and not _session_start(conv):
        return
    about = (rec.event_type or rec.domain).replace("_", " ")
    whose = f" for {_subject(profile)}" if _is_other(profile) else ""
    label = _core_topic_id(rec.domain, rec.event_type)
    hindi = core.topic(label)["label"]["hi"] if label else "पिछले सवाल"
    followup = reply_language.choose(
        f"One quick check: the window for your earlier {about} question{whose} "
        f"({rec.window_start} to {rec.window_end}) has passed — did it happen?",
        f"आपने पहले {hindi} के बारे में पूछा था। क्या ऐसा {rec.window_start} से {rec.window_end} के बीच हुआ?",
        f"Aapne pehle {about} ke baare mein poochha tha. Kya aisa {rec.window_start} se {rec.window_end} ke beech hua?")
    reply.content = reply.content.rstrip() + "\n\n" + followup
    meta["followup"] = {"id": rec.id, "options": list(FOLLOWUP_OPTIONS),
                        "question": rec.question[:140], "success_criteria": rec.success_criteria}
    reply.meta_json = json.dumps(meta)
    rec.followup_asked_at = _utcnow()


_FOLLOWUP_SHORT = {"yes": "happened", "yes it did": "happened", "it did": "happened", "yes it happened": "happened",
                   "no": "did_not", "nope": "did_not", "no it didn't": "did_not", "it didn't": "did_not",
                   "partly": "partly", "partially": "partly", "not sure": "unsure", "don't know": "unsure"}


def _record_followup_reply(db: Session, conv: Conversation, profile: BirthProfile,
                           text: str) -> bool:
    if not profile.user or not profile.user.prediction_followups:
        return False
    norm = _norm_reply(text)
    outcome = _FOLLOWUP_OUTCOME.get(norm)
    previous = next((m for m in reversed(conv.messages) if m.role == "assistant"), None)
    awaiting = json.loads(previous.meta_json or "{}").get("followup_date_for") if previous else None
    if outcome is None:
        # A short "yes"/"no" counts only right after the follow-up sentence.
        last = next((m for m in reversed(conv.messages[:-1]) if m.role == "assistant"), None)
        if last is not None and json.loads(last.meta_json or "{}").get("followup"):
            outcome = _FOLLOWUP_SHORT.get(norm.replace(",", ""))
    if outcome is None and not awaiting:
        return False
    query = db.query(PredictionRecord).filter(
        PredictionRecord.profile_id == profile.id, PredictionRecord.outcome.is_(None),
        PredictionRecord.followup_asked_at.isnot(None))
    meta = json.loads(previous.meta_json or "{}") if previous else {}
    target = awaiting or (meta.get("followup") or {}).get("id")
    if not target and outcome is not None:
        # Permit a brief interruption only if the actual question is still in context.
        for m in [m for m in conv.messages if m.role == "assistant"][-2:]:
            target = (json.loads(m.meta_json or "{}").get("followup") or {}).get("id")
            if target:
                break
    if not target:
        return False
    query = query.filter(PredictionRecord.id == target).with_for_update()
    rec = query.order_by(PredictionRecord.followup_asked_at.desc(), PredictionRecord.id.desc()).first()
    if rec is None:
        return False
    if awaiting and outcome is None:
        if not re.search(r"\b(?:19|20)\d{2}\b", text) or _QUESTIONISH.search(text):
            return False
        today = _today_at(residence_birth(profile))
        try:
            supplied = language.requested_window(text, today)
        except ValueError:
            supplied = None
        if not supplied or supplied[0] != supplied[1] or supplied[0] > today:
            _add_msg(db, conv, "assistant", "What was the exact date? For example, 15 July 2027.",
                     meta={"followup_id": rec.id, "followup_date_for": rec.id})
            return True
        rec.event_date = supplied[0]
        outcome = "happened" if rec.window_start <= rec.event_date <= rec.window_end else "outside_window"
    elif outcome in ("happened", "outside_window") and rec.protocol:
        _add_msg(db, conv, "assistant", "What date did it happen? I’ll check it against the forecast window.",
                 meta={"followup_id": rec.id, "followup_date_for": rec.id})
        return True
    rec.outcome = outcome
    rec.outcome_at = _utcnow()
    thanks = {"happened": "Thank you — I've noted that it did happen.",
              "partly": "Thank you — noted as partly right.",
              "did_not": "Thank you — I've recorded that honestly as a miss.",
              "unsure": "No problem — noted as unsure.",
              "outside_window": "Recorded as outside the forecast window; it does not count as a hit."}[outcome]
    _add_msg(db, conv, "assistant", thanks)
    return True
