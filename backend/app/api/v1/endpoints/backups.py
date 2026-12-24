"""Database backups: when the last ones were made (admins only). Making and restoring: backend/app/db/backup.py."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.core.security import require_admin
from backend.app.db.backup import KEEP
from backend.app.db.session import get_db
from backend.app.models.system import BackupRunModel

router = APIRouter()


@router.get("/status", summary="The latest database backups (admin only)")
def backup_status(db: Session = Depends(get_db), _admin: dict = Depends(require_admin)):
    runs = db.query(BackupRunModel).order_by(BackupRunModel.day.desc()).limit(KEEP).all()
    good = db.query(BackupRunModel).filter(BackupRunModel.status == "ok").order_by(BackupRunModel.day.desc()).first()
    kept = db.query(BackupRunModel).filter(BackupRunModel.status == "ok", BackupRunModel.file_key.isnot(None)).count()

    def show(r):
        return {"day": r.day, "status": r.status, "rows": r.rows, "size": r.size, "error": r.error,
                "finished_at": r.finished_at.isoformat() if r.finished_at else None}
    return {"last_good": show(good) if good else None, "kept": kept, "runs": [show(r) for r in runs]}
