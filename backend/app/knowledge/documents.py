"""
Reads the college's own PDFs into Mitra's knowledge base, page by page, so her answers can name the page.

The files are the ones CampusLocker already keeps from the official website (college_docs/scraper.py). Pages with no
text are scans: they are read with OCR when Tesseract is installed (it is optional: without it those pages are
skipped, and read later on a computer that has it).

By hand, using three processes:   python -m backend.app.knowledge.documents 3
"""
import os
import re
import threading
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime

MAX_PAGES = 150
READER = "v2"                 # change it to have every file read again
SCAN_CHARS = 60               # a page with less text than this is a scan (or blank)
MIN_CONFIDENCE = 65           # OCR words Tesseract is less sure of become [unclear], so nobody fills them in by guessing
_reading = threading.Lock()


def ocr_ready() -> bool:
    try:
        import pytesseract
        pytesseract.get_tesseract_version()
        return True
    except Exception:  # noqa: BLE001 — not installed: scans are skipped
        return False


def _ocr(page) -> str:
    """The words Tesseract is sure of, line by line, the rest as [unclear]. A page it mostly can't read gives nothing."""
    import pytesseract
    from PIL import Image
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    pix = page.get_pixmap(dpi=200, colorspace="gray")
    data = pytesseract.image_to_data(Image.frombytes("L", (pix.width, pix.height), pix.samples),
                                     output_type=pytesseract.Output.DICT, timeout=60)
    lines, words, sure = {}, 0, 0
    for i, word in enumerate(data["text"]):
        if not word.strip():
            continue
        line = lines.setdefault((data["block_num"][i], data["par_num"][i], data["line_num"][i]), [])
        words += 1
        if float(data["conf"][i]) >= MIN_CONFIDENCE:
            sure += 1
            line.append(word)
        elif re.search(r"\w", word) and line[-1:] != ["[unclear]"]:
            line.append("[unclear]")
    return "\n".join(" ".join(w) for w in lines.values() if w != ["[unclear]"]) if words >= 5 and sure >= 0.6 * words else ""


def read_pdf(data: bytes, ocr: bool = True) -> dict:
    """{title, pages: [(number, text)], scanned: pages read by OCR, missed: scans that couldn't be read}."""
    import pymupdf
    from backend.app.knowledge.crawler import _clean
    pages, scanned, missed = [], 0, 0
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        title = ((doc.metadata or {}).get("title") or "").strip()
        for number, page in enumerate(doc, 1):
            if number > MAX_PAGES:
                break
            try:
                text = _clean(page.get_text(sort=True).replace("\ufffd", " ").replace("\x00", " "))
                if len(text) < SCAN_CHARS and page.get_images():
                    found = _clean(_ocr(page)) if ocr else ""
                    if len(found) > len(text):
                        text, scanned = found, scanned + 1
                    else:
                        missed += 1
            except Exception:  # noqa: BLE001 — one broken page must not lose the rest
                missed += 1
                continue
            if text:
                pages.append((number, text))
    return {"title": title, "pages": pages, "scanned": scanned, "missed": missed}


def as_text(pages: list) -> str:
    """The pages as one text; "## Page 3" headings give every passage its page number."""
    return "\n".join(f"## Page {n}\n" + re.sub(r"(?m)^#+\s*", "", t) for n, t in pages)


def _name(doc) -> str:
    """The document's title, with the web page that lists it when the title alone says little."""
    page = (doc.page_title or "").strip(" <>:-")
    return f"{page}: {doc.title}"[:300] if page and len(doc.title) < 45 and page.lower() not in doc.title.lower() else doc.title


def _read_one(args) -> dict:
    stored_name, ocr = args
    from backend.app.college_docs.scraper import college_key
    from backend.app.core import storage
    try:
        return read_pdf(storage.read_bytes(college_key(stored_name)), ocr)
    except Exception as e:  # noqa: BLE001 — a missing or broken file is reported, not fatal
        return {"error": type(e).__name__}


def index_college_files(workers: int = 1, say=print) -> dict:
    """Read every kept college PDF that is new or changed. Files already read are skipped, so this is cheap to repeat."""
    from sqlalchemy.orm import defer
    from backend.app.db.session import SessionLocal
    from backend.app.knowledge import search, service
    from backend.app.knowledge.crawler import Fetched, listing
    from backend.app.models.college_docs import CollegeDocumentModel as Doc
    from backend.app.models.knowledge import KbDocumentModel as Kb
    stats = {"files": 0, "read": 0, "unchanged": 0, "scanned_pages": 0, "missed_pages": 0, "no_text": 0, "failed": 0, "removed": 0}
    if not _reading.acquire(blocking=False):
        return {**stats, "note": "already running"}
    db = SessionLocal()
    try:
        ocr = ocr_ready()
        docs = db.query(Doc).filter(Doc.kind == "file", Doc.stored_name.isnot(None), Doc.active.is_(True)).all()
        known = {k.url: k for k in db.query(Kb).options(defer(Kb.text)).filter(Kb.source.in_(["college", "upload"])).all()}
        todo = []
        for d in docs:
            stats["files"] += 1
            k = known.get(d.url)
            done = f"{READER}:{d.sha256}"
            # "+scans" marks a file whose scans are still unread: it is read again once OCR is available
            if k and (k.source == "upload" or k.content_hash == done or (k.content_hash == done + "+scans" and not ocr)):
                stats["unchanged"] += 1
                if k.source == "college" and k.title != _name(d):
                    k.title = _name(d)
                    stats["renamed"] = stats.get("renamed", 0) + 1
            else:
                todo.append(d)
        jobs = [(d.stored_name, ocr) for d in todo]
        pool = ProcessPoolExecutor(workers) if workers > 1 and jobs else None
        for d, got in zip(todo, pool.map(_read_one, jobs) if pool else map(_read_one, jobs)):
            if "error" in got:
                stats["failed"] += 1
                say(f"[knowledge] {d.title}: {got['error']}")
                continue
            stats["read"] += 1
            stats["scanned_pages"] += got["scanned"]
            stats["missed_pages"] += got["missed"]
            text = as_text(got["pages"])
            digest = f"{READER}:{d.sha256}" + ("+scans" if got["missed"] and not ocr else "")
            if sum(len(t) for _, t in got["pages"]) < 80:       # nothing readable: known by name and link only
                stats["no_text"] += 1
                service.store(db, Fetched(d.url, _name(d), "link", listing(_name(d), d.url, f"page '{d.page_title}'")), "college", digest)
            else:
                kind = "scan" if got["scanned"] >= len(got["pages"]) / 2 else "pdf"
                service.store(db, Fetched(d.url, _name(d), kind, text), "college", digest)
            db.commit()             # after every file: reading the next one is slow and must not hold the database
        if pool:
            pool.shutdown()
        current = {d.url for d in docs}
        for url, k in known.items():               # the website no longer links it
            if k.source == "college" and url not in current:
                db.delete(k)
                stats["removed"] += 1
        db.commit()
        if stats["read"] or stats["removed"] or stats.get("renamed"):
            search.rebuild(db)
    finally:
        db.close()
        _reading.release()
    say(f"[knowledge] college PDFs {stats}")
    return stats


if __name__ == "__main__":
    import sys
    from backend.app.db.session import Base, engine
    from backend.app.models import college_docs as _c, knowledge as _k  # noqa: F401  (register the tables)
    Base.metadata.create_all(bind=engine)
    start = datetime.now()
    index_college_files(workers=int(sys.argv[1]) if len(sys.argv) > 1 else 1)
    print(f"{(datetime.now() - start).seconds} s")
