"""Backups: every row comes back exactly, nobody can read or quietly change one, one a day, the newest 7 are kept; and
the sample-data command removes only marked rows. In-process on a throwaway copy; SIM_PG_URL for PostgreSQL.

    python tests/test_backup.py
"""
import io
import os
import sqlite3
import threading
from datetime import datetime, timedelta

import scratch

tmp = scratch.start("backup", BACKUP_KEY="scratch-backup-key")
from sqlalchemy import create_engine, func, select, text  # noqa: E402

import backend.app.main as main  # noqa: E402
from backend.app.core import storage  # noqa: E402
from backend.app.core.security import create_access_token  # noqa: E402
from backend.app.db import backup as B, remove_sample_data as R  # noqa: E402
from backend.app.db.session import SessionLocal, engine  # noqa: E402
from backend.app.models.campus import UserModel  # noqa: E402
from backend.app.models.system import BackupRunModel as Run  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

check = scratch.Checks()
PG = engine.dialect.name == "postgresql"


def contents(eng):
    """Every row of every table, as the app reads it."""
    with eng.connect() as c:
        return {t.name: [tuple(map(repr, r)) for r in c.execute(select(t).order_by(*t.primary_key.columns))] for t in B._tables()}


# ── Make, look inside, restore ──
made = B.make_backup()
blob = storage.read_bytes(made["file_key"])
before = contents(engine)
check("a backup has every row", made["rows"] == sum(map(len, before.values())) > 50000, made)
print(f"     ({made['rows']:,} rows, {made['size'] / 1e6:.1f} MB)")
some = [u.email for u in SessionLocal().query(UserModel).limit(200)]
check("names and emails can't be read in the file", not any(e.encode() in blob for e in some) and b"users" not in blob)


def refused(data, key=None):
    try:
        B.count_rows(io.BytesIO(data), key)
        return False
    except B.BadBackup:
        return True


mid = len(blob) // 2
check("the wrong key can't open it", refused(blob, "another-key"))
check("one changed byte is noticed", refused(blob[:mid] + bytes([blob[mid] ^ 1]) + blob[mid + 1:]))
check("a cut-short file is noticed", refused(blob[:mid]) and refused(blob[:-1]))
check("... also when cut exactly between two blocks", refused(blob[:21 + 4 + B.BLOCK + 16]))
check("some other file is refused", refused(b"hello" * 100))


def new_db(name):
    if not PG:
        return f"sqlite:///{(tmp / name).as_posix()}.db"
    base, db = os.environ["DATABASE_URL"].rsplit("/", 1)
    with create_engine(f"{base}/postgres", isolation_level="AUTOCOMMIT").connect() as cx:
        cx.execute(text(f"CREATE DATABASE {db}_{name}"))
    return f"{base}/{db}_{name}"


url = new_db("restored")
B.restore(io.BytesIO(blob), url)
copy = create_engine(B.normalize_url(url))
after = contents(copy)
wrong = [t for t in before if before[t] != after[t]]
check(f"restoring gives back all {len(before)} tables exactly", not wrong, wrong[:5])
with copy.begin() as c:
    top = c.execute(text("SELECT max(id) FROM sign_in_events")).scalar()
    uid = c.execute(text("SELECT min(id) FROM users")).scalar()
    from backend.app.models.campus import SignInEventModel
    new = c.execute(SignInEventModel.__table__.insert().values(user_id=uid)).inserted_primary_key[0]
check("new rows continue after the restored ones", new == top + 1, (new, top))
try:
    B.restore(io.BytesIO(blob), url)
    over = "restored over data"
except SystemExit as e:
    over = str(e)
check("it never restores over a database with data", "already has data" in over, over)
empty = new_db("untouched")
try:
    B.restore(io.BytesIO(blob[:-1]), empty)
except B.BadBackup:
    pass
from sqlalchemy import inspect  # noqa: E402
check("a damaged backup writes nothing at all", inspect(create_engine(B.normalize_url(empty))).get_table_names() == [])
copy.dispose()

# ── Once a day ──
real, calls = B.make_backup, []
B.make_backup = lambda: calls.append(1) or storage.save_bytes(f"backups/fake-{len(calls)}.csbk", b"x", "") or {"file_key": f"backups/fake-{len(calls)}.csbk", "size": 1, "rows": 1}
db = SessionLocal()
db.query(Run).delete()
db.commit()
got = []
ts = [threading.Thread(target=lambda: got.append(B.run_daily())) for _ in range(4)]
[t.start() for t in ts]
[t.join() for t in ts]
check("four servers at once make one backup", len(calls) == 1 and sorted(map(str, got)) == ["None"] * 3 + ["ok"], (calls, got))
check("a restart the same day makes no second one", B.run_daily() is None)
fake = B.make_backup


def broken():
    raise OSError("storage is down")


today = db.query(Run).one()
today.status, today.attempts = "failed", 1
db.commit()
B.make_backup = broken
check("a failure is recorded, not hidden", B.run_daily() == "failed" and "storage is down" in db.query(Run).populate_existing().one().error)
B.make_backup = fake
check("... and tried again", B.run_daily() == "ok" and db.query(Run).populate_existing().one().error is None)
for i in range(1, 10):
    storage.save_bytes(f"backups/old-{i}.csbk", b"x", "")
    db.add(Run(day=(datetime.utcnow() - timedelta(days=i)).date().isoformat(), status="ok", file_key=f"backups/old-{i}.csbk", rows=1, size=1))
run = db.query(Run).order_by(Run.day.desc()).first()
run.status = "failed"
db.commit()
B.make_backup = broken
B.run_daily()
check("a failed day deletes no old backups", all(storage.exists(f"backups/old-{i}.csbk") for i in range(1, 10)))
B.make_backup = fake
B.run_daily()
left = [i for i in range(1, 10) if storage.exists(f"backups/old-{i}.csbk")]
check("a good day keeps the newest 7 and deletes older ones", left == [1, 2, 3, 4, 5, 6], left)
B.make_backup = real

# ── Who can see it ──
client = TestClient(main.app, raise_server_exceptions=False)


def as_role(role):
    u = db.query(UserModel).filter(UserModel.role == role).first()
    u.status, u.must_change_password = "active", False
    db.commit()
    return client.get("/api/v1/backups/status", headers={"Authorization": f"Bearer {create_access_token(u.id, {'tv': u.token_version or 0})}"})


r = as_role("admin")
check("admins see when the last one was made", r.status_code == 200 and r.json()["kept"] == 7 and r.json()["last_good"], r.text)
check("... but not where it is stored", "csbk" not in r.text)
check("others don't", [as_role("student").status_code, as_role("faculty").status_code, client.get("/api/v1/backups/status").status_code] == [403, 403, 401])

# ── Removing the sample data ──
marks = R.marked(db)
check("(the copy has sample data)", sum(marks.values()) > 10000, marks)
unmarked = {}
for t in B._tables():
    if "pilot_run" in t.c:
        unmarked[t.name] = db.execute(select(func.count()).select_from(t).where(t.c.pilot_run.is_(None))).scalar()
users = db.query(UserModel).count()
db.close()
R.main([])
db = SessionLocal()
check("without --yes nothing changes", R.marked(db) == marks)
db.close()
kept = set(storage.backend().keys("backups/"))
code = R.main(["--yes"])
db = SessionLocal()
check("--yes removes every marked row", code == 0 and R.marked(db) == {}, R.marked(db))
check("... after making a backup", len(set(storage.backend().keys("backups/")) - kept) == 1)
now = {t.name: db.execute(select(func.count()).select_from(t)).scalar() for t in B._tables() if t.name in unmarked}
check("... and keeps every row that wasn't marked", now == unmarked, {k: (unmarked[k], now[k]) for k in now if now[k] != unmarked[k]})
check("... and every account", db.query(UserModel).count() == users)
if not PG:
    c = sqlite3.connect(tmp / "s.db")
    old = sqlite3.connect(scratch.ROOT / "campussphere.db")
    q = "pragma foreign_key_check"
    check("... and leaves no broken links", len(c.execute(q).fetchall()) <= len(old.execute(q).fetchall()))
db.close()
check.finish()
