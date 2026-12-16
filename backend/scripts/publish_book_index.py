"""Publish the checked private library to the configured PostgreSQL database."""
import argparse
import gzip
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import text
from app.astro import book_store, book_library, number_library
from app.db import engine_db


def publish(library=book_library):
    if engine_db.dialect.name != "postgresql" or not book_store.ready(library.INDEX, library):
        raise RuntimeError("Requires PostgreSQL and the verified release index")
    packed = gzip.compress(library.INDEX.read_bytes(), compresslevel=4, mtime=0)
    with engine_db.begin() as conn:
        conn.execute(text("CREATE SCHEMA IF NOT EXISTS jyotish_private"))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS jyotish_private.book_index (
            digest text NOT NULL, part integer NOT NULL, payload bytea NOT NULL,
            PRIMARY KEY (digest, part))"""))
        conn.execute(text("REVOKE ALL ON jyotish_private.book_index FROM PUBLIC"))
        size = 512 * 1024
        for i in range(0, len(packed), size):
            conn.execute(text("""INSERT INTO jyotish_private.book_index VALUES (:digest,:part,:payload)
                              ON CONFLICT (digest,part) DO NOTHING"""),
                         {"digest": book_store.digest_for(library), "part": i // size, "payload": packed[i:i+size]})
    if not book_store.restore(engine_db, library):
        raise RuntimeError("Failed to verify the stored index")
    print("Verified database round trip")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--numerology", action="store_true")
    publish(number_library if parser.parse_args().numerology else book_library)
