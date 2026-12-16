from datetime import date

import pytest

from app.astro import number_library as library, numerology, palm_library


@pytest.mark.parametrize(("fields", "facts", "needle", "forbidden"), [
    (("mulank",), {"mulank": {"root": 4}}, "repeatable system", "organising people"),
    (("bhagyank",), {"bhagyank": {"root": 8}}, "organising people", "repeatable system"),
    (("grid",), {"missing": [1, 3], "repeated": {8: 2}}, "empty cell", "relationship success"),
    (("variants",), {}, "spelling", "commercial success"),
    (("business", "chaldean"), {}, "business name", "relationship success"),
    (("mobile",), {}, "supplied digits", "relationship success"),
    (("compatibility",), {}, "shared roots", "commercial success"),
    (("compound",), {}, "original total", "relationship success"),
    (("year",), {"year": {"root": 3}}, "specified calendar year", "relationship success"),
    (("master",), {"master": [33]}, "guidance", "Twenty-two"),
])
def test_targeted_reviewed_notes(fields, facts, needle, forbidden):
    result = library.request_notes(fields, facts)
    assert any(needle in item["text"] for item in result)
    assert all(forbidden not in item["text"] for item in result)
    assert len(result) <= 6


def test_number_pair_partition_all_81_roots():
    for a in range(1, 10):
        for b in range(1, 10):
            left = numerology.birth(date(1990, 1, a), date(2026, 12, 17))
            right = numerology.birth(date(1990, 1, b), date(2026, 12, 17))
            report = numerology.compare(left, right)
            assert (["mulank", "mulank"] in report["matches"]) is (a == b)
            assert set(report["shared_missing"]).isdisjoint(report["complementary"])


def test_head_line_reviewed_note_requires_clear_observation():
    assert palm_library.retrieve({"head_line": "The head line is firm."}, "career")[0]["edition"] == "55082"
    assert not palm_library.retrieve({"head_line": "The head line is not firm."}, "career")
    assert not palm_library.retrieve({"head_line": "The head line is firm."}, "health")
