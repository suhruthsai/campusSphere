from datetime import datetime

from sqlalchemy import BigInteger, Column, DateTime, Integer, String

from backend.app.db.session import Base


class BackupRunModel(Base):
    """One database backup. `day` is unique, so two servers (or a restart) can't both make today's."""
    __tablename__ = "backup_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    day = Column(String, nullable=False, unique=True)       # campus date, "2026-12-24"
    status = Column(String, nullable=False)                 # running | ok | failed
    attempts = Column(Integer, nullable=False, default=1)
    started_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    finished_at = Column(DateTime, nullable=True)
    file_key = Column(String, nullable=True)                # where it is stored; empty once it is old and deleted
    size = Column(BigInteger, nullable=True)
    rows = Column(Integer, nullable=True)
    error = Column(String, nullable=True)
