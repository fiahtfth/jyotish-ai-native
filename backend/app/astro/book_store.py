"""Restore the private FTS index on ephemeral PostgreSQL-backed workers."""
import gzip
import hashlib
import logging
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from contextlib import closing

from sqlalchemy import text

from . import book_library, number_library

log = logging.getLogger(__name__)
# Only open the exact SQLite file checked at release time.
DIGEST = "2416ae0f6cbc04a235d3fe16783d25e9cb4c80177dec3d9a9fa492e9544305a4"

NUMBER_DIGEST = "2a69936fd9853821816eb63a112fc6cd1a544df0941205101d17eea2b6397699"


def digest_for(library):
    return NUMBER_DIGEST if library is number_library else DIGEST


def ready(path, library=book_library):
    try:
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest_for(library):
                return False
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            if library is number_library:
                sources = {row[0] for row in db.execute("SELECT source FROM sources")}
                return (sources == set(number_library.SOURCES) and
                        db.execute("SELECT rowid FROM passages WHERE passages MATCH 'number' LIMIT 1").fetchone() is not None)
            db.execute("SELECT rowid FROM passages WHERE passages MATCH 'dasha' LIMIT 1").fetchone()
            return bool(db.execute("SELECT count(*) FROM books").fetchone()[0])
    except (OSError, sqlite3.Error):
        return False


_cache = {}


def restore(engine, library=book_library):
    """Publish a validated private copy for the lifetime of this worker."""
    if engine.dialect.name != "postgresql":
        return ready(library.INDEX, library) if library is number_library else library.INDEX.is_file()
    try:
        cache = tempfile.TemporaryDirectory(prefix="jyotish-books-")
        target = Path(cache.name) / "books.db"
        with tempfile.TemporaryFile() as packed:
            with engine.connect() as conn:
                conn.execute(text("SET LOCAL statement_timeout = '15s'"))
                rows = conn.execute(text(
                    "SELECT payload FROM jyotish_private.book_index WHERE digest=:digest ORDER BY part"
                ), {"digest": digest_for(library)})
                for row in rows:
                    packed.write(row[0])
            packed.seek(0)
            with gzip.GzipFile(fileobj=packed) as source, target.open("xb") as output:
                os.fchmod(output.fileno(), 0o600)
                shutil.copyfileobj(source, output)
        if not ready(target, library):
            raise ValueError("Book index integrity check failed")
        library.INDEX = target
        _cache[library] = cache
        return True
    except Exception as exc:
        log.warning("Optional %s retrieval unavailable (%s)", library.__name__, type(exc).__name__)
        return False
