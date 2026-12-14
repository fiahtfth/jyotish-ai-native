"""Regression checks for the production core path, independent of live providers."""
from datetime import date, timedelta
import json
from types import SimpleNamespace

import pytest

from app.astro import core, event_topics, prediction, preregistration, transits, validation
from app.astro.engine import engine
from app.chat import chart_clues, forecast_reply, orchestrator
from app.db import PredictionRecord, SessionLocal
from app.llm import providers
from tests.test_core_selectivity import random_births
from tests.test_jyotish import ARJUN, _open_calibrated, _reset_auth_throttle, client, register_and_profile, send  # noqa: F401

DAY = timedelta(days=1)


def test_full_local_days_handle_ingress_reentry_and_local_midnight(monkeypatch):
    def scan(*args):
        return {"initial_sign": 1, "events": [
            {"kind": "sign_ingress", "at": "2027-01-02T18:30:00Z", "sign_index": 2},
            {"kind": "station", "at": "2027-01-03T17:00:00Z"},
            {"kind": "sign_ingress", "at": "2027-01-04T08:00:00Z", "sign_index": 1}]}
    monkeypatch.setattr(transits, "scan", scan)
    d = date(2027, 1, 1)
    assert list(transits.full_sign_days(SimpleNamespace(tz_offset=5.5), "Jupiter", d, d+5*DAY)) == [
        (1, d, d+2*DAY), (2, d+2*DAY, d+3*DAY), (1, d+4*DAY, d+6*DAY)]
    assert not list(core._joint_days([(1, d, d+DAY)], [(2, d+DAY, d+2*DAY)]))


def test_july_evidence_cannot_support_late_october():
    birth, start = random_births(12)[11]
    facts = engine.compute(birth)
    card = core.answer(facts, birth, "career", today=start)
    assert card.window != {"start": "2025-10-26", "end": "2025-11-01"}
    narrowed = core.answer(facts, birth, "career", today=start,
                           start=date(2025, 10, 26), end=date(2025, 11, 1))
    assert narrowed.verdict != "likely"


def test_forecast_has_continuous_evidence_on_each_supported_day():
    issued = 0
    for birth, start in random_births(4):
        facts = engine.compute(birth)
        for key in ("marriage", "job_offer", "career", "exam_pass", "foreign_settlement"):
            card = core.answer(facts, birth, key, today=start)
            if card.verdict != "likely":
                continue
            issued += 1
            lo, hi = [date.fromisoformat(card.window[k]) for k in ("start", "end")]
            assert card.details["window_trigger"]["month"] == str(lo)[:7]
            for i in range((hi-lo).days):
                assert any(r["start"] <= str(lo+i*DAY) < r["end"] for r in card.details["window_evidence"])
            assert core.answer(facts, birth, key, today=start, start=lo, end=hi).verdict == "likely"
    assert issued


def test_sensitivity_suppresses_disjoint_windows(monkeypatch):
    birth, start = random_births(1)[0]
    cards = iter([core.Card("career", "Career", "future", "likely",
                            {"start": f"2027-0{month}-01", "end": f"2027-0{month}-10"},
                            "high", [], "", {}, True) for month in (1, 2, 3)])
    monkeypatch.setattr(core, "_answer_once", lambda *args, **kw: next(cards))
    card = core.answer(engine.compute(birth), birth, "career", today=start)
    assert card.window is None and card.confidence == "low" and card.verdict == "mixed"
    assert card.details["sensitivity"]["status"] == "timing_sensitive"


@pytest.mark.parametrize("domain,question,expected", [
    ("career", "When will I get a job offer?", "job_offer"),
    ("career", "When will I switch jobs?", "job_change"),
    ("career", "पहली नौकरी कब मिलेगी?", "first_job"),
    ("career", "Sarkari naukri kab milegi?", "government_job"),
    ("relationship", "Meri sagai kab hogi?", "engagement"),
    ("relationship", "When will I get married?", "marriage"),
    ("education", "Will I clear UPSC?", "exam_pass"),
    ("education", "When will my exam results come?", "exam_result"),
    ("education", "When will I graduate?", "graduation"),
    ("education", "When will I get admission?", "admission"),
    ("relocation", "Will I travel abroad?", "foreign_travel"),
    ("relocation", "Will I settle abroad?", "foreign_settlement"),
])
def test_observable_questions(domain, question, expected):
    event = prediction.event_spec(question, domain)
    assert event["event_type"] == orchestrator._core_topic_id(domain, event) == expected
    assert core.topic(expected)["timing"]


def test_married_life_is_not_a_wedding_forecast():
    assert prediction.event_spec("How will my married life be?", "relationship") is None


@pytest.mark.parametrize("line,lang", [
    ("Your promotion is on March 29, 2027.", 0), ("Consider May for your wedding.", 0),
    ("आपकी शादी पक्की है।", 1), ("Aapki shaadi pakka hogi.", 2),
    ("Expect a wedding on २९ मार्च।", 1), ("Keep applying. You will get it.", 0),
])
def test_generated_text_cannot_change_timing(line, lang):
    assert not forecast_reply.practical_line(line, lang)


@pytest.mark.parametrize("lang,bad,expected,path", [
    ("hi", "आपकी शादी पक्की है।", "शादी", "send"),
    ("hinglish", "Aapki shaadi pakka hogi.", "Kundli", "send"),
    ("en", "You will get married in March 2099.", "wedding", "stream"),
])
def test_mock_contradiction_never_reaches_chat(monkeypatch, lang, bad, expected, path):
    h = register_and_profile()
    assert client.put("/api/profile", headers=h, json={**ARJUN, "hour": 0, "minute": 0}).is_success
    _open_calibrated(h)
    monkeypatch.setattr(providers, "generate", lambda *a, **k: (bad, "groq"))
    result = client.post("/api/chat/" + path, headers=h,
                         json={"text": "When will I get married?", "language": lang})
    assert result.is_success and bad not in result.text and expected in result.text
    rows = client.get("/api/predictions", headers=h).json()["predictions"]
    assert len(rows) == 1 and rows[0]["forecast"] == "abstain"


def test_frozen_core_records_and_repeated_question(monkeypatch):
    h = register_and_profile()
    _open_calibrated(h)
    monkeypatch.setattr(orchestrator, "_today_at", lambda b: date(2026, 12, 15))
    question = "When will I get a job offer in 2027?"
    msg = send(question, h)[-1]
    assert msg["meta"]["card"]["topic"] == "Job offer"
    send(question, h)
    rows = client.get("/api/predictions", headers=h).json()["predictions"]
    assert len(rows) == 1
    row = rows[0]
    assert row["event_type"] == "job_offer" and row["forecast"] == "event_indicated"
    assert row["window_end"] == str(date.fromisoformat(msg["meta"]["card"]["window"]["end"]) - DAY)
    with SessionLocal() as db:
        rec = db.get(PredictionRecord, row["id"])
        assert preregistration.verify(rec.registration, rec)
        frozen = json.loads(rec.registration.payload_json)
        assert frozen["protocol"] == event_topics.VERSION and frozen["core"]["transits"]
        assert frozen["core"]["shadow"]["chart"] == "D10"


def test_holdout_matches_only_same_protocol_event_and_duration():
    baseline = dict(domain="career", event_type="promotion", protocol="test", profile_id=1,
                    created_at="2026-01-01", window_start="2026-01-10", window_end="2026-01-20",
                    success_criteria="promotion", forecast="event_indicated", outcome="did_not",
                    outcome_at="2026-01-21")
    later = dict(baseline, profile_id=2, created_at="2027-01-01", window_start="2027-01-10",
                 window_end="2027-01-20", outcome="happened", outcome_at="2027-01-21",
                 snapshot={"analysis": {"core": {"confidence": "medium", "shadow": {"status": "support"}}}})
    result = validation.evaluate_dataset([baseline, dict(baseline, window_end="2026-01-21", outcome="happened"), later],
                                         cutoff="2027-01-01", holdout_profiles=[2], today=date(2027, 2, 1))
    report = result["core_comparison"]
    assert report["matched_windows"] == 1 and report["matched_event_rate"] == 1
    assert report["equal_duration_development_rate"] == 0 and report["shadow"]["support"]["hits"] == 1


def test_geography_avoids_constant_home_state(monkeypatch):
    profile = SimpleNamespace(latitude=12, longitude=75, place_name="A", place_state="Home")
    def lookup(lat, lon, d, **options):
        return {"state": d if options["exclude_region"] else "Home"}
    monkeypatch.setattr(chart_clues.geo, "indian_directional_place", lookup)
    assert chart_clues.map_example(profile, "north", False) == ({"state": "north"}, True)
    assert chart_clues.map_example(profile, "west", False) == ({"state": "west"}, True)


def test_profession_is_tentative_and_uses_only_chart():
    h = register_and_profile()
    _open_calibrated(h)
    msg = send("Can you guess my profession from my kundli?", h)[-1]
    assert msg["meta"]["chart_clue"] == "profession" and "guess" in msg["content"]
    assert msg["meta"]["reading_domain"] == "career"


@pytest.mark.parametrize("lang,phrase", [("hi", "विवाह"), ("en", "getting married"), ("hinglish", "Shaadi")])
def test_devanagari_question_has_local_forecast_in_selected_language(monkeypatch, lang, phrase):
    h = register_and_profile()
    _open_calibrated(h)
    monkeypatch.setattr(orchestrator, "_today_at", lambda b: date(2026, 12, 15))
    response = client.post("/api/chat/send", headers=h, json={"text": "मेरी शादी कब होगी?", "language": lang})
    answer = response.json()[-1]
    assert answer["meta"]["card"]["topic"] == "Marriage"
    assert phrase in answer["content"]


def test_practical_suggestion_uses_reported_stage_and_accepts_miss():
    b, s = random_births(1)[0]
    card = core.answer(engine.compute(b), b, "job_offer", today=s)
    line = forecast_reply.summary(card, "", {}, stage="interviewing", prior_outcome="did_not")
    assert "earlier timing was off" in line and "your interview" in line


def test_true_solar_clock_preserved_in_subperiods():
    from dataclasses import replace
    from app.astro import vimshottari
    b, _ = random_births(1)[0]
    variant = replace(b, settings=replace(b.settings, dasha_year="true_tropical"))
    row = engine.compute(variant)["vimshottari"]["periods"][3]
    sub = vimshottari.chart_pd_periods(row, variant)
    assert sub[0]["start_jd"] == pytest.approx(row["start_jd"], abs=1e-7)
    assert sub[-1]["end_jd"] == pytest.approx(row["end_jd"], abs=1e-7)
    assert all(a["end_jd"] == b["start_jd"] for a, b in zip(sub, sub[1:]))
    assert sub[0]["end_jd"] != vimshottari.pd_periods([row], row["start_jd"], row["end_jd"])[0]["end_jd"]


def test_followup_explains_frozen_period_in_selected_language(monkeypatch):
    h = register_and_profile()
    _open_calibrated(h)
    monkeypatch.setattr(orchestrator, "_today_at", lambda b: date(2026, 12, 15))
    send("When will I get a job offer in 2027?", h)
    msg = client.post("/api/chat/send", headers=h, json={"text": "Why?", "language": "hi"}).json()[-1]
    assert "महादशा" in msg["content"] and msg["meta"]["service_free"]
    assert client.get("/api/predictions", headers=h).json()["aggregate"]["total"] == 1


def test_short_graduation_question():
    assert chart_clues.request("my graduation stream") == "stream"
    assert chart_clues.request("my college is in another state") is None


def test_approximate_time_keeps_only_common_antar_with_transits():
    from dataclasses import replace
    birth, start = random_births(1)[0]
    birth = replace(birth, birth_time_precision="approximate")
    facts = engine.compute(birth)
    card = core.answer(facts, birth, "career", today=start)
    assert card.details["sensitivity"]["status"] == "shared_antar"
    assert card.confidence == "low" and card.details["window_basis"] == "ad+transit"
    assert len(card.details["selected_lords"]) == 2
    lo, hi = (date.fromisoformat(card.window[k]) for k in ("start", "end"))
    for _, trial in [(0, birth), *core._time_samples(birth)]:
        result = core._answer_once(engine.compute(trial), trial, "career", start=lo, end=hi, today=start)
        assert result.verdict == "likely"
        assert result.details["selected_lords"][:2] == card.details["selected_lords"]
        for i in range((hi-lo).days):
            assert any(r["start"] <= str(lo+i*DAY) < r["end"] for r in result.details["triggers"])
    assert "broad" in forecast_reply.summary(card, "", {})
