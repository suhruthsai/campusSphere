"""Which substitution belongs to which timetable class: the one rule used by attendance, My Day and reports.

A section can be split into lab batches in the same period (batch 1 in one lab, batch 2 in another), so section
and period are not enough. A substitution covers a class when the day, the period and the ROOM match, and it is
the same section or the same absent teacher (one teacher can take several sections together in one room)."""
from datetime import date
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from backend.app.models.campus import SubstitutionModel, TimetableEntryModel


def active_on(db: Session, day: date) -> list:
    return db.query(SubstitutionModel).filter(SubstitutionModel.date == day, SubstitutionModel.status == "active").all()


def covers(sub: SubstitutionModel, entry: TimetableEntryModel) -> bool:
    return (sub.day_of_week == entry.day_of_week and sub.period_number == entry.period_number
            and sub.classroom_id == entry.classroom_id
            and (sub.section == entry.section
                 or bool(entry.faculty_id) and sub.original_faculty_id == entry.faculty_id))


def substitute_for(subs: Iterable[SubstitutionModel], entry: TimetableEntryModel) -> Optional[SubstitutionModel]:
    return next((s for s in subs if covers(s, entry)), None)
