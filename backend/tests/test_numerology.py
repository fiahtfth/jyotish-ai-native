from datetime import date
from types import SimpleNamespace
import json
import pytest

from app.astro import numerology as num, number_library as lib
from app.chat import orchestrator as chat
from app.config import settings
from tests.test_jyotish import client, register_and_profile, _reset_auth_throttle  # noqa: F401

ON = date(2026, 12, 16)
PERSON = SimpleNamespace(year=1990, month=5, day=15, display_name="Arjun")


def test_worksheet():
    r = num.report(PERSON, ON, alternate="Arjoon", business="Jyotish AI", frequencies=[1]*10)
    assert r["mulank"]["steps"] == [15,6]
    assert r["bhagyank"]["steps"] == [30,3]
    assert r["name"]["chaldean"]["total"] == 15
    assert r["name"]["pythagorean"]["steps"] == [19,10,1]
    assert r["name"]["pythagorean"]["debt"] == 19
    assert r["grid"] == [["","99",""],["","55",""],["","11",""]]
    assert r["missing"] == [2,3,4,6,7,8]
    assert r["repeated"] == {1:2,5:2,9:2}
    assert [v["root"] for v in r["cycles"].values()] == [3,6,4]
    assert r["cycles"]["day"]["master"] == 22
    assert r["business"]["chaldean"]["matches"] == ["mulank"]
    assert r["alternate"]["chaldean"]["steps"] == [23,5]
    assert r["mobile"]["number"]["steps"] == [45,9]
    assert r["variants"] and all(num.name_numbers(v["spelling"])["chaldean"]["root"] == 3 for v in r["variants"])
    assert PERSON.display_name == "Arjun"


def test_book_examples_and_scripts():
    assert num.name_numbers("Joan Shirley")["pythagorean"]["steps"] == [55,10,1]
    assert num.birth(date(1913,9,12),ON)["bhagyank"]["root"] == 8
    assert num.name_numbers("Éva-J.") == num.name_numbers("EVA J")
    assert len(num.CHALDEAN) == len(num.PYTHAGOREAN) == 26
    assert num.reduce_number(29)["master"] == 11
    assert num.reduce_number(33)["steps"] == [33,6]
    assert num.reduce_number(49)["debt"] == 13
    assert num.birth(date(2000,2,29),ON)["mulank"]["steps"] == [29,11,2]
    assert num.birth(date(1999,9,9),ON)["grid"][0][1] == "99999"
    with pytest.raises(ValueError):
        num.name_numbers("Aश")


def test_keyed_sources_and_concurrence():
    context = lib.context(PERSON,ON,"career",True)
    assert '"mulank":[15,6]' in context and '"bhagyank":[30,3]' in context
    assert "palm evidence" in context and "Compare how" in context
    assert "Arjun" not in context and "1990" not in context
    assert "do not" in context.lower()
    assert lib.retrieve(["r4"])[0]["source"] == "taylor"
    assert len({n[0] for n in lib.NOTES}) == len(lib.SOURCES)
    assert not chat._number_context(PERSON, ON, "health", [], None, "")


def test_report_private_and_validated():
    h = register_and_profile()
    other = register_and_profile()
    def profile(headers):
        return client.get("/api/auth/me",headers=headers).json()["active_profile_id"]
    pid = profile(h)
    def report(**args):
        return client.post("/api/numerology",json={"profile_id":pid, **args},headers=h)
    r = report(on="2026-12-16",name="Arjun",business="Jyotish AI",frequencies=[1]*10)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.json()["mobile"]["number"]["root"] == 9
    assert report(partner_id=pid).status_code == 422
    assert report(partner_id=profile(other)).status_code == 404
    assert report(profile_id=profile(other)).status_code == 404
    assert report(on="2025-02-29").status_code == 422
    assert report(name="अर्जुन").status_code == 422
    assert report(frequencies=[0]*10).status_code == 422
    assert report(frequencies=[10]+[0]*9).status_code == 422


def test_comparison_is_symmetric():
    other = SimpleNamespace(year=1981, month=5, day=15, display_name="A")
    a = num.report(PERSON,ON,partner=other)["compatibility"]
    b = num.report(other,ON,partner=PERSON)["compatibility"]
    assert a["shared_missing"] == b["shared_missing"]
    assert a["complementary"] == b["complementary"]
    assert ["mulank","mulank"] in a["matches"]


def test_chat_numbers_are_free_and_phone_redacted(monkeypatch):
    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 0)
    h = register_and_profile()
    client.get("/api/chat/history",headers=h)
    for question, expected in [("What is my mulank?", "15 → 6"), ("My mobile number 9876543210", "45 → 9")]:
        out = client.post("/api/chat/send",json={"text":question},headers=h)
        assert out.status_code == 200, out.text
        assert expected in out.json()[-1]["content"]
        assert out.headers["x-credits-remaining"] == "0"
    assert "9876543210" not in json.dumps(client.get("/api/chat/history",headers=h).json())


def test_lookup_year_and_combined_comparison():
    assert num.lookup("What is my personal year for 2027?")
    assert "2027 · 22 → 4" in num.answer(PERSON, ON, "What is my personal year for 2027?")
    assert num.lookup("My Mulank and Bhagyank")
    assert not num.lookup("Compare my numerology and Kundali for career")
    person = SimpleNamespace(**vars(PERSON))
    person.palm_analysis = json.dumps({"sections":{"head_line":"Practical planning."}})
    line = lib.comparison(person, "career", "The chart does not fix a date.")
    assert "birth number" in line and "palm" in line and "Neither" in line
    person.palm_analysis = json.dumps({"sections":{"head_line":"A strong sense of responsibility."}})
    assert "all point" in lib.comparison(person, "career", "This suggests responsibility.")
    person.palm_analysis = json.dumps({"sections":{"head_line":"No evidence of planning."}})
    assert not lib.comparison(person, "career", "Unclear.")
    assert not lib.comparison(person, "health", "Unclear.")


def test_fulltext_requires_reviewed_spans(monkeypatch, tmp_path):
    import sqlite3
    index = tmp_path / "numbers.db"
    monkeypatch.setattr(lib, "INDEX", index)
    with sqlite3.connect(index) as db:
        db.execute("CREATE VIRTUAL TABLE passages USING fts5(source UNINDEXED, start UNINDEXED, end UNINDEXED, body)")
        db.execute("INSERT INTO passages VALUES ('taylor',4000,4012,'marriage harmony arbitrary OCR text')")
        db.execute("INSERT INTO passages VALUES ('unknown',1,9,'marriage harmony unreviewed')")
        db.execute("INSERT INTO passages VALUES ('taylor',1388,1396,'mathematical')")
    assert [item["source"] for item in lib.retrieve(["education"])] == ["westcott"]
    hits = lib.retrieve(["relationship"])
    assert any(h["source"] == "taylor" for h in hits)
    assert "arbitrary" not in str(hits) and "unreviewed" not in str(hits)
    index.write_bytes(b"damaged")
    assert lib.retrieve(["relationship"])[0]["source"] == "westcott"


def test_private_libraries_remain_independent(monkeypatch, tmp_path):
    import gzip
    import hashlib
    import sqlite3
    from unittest.mock import MagicMock
    from app.astro import book_store as store, book_library

    payloads = {}
    monkeypatch.setattr(store, "_cache", {})
    for library, digest in [(book_library, "DIGEST"), (lib, "NUMBER_DIGEST")]:
        path = tmp_path / digest
        with sqlite3.connect(path) as db:
            db.execute("CREATE VIRTUAL TABLE passages USING fts5(body)")
            db.execute("INSERT INTO passages VALUES ('number dasha')")
            db.execute("CREATE TABLE books(title)")
            db.execute("INSERT INTO books VALUES (?)", (digest,))
            db.execute("CREATE TABLE sources(source)")
            db.executemany("INSERT INTO sources VALUES (?)", [(k,) for k in lib.SOURCES])
        raw = path.read_bytes()
        signature = hashlib.sha256(raw).hexdigest()
        monkeypatch.setattr(store, digest, signature)
        monkeypatch.setattr(library, "INDEX", path)
        payloads[signature] = gzip.compress(raw)
    engine = MagicMock()
    engine.dialect.name = "postgresql"
    conn = engine.connect.return_value.__enter__.return_value
    conn.execute.side_effect = lambda sql, args=None: [(payloads[args["digest"]],)] if args else []
    assert store.restore(engine)
    first = book_library.INDEX
    assert store.restore(engine, lib)
    assert first == book_library.INDEX and store.ready(first)
    assert store.ready(lib.INDEX, lib) and not store.ready(first, lib)
    payloads[store.NUMBER_DIGEST] = gzip.compress(b"invalid")
    assert not store.restore(engine, lib)
    assert store.ready(first) and store.ready(lib.INDEX, lib)
