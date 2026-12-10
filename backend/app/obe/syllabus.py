"""
The syllabus index: every course found in the college's official syllabus PDFs (crawled from the website into
college_documents, or uploaded by the IQAC / HOD), with the Course Outcomes exactly as the Board of Studies printed them
and the units / topics. Course set-up drafts start from these, so a course's COs are the approved ones, not invented.

  course block  a course code (U25PC301IT, U21PE742IT...) followed within a few lines by "Course Objectives" or
                "Course Outcomes" starts a syllabus page; the block runs to the next such code
  COs           the lines after "Course Outcomes" (bullets, numbers or CO1-style labels) up to the units / text books
  content       the units and topics, trimmed, used to draft the mapping and tags
"""
import re
from datetime import datetime

from sqlalchemy.orm import Session

from backend.app.models.obe import ObeAutomationModel, ObeSyllabusCourseModel

CODE = re.compile(r"\b(U\d{2}[A-Z]{2,4}[A-Z0-9]{2,5})\b")
HEAD = re.compile(r"Course\s+(Objectives|Outcomes)", re.I)
END = re.compile(r"\n\s*(UNIT\s*[-–:]?\s*(I|1)\b|Unit\s*[-–:]?\s*(I|1)\b|Text\s*Books?|Suggested\s+Reading|Reference\s+Books?|"
                 r"List\s+of\s+(Experiments|Programs)|CO\s*[-–]\s*PO|Mapping|Course\s+Articulation)", re.I)
BULLET = re.compile(r"^\s*(?:[•▪➢⮚⮕\-\*–]|\(?\d{1,2}[.)]|\(?[a-e][.)]|CO\s*-?\s*\d{1,2}\s*[:.)-]?)\s*", re.I)


def _cos(block: str) -> list:
    m = re.search(r"Course\s+Outcomes?\s*:?(.*)", block, re.I | re.S)
    if not m:
        return []
    body = m.group(1)
    e = END.search(body)
    body = body[:e.start()] if e else body[:2500]
    body = re.sub(r"^[^\n]*(able to|will be able|students? (will|should))[^\n]*\n", "", body.strip(), count=1, flags=re.I)
    items, cur = [], ""
    for line in body.splitlines():
        s = line.strip()
        if not s:
            continue
        if BULLET.match(line) or (cur and cur.rstrip().endswith((".", ";")) and s[:1].isupper()):
            if cur:
                items.append(cur)
            cur = BULLET.sub("", line).strip()
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        items.append(cur)
    out = []
    for it in items:
        it = re.sub(r"\s+", " ", it).strip(" ;.") + "."
        if 15 <= len(it) <= 400 and not it.lower().startswith(("course objectives", "prerequisite")):
            out.append(it[0].upper() + it[1:])
    return out[:8]


def parse(text: str) -> dict:
    """code -> {title, cos, content} for every syllabus page in a document's text."""
    starts = []
    for m in CODE.finditer(text):
        window = text[m.end(): m.end() + 900]
        if HEAD.search(window):
            starts.append(m)
    found = {}
    for i, m in enumerate(starts):
        end = starts[i + 1].start() if i + 1 < len(starts) else len(text)
        block = text[m.start(): end]
        lines = [l.strip() for l in block.splitlines()[1:6] if l.strip()]
        title = next((l for l in lines if len(l) > 4 and not re.match(r"(Course|Core|Elective|Prerequisite)", l, re.I)), None)
        cos = _cos(block)
        u = re.search(r"\n\s*UNIT\s*[-–:]?\s*(I|1)\b(.*)", block, re.I | re.S)
        content = re.sub(r"\s+", " ", u.group(0))[:3500] if u else ""
        code = m.group(1)
        if code not in found or len(cos) > len(found[code]["cos"]):
            found[code] = {"title": title, "cos": cos, "content": content}
    return found


def pdf_text(data: bytes) -> str:
    try:
        import pymupdf
        with pymupdf.open(stream=data, filetype="pdf") as d:
            return "\n".join(p.get_text() for p in d)
    except Exception:  # noqa: BLE001 - a broken PDF is skipped, not fatal
        return ""


def index_document(db: Session, title: str, data: bytes) -> int:
    n = 0
    for code, c in parse(pdf_text(data)).items():
        row = db.query(ObeSyllabusCourseModel).filter(ObeSyllabusCourseModel.code == code).first()
        if row and len(row.cos or []) >= len(c["cos"]) and row.content:
            continue
        row = row or ObeSyllabusCourseModel(code=code)
        row.title, row.cos, row.content, row.source, row.indexed_at = c["title"], c["cos"], c["content"], title, datetime.utcnow()
        db.add(row)
        n += 1
    db.commit()
    return n


def index_college_documents(db: Session) -> dict:
    """Index syllabus PDFs not seen before (state kept in obe_automation 'syllabus_indexed_v2')."""
    from backend.app.college_docs.scraper import college_key
    from backend.app.core import storage
    from backend.app.models.college_docs import CollegeDocumentModel
    # v2: documents read as empty while the PDF library was missing on the server were wrongly recorded as done
    st = db.get(ObeAutomationModel, "syllabus_indexed_v2") or ObeAutomationModel(key="syllabus_indexed_v2", value=[])
    done = set(st.value or [])
    docs = db.query(CollegeDocumentModel).filter(CollegeDocumentModel.category == "syllabus", CollegeDocumentModel.stored_name.isnot(None)).all()
    new_docs = courses = 0
    for d in docs:
        if d.sha256 in done or not d.sha256:
            continue
        try:
            data = storage.read_bytes(college_key(d.stored_name))
        except Exception:  # noqa: BLE001
            continue
        if not pdf_text(data).strip():
            continue                      # scanned, broken or unreadable here: try again on a later run, don't mark it done
        courses += index_document(db, d.title, data)
        done.add(d.sha256)
        new_docs += 1
    st.value = sorted(done)
    db.merge(st)
    db.commit()
    return {"documents": new_docs, "courses": courses}


def lookup(db: Session, code: str):
    return db.query(ObeSyllabusCourseModel).filter(ObeSyllabusCourseModel.code == code.upper()).first()
