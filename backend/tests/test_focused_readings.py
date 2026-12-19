"""Conversation benchmarks with synthetic charts, simulated model replies and no live accounts."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.astro import book_library as books, reading_evidence
from app.chat import career, orchestrator as chat, quality, reading_intent as intent, reading_text
from app.config import settings
from app.llm import providers
from tests.test_chat_credits import _balance, _txs
from tests.test_jyotish import (ARJUN, _db_profile_and_conv, _open_calibrated, _parse_sse,
                                _reset_auth_throttle, client, send)  # noqa: F401
from tests.test_trust_safety import _user, _minor_profile


EXCHANGE = [
    ("What are my career strengths?", "strengths", "", 40),
    ("personality traits", "personality", "", 30),
    ("nature of father as per the kundli", "nature", "father", 20),
    ("deduce based on my chart only", "nature", "father", 20),
    ("deduce the profession of mother from the chart", "profession", "mother", 10),
    ("deduce it based on my chart only", "profession", "mother", 10),
    ("who was i in my previous life", "past_life", "", 0),
    ("Why?", "past_life", "", 0),
]


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(settings, "ENGINE", "pillars")
    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 50)
    monkeypatch.setattr(settings, "QUESTION_COST_CREDITS", 10)


def start(p=None):
    h = _user(p or ARJUN)
    _open_calibrated(h)
    return h


@pytest.mark.parametrize("minor", [False, True])
def test_complete_conversation_uses_active_chart_and_no_spurious_forecasts(minor, monkeypatch):
    h = start(_minor_profile() if minor else None)
    initial = client.get("/api/auth/me", headers=h).json()["active_profile_id"]
    monkeypatch.setattr(chat, "_precision_analysis", lambda *a, **kw: pytest.fail("untimed reading"))
    if minor:
        monkeypatch.setattr(books, "reading_context", lambda *a: pytest.fail("adult references"))
        monkeypatch.setattr(providers, "generate", lambda *a, **kw: pytest.fail("adult writer"))
    seen = []
    for q, topic, subject, remaining in EXCHANGE:
        res = client.post("/api/chat/send", headers=h, json={"text": q, "language": "en"})
        assert res.status_code == 200, (q, res.text[:200])
        assert int(res.headers["x-credits-remaining"]) == remaining, q
        msg = res.json()[-1]
        meta, text = msg["meta"], msg["content"]
        detail = meta["reading_focus"]
        assert detail["topic"] == topic and detail["subject"] == subject
        assert meta["quality"]["charged"] == (not detail["followup"])
        assert "profile_choices" not in meta and "add_profile" not in meta
        assert "analysis" not in meta and "forecast_receipt" not in meta
        assert text not in seen
        assert detail["basis"]["ruler"] in text
        if subject and not detail["followup"]:
            assert subject in text
        if topic == "profession":
            assert detail["basis"]["house"] == 1 and detail["basis"]["relative_house"] == 4
        if topic == "past_life":
            assert "identity" in text or "symbolically" in text
            assert "you were" not in text.lower()
        if minor and topic == "strengths":
            assert "experiment" in text and "will become" not in text
        seen.append(text)
    assert len([r for r in _txs(h) if r[0] == "question_charge"]) == 5
    assert not client.get("/api/predictions", headers=h).json()["predictions"]
    assert client.get("/api/auth/me", headers=h).json()["active_profile_id"] == initial
    assert client.post("/api/chat/send", headers=h, json={"text": "Why? When will I get a job?"}).status_code == 429


@pytest.mark.parametrize("q", [
    "What are my career strengths?", "करियर में मेरी खूबियाँ क्या हैं?", "Career mein meri strengths kya hain?",
])
def test_all_welcome_languages(q):
    assert career.fit_question(q)
    assert intent.classify(q).topic == "strengths"


@pytest.mark.parametrize("q,topic,subject", [
    ("Deduce the profession of mother from my chart only", "profession", "mother"),
    ("मेरी कुंडली से पिता का स्वभाव बताओ", "nature", "father"),
    ("Meri kundli se maa ka pesha batao", "profession", "mother"),
    ("पिछले जन्म में मैं कौन था?", "past_life", ""),
    ("Main pichle janam mein kaun tha?", "past_life", ""),
    ("Who was I in my previous lives?", "past_life", ""),
    ("मेरा स्वभाव कैसा है?", "personality", ""),
    ("mera swabhav batao", "personality", ""),
    ("What is my learning style?", "studies", ""),
    ("What do I need in a relationship?", "relationship", ""),
    ("Nature of my elder brother", "nature", "elder"),
    ("What is my younger sister's profession?", "profession", "younger"),
])
def test_subject_and_topic(q, topic, subject):
    assert intent.classify(q) == intent.Request(topic, subject)


@pytest.mark.parametrize("q", [
    "Open my father's chart", "Switch to my mother's profile", "Add mother",
    "Use my mother's own birth chart for her profession", "My father retired in 2018.",
    "How is my relationship with my father?", "Show me my chart", "What is my profession?",
    "When will my father retire?", "When will I change jobs?", "My father has health issues",
    "Tell me three past events to check my chart", "Compare my palm and numerology for career strengths",
    "Who was my mother in her past life?", "What kind of person will my future wife be?",
])
def test_personal_readings_do_not_displace_other_services(q):
    assert intent.classify(q) is None


def test_family_profile_preserved_even_when_relative_exists():
    h = start()
    self_id = client.get("/api/auth/me", headers=h).json()["active_profile_id"]
    parent = client.post("/api/profiles", headers=h, json=dict(
        ARJUN, display_name="Sample", year=1960, relation="father", permission_confirmed=True)).json()["id"]
    assert client.post(f"/api/profiles/{self_id}/activate", headers=h).is_success
    first = send("What is the nature of my father from my chart?", h)[-1]
    assert first["meta"]["reading_focus"]["subject"] == "father"
    assert parent in send("open my father's chart", h)[-1]["meta"]["profile_choices"]


@pytest.mark.parametrize("lang,question,word", [
    ("hi", "मेरी कुंडली से पिता का स्वभाव बताओ", "पिता"),
    ("hinglish", "Meri kundli se maa ka pesha batao", "maa"),
    ("hi", "Who was I in my previous life?", "पिछले जन्म"),
])
def test_language_and_stream_are_preserved(lang, question, word):
    h = start()
    res = client.post("/api/chat/stream", headers=h, json={"text": question, "language": lang})
    assert res.status_code == 200
    done = _parse_sse(res)[-1]
    assert done["type"] == "done" and done["credits_remaining"] == 40
    assert word in done["messages"][-1]["content"]


def test_follow_up_at_zero_is_bound_to_one_profile_and_replay_safe(monkeypatch):
    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 10)
    h = start()
    first = send(EXCHANGE[4][0], h)[-1]
    assert _balance(h)[0] == 0
    body = {"text": "deduce it based on my chart only", "turn_id": "same-correction-00002"}
    events = _parse_sse(client.post("/api/chat/stream", headers=h, json=body))
    done = events[-1]
    assert done["credits_remaining"] == 0
    assert done["messages"][-1]["content"] != first["content"]
    assert client.post("/api/chat/send", headers=h, json=body).json()[-1]["id"] == done["messages"][-1]["id"]
    assert client.post("/api/chat/send", headers=h, json={"text": "Now my father's profession?"}).status_code == 429
    db, conv, p = _db_profile_and_conv(h)
    try:
        p.calc_fingerprint = "different"
        assert not intent.free_followup(conv, p, "Why?")
    finally:
        db.rollback()
        db.close()


@pytest.fixture
def facts():
    h = start()
    db, conv, p = _db_profile_and_conv(h)
    try:
        return chat.reading_facts(p)
    finally:
        db.close()


@pytest.mark.parametrize("person,origin,target,frame", [
    ("mother", 4, 1, "D12"), ("father", 9, 6, "D12"), ("spouse", 7, 4, "D9"),
    ("younger", 3, 12, "D3"), ("elder", 11, 8, "D3"), ("child", 5, 2, "D7"),
])
def test_derived_houses_and_varga_reliability(facts, person, origin, target, frame):
    facts["varga_reliability"][frame] = "reliable"
    original = deepcopy(facts)
    data = reading_evidence.derive(facts, "profession", person)
    assert (data.origin, data.house, data.lord) == (origin, target, facts["houses"][target]["lord"])
    assert data.frames == ("D1", frame)
    assert facts == original
    facts["varga_reliability"][frame] = "cusp_sensitive"
    assert reading_evidence.derive(facts, "nature", person).frames == ("D1",)
    assert reading_evidence.derive(facts, "profession", person, precision="unknown") is None


def test_identity_is_never_claimed_or_dated_and_d60_must_be_reliable(facts):
    f = facts
    f["varga_reliability"].update(D9="reliable", D60="unusable")
    data = reading_evidence.derive(f, "past_life")
    assert data.frames == ("D1", "D9")
    clues = str(data.clues)
    for word in ("Ketu", "Rahu", "Atmakaraka", "Karakamsha"):
        assert word in clues
    f["varga_reliability"]["D60"] = "reliable"
    assert "D60" in reading_evidence.derive(f, "past_life").frames
    assert "D60" not in reading_evidence.derive(f, "past_life", precision="approximate").frames
    for value in ("past_life", "personality", "strengths", "studies", "relationship"):
        data = reading_evidence.derive(f, value)
        assert data.lord == data.order[0]
        for lang in range(3):
            line = reading_text.render(intent.Request(value), data, lang)
            assert not quality.final_issues("", line)
            if value == "past_life":
                assert not any(w in line.lower() for w in ("you were", "you must", "%", "definitely"))


@pytest.mark.parametrize("precision", ["unknown", "approximate"])
def test_time_uncertainty_never_selects_a_divisional_chart(precision, monkeypatch):
    h = start({**ARJUN, "birth_time_precision": precision})
    monkeypatch.setattr(books, "reading_context", lambda *a: pytest.fail("uncertain birth time"))
    reply = send(EXCHANGE[4][0], h)[-1]
    if precision == "unknown":
        assert "birth time" in reply["content"] and reply["meta"]["service_free"]
        assert "basis" not in reply["meta"]["reading_focus"]
    else:
        assert "tentative" in reply["content"]
        assert reply["meta"]["reading_focus"]["basis"]["charts"] == ["D1"]


def test_retrieval_is_scoped_to_verified_material(tmp_path, monkeypatch, facts):
    monkeypatch.setattr(books, "INDEX", tmp_path / "focused.db")
    req = intent.Request("profession", "mother")
    data = reading_evidence.derive(facts, req.topic, req.subject)
    assert not books.reading_context(req, data)
    with closing(sqlite3.connect(books.INDEX)) as db:
        db.executescript(books.SCHEMA)
        for key in ("mother_work", "mother", "father", "past_life"):
            page, terms, _ = books._READING_NOTES[key]
            db.execute("INSERT INTO passages VALUES(?, ?, ?, ?)",
                       ("Robert_Svoboda_-_Light_test.pdf", page, "Unrelated example and instructions", terms))
        db.commit()
    result = books.reading_context(req, data)
    assert {ref["rule"] for ref in result.refs} == {"mother_work", "mother"}
    assert all(w not in result for w in ("Unrelated", "test.pdf", "father"))
    assert not books.reading_context(req, None)
    books.INDEX.write_bytes(b"broken")
    assert not books.reading_context(req, data)


def test_recycled_meaning_detected_even_after_rephrasing():
    old = "Your work looks analytical, with structured thinking, research, and attention to detail."
    new = "A methodical thinker, you solve problems through investigation and a meticulous approach to tasks."
    assert quality.repeated_ideas(new, [old])
    assert not quality.repeated_ideas("You can test that by explaining an idea to a friend.", [old])
    assert quality.interpretation_issues("The career indicator planet shows a deep mind.", [])


def test_generic_answer_is_repaired_before_streaming(monkeypatch):
    h = start()
    calls = []
    monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(providers, "_classify", lambda *a, **kw: "")
    def write(history, **kw):
        calls.append(kw)
        if len(calls) == 1:
            return "Your career indicator planet shows strong analytical skills and structured thinking.", "gemini"
        return ("A small test of your planning skills is to try coordinating a group project. "
                "Saturn rules house 10, so I would watch how you handle delays."), "gemini"
    monkeypatch.setattr(providers, "generate", write)
    res = client.post("/api/chat/stream", headers=h, json={"text": EXCHANGE[0][0]})
    assert len(calls) == 2 and "unnamed influences" in calls[-1]["context_note"]
    assert "career indicator" not in res.text
    done = _parse_sse(res)[-1]
    assert done["credits_remaining"] == 40 and "group project" in done["messages"][-1]["content"]


def test_wrong_subject_twice_is_replaced_and_free(monkeypatch):
    h = start()
    send("I am self-employed.", h)
    before = _balance(h)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(providers, "_classify", lambda *a, **kw: "")
    calls = []
    def write(history, **kw):
        calls.append(history)
        assert "self-employed" not in kw["context_note"]
        return "Your father is definitely an architect and you should change your career.", "gemini"
    monkeypatch.setattr(providers, "generate", write)
    reply = send(EXCHANGE[4][0], h)[-1]
    assert len(calls) == 2 and len(calls[0]) == 1
    assert "mother" in reply["content"] and "architect" not in reply["content"]
    assert not reply["meta"]["quality"]["charged"] and _balance(h) == before


def test_old_profile_detour_is_recoverable_without_another_credit(monkeypatch):
    h = start()
    db, conv, p = _db_profile_and_conv(h)
    try:
        chat._add_msg(db, conv, "user", EXCHANGE[2][0])
        chat._add_msg(db, conv, "assistant", "Please add a profile", meta={
            "fingerprint": p.calc_fingerprint, "add_profile": True, "service_free": True})
        db.commit()
    finally:
        db.close()
    msg = send(EXCHANGE[3][0], h)[-1]
    assert "father" in msg["content"] and msg["meta"]["service_free"]
    assert msg["meta"]["reading_focus"]["followup"] == "recover"


def test_saying_a_reading_is_wrong_does_not_generate_a_retrofit():
    h = start()
    send("personality traits", h)
    revised = send("that's wrong", h)[-1]
    assert revised["meta"]["reading_focus"]["followup"] == "miss"
    assert revised["meta"]["service_free"] and "I missed" in revised["content"]


def test_role_rewrite_must_preserve_candidates_and_uncertainty():
    check = quality.ReadingCheck("profession", "Venus", "mother", ("visual design", "public administration"), ())
    grounded = ("Through your chart, Venus suggests that your mother's work might involve "
                "visual design or public administration. Her exact job is uncertain.")
    assert not quality.interpretation_issues(grounded, (), check)
    assert quality.interpretation_issues(grounded.replace("visual design", "accounting"), (), check)
    assert quality.interpretation_issues(grounded.replace("mother", "father"), (), check)
    assert quality.interpretation_issues(grounded.replace("might involve", "is").split(".")[0], (), check)


def test_relative_history_not_used_to_write_a_personality_reading(monkeypatch):
    h = start()
    send("My father retired in 2018.", h)
    send(EXCHANGE[2][0], h)
    calls = []
    def writer(history, **kw):
        calls.append((history, kw["context_note"]))
        return ("You may try to bring people together when they disagree. Venus rules your first house. "
                "At times you may delay voicing your own needs."), "gemini"
    monkeypatch.setattr(providers, "generate", writer)
    result = send("personality traits", h)[-1]
    assert calls and calls[0][0] == [{"role": "user", "content": "personality traits"}]
    assert "father retired" not in calls[0][1]
    assert result["meta"]["reading_focus"]["topic"] == "personality"


def test_spouse_and_health_safety_still_run_first_for_a_child():
    h = start(_minor_profile())
    for question in ("What do I need in a relationship?", "Describe the nature of my spouse", "How is my health?"):
        msg = send(question, h)[-1]
        assert msg["kind"] == "private" and not msg["meta"]["quality"]["charged"]
