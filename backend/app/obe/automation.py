"""
The OBE automation engine: runs every day by itself (and on demand), so outcome-based education needs no data entry
from teachers. Each step is safe to repeat: it only does what is not done yet.

  1 syllabi      index any new syllabus PDFs (official COs per course code)
  2 offerings    this year's course offerings from the timetable: every subject a programme teaches, the teacher
                 with the most periods as course coordinator, students from the roll list
  3 drafts       a set-up draft (COs, mapping, SDGs, attributes) for each offering without COs; the coordinator
                 approves it in one click
  4 auto-apply   drafts nobody reviewed within review_days apply themselves, recorded as "applied without review"
  5 surveys      course-exit surveys open to the class survey_before_end_days before the semester ends (or, for a
                 course set up late, up to survey_late_days after it) and close after survey_open_days; closing
                 feeds indirect CO attainment. Once a year (even semester): the
                 programme-exit survey for final-year students and PO-rated alumni / employer surveys (public links),
                 feeding indirect PO attainment
  6 actions      every PO / PSO below target in the last completed year gets a planned action (the suggestion), for
                 the Programme Assessment Committee to confirm or change

Settings live in obe_automation (key "settings"); every run's log in "runs" (last 30).
"""
import re
import secrets
import traceback
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from backend.app.models.obe import (ObeActionModel, ObeAutomationModel, ObeCOModel, ObeCourseModel, ObeDraftModel,
                                    ObeOutcomeModel)
from backend.app.obe import attainment as A
from backend.app.obe import autodraft as D
from backend.app.obe import llm
from backend.app.obe import syllabus as S
from backend.app.student_services.workflow import academic_year

DEFAULTS = {
    "enabled": True,            # the daily run
    "sync_offerings": True,     # create this year's course offerings from the timetable
    "auto_apply": True,         # apply unreviewed drafts after review_days
    "review_days": 7,
    "surveys": True,
    "survey_before_end_days": 14,
    "survey_open_days": 10,
    "survey_late_days": 14,     # a course set up after the window still gets its survey this long after the semester ends
    "odd_sem_end": "12-15",     # month-day the odd semester ends (in the academic year's first calendar year)
    "even_sem_end": "05-15",    # month-day the even semester ends (in the second)
    "auto_actions": True,
    "max_drafts_per_run": 40,   # bounds language-model calls per day
}
SKIP = ("COUNSELLING", "TUTORIAL", "CRT", "LIBRARY", "SPORTS")
SYSTEM = "CampusSphere"


def _get(db: Session, key: str, default=None):
    row = db.get(ObeAutomationModel, key)
    return row.value if row and row.value is not None else default


def _put(db: Session, key: str, value) -> None:
    row = db.get(ObeAutomationModel, key) or ObeAutomationModel(key=key)
    row.value = value
    db.merge(row)


def settings(db: Session) -> dict:
    return {**DEFAULTS, **(_get(db, "settings", {}) or {})}


def save_settings(db: Session, changes: dict) -> dict:
    cur = settings(db)
    for k, v in changes.items():
        if k in DEFAULTS and v is not None:
            cur[k] = v
    _put(db, "settings", cur)
    db.commit()
    return cur


def sem_end(year: str, semester: int, st: dict) -> date:
    y0 = int(year[:4])
    mm, dd = (int(x) for x in (st["odd_sem_end"] if semester % 2 else st["even_sem_end"]).split("-"))
    return date(y0 if semester % 2 else y0 + 1, mm, dd)


# ── 2 offerings ──────────────────────────────────────────────────────────────────
def sync_offerings(db: Session, year: str) -> int:
    from backend.app.accreditation.scope import dept_key
    from backend.app.models.campus import TimetableEntryModel, UserModel
    from backend.app.models.services import RosterEntryModel
    staff = {u.staff_id: u.id for u in db.query(UserModel).filter(UserModel.staff_id.isnot(None))}
    periods, names, sems = defaultdict(Counter), {}, {}
    for e in db.query(TimetableEntryModel).filter(TimetableEntryModel.is_active == True):  # noqa: E712
        if not e.subject_id or not e.section or "-" not in e.section:
            continue
        code = e.subject_id.strip().upper()
        if code in SKIP or "MCN" in code or len(code) < 6:
            continue
        prog = dept_key(e.section.split("-")[0])
        names[(prog, code)], sems[(prog, code)] = e.subject_name or code, e.semester
        if staff.get(e.faculty_id):
            periods[(prog, code)][staff[e.faculty_id]] += 1
    have = {(c.programme, c.code) for c in db.query(ObeCourseModel).filter(ObeCourseModel.year == year)}
    rolls = Counter((dept_key(r.department), r.year) for r in db.query(RosterEntryModel))
    n = 0
    for (prog, code), name in sorted(names.items()):
        if (prog, code) in have:
            continue
        sem = sems[(prog, code)] or 1
        low = f"{name} {code}".lower()
        kind = "project" if "PW" in code or "project" in low else "lab" if "lab" in low or re.search(r"\d8\d[A-Z]{2,}$", code) else "theory"
        db.add(ObeCourseModel(programme=prog, code=code, name=name, semester=sem, year=year, kind=kind,
                              credits=1.5 if kind == "lab" else 2 if kind == "project" else 3,
                              coordinator=periods[(prog, code)].most_common(1)[0][0] if periods[(prog, code)] else None,
                              students=rolls.get((prog, (sem + 1) // 2)) or None))
        n += 1
    db.commit()
    return n


# ── 3 / 4 drafts ─────────────────────────────────────────────────────────────────
def make_draft(db: Session, course: ObeCourseModel, st: dict, background: bool = False, now: datetime = None) -> ObeDraftModel:
    p = D.draft_setup(db, course, background=background)          # may raise llm.RateLimited (nothing changed yet)
    # a fresh draft replaces a pending one, and a rejected one once someone asks for a new draft
    for old in db.query(ObeDraftModel).filter(ObeDraftModel.course_id == course.id, ObeDraftModel.status.in_(["pending", "rejected"])):
        old.status = "superseded"
    d = ObeDraftModel(course_id=course.id, payload=p, source=p["source"], status="pending",
                      due_at=(now or datetime.utcnow()) + timedelta(days=int(st["review_days"])), created_at=now or datetime.utcnow())
    db.add(d)
    db.commit()
    return d


def ensure_drafts(db: Session, year: str, st: dict, now: datetime = None) -> dict:
    with_cos = {c for (c,) in db.query(ObeCOModel.course_id).distinct()}
    # a rejected draft means the coordinator sets the course up by hand: don't draft it again every day
    drafted = {c for (c,) in db.query(ObeDraftModel.course_id).filter(ObeDraftModel.status.in_(["pending", "approved", "auto_applied", "rejected"]))}
    todo = [c for c in db.query(ObeCourseModel).filter(ObeCourseModel.year == year).order_by(ObeCourseModel.programme, ObeCourseModel.semester)
            if c.id not in with_cos and c.id not in drafted][: int(st["max_drafts_per_run"])]
    made = 0
    for c in todo:
        try:
            make_draft(db, c, st, background=True, now=now)
        except llm.RateLimited:
            _put(db, "retry_at", (datetime.utcnow() + timedelta(minutes=20)).isoformat())
            db.commit()
            return {"drafted": made, "deferred": len(todo) - made, "why": "language-model quota: retrying in 20 minutes"}
        made += 1
    _put(db, "retry_at", None)
    return {"drafted": made, "deferred": 0}


def approve(db: Session, draft: ObeDraftModel, user: str, payload: dict = None, auto: bool = False, now: datetime = None) -> None:
    course = db.get(ObeCourseModel, draft.course_id)
    if payload:
        draft.payload = payload
    D.apply_setup(db, course, draft.payload)
    draft.status = "auto_applied" if auto else "approved"
    draft.decided_by, draft.decided_at = user, now or datetime.utcnow()
    if auto:
        draft.note = f"Applied automatically: not reviewed within {settings(db)['review_days']} days. The coordinator can still edit it."
    db.commit()


def auto_apply(db: Session, now: datetime) -> dict:
    """Apply pending drafts past their review window, unless the course was set up by hand meanwhile (never
    overwrite a teacher's own COs): those drafts are set aside as superseded."""
    due = db.query(ObeDraftModel).filter(ObeDraftModel.status == "pending", ObeDraftModel.due_at <= now).all()
    applied = skipped = 0
    for d in due:
        if db.query(ObeCOModel.id).filter(ObeCOModel.course_id == d.course_id).first():
            d.status, d.note, d.decided_by, d.decided_at = "superseded", "The course was set up by hand before the review window ended.", SYSTEM, now
            db.commit()
            skipped += 1
            continue
        approve(db, d, SYSTEM, auto=True, now=now)
        applied += 1
    return {"applied": applied, "kept_manual": skipped}


# ── 5 surveys ────────────────────────────────────────────────────────────────────
def _new_form(db, **kw):
    from backend.app.models.feedback import FeedbackFormModel
    f = FeedbackFormModel(salt=secrets.token_hex(16), created_by=SYSTEM, **kw)
    if kw.get("audience") == "public":
        f.public_code = secrets.token_urlsafe(8)
    db.add(f)
    return f


def surveys(db: Session, year: str, now: datetime, st: dict) -> dict:
    from backend.app.api.v1.endpoints.feedback import TEMPLATES, _questions, close_hooks
    from backend.app.models.feedback import FeedbackFormModel
    out = Counter()
    today = now.date()
    # close what is due
    for f in db.query(FeedbackFormModel).filter(FeedbackFormModel.status == "open", FeedbackFormModel.created_by == SYSTEM,
                                                FeedbackFormModel.closes_at.isnot(None), FeedbackFormModel.closes_at <= now):
        f.status = "closed"
        close_hooks(db, f)
        out["closed"] += 1
    before, days, late = int(st["survey_before_end_days"]), int(st["survey_open_days"]), int(st.get("survey_late_days", 0))
    have = {(f.kind, f.course_id or f.programme) for f in db.query(FeedbackFormModel).filter(FeedbackFormModel.year == year)}
    # Surveys reach real students, alumni and employers: never about demonstration (pilot) courses
    for c in db.query(ObeCourseModel).filter(ObeCourseModel.year == year, ObeCourseModel.semester.isnot(None),
                                             ObeCourseModel.pilot_run.is_(None)):
        end = sem_end(year, c.semester, st)
        # the window runs from `before` days ahead of the semester end to `late` days after it, so a course whose COs
        # arrive late (a draft applied after review) is still surveyed while its students sit the exams
        if not (end - timedelta(days=before) <= today <= end + timedelta(days=late)) or ("course_exit", c.id) in have:
            continue
        cos = db.query(ObeCOModel).filter(ObeCOModel.course_id == c.id).order_by(ObeCOModel.code).all()
        if not cos:
            continue
        _new_form(db, title=f"{TEMPLATES['course_exit'][0]} · {c.code} {c.name} · {year}", kind="course_exit", audience="students",
                  programme=c.programme, year=year, study_year=(c.semester + 1) // 2, course_id=c.id,
                  questions=_questions("course_exit", cos), status="open", opens_at=now, closes_at=now + timedelta(days=days))
        out["course_exit"] += 1
    # once a year, in the even semester's window: programme exit (final year), alumni and employer surveys on the POs
    even_end = sem_end(year, 2, st)
    if even_end - timedelta(days=before) <= today <= even_end:
        real = {p for (p,) in db.query(ObeCourseModel.programme).filter(ObeCourseModel.year == year, ObeCourseModel.pilot_run.is_(None)).distinct()}
        progs = {p for (p,) in db.query(ObeOutcomeModel.programme).filter(ObeOutcomeModel.kind == "PO").distinct()} & real
        for prog in sorted(progs):
            outs = db.query(ObeOutcomeModel).filter(ObeOutcomeModel.programme == prog, ObeOutcomeModel.kind.in_(["PO", "PSO"])) \
                .order_by(ObeOutcomeModel.kind, ObeOutcomeModel.ord).all()
            for kind, audience, close_after, label in (("programme_exit", "students", days, "Programme exit survey"),
                                                       ("alumni", "public", 30, "Alumni survey on the programme outcomes"),
                                                       ("employer", "public", 30, "Employer survey on the programme outcomes")):
                if (kind, prog) in have:
                    continue
                _new_form(db, title=f"{label} · {prog} · {year}", kind=kind, audience=audience, programme=prog, year=year,
                          study_year=4 if kind == "programme_exit" else None, questions=_questions(kind, [], outs),
                          status="open", opens_at=now, closes_at=now + timedelta(days=close_after))
                out[kind] += 1
    db.commit()
    return dict(out)


# ── 6 actions ────────────────────────────────────────────────────────────────────
def actions(db: Session, year: str) -> int:
    n = 0
    for (prog,) in db.query(ObeCourseModel.programme).distinct():
        done = sorted({y for (y,) in db.query(ObeCourseModel.year).filter(ObeCourseModel.programme == prog).distinct() if y < year})
        if not done:
            continue
        last = done[-1]
        r = A.programme_attainment(db, prog, last)
        # attainment resting on demonstration courses: the action is demonstration data too (removed with them)
        pilot = db.query(ObeCourseModel.pilot_run).filter(ObeCourseModel.programme == prog, ObeCourseModel.year == last,
                                                         ObeCourseModel.pilot_run.isnot(None)).first()
        have = {a.outcome for a in db.query(ObeActionModel).filter(ObeActionModel.programme == prog, ObeActionModel.year == last)}
        for g in r["suggestions"]:
            if g["outcome"] in have:
                continue
            db.add(ObeActionModel(programme=prog, year=last, outcome=g["outcome"], attained=g["attainment"], target=g["target"],
                                  observation=g["observation"], action=g["action"],
                                  responsible=f"Programme Assessment Committee ({prog})", status="planned", created_by=SYSTEM,
                                  pilot_run=pilot[0] if pilot else None))
            n += 1
    db.commit()
    return n


# ── The run ──────────────────────────────────────────────────────────────────────
def run(db: Session, now: datetime = None, force: bool = False) -> dict:
    now = now or datetime.utcnow()
    st = settings(db)
    if not st["enabled"] and not force:
        return {"skipped": "automation is turned off"}
    year = academic_year(now)
    if not _lock(db):
        return {"skipped": "another run is in progress"}
    log = {"at": now.isoformat(timespec="seconds"), "year": year, "steps": {}, "errors": []}

    def step(name, fn):
        try:
            log["steps"][name] = fn()
        except Exception as e:  # noqa: BLE001 - one failing step must not stop the others
            db.rollback()
            log["errors"].append(f"{name}: {e}")
            traceback.print_exc()

    step("syllabi", lambda: S.index_college_documents(db))
    if st["sync_offerings"]:
        step("offerings", lambda: sync_offerings(db, year))
    step("drafts", lambda: ensure_drafts(db, year, st, now))
    if st["auto_apply"]:
        step("auto_applied", lambda: auto_apply(db, now))
    if st["surveys"]:
        step("surveys", lambda: surveys(db, year, now, st))
    if st["auto_actions"]:
        step("actions", lambda: actions(db, year))
    runs = (_get(db, "runs", []) or [])[-29:] + [log]
    _put(db, "runs", runs)
    _put(db, "last_run_date", now.date().isoformat())
    _put(db, "lock", None)
    db.commit()
    return log


def _lock(db: Session) -> bool:
    """One run at a time (the daily thread and "Run now"): a lease in obe_automation, taken atomically, that
    expires after 30 minutes in case a run dies."""
    from sqlalchemy import update
    now = datetime.utcnow()
    if db.get(ObeAutomationModel, "lock") is None:
        db.add(ObeAutomationModel(key="lock", value=None))
        try:
            db.commit()
        except Exception:  # noqa: BLE001 - another process created it first
            db.rollback()
    row = db.get(ObeAutomationModel, "lock")
    db.refresh(row)
    held = row.value
    if held and datetime.fromisoformat(held) > now:
        return False
    # compare-and-set on the value we read, so two runners can't both take it
    res = db.execute(update(ObeAutomationModel).where(ObeAutomationModel.key == "lock", ObeAutomationModel.updated_at == row.updated_at)
                     .values(value=(now + timedelta(minutes=30)).isoformat(), updated_at=now))
    db.commit()
    return res.rowcount == 1


def status(db: Session) -> dict:
    year = academic_year()
    drafts = Counter(s for (s,) in db.query(ObeDraftModel.status))
    courses = db.query(ObeCourseModel).filter(ObeCourseModel.year == year).all()
    with_cos = {c for (c,) in db.query(ObeCOModel.course_id).distinct()}
    from backend.app.models.obe import ObeAssessmentModel, ObeSyllabusCourseModel
    with_marks = {c for (c,) in db.query(ObeAssessmentModel.course_id).distinct()}
    return {"settings": settings(db), "runs": list(reversed(_get(db, "runs", []) or []))[:10], "year": year,
            "drafts": dict(drafts), "courses": len(courses), "set_up": sum(c.id in with_cos for c in courses),
            "with_marks": sum(c.id in with_marks for c in courses),
            "syllabus_courses": db.query(ObeSyllabusCourseModel).count()}


def start_scheduler() -> None:
    """A daemon thread: the first run two minutes after start-up, then once a day."""
    import threading
    import time

    from backend.app.db.session import SessionLocal

    import os
    delay = int(os.getenv("OBE_AUTOMATION_DELAY", "120"))     # seconds after start-up before the first check

    def loop():
        time.sleep(delay)
        while True:
            db = SessionLocal()
            try:
                retry = _get(db, "retry_at")
                if _get(db, "last_run_date") != date.today().isoformat():
                    log = run(db)
                    print(f"[obe-automation] {log.get('steps') or log}")
                elif retry and datetime.fromisoformat(retry) <= datetime.utcnow() and _lock(db):
                    try:
                        print(f"[obe-automation] retry: {ensure_drafts(db, academic_year(), settings(db))}")
                    finally:
                        _put(db, "lock", None)
                        db.commit()
            except Exception as e:  # noqa: BLE001
                print(f"[obe-automation] run failed: {e}")
            finally:
                db.close()
            time.sleep(600)

    threading.Thread(target=loop, daemon=True, name="obe-automation").start()
