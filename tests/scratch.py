"""A throwaway copy of the database for in-process tests: SQLite by default, or a PostgreSQL clone when
SIM_PG_URL=postgresql://.../template_db is set (the live site runs on PostgreSQL). Import and call start() before
anything from backend.app."""
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def start(name: str, **extra) -> Path:
    """Copy the database, point the app at the copy and at an empty uploads folder. Returns the temp folder."""
    sys.path.insert(0, str(ROOT))
    sys.stdout.reconfigure(encoding="utf-8")
    tmp = Path(tempfile.mkdtemp(prefix=f"{name}-"))
    pg = os.environ.get("SIM_PG_URL")
    if pg:
        from sqlalchemy import create_engine, text
        base, template = pg.replace("postgresql://", "postgresql+psycopg2://", 1).rsplit("/", 1)
        db = f"{name.replace('-', '_')}_{os.getpid()}"
        with create_engine(f"{base}/postgres", isolation_level="AUTOCOMMIT").connect() as cx:
            cx.execute(text(f'CREATE DATABASE {db} TEMPLATE "{template}"'))
        url = f"{base}/{db}"
    else:
        a, b = sqlite3.connect(ROOT / "campussphere.db"), sqlite3.connect(tmp / "s.db")
        a.backup(b)
        a.close()
        b.close()
        url = f"sqlite:///{(tmp / 's.db').as_posix()}"
    os.environ.update({"DATABASE_URL": url, "PRIVATE_UPLOADS_DIR": str(tmp / "up"), "STORAGE_BACKEND": "local",
                       "PAYMENT_MODE": "test", "OBE_AUTOMATION": "0", "BACKGROUND_CRAWLS": "false",
                       "WARM_UTILIZATION_MODEL": "false", "BACKUP_DAILY": "false", "ENVIRONMENT": "development",
                       "SECRET_KEY": "scratch-test-key", **extra})
    os.chdir(ROOT)
    return tmp


class Checks:
    def __init__(self):
        self.failed, self.n = [], 0

    def __call__(self, name, ok, info=""):
        self.n += 1
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{str(info)[:300]}]"))
        if not ok:
            self.failed.append(name)

    def finish(self):
        print(f"\n{len(self.failed)} failure(s)" if self.failed else f"\nAll {self.n} checks passed")
        sys.exit(1 if self.failed else 0)
