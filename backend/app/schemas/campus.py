from pydantic import BaseModel, Field, EmailStr
from typing import List, Optional, Any, Literal
from datetime import date, datetime

# --- Auth & User ---
class Token(BaseModel):
    """A finished sign-in, or (second_step) a right password still waiting for the authenticator-app code."""
    access_token: Optional[str] = None      # left out for the website, whose token goes in an HttpOnly cookie
    token_type: str = "bearer"
    second_step: bool = False
    login_ticket: Optional[str] = None      # proves the password step for five minutes; signs nobody in by itself

class UserLogin(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)   # an email, or a student's roll number
    password: str

class UserCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=72)  # bcrypt only uses the first 72 bytes
    role: Literal["student", "faculty", "staff", "admin"] = "student"
    department: str = Field("CSE", max_length=50)

class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=8, max_length=72)

class UserOut(BaseModel):
    id: str
    name: str
    email: EmailStr
    role: str
    department: str
    status: str
    must_change_password: Optional[bool] = False
    totp_enabled: Optional[bool] = False    # the second login step is on
    joined_at: Optional[str] = None
    last_active: Optional[str] = None

    class Config:
        from_attributes = True

# --- Building ---
class BuildingOut(BaseModel):
    id: str
    name: str
    type: str
    x: float
    z: float
    height: float
    floors: int
    color: str
    occupancy: int
    health: str
    capacity: int
    departments: Optional[list] = None

    class Config:
        from_attributes = True

# --- Classroom ---
class ClassroomCreate(BaseModel):
    id: str
    name: str
    building: Optional[str] = None
    floor: int = 1
    capacity: int = 60
    equipment: List[str] = []
    status: str = "available"
    type: str = "Lecture Hall"
    location_type: str = "CLASSROOM"

class ClassroomUpdate(BaseModel):
    name: Optional[str] = None
    building: Optional[str] = None
    floor: Optional[int] = None
    capacity: Optional[int] = None
    equipment: Optional[List[str]] = None
    status: Optional[str] = None
    type: Optional[str] = None
    location_type: Optional[str] = None

class ClassroomOut(BaseModel):
    id: str
    name: str
    building: Optional[str] = None
    floor: int
    capacity: int
    equipment: Optional[List[Any]] = Field(default_factory=list)
    occupancy: Optional[int] = 0
    status: Optional[str] = "FREE"
    type: str
    location_type: Optional[str] = "CLASSROOM"

    class Config:
        from_attributes = True

# --- Subject ---
class SubjectCreate(BaseModel):
    id: str
    name: str
    code: str
    department: str = "IT"
    semester: Optional[int] = None
    credits: Optional[int] = None
    subject_type: str = "theory"

class SubjectOut(BaseModel):
    id: str
    name: str
    code: str
    department: str
    semester: Optional[int] = None
    credits: Optional[int] = None
    subject_type: str

    class Config:
        from_attributes = True

# --- Faculty Profile ---
class FacultyProfileCreate(BaseModel):
    id: str
    name: str
    department: str = "IT"
    designation: Optional[str] = None
    email: Optional[str] = None
    specialization: Optional[str] = None

class FacultyProfileOut(BaseModel):
    id: str
    name: str
    department: str
    designation: Optional[str] = None
    email: Optional[str] = None
    specialization: Optional[str] = None
    is_active: bool

    class Config:
        from_attributes = True

# --- Timetable Entry ---
class TimetableEntryCreate(BaseModel):
    day_of_week: int
    period_number: int
    start_time: str
    end_time: str
    classroom_id: str
    subject_id: Optional[str] = None
    subject_name: str
    faculty_id: Optional[str] = None
    faculty_name: str
    department: str = "IT"
    academic_year: str = "2026-2027"
    section: str
    semester: int = 7
    batch: Optional[str] = None
    effective_from: Optional[date] = None
    effective_until: Optional[date] = None

class TimetableEntryUpdate(BaseModel):
    day_of_week: Optional[int] = None
    period_number: Optional[int] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    classroom_id: Optional[str] = None
    subject_id: Optional[str] = None
    subject_name: Optional[str] = None
    faculty_id: Optional[str] = None
    faculty_name: Optional[str] = None
    department: Optional[str] = None
    academic_year: Optional[str] = None
    section: Optional[str] = None
    semester: Optional[int] = None
    batch: Optional[str] = None
    effective_from: Optional[date] = None
    effective_until: Optional[date] = None
    is_active: Optional[bool] = None

class TimetableEntryOut(BaseModel):
    id: int
    day_of_week: int
    period_number: int
    start_time: str
    end_time: str
    classroom_id: str
    subject_id: Optional[str] = None
    subject_name: str
    faculty_id: Optional[str] = None
    faculty_name: str
    department: str
    academic_year: str
    section: str
    semester: int
    batch: Optional[str] = None
    is_active: bool

    class Config:
        from_attributes = True

# --- Runtime State ---
class CurrentClassResponse(BaseModel):
    classroom_id: str
    classroom_name: str
    building: Optional[str] = None
    floor: int
    status: str
    day_name: Optional[str] = None
    current_entry: Optional[TimetableEntryOut] = None
    next_entry: Optional[TimetableEntryOut] = None
    is_substitution: bool = False
    substitution_reason: Optional[str] = None
    substitution_original_faculty: Optional[str] = None

class ConflictItem(BaseModel):
    conflict_type: str
    description: str
    entries: List[TimetableEntryOut]

class ConflictReport(BaseModel):
    total_conflicts: int
    conflicts: List[ConflictItem]

class TimetableOverrideCreate(BaseModel):
    start_date: date
    end_date: date
    classroom_id: str
    period_number: int
    new_faculty_id: Optional[str] = None
    new_faculty_name: str
    new_subject_name: Optional[str] = None
    reason: str
    created_by: str

class TimetableOverrideOut(TimetableOverrideCreate):
    id: int
    created_at: datetime

    class Config:
        from_attributes = True

class TimetableAuditLogOut(BaseModel):
    id: int
    action: str
    details: dict
    user: str
    timestamp: datetime

    class Config:
        from_attributes = True


# ─── Substitution / Temporary Faculty Management ─────────────────────────────

SUBSTITUTION_REASONS = [
    "Faculty Absent",
    "Faculty On Leave",
    "Faculty Unavailable",
    "Emergency",
    "Faculty Substitution",
    "Administrative Change",
    "Other",
]

class SubstitutionCreate(BaseModel):
    date: date
    period_number: int
    start_time: str
    end_time: str
    classroom_id: str
    section: str
    subject_id: Optional[str] = None
    subject_name: str
    original_faculty_id: Optional[str] = None
    original_faculty_name: str
    replacement_faculty_id: Optional[str] = None
    replacement_faculty_name: str
    reason: str = "Faculty Absent"
    notes: Optional[str] = None
    created_by: str

class SubstitutionUpdate(BaseModel):
    replacement_faculty_id: Optional[str] = None
    replacement_faculty_name: Optional[str] = None
    reason: Optional[str] = None
    notes: Optional[str] = None
    updated_by: str

class SubstitutionOut(BaseModel):
    id: int
    date: date
    day_of_week: int
    period_number: int
    start_time: str
    end_time: str
    classroom_id: str
    section: str
    subject_id: Optional[str] = None
    subject_name: str
    original_faculty_id: Optional[str] = None
    original_faculty_name: str
    replacement_faculty_id: Optional[str] = None
    replacement_faculty_name: str
    reason: str
    notes: Optional[str] = None
    status: str
    created_by: str
    created_at: datetime
    updated_at: Optional[datetime] = None
    cancelled_by: Optional[str] = None
    cancelled_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class SubstitutionCancelRequest(BaseModel):
    cancelled_by: str

class FacultyConflictCheckRequest(BaseModel):
    replacement_faculty_id: str
    date: date
    period_number: int
    start_time: str
    end_time: str
    exclude_substitution_id: Optional[int] = None  # when editing

class FacultyConflictResult(BaseModel):
    has_conflict: bool
    conflict_type: Optional[str] = None   # "timetable" | "substitution"
    conflict_detail: Optional[str] = None  # human-readable description

class SubstitutionAuditLogOut(BaseModel):
    id: int
    substitution_id: Optional[int] = None
    action: str
    snapshot: dict
    changed_by: str
    timestamp: datetime

    class Config:
        from_attributes = True

