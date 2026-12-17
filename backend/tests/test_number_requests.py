"""Pure tests for number questions. No database or provider needed."""
from datetime import date
from types import SimpleNamespace

import pytest

from app.chat import number_requests as nr, concurrence

PROFILE = SimpleNamespace(year=1990, month=5, day=15, display_name="Arjun",
                          palm_analysis='{"sections":{"head_line":"Practical planning."},'
                                        '"observations":{"head_line":{"feature":"straight","views":["full"],'
                                        '"visibility":"clear","polarity":"positive","confidence":"high","agreement":"single"}}}')
ON = date(2026, 12, 17)


@pytest.mark.parametrize("question", ["What is my Mulank?", "Mera mulank kya hai?", "मेरा मूलांक क्या है?"])
def test_single_lookup(question):
    request = nr.classify(question)
    assert request.free and request.fields == ("mulank",)
    answer = nr.resolve(request, PROFILE, ON)
    assert answer.facts["mulank"]["root"] == 6
    assert "Bhagyank" not in answer.text and "Lo Shu" not in answer.text


def test_business_name_compare_uses_engine():
    q = "Compare the business names ARYA and AARYA using Chaldean numerology. Show both totals."
    request = nr.classify(q)
    assert request.free and request.names == ("ARYA", "AARYA")
    result = nr.resolve(request, PROFILE, ON)
    assert [obj["chaldean"]["total"] for obj in result.facts["names"].values()] == [5, 6]


def test_multi_mobile_is_private_even_without_keyword():
    q = "Compare mobile numbers 98765-43210 and (111) 111 1111."
    request = nr.classify(q)
    assert request.safe_text.count("[private number]") == 2
    assert not any(s in request.safe_text for s in ("98765", "(111)"))
    result = nr.resolve(request, PROFILE, ON)
    assert [obj["number"]["total"] for obj in result.facts["mobile"].values()] == [45, 10]
    assert "9876543210" not in nr.classify("Is 9876543210 lucky?").safe_text
    assert nr.classify("Will I get a promotion in 2027?").route == "ordinary"
    assert nr.classify("Will I get promoted by 2027-04-15?").safe_text.endswith("2027-04-15?")


def test_grid_and_explicit_cycle():
    result = nr.resolve(nr.classify("What does my Lo Shu grid mean for my career?"), PROFILE, ON)
    assert result.facts["repeated"] == {1: 2, 5: 2, 9: 2}
    assert "Repeated digits to reflect on" in result.text
    year = nr.resolve(nr.classify("What is my personal year for 2027?"), PROFILE, ON)
    assert "2027 · 22 → 4" in year.text


def test_concurrence_takes_computed_placement_and_observation():
    facts = {"planets": {"Saturn": {"house": 9}}}
    result = concurrence.for_profile(PROFILE, facts, "career")
    assert result.agreement == {}
    assert "different themes" in concurrence.line(result)
    assert "points to structure" in concurrence.line(result)
    assert "Timing" not in concurrence.line(result)
    assert "Timing comes from the Kundali" in concurrence.line(result, include_timing=True)
    facts["planets"]["Saturn"]["house"] = 10
    result = concurrence.for_profile(PROFILE, facts, "career")
    assert {item.method for item in result.agreement[4]} == {"palm", "chart"}
    assert "birth numbers" not in concurrence.line(result)
    assert not concurrence.for_profile(PROFILE, facts, "health").evidence



@pytest.mark.parametrize("question", ["Numerology compatibility", "Number compatibility", "अंक मिलान"])
def test_compatibility_without_profiles_has_free_clarification(question):
    request = nr.classify(question)
    assert request.route == "clarification" and request.free
    answer = nr.resolve(request, PROFILE, ON)
    assert answer.free and "permitted profiles" in answer.text



@pytest.mark.parametrize("month", ["March 2027", "2027-03", "मार्च 2027"])
def test_personal_month_with_explicit_month_year(month):
    request = nr.classify(f"Personal month for {month}")
    assert nr.resolve(request, PROFILE, ON).facts["month"]["date"] == "2027-03"


def test_personal_day_needs_full_date_when_year_given():
    request = nr.classify("Personal day in 2027")
    assert request.free and request.problem == "date"
