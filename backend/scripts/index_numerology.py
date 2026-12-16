"""Build a private, searchable source archive from vetted historical text editions."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.astro.number_library import INDEX, SOURCES, NOTES


def url(identifier):
    if identifier.isdigit():
        return f"https://www.gutenberg.org/cache/epub/{identifier}/pg{identifier}.txt"
    return f"https://archive.org/download/{identifier}/{identifier}_djvu.txt"


def build(folder):
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=INDEX.parent) as tmp:
        target = Path(tmp) / "books.db"
        db = sqlite3.connect(target)
        try:
            db.execute("CREATE TABLE sources (source TEXT PRIMARY KEY, title TEXT, url TEXT, sha256 TEXT)")
            db.execute("CREATE VIRTUAL TABLE passages USING fts5(source UNINDEXED, start UNINDEXED, end UNINDEXED, body)")
            for key, (title, ident) in SOURCES.items():
                path = folder / (ident + ".txt")
                if not path.exists():
                    with urllib.request.urlopen(url(ident), timeout=60) as response:
                        raw = response.read(8_000_000)
                else:
                    raw = path.read_bytes()
                lines = raw.decode("utf-8-sig").splitlines()
                if len(raw) < 50000 or b"<html" in raw[:500].lower() or len(lines) < max(n[2] for n in NOTES if n[0] == key):
                    raise ValueError("Source missing or incomplete: " + key)
                if not path.exists():
                    path.write_bytes(raw)
                db.execute("INSERT INTO sources VALUES(?,?,?,?)", (key,title,url(ident),hashlib.sha256(raw).hexdigest()))
                for i in range(0, len(lines), 14):
                    body = re.sub(r"\s+", " ", " ".join(lines[i:i+18])).strip()
                    if len(body) > 75:
                        db.execute("INSERT INTO passages VALUES(?,?,?,?)", (key, i+1, min(i+18,len(lines)), body))
            db.commit()
            print(len(SOURCES), "works,", db.execute("SELECT count(*) FROM passages").fetchone()[0], "passages")
        finally:
            db.close()
        os.chmod(target, 0o600)
        os.replace(target, INDEX)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    args.folder.mkdir(parents=True, exist_ok=True)
    build(args.folder)
