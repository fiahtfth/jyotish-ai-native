"""Build the local page index with Poppler and Tesseract."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import file_digest
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.astro.book_library import INDEX, SCHEMA, normalise

_MIN_LETTERS = 80


def clean(text):
    return " ".join(text.replace("\u00ad", "").split())


def usable(text):
    return sum(c.isalpha() for c in text) >= _MIN_LETTERS and text.count("\ufffd") < 5


def ocr_page(path, page, language, tessdata):
    image = subprocess.run(
        ["pdftoppm", "-f", str(page), "-l", str(page), "-gray", "-scale-to", "1650", str(path)],
        capture_output=True, check=True, timeout=25,
    )
    cmd = ["tesseract", "stdin", "stdout", "-l", language, "--psm", "3"]
    if tessdata:
        cmd.extend(["--tessdata-dir", str(tessdata)])
    result = subprocess.run(cmd, input=image.stdout, capture_output=True, check=True, timeout=45,
                            env={**os.environ, "OMP_THREAD_LIMIT": "1"})
    return clean(result.stdout.decode("utf-8", "replace"))


def book_pages(path, allow_scan):
    pdfinfo = subprocess.run(["pdfinfo", str(path)], capture_output=True, check=True, timeout=25)
    match = re.search(rb"^Pages:\s+(\d+)", pdfinfo.stdout, re.M)
    if not match:
        raise ValueError("PDF has no page count")
    count = int(match[1])
    raw = subprocess.run(["pdftotext", "-enc", "UTF-8", str(path), "-"],
                         capture_output=True, timeout=120)
    if raw.returncode and not allow_scan:
        raise ValueError("Poppler could not extract text")
    pages = raw.stdout.decode("utf-8", "replace").split("\f")[:count]
    pages.extend([""] * (count - len(pages)))
    return [clean(p) for p in pages]


def chunks(page):
    words = page.split()
    return [" ".join(words[start:start + 175]) for start in range(0, len(words), 145)
            if start == 0 or len(words) - start > 35]


def index_book(db, name, checksum, pages, ocr):
    count = 0
    with db:
        db.execute("DELETE FROM passages WHERE file = ?", (name,))
        for number, page in enumerate(pages, 1):
            if usable(page):
                db.executemany("INSERT INTO passages(file, page, body, terms) VALUES (?, ?, ?, ?)",
                               ((name, number, part, normalise(part)) for part in chunks(page)))
                count += 1
        db.execute("INSERT OR REPLACE INTO books VALUES (?, ?, ?, ?, ?)",
                   (name, checksum, len(pages), count, int(ocr)))
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--text-only", action="store_true")
    parser.add_argument("--tessdata", type=Path)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    files = sorted(f for f in args.folder.rglob("*") if f.is_file() and f.suffix.lower() == ".pdf")
    if not files:
        parser.error("no PDFs in the supplied folder")
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    INDEX.touch(mode=0o600, exist_ok=True)
    failures = 0
    with closing(sqlite3.connect(INDEX, timeout=15)) as db, ThreadPoolExecutor(args.workers) as pool:
        db.executescript(SCHEMA)
        active = {str(book.relative_to(args.folder)) for book in files}
        with db:
            for (name,) in db.execute("SELECT file FROM books").fetchall():
                if name not in active:
                    db.execute("DELETE FROM passages WHERE file = ?", (name,))
                    db.execute("DELETE FROM books WHERE file = ?", (name,))
        for book in files:
            name = str(book.relative_to(args.folder))
            error_pages = 0
            try:
                with book.open("rb") as stream:
                    checksum = file_digest(stream, "sha256").hexdigest()
                old = db.execute("SELECT checksum, ocr FROM books WHERE file = ?", (name,)).fetchone()
                if old and old[0] == checksum and (old[1] or args.text_only):
                    continue
                pages = book_pages(book, not args.text_only)
                if not args.text_only:
                    language = "eng"
                    if args.tessdata and "parashara hora" in name.lower():
                        language = "hin+san+eng"
                    elif args.tessdata and "saravali" in name.lower():
                        language = "san+eng"
                    pending = {pool.submit(ocr_page, book, i, language, args.tessdata): i
                               for i, page in enumerate(pages, 1) if not usable(page)}
                    if pending:
                        print(f"OCR {len(pending)} pages: {name}", flush=True)
                    for completed, (task, number) in enumerate(pending.items(), 1):
                        try:
                            pages[number - 1] = task.result()
                        except (OSError, subprocess.SubprocessError):
                            error_pages += 1
                        if completed % 100 == 0:
                            print(f"OCR processed {completed}/{len(pending)} pages: {name}", flush=True)
                indexed = index_book(db, name, checksum, pages,
                                     not args.text_only and not error_pages)
                failures += error_pages
                print(f"Indexed {indexed}/{len(pages)} pages: {name}"
                      + (f" ({error_pages} OCR errors)" if error_pages else ""), flush=True)
            except (OSError, ValueError, subprocess.SubprocessError, sqlite3.Error) as exc:
                failures += 1
                print(f"Could not index {name}: {type(exc).__name__}", file=sys.stderr, flush=True)
        print(*db.execute("SELECT COUNT(*), SUM(indexed), SUM(pages) FROM books").fetchone(),
              sep=" / ", flush=True)
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
