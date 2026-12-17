"""Prepare randomized four-arm review packets from fictional answers, then score them."""
import argparse
import hashlib
import json
from pathlib import Path
import secrets
from scripts.compare_reading_quality import MODES, CRITERIA, summarize


def prepare(rows):
    private, public, seen = {}, [], {}
    for r in rows:
        case, mode = r["case_id"], r["mode"]
        if mode not in MODES or r.get("fictional") is not True or not r["decision"] or not r["reply"]:
            raise ValueError("Require fictional cases, valid modes, decisions and replies.")
        canonical = json.dumps([r["question"], r["decision"], r["strength"]], sort_keys=True)
        digest = hashlib.sha256(canonical.encode()).hexdigest()
        prev = seen.setdefault(case, (digest, set()))
        if prev[0] != digest or mode in prev[1]:
            raise ValueError("The question, decision and strength must stay identical across unique modes.")
        prev[1].add(mode)
        key = secrets.token_hex(12)
        private[key] = dict(case_id=case, mode=mode, decision_digest=digest)
        public.append(dict(answer_id=key, question=r["question"], answer=r["reply"],
                           **{k: None for k in (*CRITERIA, "useful", "false_agreement")}))
    if not seen or any(len(item[1]) != len(MODES) for item in seen.values()):
        raise ValueError("Require one answer in each of four modes.")
    secrets.SystemRandom().shuffle(public)
    return public, private


def score(rows, manifest):
    if len(rows) != len(manifest) or {r["answer_id"] for r in rows} != set(manifest):
        raise ValueError("Missing or repeated answer IDs")
    if any(type(r.get(k)) is not bool for r in rows for k in ("useful", "false_agreement")):
        raise ValueError("Complete the usefulness and false agreement ratings.")
    joined = [{**r, **manifest[r["answer_id"]]} for r in rows]
    report = summarize(joined)
    for k in ("useful", "false_agreement"):
        report[k] = {mode: sum(r[k] for r in joined if r["mode"] == mode) for mode in MODES}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "score"])
    parser.add_argument("file", type=Path)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    rows = json.loads(args.file.read_text())
    key = args.directory / "private.json"
    if args.action == "prepare":
        packet, manifest = prepare(rows)
        args.directory.mkdir(parents=True, exist_ok=False)
        key.write_text(json.dumps(manifest, indent=2))
        (args.directory/"review.json").write_text(json.dumps(packet, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(score(rows, json.loads(key.read_text())), indent=2))
