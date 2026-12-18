"""Run from backend with python -m scripts.reconcile_play in a scheduled job."""
from fastapi import HTTPException
from app import play
from app.db import SessionLocal


def main():
    if not play.configured():
        print("Play verification is disabled or the payment credentials are missing.")
        return 2
    try:
        with SessionLocal() as db:
            summary = play.reconcile(db)
    except HTTPException as error:
        print(f"Play sync unavailable (HTTP {error.status_code}).")
        return 1
    print("Checked {checked}, reversed {reversed}, failed {failed}.".format(**summary))
    return int(bool(summary["failed"]))


if __name__ == "__main__":
    raise SystemExit(main())
