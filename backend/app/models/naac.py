# NAAC autopilot (phase 2): the AQAR register (one Annual Quality Assurance Report per academic year, from draft to
# published on the website) and the figures the college filed on other national portals (AISHE, NIRF, AICTE), which
# NAAC's "One Nation One Data" cross-checks against the accreditation data.
from datetime import datetime

from sqlalchemy import Column, Date, DateTime, Float, Integer, String, Text, UniqueConstraint

from backend.app.db.session import Base


class AqarModel(Base):
    __tablename__ = "aqar_reports"

    id           = Column(Integer, primary_key=True, autoincrement=True)
    year         = Column(String, nullable=False, unique=True)     # the academic year reported, "2025-26"
    status       = Column(String, nullable=False, default="draft") # draft | approved (by the IQAC) | submitted | published
    approved_on  = Column(Date, nullable=True)                     # IQAC meeting that approved it
    submitted_on = Column(Date, nullable=True)                     # filed on the NAAC portal
    published_url = Column(String, nullable=True)                  # where it is on the college website
    notes        = Column(Text, nullable=True)
    updated_by   = Column(String, nullable=True)
    updated_at   = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ExternalFilingModel(Base):
    """One figure as filed on a national portal for a year (typed from the filed return, with where it came from)."""
    __tablename__ = "external_filings"

    id         = Column(Integer, primary_key=True, autoincrement=True)
    portal     = Column(String, nullable=False)                    # aishe | nirf | aicte
    year       = Column(String, nullable=False)                    # academic year the figure is for
    field      = Column(String, nullable=False)                    # students_enrolled, teachers_fulltime, ...
    value      = Column(Float, nullable=False)
    source     = Column(String, nullable=True)                     # link or reference to the filed return
    entered_by = Column(String, nullable=True)
    entered_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    pilot_run  = Column(String, nullable=True, index=True)

    __table_args__ = (UniqueConstraint("portal", "year", "field", name="uq_external_filing"),)
