"""Summarize blind human ratings of reading modes and a mismatched-source control on the same fixtures.

Use only fictional cases. Give reviewers each answer under an opaque answer_id.
After review, join those ratings with the private answer manifest. Provide a
JSON list with case_id, mode, decision_digest, and boolean ratings for each
field in CRITERIA. Decision digests should cover the immutable forecast result,
window and confidence, using the same canonical serialization for all modes.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

MODES = ("chart", "chart_books", "chart_books_palm", "chart_books_numbers",
         "chart_books_palm_numbers", "mismatched_books")
CRITERIA = ("factual", "complete", "relevant", "specific", "supported_comparison")


def summarize(rows):
    cases = defaultdict(dict)
    for row in rows:
        mode = row["mode"]
        group = cases[row["case_id"]]
        if mode not in MODES or mode in group:
            raise ValueError("Expected one row per case and reading mode.")
        if not row.get("decision_digest") or any(type(row.get(key)) is not bool for key in CRITERIA):
            raise ValueError("Each row needs a decision digest and five boolean ratings.")
        group[mode] = row

    totals = {mode: Counter() for mode in MODES}
    complete = discordant = 0
    for group in cases.values():
        if len(group) != len(MODES):
            continue
        complete += 1
        discordant += int(len({row["decision_digest"] for row in group.values()}) > 1)
        for mode, row in group.items():
            totals[mode].update(key for key in CRITERIA if row[key])
    return {"rated_cases": complete, "unpaired_cases": len(cases) - complete,
            "changed_decisions": discordant,
            "passing_counts": {mode: {key: totals[mode][key] for key in CRITERIA} for mode in MODES}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ratings", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(json.loads(args.ratings.read_text())), indent=2))


if __name__ == "__main__":
    main()
