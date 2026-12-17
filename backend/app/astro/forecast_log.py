"""Freeze observable core forecasts with their evidence before streaming."""
from datetime import date, timedelta
import json

from . import career_events, core, event_topics, preregistration
from ..db import BirthProfile, PredictionRecord, _utcnow


def comparison(facts, card):
    """Shadow divisional-house test. Never changes the issued verdict."""
    t = core.topic(card.topic)
    v = t["varga"]
    lords = card.details.get("selected_lords", [])
    if (not lords or not core._varga_ok(facts, v, card.time_known)
            or "Lagna" not in facts["vargas"].get(v, {})):
        return {"chart": v, "status": "unavailable"}
    if card.topic in career_events.RULES:
        if len(lords) != 3:
            return {"chart": v, "status": "unavailable"}
        result = career_events.signals(facts, lords, card.topic)
        ok = result["qualifies"]
        factors = [c["factor"] for c in result["contacts"]]
    else:
        contacts = career_events.house_contacts(facts, lords[1:], t["houses"][:2], v)
        factors = [c["factor"] for c in contacts]
        ok = bool(contacts)
    return {"chart": v, "status": "support" if ok else "no_support", "contacts": sorted(set(factors))}


def record(db, profile, birth, facts, card, domain, event, question, reply, today, *, stage=None):
    if (not profile.predictions_allowed or card.tense != "future" or not card.range
            or not isinstance(event, dict) or not event.get("definition")):
        return
    issued = card.verdict == "likely" and bool(card.window)
    window = card.window if issued else card.range
    lo = date.fromisoformat(window["start"])
    hi = date.fromisoformat(window["end"]) - timedelta(days=1)
    if lo <= today or hi < lo:
        return
    # Serialise concurrent turns on Postgres. The chart fingerprint may have
    # changed while the provider was writing the reply.
    fingerprint = db.query(BirthProfile.calc_fingerprint).filter_by(id=profile.id).with_for_update().scalar()
    if fingerprint != profile.calc_fingerprint:
        return
    disposition = "event_indicated" if issued else "abstain"
    criteria = f"{event['definition']} within {lo} to {hi}." if issued else None
    existing = db.query(PredictionRecord).filter_by(
        profile_id=profile.id, protocol=event_topics.VERSION, event_type=event["event_type"],
        forecast=disposition, window_start=lo, window_end=hi)
    for row in existing:
        if row.registration and preregistration.verify(row.registration, row):
            if json.loads(row.registration.payload_json)["calc_fingerprint"] == fingerprint:
                return
    bounds = {"start": lo.isoformat(), "end": hi.isoformat()}
    decision = {"event": event, "window": bounds, "disposition": disposition, "success_criteria": criteria}
    evidence = {"topic": card.topic, "confidence": card.confidence, "verdict": card.verdict,
                "sensitivity": card.details["sensitivity"], "rules": card.rule_ids,
                "lords": card.details.get("selected_lords", []),
                "transits": card.details.get("window_evidence", []),
                "shadow": comparison(facts, card) if issued else {"status": "unavailable"}}
    analysis = {"domain": domain, "decision": decision, "analysis_window": bounds, "engine": "core",
                "reported_stage": stage, "source_audit": {"core": True},
                "calibration_state": getattr(profile, "calibration_state", None),
                "requested_window": {"start": card.range["start"],
                                     "end": str(date.fromisoformat(card.range["end"]) - timedelta(days=1))},
                "display_label": card.confidence, "sensitivity": {"assumed_precision": birth.birth_time_precision},
                "classical": {"promise": card.details["promise"]["grade"]}, "core": evidence}
    registered_at = _utcnow()
    payload = preregistration.build(analysis, question=question, reply=reply, settings_dict=birth.settings.fingerprint_dict(), now=registered_at,
                                    calc_fingerprint=fingerprint, protocol=event_topics.VERSION)
    payload["core"] = evidence
    payload["core_rule_hash"] = preregistration.sha256(core.topic(card.topic))
    payload["rule_pack"]["version"] = event_topics.VERSION
    rec = PredictionRecord(created_at=registered_at, profile_id=profile.id, domain=domain, question=question, window_start=lo,
                           window_end=hi, protocol=event_topics.VERSION, forecast=disposition,
                           event_type=event["event_type"], success_criteria=criteria,
                           convergence=card.confidence, layer_verdicts=preregistration.canonical({"core": card.verdict}),
                           snapshot_json=preregistration.canonical({"analysis": analysis, "reply": reply,
                                                                  "fingerprint": fingerprint}))
    rec.registration = preregistration.make_registration(payload)
    db.add(rec)
    db.flush()
