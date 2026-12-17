import json
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from tests.test_outcomes import _profile_id, register_and_profile, client, _analysis
from tests.test_jyotish import _open_calibrated
from app.astro import offer_trial as study, preregistration as pr, palm_library, career_events
from app.db import ForecastTrial, SessionLocal
from app import api_outcomes


def test_narrow_window():
    a = _analysis()
    a["decision"]["window"] = {"start": "2020-02-04", "end": "2020-02-09"}
    payload = pr.build(a, reply="test")
    assert payload["requested_window"] == a["analysis_window"]
    assert payload["reply_hash"] == pr.sha256("test")
    assert pr.verify(pr.make_registration(payload), SimpleNamespace(
        window_start=date(2020,2,4), window_end=date(2020,2,9), event_type="promotion"))


def test_study_is_private_optional_and_frozen(monkeypatch):
    h = register_and_profile()
    _open_calibrated(h)
    url = f"/api/offer-study/{_profile_id(h)}"
    assert not client.get(url, headers=h).json()["enrolled"]
    assert client.get(url, headers=register_and_profile()).status_code == 404
    body = dict(consent=True, stage="interviewing")
    assert client.post(url, headers=h, json=dict(body, consent=False)).status_code == 422
    res = client.post(url, headers=h, json=body)
    assert res.status_code == 200, res.text
    info = res.json()
    assert info["enrolled"] and not info["due"] and "methods" not in info
    with SessionLocal() as db:
        row = db.query(ForecastTrial).filter_by(profile_id=_profile_id(h)).one()
        methods = study.read(row)["methods"]
        assert all(methods[k] is not None for k in study.METHODS), methods
        assert "birth_input" not in row.payload_json
    assert client.post(url, headers=h, json=body).status_code == 409
    assert client.put(url, headers=h, json={"outcome":"did_not"}).status_code == 409
    from datetime import timezone
    due_instant = datetime.fromisoformat(info["checkin_at"].replace("Z", "+00:00")).astimezone(timezone.utc).replace(tzinfo=None)
    monkeypatch.setattr(api_outcomes, "_utcnow", lambda: due_instant - timedelta(seconds=1))
    assert not client.get(url, headers=h).json()["due"]
    monkeypatch.setattr(api_outcomes, "_utcnow", lambda: due_instant)
    assert client.get(url, headers=h).json()["due"]
    later = datetime.fromisoformat(info["end"]) + timedelta(days=1)
    monkeypatch.setattr(api_outcomes, "_utcnow", lambda: later)
    assert client.get(url, headers=h).json()["due"]
    for day in (None, str(later.date())):
        assert client.put(url, headers=h, json=dict(outcome="happened",event_date=day)).status_code == 422
    assert client.put(url, headers=h, json=dict(outcome="happened",event_date=info["end"])).json()["completed"]
    assert client.put(url, headers=h, json=dict(outcome="skip")).status_code == 409
    assert client.get("/api/admin/offer-study", headers=h).status_code == 403
    with SessionLocal() as db:
        result = study.report(db.query(ForecastTrial).all(), later.date())
        assert result["resolved"] and result["sealed"] and not result["losses"]
    assert not client.delete(url, headers=h).json()["enrolled"]


def test_negative_palm_and_conflicting_views():
    for bad in ("You struggle with practical planning", "व्यावहारिक योजना में कठिनाई", "planning skills mein dikkat"):
        assert not palm_library.approved({"head_line":bad})
    obs = dict(feature="straight", views=["full","centre"], visibility="clear", confidence="high",
               polarity="positive", agreement="conflicting")
    record = dict(sections={"head_line":"planning skills"}, observations={"head_line":obs})
    assert not palm_library.clean_record(record)
    obs["agreement"] = "consistent"
    assert palm_library.clean_record(record)["sections"]["head_line"]
    assert not palm_library.observations(record["observations"],["full"])
    assert career_events.reported_stage("job_offer", ["मेरा इंटरव्यू तय है"]) == "interviewing"
    assert career_events.reported_stage("job_offer", ["mera interview tay nahi hai"]) is None


def test_study_controls():
    data = [dict(methods={"core":dict(signal=True,days=[20,29])}, stage="applying", precision="exact",
                 day=day, actual=int(day is not None), scheduled=None, owner=str(i), start="2027-02-01")
            for i,day in enumerate([21, 30, None])]
    result = study.timing(data,"core")
    assert result["hits"] == result["no_offer"] == 1
    assert result["days_covered"] == 10/90 and result["mean_days_outside"] == 0.5
    p = study.probabilities(data, data[0])
    assert "shuffled+core" in p and "stage+core" in p
    assert study.losses([dict(row, probabilities=p) for row in data]) == {}


def test_blinding_locks_decision_and_separates_false_agreement():
    import pytest
    from scripts import blind_readings as blind
    inputs = [dict(case_id=1, fictional=True, mode=m, question="When?", decision={"disposition":"abstain"},
                   strength="weak", reply="There is no clear date.") for m in blind.MODES]
    packet, key = blind.prepare(inputs)
    assert all("mode" not in r and "case_id" not in r for r in packet)
    for r in packet:
        r.update({k: True for k in (*blind.CRITERIA, "useful")}, false_agreement=False)
    assert blind.score(packet, key)["rated_cases"] == 1
    inputs[0]["strength"] = "strong"
    with pytest.raises(ValueError):
        blind.prepare(inputs)


def test_repeatability_only_between_same_hand_and_structured_views():
    obs = dict(feature="straight", views=["full"], visibility="clear", confidence="high",
               polarity="positive", agreement="single")
    r = dict(hand="left", observations={"head_line":obs})
    assert palm_library.repeatability(json.dumps(r), r)["same_polarity"] == 1
    assert palm_library.repeatability(json.dumps(r), dict(r, hand="right")) is None


def test_predeclared_threshold_and_paired_gains():
    rows = [dict(probabilities={"stage":0.5, "stage+core":0.8, "shuffled+core":0.5}, actual=1)
            for _ in range(study.MIN_TEST)]
    assert not study.losses(rows[:-1])
    stats = study.losses(rows)["stage+core"]
    assert stats["stage_gain_95"][0] > study.MIN_GAIN
    assert stats["shuffled+core_gain_95"][0] > study.MIN_GAIN
