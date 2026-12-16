"""Profile-scoped controls for a saved palm analysis."""

from fastapi import HTTPException
from sqlalchemy import update

from ..db import BirthProfile


def status(profile):
    return {
        "has_palm": bool(profile.palm_analysis),
        "palm_enabled": bool(profile.palm_enabled),
        "palm_scan_used": bool(profile.palm_scan_used or profile.palm_analysis),
    }


def update_saved(db, profile, *, enabled=None, delete=False):
    table = BirthProfile
    values = {"palm_revision": table.palm_revision + 1}
    if delete:
        values.update(palm_analysis=None, palm_enabled=False)
    else:
        values["palm_enabled"] = enabled
    db.execute(update(table).where(table.id == profile.id).values(**values))
    db.commit()
    db.refresh(profile)
    return status(profile)


def reserve_completed_scan(db, profile, revision):
    # The conditional update also takes a write lock while billing and saving.
    table = BirthProfile
    changed = db.execute(update(table).where(table.id == profile.id, table.palm_revision == revision)
                         .values(palm_revision=table.palm_revision + 1, palm_scan_used=True))
    if not changed.rowcount:
        raise HTTPException(409, "The saved palm settings changed. Try the scan again.")
    db.refresh(profile)
