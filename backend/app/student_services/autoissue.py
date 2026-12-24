# Automatic certificates: checks a bonafide or NOC request against college records, then picks its route.
#   instant  every check passed on an everyday bonafide: issued at once, no approver
#   one      low risk (or automatic issue is switched off): the HOD only
#   full     higher risk, or a check failed: Mentor -> HOD -> Principal
# A failed check never rejects a student: it sends the request to people, with the reason.
import re
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from backend.app.core.campus_time import campus_today
from backend.app.models.admissions import AdmissionModel
from backend.app.models.campus import UserModel
from backend.app.models.leaving import ExitModel
from backend.app.models.services import DocumentRequestModel, RosterEntryModel, ServiceSettingModel, StudentProfileModel
from backend.app.student_services.catalog import AUTO_DOCS, NOC_DATED_PURPOSES, NOC_ONE_APPROVAL, OTHER, ROUTES
from backend.app.student_services.workflow import academic_year

SHORT_EVENT_DAYS = 3       # a hackathon or competition up to this long needs only the HOD
MAX_NOC_DAYS = 366
RULE_KEY = "auto_issue"


# ── The on/off switch ──────────────────────────────────────────────────────────
def rule(db: Session) -> dict:
    """Off until the Principal or an admin switches it on: certificates name the person who did."""
    row = db.get(ServiceSettingModel, RULE_KEY)
    return {"enabled": False, "by_name": None, "by_role": None, "at": None, "history": [], **((row.value if row else None) or {})}


def set_rule(db: Session, enabled: bool, current: dict, role_label: str) -> dict:
    old = rule(db)
    entry = {"enabled": enabled, "by_id": current["sub"], "by_name": current["name"], "by_role": role_label,
             "at": datetime.utcnow().isoformat()}
    row = db.get(ServiceSettingModel, RULE_KEY)
    if not row:
        row = ServiceSettingModel(key=RULE_KEY)
        db.add(row)
    row.value = {**entry, "history": ([entry] + old["history"])[:20]}
    db.flush()
    return rule(db)


# ── Checks ─────────────────────────────────────────────────────────────────────
def _name(s) -> str:
    return re.sub(r"[^a-z]", "", (s or "").lower())


def _roll_list(db: Session, user: UserModel, profile: StudentProfileModel):
    roll = profile.roll_no or user.roll_no
    entry = db.get(RosterEntryModel, roll) if roll else None
    if not entry:
        return entry, "Roll number isn't on the college roll list"
    if entry.department.upper() != (profile.department or "").upper() or entry.year != profile.year or (
            entry.section and entry.section.upper() != (profile.section or "").upper()):
        return entry, "Branch, year or section doesn't match the college roll list"
    if _name(entry.name) != _name(user.name):
        return entry, "Account name is different from the college roll list"
    return entry, None


def _already_issued(db: Session, user: UserModel, doc_type: str, purpose: str, details: dict):
    rows = db.query(DocumentRequestModel).filter(
        DocumentRequestModel.student_id == user.id, DocumentRequestModel.doc_type == doc_type,
        DocumentRequestModel.purpose == purpose, DocumentRequestModel.status == "approved",
        DocumentRequestModel.pilot_run.is_(None)).order_by(DocumentRequestModel.issued_at.desc()).all()
    return next((r for r in rows if (r.student or {}).get("academic_year") == academic_year()
                 and (doc_type != "noc" or (r.details or {}) == details)), None)


def just_issued(db: Session, user: UserModel, doc_type: str, purpose: str, details: dict):
    """The same certificate issued in the last ten minutes: a double click, not a new request."""
    r = _already_issued(db, user, doc_type, purpose, details)
    return r if r and (r.details or {}) == details and r.issued_at and datetime.utcnow() - r.issued_at < timedelta(minutes=10) else None


def _dates_problem(details: dict):
    start, end = date.fromisoformat(details["from_date"]), date.fromisoformat(details["to_date"])
    if start < campus_today():
        return "The start date has already passed"
    if (end - start).days > MAX_NOC_DAYS:
        return "The dates cover more than a year"
    return None


def _attendance(db: Session, entry: RosterEntryModel):
    """(problem or None, what the record says)"""
    from backend.app.api.v1.endpoints.attendance import student_report

    report = student_report(db, entry.roll_no, entry)
    pct, target = report["overall"]["pct"], report["rules"]["target_pct"]
    if pct is None:
        return "No attendance is recorded this semester", None
    return (f"Attendance is {pct}%, below {target}%" if pct < target else None), f"Attendance {pct}%"


def parent_confirmed(db: Session, user: UserModel, profile: StudentProfileModel) -> bool:
    """Whether a college record (not just the student) gives this parent's name."""
    typed = _name(profile.parent_name)
    entry = db.get(RosterEntryModel, profile.roll_no or user.roll_no or "")
    adm = db.query(AdmissionModel).filter(AdmissionModel.user_id == user.id, AdmissionModel.status == "enrolled").first()
    return bool(typed) and typed in {_name(entry.father_name) if entry else "", _name(adm.father_name) if adm else ""}


# ── The decision ───────────────────────────────────────────────────────────────
def decide(db: Session, user: UserModel, profile: StudentProfileModel, doc_type: str, purpose: str, details: dict, fee: int = 0) -> dict:
    """{route, roles, why, checks: [{label, ok, note}], rule}; only for AUTO_DOCS."""
    assert doc_type in AUTO_DOCS
    checks = []

    def add(label, problem, note=None):
        checks.append({"label": label, "ok": not problem, "note": problem or note})

    entry, problem = _roll_list(db, user, profile)
    add("On the college roll list", problem)
    leaving = db.query(ExitModel.id).filter(ExitModel.user_id == user.id).first()
    add("Still studying here", "Leaving the college has been started" if leaving else None)
    issued = _already_issued(db, user, doc_type, purpose, details)
    add("Not issued already", f"Already issued this year ({issued.ref_no})" if issued else None)
    dated = doc_type == "noc" and purpose in NOC_DATED_PURPOSES
    if dated:
        add("Dates are sensible", _dates_problem(details))
    if doc_type == "noc":
        if entry:
            problem, note = _attendance(db, entry)
        else:
            problem, note = "Attendance can't be checked without the roll list", None
        add("Attendance is high enough", problem, note)

    r = rule(db)
    short = dated and purpose == "Hackathon / competition" and (
        date.fromisoformat(details["to_date"]) - date.fromisoformat(details["from_date"])).days < SHORT_EVENT_DAYS
    if not all(c["ok"] for c in checks):
        route, why = "full", "One of the checks needs a person to look at it."
    elif purpose == OTHER:
        route, why = "full", "An unusual purpose is always read by a person."
    elif doc_type == "bonafide":
        if fee:
            route, why = "one", "This certificate has a fee, so the HOD confirms it."
        elif r["enabled"]:
            route, why = "instant", "Every check passed, so it is issued straight away."
        else:
            route, why = "one", "Every check passed. Automatic issue is switched off, so the HOD confirms it."
    elif purpose in NOC_ONE_APPROVAL or short:
        route, why = "one", "Every check passed, so only the HOD needs to approve."
    else:
        route, why = "full", "This kind of NOC takes the student away from class, so it gets the full check."
    return {"route": route, "roles": ROUTES[route], "why": why, "checks": checks,
            "rule": {k: r[k] for k in ("by_name", "by_role", "at")} if route == "instant" else None}
