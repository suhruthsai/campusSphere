"""Two HODs press Assign at the same moment: a substitute teacher is booked once, a class gets one substitute, and
different dates still work side by side. In-process on a throwaway copy; SIM_PG_URL for PostgreSQL.

    python tests/test_double_booking.py
"""
import threading
import time
from datetime import timedelta

import scratch

scratch.start("double-booking")
from fastapi import HTTPException  # noqa: E402

from backend.app.api.v1.endpoints import substitutions as S  # noqa: E402
import backend.app.main  # noqa: E402,F401  (creates tables and columns)
from backend.app.core.campus_time import campus_today  # noqa: E402
from backend.app.db.session import SessionLocal  # noqa: E402
from backend.app.models.campus import FacultyProfileModel, SubstitutionModel, TimetableEntryModel as T  # noqa: E402
from backend.app.schemas.campus import SubstitutionCreate, SubstitutionUpdate  # noqa: E402

check = scratch.Checks()
ADMIN = {"sub": "race-test", "role": "admin", "name": "Race Test"}
real_check = S.check_faculty_conflict


def slow_check(*a, **kw):
    """The real check, then a pause: the moment between "is the teacher free?" and "save it", made longer."""
    out = real_check(*a, **kw)
    time.sleep(0.4)
    return out


S.check_faculty_conflict = slow_check
db = SessionLocal()
db.query(SubstitutionModel).filter(SubstitutionModel.date > campus_today()).delete(synchronize_session=False)
db.commit()

# Two classes at the same time in different rooms, and two teachers who are free then
entries = db.query(T).filter(T.is_active.is_(True), T.faculty_id.isnot(None)).order_by(T.day_of_week, T.period_number, T.id).all()
pair = next((a, b) for a in entries for b in entries
            if a.id < b.id and (a.day_of_week, a.start_time, a.end_time) == (b.day_of_week, b.start_time, b.end_time)
            and a.classroom_id != b.classroom_id and a.section != b.section)
busy = {e.faculty_id for e in entries if e.day_of_week == pair[0].day_of_week}
free = [f.id for f in db.query(FacultyProfileModel).filter(FacultyProfileModel.is_active.is_(True)) if f.id not in busy][:2]
day = campus_today() + timedelta(days=((pair[0].day_of_week - campus_today().weekday()) % 7) or 7)


def body(e, teacher, on):
    return SubstitutionCreate(date=on, period_number=e.period_number, start_time=e.start_time, end_time=e.end_time,
                              classroom_id=e.classroom_id, section=e.section, subject_id=e.subject_id, subject_name=e.subject_name,
                              original_faculty_id=e.faculty_id, original_faculty_name=e.faculty_name or "x", replacement_faculty_id=teacher,
                              replacement_faculty_name="x", reason="Faculty On Leave", created_by="x")


def together(*jobs):
    """Run the jobs at the same moment, each on its own connection like separate requests. Returns statuses."""
    gate, out = threading.Barrier(len(jobs)), [None] * len(jobs)

    def go(i, job):
        s = SessionLocal()
        try:
            gate.wait()
            out[i] = (200, job(s).id)
        except HTTPException as e:
            out[i] = (e.status_code, e.detail)
        except Exception as e:  # noqa: BLE001
            out[i] = (500, repr(e))
        finally:
            s.close()
    ts = [threading.Thread(target=go, args=(i, j)) for i, j in enumerate(jobs)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return out


def active(**by):
    db.expire_all()
    db.rollback()
    return db.query(SubstitutionModel).filter_by(status="active", **by).count()


create = lambda e, teacher, on=day: (lambda s: S.create_substitution(body(e, teacher, on), db=s, _admin=ADMIN))  # noqa: E731

r = together(create(pair[0], free[0]), create(pair[1], free[0]))
check("same teacher, two classes, same moment: one succeeds, one is told", sorted(x[0] for x in r) == [200, 400], r)
check("... and the message says the teacher is taken", any("already assigned as substitute" in str(x[1]) for x in r), r)
check("... and the teacher is booked once", active(date=day, replacement_faculty_id=free[0]) == 1)

later = day + timedelta(days=7)
r = together(create(pair[0], free[0], later), create(pair[0], free[1], later))
check("one class, two substitutes, same moment: one succeeds, one gets a conflict", sorted(x[0] for x in r) == [200, 409], r)
check("... and the class has one substitute", active(date=later, classroom_id=pair[0].classroom_id) == 1)

third = day + timedelta(days=14)
a, b = together(create(pair[0], free[0], third), create(pair[1], free[1], third))
check("two classes, two teachers, same moment: both succeed", (a[0], b[0]) == (200, 200), (a, b))
swap = lambda sid: (lambda s: S.update_substitution(sid, SubstitutionUpdate(replacement_faculty_id=third_teacher, updated_by="x"), db=s, _admin=ADMIN))  # noqa: E731
third_teacher = next(f.id for f in db.query(FacultyProfileModel).filter(FacultyProfileModel.is_active.is_(True)) if f.id not in busy | set(free))
r = together(swap(a[1]), swap(b[1]))
check("two edits to the same new teacher, same moment: one succeeds", sorted(x[0] for x in r) == [200, 400], r)
check("... and that teacher is booked once", active(date=third, replacement_faculty_id=third_teacher) == 1)
db.close()
check.finish()
