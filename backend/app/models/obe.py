# Outcome-based education (NBA criteria 2, 3, 7; NAAC 2.6): each programme's PEOs, POs and PSOs; each course
# offering's COs and CO-PO/PSO mapping; assessments with per-question CO tags; course-exit surveys; the attainment
# rules; and the actions taken when a PO falls short.
#
# Marks: a marks sheet is read when it is imported, and only each question's totals are kept (students who attempted
# it, how many reached the target, the average). CampusSphere never stores an individual student's marks.
from datetime import datetime

from sqlalchemy import JSON, Column, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint

from backend.app.db.session import Base


class ObeOutcomeModel(Base):
    """A programme's PEO, PO or PSO."""
    __tablename__ = "obe_outcomes"

    id        = Column(Integer, primary_key=True, autoincrement=True)
    programme = Column(String, nullable=False, index=True)        # "IT"
    kind      = Column(String, nullable=False)                    # PEO | PO | PSO
    code      = Column(String, nullable=False)                    # "PO1", "PSO2", "PEO3"
    title     = Column(String, nullable=True)                     # "Engineering knowledge"
    text      = Column(Text, nullable=False)
    ord       = Column(Integer, nullable=False, default=0)
    pilot_run = Column(String, nullable=True, index=True)

    __table_args__ = (UniqueConstraint("programme", "code", name="uq_obe_outcome"),)


class ObeCourseModel(Base):
    """One offering of a course: a subject in an academic year, with its course coordinator."""
    __tablename__ = "obe_courses"

    id            = Column(Integer, primary_key=True, autoincrement=True)
    programme     = Column(String, nullable=False, index=True)
    code          = Column(String, nullable=False)                # subject code, "U21PC501IT"
    name          = Column(String, nullable=False)
    semester      = Column(Integer, nullable=True)
    year          = Column(String, nullable=False, index=True)    # academic year offered, "2025-26"
    kind          = Column(String, nullable=False, default="theory")   # theory | lab | project
    credits       = Column(Float, nullable=True)
    coordinator   = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    students      = Column(Integer, nullable=True)                # registered students
    sdgs          = Column(String, nullable=True)                 # UN SDGs the course addresses: "4,9" (NBA SAR 2025)
    cep           = Column(String, nullable=True)                 # complex-problem attributes it exercises: "WP1,WP3"
    pilot_run     = Column(String, nullable=True, index=True)

    __table_args__ = (UniqueConstraint("programme", "code", "year", name="uq_obe_course"),)


class ObeCOModel(Base):
    __tablename__ = "obe_cos"

    id        = Column(Integer, primary_key=True, autoincrement=True)
    course_id = Column(Integer, ForeignKey("obe_courses.id", ondelete="CASCADE"), nullable=False, index=True)
    code      = Column(String, nullable=False)                    # "CO1"
    text      = Column(Text, nullable=False)
    bloom     = Column(String, nullable=True)                     # K1 Remember ... K6 Create

    __table_args__ = (UniqueConstraint("course_id", "code", name="uq_obe_co"),)


class ObeMappingModel(Base):
    """How strongly a CO addresses a PO / PSO: 1 low, 2 medium, 3 high."""
    __tablename__ = "obe_mapping"

    id        = Column(Integer, primary_key=True, autoincrement=True)
    course_id = Column(Integer, ForeignKey("obe_courses.id", ondelete="CASCADE"), nullable=False, index=True)
    co_code   = Column(String, nullable=False)
    outcome   = Column(String, nullable=False)                    # "PO3", "PSO1"
    strength  = Column(Integer, nullable=False)

    __table_args__ = (UniqueConstraint("course_id", "co_code", "outcome", name="uq_obe_mapping"),)


class ObeAssessmentModel(Base):
    __tablename__ = "obe_assessments"

    id          = Column(Integer, primary_key=True, autoincrement=True)
    course_id   = Column(Integer, ForeignKey("obe_courses.id", ondelete="CASCADE"), nullable=False, index=True)
    name        = Column(String, nullable=False)                  # "CIE-1", "Assignment 1", "SEE"
    kind        = Column(String, nullable=False, default="internal")   # internal (CIE) | external (SEE)
    held_on     = Column(Date, nullable=True)
    students    = Column(Integer, nullable=False, default=0)      # rows in the imported sheet
    source      = Column(String, nullable=True)                   # file name imported
    imported_by = Column(String, nullable=True)
    imported_at = Column(DateTime, default=datetime.utcnow)
    pilot_run   = Column(String, nullable=True, index=True)


class ObeQuestionModel(Base):
    """One question's totals (never per-student marks)."""
    __tablename__ = "obe_questions"

    id            = Column(Integer, primary_key=True, autoincrement=True)
    assessment_id = Column(Integer, ForeignKey("obe_assessments.id", ondelete="CASCADE"), nullable=False, index=True)
    label         = Column(String, nullable=False)                # "Q1a"
    co_code       = Column(String, nullable=False)
    max_marks     = Column(Float, nullable=False)
    attempted     = Column(Integer, nullable=False, default=0)
    reached       = Column(Integer, nullable=False, default=0)    # scored at least the target % of max_marks
    mean          = Column(Float, nullable=True)
    bloom         = Column(String, nullable=True)                 # K1 Remember ... K6 Create (optional row of the sheet)


class ObeSurveyModel(Base):
    """Course-exit survey (indirect attainment): students rate each CO 1-5."""
    __tablename__ = "obe_surveys"

    id        = Column(Integer, primary_key=True, autoincrement=True)
    course_id = Column(Integer, ForeignKey("obe_courses.id", ondelete="CASCADE"), nullable=False, index=True)
    co_code   = Column(String, nullable=False)
    responses = Column(Integer, nullable=False, default=0)
    mean      = Column(Float, nullable=True)                      # 1-5

    __table_args__ = (UniqueConstraint("course_id", "co_code", name="uq_obe_survey"),)


class ObePoSurveyModel(Base):
    """Indirect PO / PSO attainment: programme exit, alumni and employer surveys rate each outcome 1-5."""
    __tablename__ = "obe_po_surveys"

    id        = Column(Integer, primary_key=True, autoincrement=True)
    programme = Column(String, nullable=False, index=True)
    year      = Column(String, nullable=False)                    # the academic year the survey is counted in
    outcome   = Column(String, nullable=False)                    # "PO3", "PSO1"
    source    = Column(String, nullable=False)                    # exit | alumni | employer
    responses = Column(Integer, nullable=False, default=0)
    mean      = Column(Float, nullable=True)                      # 1-5
    pilot_run = Column(String, nullable=True, index=True)

    __table_args__ = (UniqueConstraint("programme", "year", "outcome", "source", name="uq_obe_po_survey"),)


class ObeSettingsModel(Base):
    """The programme's attainment rules (the DAB / PAC decides them; NBA asks that they be stated)."""
    __tablename__ = "obe_settings"

    programme      = Column(String, primary_key=True)
    target_pct     = Column(Float, nullable=False, default=60)    # a student 'reaches' a question at this % of its marks
    level1_pct     = Column(Float, nullable=False, default=50)    # share of students reaching it -> level 1 / 2 / 3
    level2_pct     = Column(Float, nullable=False, default=60)
    level3_pct     = Column(Float, nullable=False, default=70)
    internal_weight = Column(Float, nullable=False, default=0.4)  # CIE share of direct attainment (SEE: the rest)
    direct_weight  = Column(Float, nullable=False, default=0.8)   # direct share of CO attainment (survey: the rest)
    po_target      = Column(Float, nullable=False, default=2.0)   # PO / PSO attainment target (on the 0-3 scale)
    po_direct_weight = Column(Float, nullable=True, default=0.8)  # PO: direct (from COs) share; surveys the rest
    updated_by     = Column(String, nullable=True)
    updated_at     = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ObeActionModel(Base):
    """Closing the loop (NBA 7.1): what was done about a PO / PSO below target, and what happened next year."""
    __tablename__ = "obe_actions"

    id          = Column(Integer, primary_key=True, autoincrement=True)
    programme   = Column(String, nullable=False, index=True)
    year        = Column(String, nullable=False)                  # the year whose attainment fell short
    outcome     = Column(String, nullable=False)                  # "PO5"
    attained    = Column(Float, nullable=True)
    target      = Column(Float, nullable=True)
    observation = Column(Text, nullable=False)
    action      = Column(Text, nullable=False)
    responsible = Column(String, nullable=True)
    due         = Column(Date, nullable=True)
    status      = Column(String, nullable=False, default="planned")   # planned | in_progress | done
    result      = Column(Text, nullable=True)                     # the effect seen the next year
    created_by  = Column(String, nullable=True)
    created_at  = Column(DateTime, default=datetime.utcnow)
    pilot_run   = Column(String, nullable=True, index=True)


# ── Zero-entry automation ────────────────────────────────────────────────────────
class ObeSyllabusCourseModel(Base):
    """A course as written in an official syllabus (the college's syllabus PDFs): its COs and content, indexed once."""
    __tablename__ = "obe_syllabus_courses"

    id        = Column(Integer, primary_key=True, autoincrement=True)
    code      = Column(String, nullable=False, unique=True, index=True)   # "U25PC301IT"
    title     = Column(String, nullable=True)
    cos       = Column(JSON, nullable=False, default=list)              # ["Explain ...", ...] as printed
    content   = Column(Text, nullable=True)                             # units / topics (trimmed)
    source    = Column(String, nullable=True)                           # the syllabus document's title
    indexed_at = Column(DateTime, default=datetime.utcnow)


class ObeDraftModel(Base):
    """A course's set-up drafted by CampusSphere (COs with Bloom levels, CO-PO / PSO mapping, SDGs, complex-problem
    attributes). The course coordinator approves it in one click; unreviewed drafts apply themselves after the
    programme's review window and say so."""
    __tablename__ = "obe_drafts"

    id         = Column(Integer, primary_key=True, autoincrement=True)
    course_id  = Column(Integer, ForeignKey("obe_courses.id", ondelete="CASCADE"), nullable=False, index=True)
    kind       = Column(String, nullable=False, default="setup")
    payload    = Column(JSON, nullable=False)
    source     = Column(String, nullable=False)                          # syllabus | ai | rules (joined with +)
    status     = Column(String, nullable=False, default="pending")       # pending | approved | auto_applied | rejected | superseded
    due_at     = Column(DateTime, nullable=True)                         # applied automatically after this, if still pending
    note       = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    decided_by = Column(String, nullable=True)
    decided_at = Column(DateTime, nullable=True)


class ObePaperModel(Base):
    """A question paper read by CampusSphere: each question's text, marks, CO and Bloom level (tagged automatically).
    Marks sheets for this assessment then need only roll numbers and marks."""
    __tablename__ = "obe_papers"

    id         = Column(Integer, primary_key=True, autoincrement=True)
    course_id  = Column(Integer, ForeignKey("obe_courses.id", ondelete="CASCADE"), nullable=False, index=True)
    name       = Column(String, nullable=False)                          # "CIE-1", "SEE"
    kind       = Column(String, nullable=False, default="internal")
    questions  = Column(JSON, nullable=False)                            # [{"label", "text", "max", "co", "bloom"}]
    source     = Column(String, nullable=True)                           # file name
    tagged_by  = Column(String, nullable=True)                           # ai | rules
    status     = Column(String, nullable=False, default="tagged")        # tagged | approved
    created_by = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("course_id", "name", name="uq_obe_paper"),)


class ObeAutomationModel(Base):
    """Settings and state of the OBE automation engine, as key -> JSON value."""
    __tablename__ = "obe_automation"

    key        = Column(String, primary_key=True)
    value      = Column(JSON, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
