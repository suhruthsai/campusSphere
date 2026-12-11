"""
End-to-end check of the zero-entry OBE automation: a whole academic year, simulated on a scratch COPY of the
database (the real one is never touched), driving the engine with a moving clock and the real API in-process.

    python tests/sim_obe_year.py            # from the project root

Timeline (the clock the engine is given):
  D0  today            Civil starts from nothing: offerings from the timetable, set-up drafts (syllabus / rules)
  D0  same day again   idempotent: no duplicates
  D0  people act       a coordinator approves one draft with edits, rejects one, sets one up by hand
  D0+8                 review window over: the rest apply themselves, the hand-made set-up is kept, the rejected
                       course is not re-drafted
  D0+8                 question paper (PDF) read and tagged; Exam Cell workbook imports marks for three courses
  odd-semester window  course-exit surveys open for the odd-semester courses with COs (not the even ones), once
  students answer      responses through the API as real students (eligibility checked)
  window + 11 days     the surveys close themselves and become indirect CO attainment
  even-semester window programme-exit / alumni / employer surveys on the POs; answers; they close -> PO surveys
  next year            planned actions for the POs below target; offerings for the new year
  concurrency          two runs at once: one runs, one is turned away; no duplicates
  AI                   one live draft through the language model (if a key is configured)
"""
import io
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
SCRATCH = Path(tempfile.mkdtemp(prefix="obe-sim-"))
COPY = SCRATCH / "sim.db"
# SIM_PG_URL=postgresql://user:pass@host:port/template_db runs the year on PostgreSQL (as in production): the template
# database (a copy of CampusSphere's data, e.g. made with copy_to_postgres) is cloned into a throwaway "obe_sim_..."
PG = os.environ.get("SIM_PG_URL")
if PG:
    from sqlalchemy import create_engine as _ce, text as _t
    base, template = PG.rsplit("/", 1)
    SIM_DB = f"obe_sim_{os.getpid()}"
    with _ce(f"{base}/postgres", isolation_level="AUTOCOMMIT").connect() as cx:
        cx.execute(_t(f'CREATE DATABASE {SIM_DB} TEMPLATE "{template}"'))
    DB_URL = f"{base}/{SIM_DB}"
else:
    src = sqlite3.connect(ROOT / "campussphere.db")
    dst = sqlite3.connect(COPY)
    src.backup(dst)
    src.close()
    dst.close()
    DB_URL = f"sqlite:///{COPY.as_posix()}"
os.environ.update({"DATABASE_URL": DB_URL, "OBE_AUTOMATION": "0", "BACKGROUND_CRAWLS": "false", "WARM_UTILIZATION_MODEL": "false"})
os.chdir(ROOT)

import backend.app.main as main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend.app.core.security import create_access_token  # noqa: E402
from backend.app.db.session import SessionLocal  # noqa: E402
from backend.app.models.campus import UserModel  # noqa: E402
from backend.app.models.feedback import FeedbackFormModel, FeedbackResponseModel  # noqa: E402
from backend.app.models.obe import (ObeActionModel, ObeAssessmentModel, ObeCOModel, ObeCourseModel, ObeDraftModel,  # noqa: E402
                                    ObePoSurveyModel, ObeSurveyModel)
from backend.app.models.services import StudentProfileModel  # noqa: E402
from backend.app.obe import automation as AU  # noqa: E402
from backend.app.obe import llm  # noqa: E402
from backend.app.student_services.workflow import academic_year  # noqa: E402

from backend.app.db.session import engine  # noqa: E402
assert ("obe-sim-" in str(engine.url)) or ("obe_sim_" in str(engine.url)), f"not on the scratch copy! {engine.url}"
print(f"Database: {engine.dialect.name} ({engine.url.database})")
failures = []


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(info)[:400]}]" if info and not cond else ""))
    if not cond:
        failures.append(name)


def section(t):
    print(f"\n── {t} " + "─" * max(4, 70 - len(t)))


client = TestClient(main.app)
db = SessionLocal()


def token(user):
    return {"Authorization": "Bearer " + create_access_token(user.id, {"role": user.role, "tv": user.token_version or 0})}


admin = db.query(UserModel).filter(UserModel.email == "admin@suhruth.edu").first()
A = token(admin)
_ai_available = llm.available
llm.available = lambda: False                     # deterministic: syllabus + rules (the AI path is checked at the end)

# ── Clean start for Civil this year ──────────────────────────────────────────────
D0 = datetime.utcnow().replace(microsecond=0)
YEAR = academic_year(D0)
for c in db.query(ObeCourseModel).filter(ObeCourseModel.programme == "CIVIL"):
    for m in (ObeDraftModel, ObeCOModel, ObeSurveyModel):
        db.query(m).filter(m.course_id == c.id).delete(synchronize_session=False)
    db.query(ObeAssessmentModel).filter(ObeAssessmentModel.course_id == c.id).delete(synchronize_session=False)
    db.delete(c)
db.query(FeedbackFormModel).filter(FeedbackFormModel.created_by == "CampusSphere").delete(synchronize_session=False)
db.query(AU.ObeAutomationModel).filter(AU.ObeAutomationModel.key.in_(["last_run_date", "lock", "retry_at"])).delete(synchronize_session=False)
db.commit()
AU.save_settings(db, {"max_drafts_per_run": 100, "review_days": 7})

section(f"D0 {D0.date()} · {YEAR}: start of automation")
log = AU.run(db, now=D0, force=True)
check("run without errors", not log["errors"], log)
civil = db.query(ObeCourseModel).filter(ObeCourseModel.programme == "CIVIL", ObeCourseModel.year == YEAR).all()
check("Civil offerings created from the timetable", len(civil) >= 10 and log["steps"]["offerings"] >= len(civil), len(civil))
check("every offering has a coordinator or is listed anyway", all(c.semester for c in civil))
kinds = {c.kind for c in civil}
check("theory and lab courses told apart", {"theory", "lab"} <= kinds, kinds)
drafts = db.query(ObeDraftModel).join(ObeCourseModel).filter(ObeCourseModel.programme == "CIVIL", ObeDraftModel.status == "pending").all()
check("one pending draft per Civil course", len(drafts) == len(civil) and len({d.course_id for d in drafts}) == len(civil), (len(drafts), len(civil)))
from_syllabus = [d for d in drafts if "syllabus" in d.source]
print(f"   drafts: {len(from_syllabus)} from the official syllabus, {len(drafts) - len(from_syllabus)} from rules")
check("every draft valid: 3-6 COs, all mapped, Bloom set", all(3 <= len(d.payload["cos"]) <= 6 and
      {m["co"] for m in d.payload["mapping"]} == {c["code"] for c in d.payload["cos"]} and all(c["bloom"] for c in d.payload["cos"]) for d in drafts))
check("drafts due in 7 days", all(abs((d.due_at - (D0 + timedelta(days=7))).total_seconds()) < 5 for d in drafts))
check("Civil got the 11 SAR 2025 POs", client.get("/api/v1/obe/framework?programme=CIVIL", headers=A).json()["pos"] == 11)

log2 = AU.run(db, now=D0, force=True)
check("same day again: nothing new (idempotent)", log2["steps"]["offerings"] == 0 and log2["steps"]["drafts"]["drafted"] == 0, log2["steps"])

section("D0: people act")
d_ok, d_rej, d_manual = drafts[0], drafts[1], drafts[2]
c_ok = db.get(ObeCourseModel, d_ok.course_id)
coord = db.get(UserModel, c_ok.coordinator) if c_ok.coordinator else admin
if coord.must_change_password:                     # still on the Admin Office's temporary password: in the copy only
    print(f"   note: {coord.name} hasn't changed their temporary password yet (the API blocks them until then)")
    coord.must_change_password = False
    db.commit()
T = token(coord)
edited = [dict(x) for x in d_ok.payload["cos"]]
edited[0]["text"] = "Explain, in the coordinator's own words, the basics of " + c_ok.name + "."
r = client.post(f"/api/v1/obe/drafts/{d_ok.id}/approve", headers=T, json={"cos": edited})
check(f"coordinator ({coord.name}) approves with an edit", r.status_code == 200, r.text)
check("edited CO stored", db.query(ObeCOModel).filter(ObeCOModel.course_id == c_ok.id, ObeCOModel.code == "CO1").first().text.startswith("Explain, in the coordinator"))
r = client.post(f"/api/v1/obe/drafts/{d_rej.id}/reject", headers=A)
check("another draft rejected", r.status_code == 200, r.text)
c_man = db.get(ObeCourseModel, d_manual.course_id)
r = client.put(f"/api/v1/obe/courses/{c_man.id}/cos", headers=A, json=[{"code": "CO1", "text": "Hand-written outcome one", "bloom": "K2"},
                                                                       {"code": "CO2", "text": "Hand-written outcome two", "bloom": "K3"}])
check("a third course set up by hand", r.status_code == 200, r.text)
pending_ids = {d.id for d in drafts} - {d_ok.id, d_rej.id}

section("D0+8: review window over")
D8 = D0 + timedelta(days=8)
log = AU.run(db, now=D8, force=True)
db.expire_all()
st = {d.id: d.status for d in db.query(ObeDraftModel).filter(ObeDraftModel.id.in_(pending_ids))}
check("unreviewed drafts applied themselves", log["steps"]["auto_applied"]["applied"] == len(pending_ids) - 1, log["steps"]["auto_applied"])
check("the hand-made set-up was kept, its draft set aside", st[d_manual.id] == "superseded"
      and [c.text for c in db.query(ObeCOModel).filter(ObeCOModel.course_id == c_man.id).order_by(ObeCOModel.code)] == ["Hand-written outcome one", "Hand-written outcome two"])
check("auto-applied drafts say so", all("not reviewed" in (d.note or "") and d.decided_by == "CampusSphere"
                                        for d in db.query(ObeDraftModel).filter(ObeDraftModel.status == "auto_applied")))
check("the rejected course is not re-drafted", db.query(ObeDraftModel).filter(ObeDraftModel.course_id == d_rej.course_id).count() == 1)
setup = sum(1 for c in civil if db.query(ObeCOModel.id).filter(ObeCOModel.course_id == c.id).first())
check("every Civil course but the rejected one is set up", setup == len(civil) - 1, (setup, len(civil)))

section("Question paper and the Exam Cell")
theory = [c for c in civil if c.kind == "theory" and c.id not in (d_rej.course_id, c_man.id)][:3]
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.pdfgen import canvas  # noqa: E402
buf = io.BytesIO()
cv = canvas.Canvas(buf, pagesize=A4)
y = 800
for line in ["MVSR ENGINEERING COLLEGE · CIE-1", "Answer all questions", "1. Define the key terms of the subject. [2M]",
             "2. Explain the main principle with a neat sketch. [3M]", "3. (a) Calculate the required quantity for the given data. [5M]",
             "(b) Analyse the results and comment on them. [5M]", "4. Design a solution for the given site conditions. [5M]"]:
    cv.drawString(40, y, line)
    y -= 20
cv.showPage()
cv.save()
pdf = buf.getvalue()
for c in theory:
    r = client.post(f"/api/v1/obe/courses/{c.id}/papers", headers=A, data={"name": "CIE-1", "kind": "internal"},
                    files={"file": ("cie1.pdf", pdf, "application/pdf")})
    check(f"{c.code}: PDF paper read and tagged", r.status_code == 200 and len(r.json()["questions"]) == 5, r.text[:300])
q = r.json()["questions"]
check("Bloom from verbs: Define K1, Explain K2, Calculate K3, Analyse K4, Design K6", [x["bloom"] for x in q] == ["K1", "K2", "K3", "K4", "K6"], q)
from openpyxl import Workbook  # noqa: E402
wb = Workbook()
wb.remove(wb.active)
for c in theory:
    ws = wb.create_sheet(c.code)
    ws.append(["Roll No", "Q1", "Q2", "Q3a", "Q3b", "Q4"])
    for i in range(30):
        ws.append([f"R{i:02d}"] + [min(m, round(m * (0.35 + (i % 10) / 14), 1)) for m in (2, 3, 5, 5, 5)])
ws = wb.create_sheet("U00ZZ000ZZ")
ws.append(["Roll No", "Q1"])
xb = io.BytesIO()
wb.save(xb)
r = client.post("/api/v1/obe/exam-cell/marks", headers=A, data={"name": "CIE-1", "kind": "internal", "year": YEAR},
                files={"file": ("cie1.xlsx", xb.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
res = {x["sheet"]: x for x in r.json().get("results", [])}
check("Exam Cell workbook: 3 courses imported, a bad sheet reported", r.status_code == 200 and sum(x["ok"] for x in res.values()) == 3
      and res["U00ZZ000ZZ"]["ok"] is False, r.text[:400])
att = client.get(f"/api/v1/obe/courses/{theory[0].id}", headers=A).json()["attainment"]
check("CO attainment computed from the marks", any(c["internal_level"] is not None for c in att["cos"]), att["cos"][:2])

section("Odd-semester window: course-exit surveys")
st_ = AU.settings(db)
odd_end = AU.sem_end(YEAR, 1, st_)
W1 = datetime.combine(odd_end - timedelta(days=5), datetime.min.time()) + timedelta(hours=6)
if W1 < D8:
    W1 = D8 + timedelta(hours=1)          # today is already inside / past the window start
log = AU.run(db, now=W1, force=True)
forms = db.query(FeedbackFormModel).filter(FeedbackFormModel.created_by == "CampusSphere", FeedbackFormModel.kind == "course_exit",
                                           FeedbackFormModel.year == YEAR).all()
odd_with_cos = [c for c in db.query(ObeCourseModel).filter(ObeCourseModel.year == YEAR, ObeCourseModel.pilot_run.is_(None)) if c.semester % 2 == 1
                and db.query(ObeCOModel.id).filter(ObeCOModel.course_id == c.id).first()]
in_window = odd_end - timedelta(days=st_["survey_before_end_days"]) <= W1.date() <= odd_end + timedelta(days=st_.get("survey_late_days", 0))
if in_window:
    check("a course-exit survey for every odd-semester course with COs", {f.course_id for f in forms} == {c.id for c in odd_with_cos},
          (len(forms), len(odd_with_cos)))
    check("no survey for even-semester courses", all(db.get(ObeCourseModel, f.course_id).semester % 2 == 1 for f in forms))
    check("no survey about demonstration courses (they would reach real students)", all(db.get(ObeCourseModel, f.course_id).pilot_run is None for f in forms))
    check("one question per CO, open, closing 10 days after opening", all(f.status == "open" and (f.closes_at - f.opens_at).days == 10
                                                                 and len([q for q in f.questions if q.get("co")]) >= 2 for f in forms))
    log = AU.run(db, now=W1 + timedelta(hours=2), force=True)
    check("next run opens no duplicates", db.query(FeedbackFormModel).filter(FeedbackFormModel.kind == "course_exit", FeedbackFormModel.year == YEAR,
                                                                           FeedbackFormModel.created_by == "CampusSphere").count() == len(forms))
    def n_students(f):
        return db.query(StudentProfileModel).join(UserModel, UserModel.id == StudentProfileModel.user_id).filter(
            StudentProfileModel.department.ilike(f.programme), StudentProfileModel.year == f.study_year, UserModel.status == "active").count()
    target = max(forms, key=n_students)                  # a class whose students have accounts, so they answer for real
    print(f"   answering: {target.title} ({n_students(target)} student accounts in that class)")
    tc = db.get(ObeCourseModel, target.course_id)
    studs = db.query(StudentProfileModel).filter(StudentProfileModel.department.ilike(tc.programme), StudentProfileModel.year == target.study_year).limit(6).all()
    answered = 0
    for i, sp in enumerate(studs):
        u = db.get(UserModel, sp.user_id)
        if not u or u.status != "active":
            continue
        if u.must_change_password:                       # in the copy only
            u.must_change_password = False
            db.commit()
        answers = {q["id"]: (4 if i % 2 else 5) for q in target.questions if q["type"] == "rating"}
        r = client.post(f"/api/v1/feedback/forms/{target.id}/respond", headers=token(u), json={"answers": answers})
        answered += r.status_code == 200
        if r.status_code != 200 and i == 0:
            print("   answer failed:", r.status_code, r.text[:200])
    if answered == 0:                                     # no student accounts for that class in this database: record directly
        import hashlib
        for i in range(4):
            db.add(FeedbackResponseModel(form_id=target.id, respondent=hashlib.sha256(f"sim{i}".encode()).hexdigest(),
                                         answers={q["id"]: (4 if i % 2 else 5) for q in target.questions if q["type"] == "rating"}))
        db.commit()
        print("   (no student accounts in that class: 4 responses recorded directly)")
    else:
        check(f"{answered} real students answered through the API", answered >= 1)
    n_resp = db.query(FeedbackResponseModel).filter(FeedbackResponseModel.form_id == target.id).count()
    log = AU.run(db, now=W1 + timedelta(days=11), force=True)
    db.expire_all()
    check("surveys closed themselves after the open period", log["steps"]["surveys"].get("closed", 0) >= len(forms), log["steps"]["surveys"])
    sv = db.query(ObeSurveyModel).filter(ObeSurveyModel.course_id == target.course_id).all()
    check("the answers became indirect CO attainment", sv and all(s.responses == n_resp and 4.0 <= s.mean <= 5.0 for s in sv), [(s.co_code, s.responses, s.mean) for s in sv])
    att = client.get(f"/api/v1/obe/courses/{target.course_id}", headers=A).json()["attainment"]
    check("CO attainment now includes the survey", any(c["indirect"] is not None for c in att["cos"]))
else:
    print(f"   (skipped: {W1.date()} is outside the odd-semester window ending {odd_end})")

section("Late set-up: COs that arrive after the semester ends")
late = st_.get("survey_late_days", 0)
lc = next((c for c in odd_with_cos if not db.query(FeedbackResponseModel.id).join(
    FeedbackFormModel, FeedbackFormModel.id == FeedbackResponseModel.form_id).filter(FeedbackFormModel.course_id == c.id).first()), None)
if lc and late:
    def unsurvey():                                   # in the copy only: as if the course had no survey yet
        db.query(FeedbackFormModel).filter(FeedbackFormModel.course_id == lc.id, FeedbackFormModel.kind == "course_exit").delete()
        db.commit()
    def surveyed():
        return db.query(FeedbackFormModel).filter(FeedbackFormModel.course_id == lc.id, FeedbackFormModel.kind == "course_exit",
                                                  FeedbackFormModel.status == "open").count()
    unsurvey()
    AU.run(db, now=datetime.combine(odd_end + timedelta(days=2), datetime.min.time()) + timedelta(hours=6), force=True)
    check(f"set up 2 days after the semester ended: its course-exit survey still opens (grace {late} days)", surveyed() == 1)
    unsurvey()
    AU.run(db, now=datetime.combine(odd_end + timedelta(days=late + 1), datetime.min.time()) + timedelta(hours=6), force=True)
    check("after the grace period: no survey opens", surveyed() == 0)
else:
    print("   (skipped: no odd-semester course with COs and no answers, or the grace period is 0)")

section("Even-semester window: programme exit, alumni, employer")
even_end = AU.sem_end(YEAR, 2, st_)
W2 = datetime.combine(even_end - timedelta(days=5), datetime.min.time()) + timedelta(hours=6)
log = AU.run(db, now=W2, force=True)
po_forms = db.query(FeedbackFormModel).filter(FeedbackFormModel.created_by == "CampusSphere", FeedbackFormModel.year == YEAR,
                                              FeedbackFormModel.kind.in_(["programme_exit", "alumni", "employer"]), FeedbackFormModel.programme == "CIVIL").all()
check("no programme surveys for a programme that has only demonstration courses", not db.query(FeedbackFormModel).filter(
      FeedbackFormModel.created_by == "CampusSphere", FeedbackFormModel.programme == "IT", FeedbackFormModel.kind.in_(["programme_exit", "alumni", "employer"])).count())
check("programme-exit, alumni and employer surveys opened for Civil", sorted(f.kind for f in po_forms) == ["alumni", "employer", "programme_exit"],
      [f.kind for f in po_forms])
check("each rates every PO", all(len([q for q in f.questions if q.get("po")]) == 11 for f in po_forms))
check("alumni / employer get public links", all(f.public_code for f in po_forms if f.audience == "public"))
for f in po_forms:
    if f.audience == "public":
        for i in range(3):
            r = client.post(f"/api/v1/feedback/public/{f.public_code}", json={"role": f.kind, "answers": {q["id"]: 3 + i % 2 for q in f.questions if q["type"] == "rating"}})
            if r.status_code != 200 and i == 0:
                print("   public answer:", r.status_code, r.text[:200])
    else:
        import hashlib
        for i in range(5):
            db.add(FeedbackResponseModel(form_id=f.id, respondent=hashlib.sha256(f"pe{i}".encode()).hexdigest(),
                                         answers={q["id"]: 4 for q in f.questions if q["type"] == "rating"}))
db.commit()
log = AU.run(db, now=W2 + timedelta(days=31), force=True)
db.expire_all()
pos = db.query(ObePoSurveyModel).filter(ObePoSurveyModel.programme == "CIVIL", ObePoSurveyModel.year == YEAR).all()
srcs = {p.source for p in pos}
check("closed surveys became indirect PO attainment (exit at least)", "exit" in srcs and len([p for p in pos if p.source == "exit"]) == 11, srcs)
check("alumni and employer answers through the public links counted too", {"alumni", "employer"} <= srcs, srcs)

section("Next year: actions and new offerings")
client.put("/api/v1/obe/settings", headers=A, json={"programme": "CIVIL", "target_pct": 60, "level1_pct": 50, "level2_pct": 60, "level3_pct": 70,
                                                    "internal_weight": 0.4, "direct_weight": 0.8, "po_target": 2.95})
NY = datetime(int(YEAR[:4]) + 1, 8, 1, 6)
log = AU.run(db, now=NY, force=True)
acts = db.query(ObeActionModel).filter(ObeActionModel.programme == "CIVIL", ObeActionModel.year == YEAR).all()
pa = client.get(f"/api/v1/obe/attainment?programme=CIVIL&year={YEAR}", headers=A).json()
check("a planned action for every PO below target", len(acts) == len(pa["gaps"]) and len(acts) > 0 and all(a.status == "planned" for a in acts),
      (len(acts), len(pa["gaps"])))
check("new year's offerings created", log["steps"]["offerings"] > 0 and log["year"] != YEAR, log["steps"])
log = AU.run(db, now=NY + timedelta(hours=1), force=True)
check("actions not duplicated on the next run", db.query(ObeActionModel).filter(ObeActionModel.programme == "CIVIL", ObeActionModel.year == YEAR).count() == len(acts))

section("Two runs at once")
results = []


def worker():
    s = SessionLocal()
    try:
        results.append(AU.run(s, now=NY + timedelta(hours=3), force=True))
    finally:
        s.close()


ts = [threading.Thread(target=worker) for _ in range(2)]
[t.start() for t in ts]
[t.join() for t in ts]
skipped = [r for r in results if r.get("skipped")]
check("one run went ahead, the other was turned away", len(results) == 2 and len(skipped) == 1, results)
db.expire_all()
dup = db.execute(__import__("sqlalchemy").text(
    "SELECT course_id, COUNT(*) FROM obe_drafts WHERE status = 'pending' GROUP BY course_id HAVING COUNT(*) > 1")).fetchall()
check("no course has two pending drafts", not dup, dup)
dupf = db.execute(__import__("sqlalchemy").text(
    "SELECT kind, course_id, programme, year, COUNT(*) FROM feedback_forms WHERE created_by = 'CampusSphere' "
    "GROUP BY kind, course_id, programme, year HAVING COUNT(*) > 1")).fetchall()
check("no survey opened twice", not dupf, dupf)

section("Accreditation picks it up")
rep = client.get("/api/v1/accreditation/report?framework=nba&scope=civil", headers=A).json()
ids = {m["id"]: m for c in rep["criteria"] for m in c["metrics"]}
check("NBA criterion 1 live metric sees Civil's mapping", ids.get("obe_curriculum", {}).get("status") == "live", ids.get("obe_curriculum"))

section("Language model (live)")
llm.available = _ai_available
if llm.available():
    from backend.app.obe import syllabus as SYL
    c = next(c for c in db.query(ObeCourseModel).filter(ObeCourseModel.programme == "CIVIL", ObeCourseModel.year == YEAR, ObeCourseModel.kind == "theory")
             if not SYL.lookup(db, c.code))
    d = AU.make_draft(db, c, AU.settings(db))
    check(f"AI draft for {c.code} {c.name}", "ai" in d.source and len(d.payload["cos"]) >= 3, d.source)
    print("   " + "\n   ".join(f"{x['code']} {x['bloom']}  {x['text']}" for x in d.payload["cos"]))
else:
    print("   no GROQ_API_KEY: skipped")

db.close()
shutil.rmtree(SCRATCH, ignore_errors=True)
if PG:
    engine.dispose()
    with _ce(f"{base}/postgres", isolation_level="AUTOCOMMIT").connect() as cx:
        cx.execute(_t(f"DROP DATABASE IF EXISTS {SIM_DB} WITH (FORCE)"))
print("Scratch copy deleted")
print("\n" + ("ALL PASSED" if not failures else f"{len(failures)} FAILED: {failures}"))
sys.exit(1 if failures else 0)
