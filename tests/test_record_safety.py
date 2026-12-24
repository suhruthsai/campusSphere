"""Records must survive ordinary edits: removing a class keeps its attendance, an edit can't create a clash, a lab
batch's substitute doesn't touch the other batch, changed dues can't be underpaid, every user can be found, files with
names in any language open, placement results stay private until declared, attendance has time limits, a substitution
needs a real class, and a waiting request can move to another approver. In-process on a throwaway copy of the database and an empty uploads folder.

    python tests/test_record_safety.py
"""
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
TMP = Path(tempfile.mkdtemp(prefix="record-safety-"))
a, b = sqlite3.connect(ROOT / "campussphere.db"), sqlite3.connect(TMP / "s.db")
a.backup(b)
a.close()
b.close()
os.environ.update({"DATABASE_URL": f"sqlite:///{(TMP / 's.db').as_posix()}", "PRIVATE_UPLOADS_DIR": str(TMP / "up"),
                   "STORAGE_BACKEND": "local", "PAYMENT_MODE": "test", "OBE_AUTOMATION": "0",
                   "BACKGROUND_CRAWLS": "false", "WARM_UTILIZATION_MODEL": "false"})
os.chdir(ROOT)

from fastapi.testclient import TestClient  # noqa: E402

import backend.app.main as main  # noqa: E402
from backend.app.core.campus_time import campus_today  # noqa: E402
from backend.app.core.security import create_access_token  # noqa: E402
from backend.app.core.storage import content_disposition  # noqa: E402
from backend.app.db.session import SessionLocal, engine  # noqa: E402
from backend.app.models.attendance import AttendanceMarkModel, AttendanceSessionModel  # noqa: E402
from backend.app.models.campus import (  # noqa: E402
    ClassroomModel, FacultyProfileModel, SubstitutionModel, TimetableEntryModel as T, UserModel,
)
from backend.app.models.leaving import ClearanceItemModel, ExitModel  # noqa: E402
from backend.app.models.services import RosterEntryModel, StudentProfileModel  # noqa: E402

assert "record-safety-" in str(engine.url), "not the throwaway copy"
db = SessionLocal()
client = TestClient(main.app, raise_server_exceptions=False)
fails = []


def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{str(info)[:300]}]"))
    if not ok:
        fails.append(name)


def auth(u):
    u.must_change_password, u.status = False, "active"
    db.commit()
    return {"Authorization": "Bearer " + create_access_token(u.id, {"tv": u.token_version or 0})}


def call(method, path, who, **kw):
    r = client.request(method, "/api/v1" + path, headers=who, **kw)
    db.expire_all()
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, r.content[:200]


def teacher(faculty_id):
    f = db.get(FacultyProfileModel, faculty_id)
    return db.query(UserModel).filter(UserModel.email.ilike(f.email)).first()


admin = auth(db.query(UserModel).filter(UserModel.role == "admin").first())
active = db.query(T).filter(T.is_active == True).all()  # noqa: E712

# ── 1. Editing a class: a new clash is refused, anything else still works ──
clashes = call("GET", "/timetable/conflicts", admin)[1]["total_conflicts"]
x = next(e for e in active if not e.batch)
y = next(e for e in active if e.day_of_week == x.day_of_week and e.period_number == x.period_number
         and e.classroom_id != x.classroom_id and e.faculty_id and e.faculty_id != x.faculty_id and e.section != x.section)
s, d = call("PUT", f"/timetable/{x.id}", admin, json={"classroom_id": y.classroom_id})
check("edit into an occupied room is refused", s == 400 and "Room conflict" in d["detail"], (s, d))
s, d = call("PUT", f"/timetable/{x.id}", admin, json={"faculty_id": y.faculty_id, "faculty_name": y.faculty_name})
check("edit onto a busy teacher is refused", s == 400 and "Faculty conflict" in d["detail"], (s, d))
check("refused edits changed nothing", db.get(T, x.id).classroom_id != y.classroom_id
      and call("GET", "/timetable/conflicts", admin)[1]["total_conflicts"] == clashes)
bad = [e.id for e in active if call("PUT", f"/timetable/{e.id}", admin, json={
    "day_of_week": e.day_of_week, "classroom_id": e.classroom_id, "subject_name": e.subject_name, "batch": e.batch or ""})[0] != 200]
check(f"all {len(active)} classes (combined, split and already clashing) can be saved unchanged", not bad, bad)

# ── 2. Lab batches: the substitute belongs to one lab only ──
one, two = next((p, q) for p in active for q in active if p.batch and q.batch and p.batch != q.batch and p.section == q.section
                and (p.day_of_week, p.period_number) == (q.day_of_week, q.period_number)
                and p.faculty_id and q.faculty_id and p.faculty_id != q.faculty_id and p.classroom_id != q.classroom_id
                and teacher(p.faculty_id) and teacher(q.faculty_id))
day = campus_today()
while day.weekday() != one.day_of_week or db.query(SubstitutionModel).filter(SubstitutionModel.date == day).count():
    day -= timedelta(days=1)
busy = {e.faculty_id for e in active if e.day_of_week == one.day_of_week}
spare = [f for f in db.query(FacultyProfileModel).filter(FacultyProfileModel.is_active == True)  # noqa: E712
         if f.id not in busy and teacher(f.id) and teacher(f.id).role == "faculty"]


def substitute(e, f):
    return call("POST", "/substitutions/", admin, json={
        "date": str(day), "period_number": e.period_number, "start_time": e.start_time, "end_time": e.end_time,
        "classroom_id": e.classroom_id, "section": e.section, "subject_name": e.subject_name, "original_faculty_id": e.faculty_id,
        "original_faculty_name": e.faculty_name, "replacement_faculty_id": f.id, "replacement_faculty_name": f.name, "created_by": "test"})


def opens(e, faculty_id):
    return call("GET", f"/attendance/session?entry_id={e.id}&date={day}", auth(teacher(faculty_id)))[0]


s, d = substitute(one, spare[0])
check("substitute arranged for one lab batch", s == 200, (s, d))
check("the absent teacher can't mark that lab", opens(one, one.faculty_id) == 403)
check("the substitute can mark that lab", opens(one, spare[0].id) == 200)
check("the other batch's teacher still marks their own lab", opens(two, two.faculty_id) == 200)
check("the substitute can't mark the other batch's lab", opens(two, spare[0].id) == 403)
rows = {c["entry_id"]: c for c in call("GET", f"/attendance/classes?date={day}&scope=department", admin)[1]["classes"]}
check("only that lab is listed as substituted", rows[one.id]["substitute"] and not rows[two.id]["substitute"])
s, d = substitute(two, spare[1])
check("the other batch can have its own substitute", s == 200 and opens(two, spare[1].id) == 200 and opens(two, spare[0].id) == 403, (s, d))

# One teacher taking several sections together in one room: one substitution covers them all
combined = next(([p, q] for p in active for q in active if p.id < q.id and p.section != q.section and p.classroom_id == q.classroom_id
                 and p.faculty_id and p.faculty_id == q.faculty_id and teacher(p.faculty_id)
                 and (p.day_of_week, p.period_number) == (q.day_of_week, q.period_number)), None)
if combined:
    p, q = combined
    while day.weekday() != p.day_of_week or db.query(SubstitutionModel).filter(SubstitutionModel.date == day).count():
        day -= timedelta(days=1)
    busy = {e.faculty_id for e in active if e.day_of_week == p.day_of_week}
    f = next(f for f in db.query(FacultyProfileModel).filter(FacultyProfileModel.is_active == True)  # noqa: E712
             if f.id not in busy and teacher(f.id) and teacher(f.id).role == "faculty")
    substitute(p, f)
    check("a combined class's substitute can mark every section in it", opens(p, f.id) == 200 and opens(q, f.id) == 200)

# ── 3. Dues: the amount is checked again when the student pays ──
leaving = {e.user_id for e in db.query(ExitModel).all()}
prof = next(p for p in db.query(StudentProfileModel).all() if p.user_id not in leaving and p.year == 4)
prof.parent_name, prof.gender, prof.section = prof.parent_name or "Parent", prof.gender or "Male", prof.section or "A"
db.commit()
student = auth(db.get(UserModel, prof.user_id))
reasons = call("GET", "/leaving/config", student)[1].get("reasons") or ["Course completed"]
reason = reasons[0] if isinstance(reasons[0], str) else reasons[0].get("key")
s, d = call("POST", "/leaving/me/start", student, json={"reason": reason, "leaving_date": str(campus_today())})
check("exit started", s == 200, (s, d))
item = d["items"][0]["id"]
dues = lambda n: call("POST", f"/leaving/clearance/items/{item}/dues", admin, json={"amount": n, "remarks": "library books"})  # noqa: E731
start = lambda: call("POST", f"/leaving/me/items/{item}/pay", student)[1]["id"]  # noqa: E731
finish = lambda i: call("POST", f"/leaving/payments/{i}/test-complete", student, json={"outcome": "success"})  # noqa: E731
dues(10)
old = start()
dues(5000)
s, d = finish(old)
check("a ₹10 payment can't settle ₹5,000", s == 409 and db.get(ClearanceItemModel, item).status == "dues", (s, d))
check("trying the old payment again is refused too", finish(old)[0] == 409)
second, third = start(), start()
s, d = finish(second)
check("paying the full amount clears the unit", s == 200 and d["amount"] == 5000 and db.get(ClearanceItemModel, item).status == "cleared", (s, d))
check("dues already settled can't be paid twice", finish(third)[0] == 409)

# ── 4. Every user can be found ──
seen, offset, total = [], 0, 1
while offset < total:
    s, d = call("GET", f"/auth/users?limit=100&offset={offset}", admin)
    total, offset = d["total"], offset + 100
    seen += [u["id"] for u in d["users"]]
check("the pages hold every user exactly once", len(seen) == len(set(seen)) == total == db.query(UserModel).count() == sum(d["by_role"].values()),
      (len(seen), total))
roll = db.query(StudentProfileModel).filter(StudentProfileModel.roll_no.isnot(None)).first()
s, d = call("GET", f"/auth/users?search={roll.roll_no}", admin)
check("search by roll number", [u["id"] for u in d["users"]] == [roll.user_id], d)
check("a % in the search is just a character", call("GET", "/auth/users?search=%25", admin)[1]["total"] == 0)
students = db.query(UserModel).filter(UserModel.role == "student").count()
check("every student is in the setup list", len(call("GET", "/services/admin/students", admin)[1]) == students)
s, d = call("GET", f"/services/admin/students?search={roll.roll_no}&limit=51", admin)
check("setup list: search by roll number", [u["user_id"] for u in d] == [roll.user_id], d)

# ── 5. File names in any language ──
for name in ("marks.pdf", "మార్కులు.pdf", "SSC – memo.pdf", 'a"b\r\nX-Bad: 1.pdf'):
    s, d = call("POST", "/locker/files", student, files={"file": (name, b"%PDF-1.4 test", "application/pdf")}, data={"title": "t", "category": "other"})
    r = client.get(f"/api/v1/locker/items/{d.get('ref')}/file", headers=student)
    check(f"locker file opens: {name!r}", s == 200 and r.status_code == 200 and r.content == b"%PDF-1.4 test" and "x-bad" not in r.headers,
          (s, d, r.status_code))
check("the real name is kept for the browser", "filename*=UTF-8''SSC%20%E2%80%93%20memo.pdf" in content_disposition("SSC – memo.pdf"))

# ── 6. Placements: results stay private until declared, and withdrawing isn't final ──
from backend.app.api.v1.endpoints.placements import batch_of  # noqa: E402

st_prof = next(p for p in db.query(StudentProfileModel).all() if p.roll_no and db.get(RosterEntryModel, p.roll_no) and db.get(RosterEntryModel, p.roll_no).year == 4)
entry = db.get(RosterEntryModel, st_prof.roll_no)
batch, dept, pupil, roll_no = batch_of(entry.roll_no), entry.department, auth(db.get(UserModel, st_prof.user_id)), entry.roll_no
now = datetime.utcnow()
drive_body = lambda name: {"company": name, "role": "Engineer", "ctc_lpa": 190, "departments": [dept], "batch": batch, "rounds": ["Test", "HR"],  # noqa: E731
                           "opens_at": str(now - timedelta(days=1)), "register_by": str(now + timedelta(days=2)), "drive_date": str((now + timedelta(days=5)).date())}
s, dr = call("POST", "/placements/drives", admin, json=drive_body("QA Private"))
did = dr["id"]
mine = lambda i=did: next(d for d in call("GET", "/placements/me", pupil)[1]["drives"] if d["id"] == i)  # noqa: E731
apply_ = lambda i=did: call("POST", f"/placements/drives/{i}/register", pupil)[0]  # noqa: E731
check("applied", apply_() == 200 and mine()["my_status"] == "registered" and not mine()["can_register"])
check("withdrawn: Apply is offered again", call("POST", f"/placements/drives/{did}/withdraw", pupil)[0] == 200 and mine()["can_register"])
check("and applying again works", apply_() == 200 and mine()["my_status"] == "registered" and not mine()["can_register"])
offers = lambda: call("GET", "/placements/me", pupil)[1]["offers"]  # noqa: E731
report = lambda: {k: v for k, v in call("GET", f"/placements/report?department={dept}&batch={batch}", admin)[1].items() if k in ("placed", "offers", "highest_ctc")}  # noqa: E731
had, was = len(offers()), report()
result = lambda st, declare=False: call("PUT", f"/placements/drives/{did}/results", admin, json={"results": [{"roll_no": roll_no, "status": st, "round_reached": 2}], "declare": declare})[0]  # noqa: E731
for final in ("selected", "not_selected", "absent"):
    check(f"'{final}' is hidden until declared", result(final) == 200 and mine()["my_status"] == "registered" and mine()["my_round"] is None)
result("shortlisted")
check("a shortlist is shown (it isn't a final result)", mine()["my_status"] == "shortlisted" and mine()["my_round"] == 2)
result("selected")
check("an undeclared selection is no offer and isn't in the report", len(offers()) == had and report() == was, (was, report()))
s, d2 = call("POST", "/placements/drives", admin, json={**drive_body("QA Small"), "ctc_lpa": 3})
check("the Placement Cell still sees the real result", call("GET", f"/placements/drives/{did}", admin)[1]["registrations"][0]["status"] == "selected")
result("selected", True)
check("after declaring: selected, an offer, and counted", mine()["my_status"] == "selected" and len(offers()) == had + 1 and report()["offers"] == was["offers"] + 1, report())
check("the one-offer rule now applies", apply_(d2["id"]) == 400 and not mine(d2["id"])["can_register"])

# ── 7. Attendance: not before class, not for an earlier semester ──
import backend.app.attendance.core as A  # noqa: E402

real_now = A.campus_now
lec = next(e for e in active if not e.batch and e.faculty_id and teacher(e.faculty_id) and teacher(e.faculty_id).role == "faculty"
           and A.class_list(db, e.section))
sem = A.semester(A.rules(db))[0]
marked = lambda d: db.query(AttendanceSessionModel).filter(AttendanceSessionModel.timetable_entry_id == lec.id, AttendanceSessionModel.date == d).count()  # noqa: E731
taken = lambda d: marked(d) or db.query(SubstitutionModel).filter(SubstitutionModel.date == d).count()  # noqa: E731
free_day = campus_today() - timedelta(days=1)
while free_day.weekday() != lec.day_of_week or taken(free_day):
    free_day -= timedelta(days=1)
old_day = sem - timedelta(days=1)
while old_day.weekday() != lec.day_of_week or taken(old_day):
    old_day -= timedelta(days=1)
lecturer = auth(teacher(lec.faculty_id))
save = lambda d, who, **k: call("PUT", "/attendance/session", who, json={"entry_id": lec.id, "date": str(d), "absent": [], "late": [], **k})  # noqa: E731
at = lambda h, m: datetime.combine(free_day, datetime.min.time()).replace(hour=h, minute=m)  # noqa: E731
hh, mm = map(int, lec.start_time.split(":"))
A.campus_now = lambda: at(hh, mm) - timedelta(minutes=1)
s, d = save(free_day, lecturer)
check("a minute before class: refused", s == 403 and "starts at" in d["detail"] and not marked(free_day), (s, d))
check("the admin can't either", save(free_day, admin)[0] == 403)
s, d = call("GET", f"/attendance/session?entry_id={lec.id}&date={free_day}", lecturer)
check("the page says why it's closed", s == 200 and not d["can_edit"] and lec.start_time in d["locked_reason"], d)
A.campus_now = lambda: at(hh, mm)
check("at the start: saved", save(free_day, lecturer)[0] == 200 and marked(free_day) == 1)
A.campus_now = lambda: at(23, 59) + timedelta(days=3)
check("three days later the teacher is locked out, the admin isn't", save(free_day, lecturer)[0] == 403 and save(free_day, admin)[0] == 200)
A.campus_now = real_now
for who, name in ((lecturer, "teacher"), (admin, "admin")):
    s, d = save(old_day, who)
    check(f"a new class from an earlier semester is refused ({name})", s == 403 and "earlier semester" in d["detail"] and not marked(old_day), (s, d))

# ── 8. Substitutions need a real class ──
cls = next(e for e in active if not e.batch and e.faculty_id and e.subject_name)
when = campus_today() + timedelta(days=7)
while when.weekday() != cls.day_of_week or db.query(SubstitutionModel).filter(SubstitutionModel.date == when).count():
    when += timedelta(days=1)
busy = {e.faculty_id for e in active if e.day_of_week == cls.day_of_week}
cover = next(f for f in db.query(FacultyProfileModel).filter(FacultyProfileModel.is_active == True) if f.id not in busy)  # noqa: E712
body = {"date": str(when), "period_number": cls.period_number, "start_time": cls.start_time, "end_time": cls.end_time, "classroom_id": cls.classroom_id,
        "section": cls.section, "subject_name": cls.subject_name, "original_faculty_id": cls.faculty_id, "original_faculty_name": cls.faculty_name,
        "replacement_faculty_id": cover.id, "replacement_faculty_name": cover.name, "created_by": "x"}
put = lambda **k: call("POST", "/substitutions/", admin, json={**body, **k})  # noqa: E731
other_section = next(e.section for e in active if e.section != cls.section and not any(
    q.section == e.section and (q.day_of_week, q.period_number, q.classroom_id) == (cls.day_of_week, cls.period_number, cls.classroom_id) for q in active))
sunday = when + timedelta(days=6 - when.weekday())
for name, change in (("a period that doesn't exist", {"period_number": 9}), ("a section that isn't there", {"section": other_section}), ("a Sunday", {"date": str(sunday)})):
    s, d = put(**change)
    check(f"refused: {name}", s == 422 and "has no class" in d["detail"], (s, d))
s, d = put(start_time="01:00", end_time="02:00", subject_name="Fake", original_faculty_id="nobody", original_faculty_name="Fake", replacement_faculty_name="Fake")
check("the timetable decides the time, subject and teachers", s == 200 and (d["start_time"], d["subject_name"], d["original_faculty_id"], d["replacement_faculty_name"])
      == (cls.start_time, cls.subject_name, cls.faculty_id, cover.name), (s, d))
check("editing to an unknown teacher is refused", call("PUT", f"/substitutions/{d['id']}", admin, json={"replacement_faculty_id": "nobody", "updated_by": "x"})[0] == 404)
check("every real class can be covered", all(call("POST", "/substitutions/", admin, json={**body, "date": str(when + timedelta(days=(e.day_of_week - when.weekday()) % 7 + 7)),
      "period_number": e.period_number, "classroom_id": e.classroom_id, "section": e.section, "original_faculty_id": e.faculty_id})[0] in (200, 400, 409) for e in active))

# ── 9. Changing an approver ──
from backend.app.models.services import DocumentRequestModel  # noqa: E402

req = next(r for r in db.query(DocumentRequestModel).filter(DocumentRequestModel.status == "in_review"))
rid, step = req.id, dict(req.steps[req.current_step])
old_user = db.get(UserModel, step["approver_id"])
new_user = next(u for u in db.query(UserModel).filter(UserModel.role == "faculty", UserModel.status == "active") if u.id not in {x["approver_id"] for x in req.steps})
new_id, new_name, stud_id, old_id = new_user.id, new_user.name, req.student_id, old_user.id
old_h, new_h, stu_h = auth(old_user), auth(new_user), auth(db.get(UserModel, stud_id))
change = lambda who, uid, i=rid: call("POST", f"/services/admin/requests/{i}/approver", who, json={"user_id": uid})  # noqa: E731
check("only admins change an approver", [change(h, new_id)[0] for h in (old_h, new_h, stu_h)] == [403] * 3)
check("not to a student, and not to the same person", change(admin, stud_id)[0] == 400 and change(admin, old_id)[0] == 400)
s, d = change(admin, new_id)
cur = d["steps"][d["current_step"]]
check("moved, with the change recorded", s == 200 and cur["approver_id"] == new_id and cur["changes"][0]["from_id"] == old_id and cur["changes"][0]["by_name"] and d["waiting_hours"] < 1, d)
inbox = lambda h: [r["id"] for r in call("GET", "/services/approvals/inbox", h)[1]["mine"]]  # noqa: E731
check("it's in the new approver's inbox, not the old one's", rid in inbox(new_h) and rid not in inbox(old_h))
check("the old approver can't act on it", call("POST", f"/services/requests/{rid}/approve", old_h, json={})[0] == 403)
s, d = call("POST", f"/services/requests/{rid}/approve", new_h, json={"remarks": "ok"})
check("the new approver can approve", s == 200 and next(x for x in d["steps"] if x["role"] == step["role"])["acted_by_name"] == new_name, (s, d))
done = db.query(DocumentRequestModel).filter(DocumentRequestModel.status == "approved").first().id
check("a finished request can't be moved", change(admin, new_id, done)[0] == 400)
rows = [r["status"] for r in call("GET", "/services/admin/requests", admin)[1]]
check("waiting requests are listed first", "in_review" not in rows[rows.count("in_review"):], rows[:20])

# ── 10. Mitra has no made-up student characters ──
import backend.app.api.v1.endpoints.ai as ai  # noqa: E402

check("no student characters left", not hasattr(ai, "STUDENT_PERSONAS") and "target" not in ai.AIChatRequest.model_fields)
replies = iter([{"tool_calls": [{"id": "1", "function": {"name": "fly_to_building", "arguments": '{"buildingName": "Library"}'}}]}, {"content": "Here it is."}])
real_groq, real_key = ai._groq, ai.settings.GROQ_API_KEY
ai._groq, ai.settings.GROQ_API_KEY = lambda *a, **k: next(replies), "test"      # no real AI call
s, d = call("POST", "/ai/chat", student, json={"messages": [{"role": "user", "content": "Where is the library?"}]})
ai._groq, ai.settings.GROQ_API_KEY = real_groq, real_key
check("the campus guide chat still works", s == 200 and d["reply"] == "Here it is." and d["actions"][0]["args"]["buildingName"] == "Library", (s, d))

# ── 11. Removing a class keeps its attendance (last: it changes the timetable) ──
count = lambda: (db.query(AttendanceSessionModel).count(), db.query(AttendanceMarkModel).count())  # noqa: E731
sess = db.query(AttendanceSessionModel).join(T, T.id == AttendanceSessionModel.timetable_entry_id).filter(T.is_active == True).first()  # noqa: E712
held, history = db.get(T, sess.timetable_entry_id), count()
eid, slot = held.id, {k: getattr(held, k) for k in ("day_of_week", "period_number", "start_time", "end_time", "classroom_id", "subject_name",
                                                    "faculty_id", "faculty_name", "department", "section", "semester", "batch")}
mark = db.query(AttendanceMarkModel).filter(AttendanceMarkModel.session_id == sess.id).first()
roster = db.get(RosterEntryModel, mark.roll_no)
from backend.app.api.v1.endpoints.attendance import student_report  # noqa: E402

overall = lambda: {k: student_report(db, roster.roll_no, roster)["overall"][k] for k in ("attended", "held")}  # noqa: E731
before = overall()
s, d = call("DELETE", f"/timetable/{eid}", admin)
check("class removed", s == 200 and d["attendance_sessions_kept"] > 0, (s, d))
check("all attendance is still there", count() == history, (history, count()))
check("the student's percentage didn't change", overall() == before, (before, overall()))
check("the class is gone from the timetable", eid not in [e["id"] for e in call("GET", "/timetable/", admin)[1]])
check("it can't be removed twice", call("DELETE", f"/timetable/{eid}", admin)[0] == 404)
s, new = call("POST", "/timetable/", admin, json=slot)
check("its slot is free again", s == 200, (s, new))
check("a class that was never held is really deleted", call("DELETE", f"/timetable/{new['id']}", admin)[0] == 200 and db.get(T, new["id"]) is None)
s, d = call("DELETE", f"/classrooms/{slot['classroom_id']}", admin)
check("a room with classes can't be deleted", s == 409 and count() == history, (s, d))
db.add(ClassroomModel(id="QA-EMPTY", name="QA empty", building=None))
db.commit()
check("an unused room can be deleted", call("DELETE", "/classrooms/QA-EMPTY", admin)[0] == 200)

print(f"\n{'ALL PASSED' if not fails else str(len(fails)) + ' FAILED: ' + ', '.join(fails)}")
sys.exit(1 if fails else 0)
