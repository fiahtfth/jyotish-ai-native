"""Regressions based on anonymized pilot conversation patterns."""
import pytest

from app.chat import quality
from app.config import settings
from app.llm import providers
from tests.test_jyotish import _open_calibrated, _reset_auth_throttle, register_and_profile, client, send  # noqa: F401


@pytest.fixture
def headers():
    h = register_and_profile()
    _open_calibrated(h)
    return h


def test_past_checks_separate_frozen_and_private(headers):
    out = send("Tell me three events in my life to confirm my kundli", headers)[-1]
    rows = out["meta"]["past_checks"]
    assert 1 <= len(rows) <= 3
    assert len({r["start"] for r in rows}) == len(rows)
    url = f"/api/messages/{out['id']}/past-checks"
    votes = ["miss"] * len(rows)
    assert client.post(url, headers=register_and_profile(), json=votes).status_code == 404
    assert client.post(url, headers=headers, json=["bad"]).status_code == 422
    assert client.post(url, headers=headers, json=votes).status_code == 200
    assert client.post(url, headers=headers, json=["match"] * len(rows)).status_code == 409
    assert client.get("/api/chat/history", headers=headers).json()[-1]["meta"]["past_ratings"] == votes
    assert send("Kundli verification", headers)[-1]["content"] == out["content"]
    assert client.get("/api/predictions", headers=headers).json()["predictions"] == []


def test_partner_correction_is_not_a_hit(headers):
    q = "Which state is my life partner from?"
    first = send(q, headers)[-1]
    reply = send("She is from Fictionalville", headers)[-1]
    assert reply["meta"]["original_reading"] == first["id"]
    assert "wrong" in reply["content"] and reply["meta"]["service_free"]
    follow = send(q, headers)[-1]
    assert "Fictionalville" in follow["content"] and "already told" in follow["content"]


def test_ambiguous_state_and_present_profession(headers):
    assert send("What is the state of my life partner?", headers)[-1]["meta"]["clarify_partner"]
    assert send("Hometown", headers)[-1]["meta"]["chart_clue"] == "partner"
    assert send("What is my profession presently?", headers)[-1]["meta"]["chart_clue"] == "profession"


@pytest.mark.parametrize("q,domain", [("Job or business?", "career"),
                                      ("Will I have a love or arranged marriage?", "relationship")])
def test_comparison_is_not_timing(headers, q, domain):
    reply = send(q, headers)[-1]
    assert reply["meta"]["comparison"] == [domain]
    assert not quality.issues(q, reply["content"])
    assert "analysis" not in reply["meta"]


def test_incomplete_answer_is_repaired_and_traced(headers, monkeypatch):
    replies = iter(["All three draw on the same skills.", "A job has structure. Business involves sales and risk."])
    monkeypatch.setattr(providers, "_available_providers", lambda allow_external: ["gemini"])
    monkeypatch.setitem(providers.PROVIDERS, "gemini", lambda *a, **kw: next(replies))
    answer = send("Job or business?", headers)[-1]
    assert "sales" in answer["content"]
    trace = answer["meta"]["quality"]
    assert len(trace["attempts"]) == 2 and "incomplete" in trace["checks"]
    assert client.get("/api/admin/response-quality", headers=headers).status_code == 403
    email = client.get("/api/auth/me", headers=headers).json()["email"]
    monkeypatch.setattr(settings, "ADMIN_EMAILS", [email])
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    response = client.post(f"/api/messages/{answer['id']}/feedback", headers=headers,
                           json={"rating": -1, "comment": "Too generic"})
    assert response.status_code == 200
    totals = client.get("/api/admin/response-quality", headers=headers).json()
    assert totals["reasons"]["Too generic"] >= 1
    assert totals["providers"]["gemini"]["attempts"] >= 2


def test_no_guarantees_or_unfinished_lists():
    assert quality.issues("Will I become an IAS officer?", "You will become an officer.")
    assert quality.issues("Give me three options", "1. Teaching\n2. Writing")
    assert not quality.issues("Give me three options", "1. Teaching\n2. Writing\n3. Analysis")


def test_zero_balance_still_accepts_correction(monkeypatch):
    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 10)
    monkeypatch.setattr(settings, "QUESTION_COST_CREDITS", 10)
    h = register_and_profile()
    _open_calibrated(h)
    send("What is my current profession?", h)
    assert client.get("/api/auth/me", headers=h).json()["credits_remaining"] == 0
    out = send("Actually, I am a violinist", h)[-1]
    assert "wrong" in out["content"] and out["meta"]["service_free"]
    assert client.get("/api/auth/me", headers=h).json()["credits_remaining"] == 0


def test_three_states_are_map_examples(headers):
    answer = send("Which state is my future partner from? Give three guesses.", headers)[-1]
    assert "map examples" in answer["content"]
    assert "cannot establish" in answer["content"]


@pytest.mark.parametrize("repair", [True, False])
def test_fatalistic_advice_is_never_shown_or_saved(headers, monkeypatch, repair):
    harsh = "Your business will definitely fail. A job offers more structure."
    gentle = "A job offers structure. For a business, you could first test demand with a small project."
    prompts = []

    def writer(system, messages, timeout):
        prompts.append(system)
        return gentle if repair and len(prompts) > 1 else harsh

    monkeypatch.setattr(providers, "_available_providers", lambda allow_external: ["gemini"])
    monkeypatch.setitem(providers.PROVIDERS, "gemini", writer)
    answer = send("Job or business?", headers)[-1]
    assert len(prompts) == 2 and providers.READING_TONE in prompts[0]
    assert "definitely fail" not in answer["content"]
    assert ("test demand" in answer["content"]) == repair
    saved = client.get("/api/chat/history", headers=headers).json()[-1]
    assert saved["content"] == answer["content"]
