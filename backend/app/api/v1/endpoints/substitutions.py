"""
Temporary Faculty Substitution Management — FastAPI Router
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import date, datetime

from backend.app.db.session import get_db
from backend.app.core.security import get_current_user
from backend.app.core.roles import user_roles
from backend.app.core.realtime import broadcast_timetable
from backend.app.core.campus_time import campus_today
from backend.app.models.campus import (
    SubstitutionModel,
    SubstitutionAuditLogModel,
    TimetableEntryModel,
    FacultyProfileModel,
    ClassroomModel,
)
from backend.app.schemas.campus import (
    SubstitutionCreate,
    SubstitutionUpdate,
    SubstitutionOut,
    SubstitutionCancelRequest,
    FacultyConflictCheckRequest,
    FacultyConflictResult,
    SubstitutionAuditLogOut,
)

router = APIRouter()

DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _time_to_minutes(t: str) -> int:
    h, m = t.split(":")
    return int(h) * 60 + int(m)


def _overlaps(a_start: str, a_end: str, b_start: str, b_end: str) -> bool:
    return (
        _time_to_minutes(a_start) < _time_to_minutes(b_end)
        and _time_to_minutes(a_end) > _time_to_minutes(b_start)
    )


def _sub_to_snapshot(sub: SubstitutionModel) -> dict:
    return {
        "id": sub.id,
        "date": str(sub.date),
        "period_number": sub.period_number,
        "classroom_id": sub.classroom_id,
        "section": sub.section,
        "subject_name": sub.subject_name,
        "original_faculty_name": sub.original_faculty_name,
        "replacement_faculty_name": sub.replacement_faculty_name,
        "reason": sub.reason,
        "status": sub.status,
    }


def _broadcast(event_type: str, payload: dict):
    broadcast_timetable({"type": event_type, **payload})


def _one_at_a_time(db: Session, day: date) -> None:
    """Make everyone changing substitutions for the same date take turns, until this request commits.

    "Is this teacher free?" and "save it" are two steps. Without this, two HODs who press Assign at the same
    moment both see the teacher as free, and both save. The second one now waits here, checks after the first
    has saved, and is told the teacher is taken. Different dates never wait for each other on Postgres."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(:space, :day)"), {"space": 7301, "day": day.toordinal()})
    else:   # SQLite has one writer at a time: a write that changes nothing takes that turn now
        db.execute(text("UPDATE substitutions SET id = id WHERE 1 = 0"))


def section_department(db: Session, section: str) -> str:
    """The department a timetable section belongs to ('IT-4A' -> IT, 'Civil-3' -> CIVIL)."""
    e = db.query(TimetableEntryModel).filter(TimetableEntryModel.section == section).first()
    return (e.department if e else (section or "").split("-")[0]).strip().upper()


def _require_manager(db: Session, current: dict, section: str) -> None:
    """Admins arrange substitutions for every department; an HOD for their own department's classes."""
    if current.get("role") == "admin":
        return
    hod_of = user_roles(db, current)["hod_departments"]
    if not hod_of:
        raise HTTPException(status_code=403, detail="Only HODs and admins arrange substitutions")
    if section_department(db, section) not in hod_of:
        raise HTTPException(status_code=403, detail=f"You arrange substitutions for {', '.join(hod_of)} only")


def _scheduled_class(db: Session, p: SubstitutionCreate) -> TimetableEntryModel:
    """The timetable class being covered. The timetable, not the caller, says who teaches it, what and when."""
    rows = db.query(TimetableEntryModel).filter(
        TimetableEntryModel.is_active == True, TimetableEntryModel.day_of_week == p.date.weekday(),
        TimetableEntryModel.period_number == p.period_number, TimetableEntryModel.classroom_id == p.classroom_id,
        TimetableEntryModel.section == p.section,
    ).order_by(TimetableEntryModel.id).all()
    if not rows:
        raise HTTPException(status_code=422, detail=f"{p.section} has no class in {p.classroom_id} on "
                                                    f"{DAY_NAMES[p.date.weekday()]}, period {p.period_number}")
    return next((e for e in rows if e.faculty_id and e.faculty_id == p.original_faculty_id), rows[0])


def _replacement(db: Session, faculty_id: str) -> FacultyProfileModel:
    f = db.query(FacultyProfileModel).filter(FacultyProfileModel.id == faculty_id, FacultyProfileModel.is_active == True).first()
    if not f:
        raise HTTPException(status_code=404, detail="Replacement faculty not found or inactive")
    return f


@router.post("/check-conflict", response_model=FacultyConflictResult)
def check_faculty_conflict(
    payload: FacultyConflictCheckRequest,
    db: Session = Depends(get_db),
):
    dow = payload.date.weekday()

    if not payload.replacement_faculty_id:
        return FacultyConflictResult(has_conflict=False)

    tt_entries = db.query(TimetableEntryModel).filter(
        TimetableEntryModel.faculty_id == payload.replacement_faculty_id,
        TimetableEntryModel.day_of_week == dow,
        TimetableEntryModel.is_active == True,
    ).all()

    for entry in tt_entries:
        if _overlaps(payload.start_time, payload.end_time, entry.start_time, entry.end_time):
            return FacultyConflictResult(
                has_conflict=True,
                conflict_type="timetable",
                conflict_detail=(
                    f"Faculty is already scheduled in room {entry.classroom_id} "
                    f"({entry.section} - {entry.subject_name}) "
                    f"from {entry.start_time} to {entry.end_time} on {DAY_NAMES[dow]}s."
                ),
            )

    sub_query = db.query(SubstitutionModel).filter(
        SubstitutionModel.replacement_faculty_id == payload.replacement_faculty_id,
        SubstitutionModel.date == payload.date,
        SubstitutionModel.status == "active",
    )
    if payload.exclude_substitution_id:
        sub_query = sub_query.filter(SubstitutionModel.id != payload.exclude_substitution_id)

    for sub in sub_query.all():
        if _overlaps(payload.start_time, payload.end_time, sub.start_time, sub.end_time):
            return FacultyConflictResult(
                has_conflict=True,
                conflict_type="substitution",
                conflict_detail=(
                    f"Faculty is already assigned as substitute in room {sub.classroom_id} "
                    f"({sub.section} - {sub.subject_name}) "
                    f"from {sub.start_time} to {sub.end_time} on {sub.date}."
                ),
            )

    return FacultyConflictResult(has_conflict=False)


@router.get("/today", response_model=List[SubstitutionOut])
def get_today_substitutions(db: Session = Depends(get_db)):
    today = campus_today()   # India's date, whatever the server's time zone
    return (
        db.query(SubstitutionModel)
        .filter(SubstitutionModel.date == today, SubstitutionModel.status == "active")
        .order_by(SubstitutionModel.period_number)
        .all()
    )


@router.get("/history/audit", response_model=List[SubstitutionAuditLogOut])
def get_audit_history(
    substitution_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
):
    q = db.query(SubstitutionAuditLogModel)
    if substitution_id:
        q = q.filter(SubstitutionAuditLogModel.substitution_id == substitution_id)
    return q.order_by(SubstitutionAuditLogModel.timestamp.desc()).all()


@router.get("/", response_model=List[SubstitutionOut])
def list_substitutions(
    date_filter: Optional[date] = Query(None, alias="date"),
    classroom_id: Optional[str] = Query(None),
    section: Optional[str] = Query(None),
    original_faculty_id: Optional[str] = Query(None),
    replacement_faculty_id: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    q = db.query(SubstitutionModel)
    if date_filter:
        q = q.filter(SubstitutionModel.date == date_filter)
    if classroom_id:
        q = q.filter(SubstitutionModel.classroom_id == classroom_id)
    if section:
        q = q.filter(SubstitutionModel.section == section)
    if original_faculty_id:
        q = q.filter(SubstitutionModel.original_faculty_id == original_faculty_id)
    if replacement_faculty_id:
        q = q.filter(SubstitutionModel.replacement_faculty_id == replacement_faculty_id)
    if status:
        q = q.filter(SubstitutionModel.status == status)
    return q.order_by(SubstitutionModel.date.desc(), SubstitutionModel.period_number).all()


@router.post("/", response_model=SubstitutionOut)
def create_substitution(payload: SubstitutionCreate, db: Session = Depends(get_db), _admin: dict = Depends(get_current_user)):
    _require_manager(db, _admin, payload.section)
    payload.created_by = _admin["name"]
    if not db.query(ClassroomModel).filter(ClassroomModel.id == payload.classroom_id).first():
        raise HTTPException(status_code=404, detail="Classroom not found")
    entry = _scheduled_class(db, payload)
    payload.start_time, payload.end_time = entry.start_time, entry.end_time
    payload.subject_id, payload.subject_name = entry.subject_id, entry.subject_name
    payload.original_faculty_id, payload.original_faculty_name = entry.faculty_id, entry.faculty_name or "Not assigned"

    if payload.replacement_faculty_id:
        payload.replacement_faculty_name = _replacement(db, payload.replacement_faculty_id).name

    _one_at_a_time(db, payload.date)      # everything below sees what the others have already saved
    existing = db.query(SubstitutionModel).filter(
        SubstitutionModel.classroom_id == payload.classroom_id,
        SubstitutionModel.date == payload.date,
        SubstitutionModel.period_number == payload.period_number,
        SubstitutionModel.status == "active",
    ).first()
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"An active substitution already exists for room {payload.classroom_id} on {payload.date}, period {payload.period_number}.",
        )

    dow = payload.date.weekday()
    if payload.replacement_faculty_id:
        result = check_faculty_conflict(
            FacultyConflictCheckRequest(
                replacement_faculty_id=payload.replacement_faculty_id,
                date=payload.date,
                period_number=payload.period_number,
                start_time=payload.start_time,
                end_time=payload.end_time,
            ),
            db=db,
        )
        if result.has_conflict:
            raise HTTPException(status_code=400, detail=f"FACULTY CONFLICT: {result.conflict_detail}")

    sub = SubstitutionModel(
        date=payload.date,
        day_of_week=dow,
        period_number=payload.period_number,
        start_time=payload.start_time,
        end_time=payload.end_time,
        classroom_id=payload.classroom_id,
        section=payload.section,
        subject_id=payload.subject_id,
        subject_name=payload.subject_name,
        original_faculty_id=payload.original_faculty_id,
        original_faculty_name=payload.original_faculty_name,
        replacement_faculty_id=payload.replacement_faculty_id,
        replacement_faculty_name=payload.replacement_faculty_name,
        reason=payload.reason,
        notes=payload.notes,
        status="active",
        created_by=payload.created_by,
    )
    db.add(sub)
    db.flush()

    audit = SubstitutionAuditLogModel(
        substitution_id=sub.id,
        action="CREATED",
        snapshot=_sub_to_snapshot(sub),
        changed_by=payload.created_by,
    )
    db.add(audit)
    db.commit()
    db.refresh(sub)

    _broadcast("SUBSTITUTION_CREATED", {
        "substitution_id": sub.id,
        "classroom_id": sub.classroom_id,
        "date": str(sub.date),
        "period_number": sub.period_number,
        "replacement_faculty_name": sub.replacement_faculty_name,
        "reason": sub.reason,
    })

    return sub


@router.put("/{sub_id}", response_model=SubstitutionOut)
def update_substitution(sub_id: int, payload: SubstitutionUpdate, db: Session = Depends(get_db), _admin: dict = Depends(get_current_user)):
    payload.updated_by = _admin["name"]
    sub = db.query(SubstitutionModel).filter(SubstitutionModel.id == sub_id).first()
    if not sub:
        raise HTTPException(status_code=404, detail="Substitution not found")
    _require_manager(db, _admin, sub.section)
    _one_at_a_time(db, sub.date)
    db.refresh(sub)                       # someone may have changed it while this request waited
    if sub.status != "active":
        raise HTTPException(status_code=400, detail="Cannot edit a cancelled substitution")

    new_fac_id = payload.replacement_faculty_id or sub.replacement_faculty_id
    if new_fac_id == sub.replacement_faculty_id:
        payload.replacement_faculty_name = None if new_fac_id else payload.replacement_faculty_name   # their name isn't the caller's to change
    else:
        payload.replacement_faculty_name = _replacement(db, new_fac_id).name
        result = check_faculty_conflict(
            FacultyConflictCheckRequest(
                replacement_faculty_id=new_fac_id,
                date=sub.date,
                period_number=sub.period_number,
                start_time=sub.start_time,
                end_time=sub.end_time,
                exclude_substitution_id=sub_id,
            ),
            db=db,
        )
        if result.has_conflict:
            raise HTTPException(status_code=400, detail=f"FACULTY CONFLICT: {result.conflict_detail}")

    old_snapshot = _sub_to_snapshot(sub)

    if payload.replacement_faculty_id is not None:
        sub.replacement_faculty_id = payload.replacement_faculty_id
    if payload.replacement_faculty_name is not None:
        sub.replacement_faculty_name = payload.replacement_faculty_name
    if payload.reason is not None:
        sub.reason = payload.reason
    if payload.notes is not None:
        sub.notes = payload.notes
    sub.updated_at = datetime.utcnow()

    audit = SubstitutionAuditLogModel(
        substitution_id=sub.id,
        action="EDITED",
        snapshot={"before": old_snapshot, "after": _sub_to_snapshot(sub), "changed_by": payload.updated_by},
        changed_by=payload.updated_by,
    )
    db.add(audit)
    db.commit()
    db.refresh(sub)

    _broadcast("SUBSTITUTION_UPDATED", {
        "substitution_id": sub.id,
        "classroom_id": sub.classroom_id,
        "date": str(sub.date),
        "period_number": sub.period_number,
    })

    return sub


@router.post("/{sub_id}/cancel", response_model=SubstitutionOut)
def cancel_substitution(
    sub_id: int,
    payload: SubstitutionCancelRequest,
    db: Session = Depends(get_db),
    _admin: dict = Depends(get_current_user),
):
    payload.cancelled_by = _admin["name"]
    sub = db.query(SubstitutionModel).filter(SubstitutionModel.id == sub_id).first()
    if not sub:
        raise HTTPException(status_code=404, detail="Substitution not found")
    _require_manager(db, _admin, sub.section)
    if sub.status == "cancelled":
        raise HTTPException(status_code=400, detail="Substitution is already cancelled")

    sub.status = "cancelled"
    sub.cancelled_by = payload.cancelled_by
    sub.cancelled_at = datetime.utcnow()

    audit = SubstitutionAuditLogModel(
        substitution_id=sub.id,
        action="CANCELLED",
        snapshot={**_sub_to_snapshot(sub), "cancelled_by": payload.cancelled_by},
        changed_by=payload.cancelled_by,
    )
    db.add(audit)
    db.commit()
    db.refresh(sub)

    _broadcast("SUBSTITUTION_CANCELLED", {
        "substitution_id": sub.id,
        "classroom_id": sub.classroom_id,
        "date": str(sub.date),
        "period_number": sub.period_number,
    })

    return sub


@router.get("/{sub_id}", response_model=SubstitutionOut)
def get_substitution(sub_id: int, db: Session = Depends(get_db)):
    sub = db.query(SubstitutionModel).filter(SubstitutionModel.id == sub_id).first()
    if not sub:
        raise HTTPException(status_code=404, detail="Substitution not found")
    return sub
