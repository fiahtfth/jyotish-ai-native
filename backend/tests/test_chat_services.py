"""Exercise the same chat endpoints used by web and Android."""
from tests.test_jyotish import client, register_and_profile, send, _reset_auth_throttle, ARJUN
from app.config import settings


def test_match_consent_and_private_inputs(monkeypatch):
    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 30)
    h = register_and_profile()
    for text, step in [("Kundli matching", "consent"), ("yes", "role"), ("groom", "date"),
                       ("17 August 1994", "time"), ("8:47 AM", "birthplace"), ("Lucknow", None)]:
        r = client.post("/api/chat/send", headers=h, json={"text": text})
        assert r.status_code == 200, r.text
        m = r.json()[-1]
        assert m["meta"].get("service_state", {}).get("step") == step, m
        assert r.headers["x-credits-remaining"] == ("30" if step else "20")
    assert m["meta"]["matching"]["max"] == 36
    assert "Graha Maitri" in send("why?", h)[-1]["content"]
    history = client.get("/api/chat/history", headers=h).text
    assert all(x not in history for x in ("17 August 1994", "8:47 AM", "Lucknow"))


def test_muhurta():
    h = register_and_profile()
    m = send("Mujhe January 2028 mein new car leni hai. Achha muhurat batao", h)[-1]
    assert m["meta"]["service_state"]["step"] == "city", m
    m = send("Jaipur", h)[-1]
    assert m["meta"]["muhurta"]["slots"][0]["date"].startswith("2028-01"), m
    assert m["meta"]["muhurta"]["slots"][0]["nakshatra"] in send("kyun?", h)[-1]["content"]


def test_calendar_and_prashna():
    h = register_and_profile()
    m = send("Panchang in Jaipur on 2027-05-19", h)[-1]
    assert "2027-05-19" in m["content"] and m["meta"]["place"] == "Jaipur", m
    assert send("Prashna in Jaipur", h)[-1]["meta"]["service_state"]["step"] == "topic"
    m = send("Will I get a job?", h)[-1]
    assert m["meta"]["prashna"]["topic"] == "career", m


def test_chart_and_annual():
    h = register_and_profile()
    assert send("Show my D9 chart", h)[-1]["meta"]["varga"] == "D9"
    m = send("Varshaphal 2027", h)[-1]
    assert m["meta"]["annual_year"] == 2027 and m["meta"]["chart"]


def test_family_and_pdf():
    h = register_and_profile()
    pid = send("Download my kundli PDF", h)[-1]["meta"]["pdf_profile_id"]
    assert client.get(f"/api/report.pdf?profile_id={pid}", headers=h).content.startswith(b"%PDF")
    r = client.post("/api/profiles", headers=h, json={**ARJUN, "display_name": "Asha",
                    "relation": "spouse", "permission_confirmed": True, "year": 1993})
    assert r.status_code == 200, r.text
    assert client.get(f"/api/report.pdf?profile_id={pid}", headers=h).status_code == 409
    assert send("switch back to my profile", h)[-1]["meta"]["profile_choices"] == [pid]
    assert send("match my kundli with Arjun", h)[-1]["meta"]["service_state"]["step"] == "role"
    assert send("bride", h)[-1]["meta"]["matching"]["max"] == 36


def test_city_disambiguation_and_date():
    from app.chat.services import _city_in
    assert not _city_in("muhurta for wedding")
    assert _city_in("wedding muhurat in delhi, india in may 2027")["name"] == "Delhi"
    h = register_and_profile()
    m = send("Delhi ka panchang 19/05/2027", h)[-1]
    assert m["meta"]["service_state"]["step"] == "city", m
    m = send("Delhi, India", h)[-1]
    assert "2027-05-19" in m["content"] and m["meta"]["place"] == "Delhi"
    assert "2027-01-20" in send("जयपुर का पंचांग 20 जनवरी 2027", h)[-1]["content"]


def test_consent_decline_and_cancel():
    h = register_and_profile()
    send("Kundli milan", h)
    assert "service_state" not in send("no", h)[-1]["meta"]
    send("कुंडली मिलान", h)
    assert send("हाँ", h)[-1]["meta"]["service_state"]["step"] == "role"
    assert "service_state" not in send("cancel", h)[-1]["meta"]
    assert send("Meri kundli dikhao", h)[-1]["meta"]["varga"] == "D1"


def test_unknown_birth_time_and_sensitive_prashna():
    h = register_and_profile()
    assert client.put("/api/profile", headers=h, json={**ARJUN, "birth_time_precision": "unknown"}).is_success
    assert "annual_year" not in send("annual reading", h)[-1]["meta"]
    assert "prashna" not in send("Prashna about surgery in Jaipur", h)[-1]["meta"]
    assert client.get("/api/report.pdf", headers=h).content.startswith(b"%PDF")


def test_free_actions_at_zero_balance(monkeypatch):
    from tests.test_jyotish import _parse_sse
    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 0)
    h = register_and_profile()
    assert send("family profiles", h)[-1]["meta"]["add_profile"]
    response = client.post("/api/chat/stream", headers=h, json={"text": "Download my kundli PDF"})
    done = _parse_sse(response)[-1]
    assert done["credits_remaining"] == 0
    assert done["messages"][-1]["meta"]["pdf_profile_id"]
    assert client.post("/api/chat/send", headers=h, json={"text": "Show my D9 chart"}).status_code == 429


def test_switching_a_b_a_keeps_each_persons_chart_and_history():
    h = register_and_profile()
    first = client.get("/api/auth/me", headers=h).json()["active_profile_id"]

    def reading():
        dasha = send("What is my current dasha?", h)[-1]["content"]
        return dasha, send("show my chart", h)[-1]["meta"]["chart"]

    own = reading()
    other = client.post("/api/profiles", headers=h, json={
        **ARJUN, "year": 1985, "month": 3, "day": 2, "display_name": "B", "relation": "spouse",
        "permission_confirmed": True}).json()["id"]
    assert reading() != own
    assert client.post(f"/api/profiles/{first}/activate", headers=h).status_code == 200
    assert len(client.get(f"/api/chat/history?profile_id={first}", headers=h).json()) == 4
    assert reading() == own
    assert client.get(f"/api/chat/history?profile_id={other}", headers=h).status_code == 409
