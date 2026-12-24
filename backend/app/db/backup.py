"""Database backups: every table, compressed and encrypted, once a day, in the private file storage.

    python -m backend.app.db.backup --make                      make one now
    python -m backend.app.db.backup --list                      the backups kept
    python -m backend.app.db.backup --check  FILE               can it be opened, and is every row there?
    python -m backend.app.db.backup --restore FILE --to URL     put it into a new, EMPTY database

FILE is a backup's name from --list, or a downloaded .csbk file. The app makes one a day by itself in production
(start_scheduler) and keeps the newest 7. Each one is read back from storage and checked before it counts.

THE KEY. Backups hold students' personal details, so they are encrypted with BACKUP_KEY, or with SECRET_KEY when
BACKUP_KEY isn't set. Without that key a backup can't be opened by anyone, so keep a copy of it somewhere other
than the server. When restoring on another computer, give the key in BACKUP_KEY or type it when asked.

What is not in here: uploaded files. They already live in the file storage, not in the database.

File format: "CSBK1", 16 random bytes, then blocks of (length, AES-256-GCM ciphertext). Each block is numbered and
the last one is marked, so a changed, reordered or cut-short file is refused. Inside is gzip, one JSON line per row.
"""
import argparse
import base64
import getpass
import gzip
import hashlib
import importlib
import io
import json
import os
import pkgutil
import struct
import sys
import tempfile
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import BinaryIO, Iterator, Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import JSON, Date, DateTime, Integer, LargeBinary, create_engine, func, inspect, select, text
from sqlalchemy.exc import IntegrityError

from backend.app.core import storage
from backend.app.core.campus_time import campus_now, campus_today
from backend.app.core.config import settings
from backend.app.db.session import Base, SessionLocal, engine, normalize_url

MAGIC = b"CSBK1"
BLOCK = 1024 * 1024
KEEP = 7                    # daily backups kept
MAX_ATTEMPTS = 5            # per day, an hour apart
STALE = timedelta(hours=1)  # a "running" backup older than this was cut off by a restart


class BadBackup(Exception):
    """The file is damaged, incomplete, or was made with another key."""


# ── Encryption ───────────────────────────────────────────────────────────────
def _key(salt: bytes, secret: Optional[str] = None) -> AESGCM:
    secret = secret or settings.BACKUP_KEY or settings.SECRET_KEY
    return AESGCM(hashlib.scrypt(secret.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32))


class _Sealer(io.RawIOBase):
    """A write-only file that encrypts what is written to it, block by block."""

    def __init__(self, out: BinaryIO):
        salt = os.urandom(16)
        self.out, self.box, self.n, self.buf = out, _key(salt), 0, bytearray()
        out.write(MAGIC + salt)

    def writable(self):
        return True

    def write(self, data):
        self.buf += data
        while len(self.buf) > BLOCK:          # always keep something back for the marked last block
            self._block(bytes(self.buf[:BLOCK]), b"more")
            del self.buf[:BLOCK]
        return len(data)

    def _block(self, plain: bytes, mark: bytes):
        sealed = self.box.encrypt(self.n.to_bytes(12, "big"), plain, mark)
        self.out.write(struct.pack(">I", len(sealed)) + sealed)
        self.n += 1

    def finish(self):
        self._block(bytes(self.buf), b"last")


class _Opener(io.RawIOBase):
    """The reverse: a read-only file of the decrypted contents."""

    def __init__(self, src: BinaryIO, secret: Optional[str] = None):
        head = src.read(len(MAGIC) + 16)
        if len(head) != len(MAGIC) + 16 or head[:len(MAGIC)] != MAGIC:
            raise BadBackup("This is not a CampusSphere backup file.")
        self.src, self.box, self.n, self.buf, self.done = src, _key(head[len(MAGIC):], secret), 0, b"", False

    def readable(self):
        return True

    def readinto(self, target):
        while not self.buf and not self.done:
            size = self.src.read(4)
            length = struct.unpack(">I", size)[0] if len(size) == 4 else 0
            sealed = self.src.read(length) if 0 < length <= BLOCK + 16 else b""
            if not sealed or len(sealed) != length:
                raise BadBackup("The backup is cut short.")
            nonce = self.n.to_bytes(12, "big")
            for mark in (b"more", b"last"):
                try:
                    self.buf = self.box.decrypt(nonce, sealed, mark)
                    self.done = mark == b"last"
                    break
                except InvalidTag:
                    continue
            else:
                raise BadBackup("Wrong key, or the backup was changed or damaged.")
            self.n += 1
        n = min(len(target), len(self.buf))
        target[:n], self.buf = self.buf[:n], self.buf[n:]
        return n


# ── Tables to lines and back ─────────────────────────────────────────────────
def _tables():
    import backend.app.models as models
    for m in pkgutil.iter_modules(models.__path__):
        importlib.import_module(f"backend.app.models.{m.name}")
    return Base.metadata.sorted_tables                   # parents before children


def _plain(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, (bytes, memoryview)):
        return base64.b64encode(bytes(value)).decode()
    return value


def _reader(column):
    """How to turn a column's JSON value back into what the database expects."""
    if isinstance(column.type, DateTime):
        return datetime.fromisoformat
    if isinstance(column.type, Date):
        return date.fromisoformat
    if isinstance(column.type, LargeBinary):
        return base64.b64decode
    return None


def write_backup(src_engine, out: BinaryIO) -> int:
    """Write every table to `out`, all as it stood at one moment. Returns the number of rows."""
    sealer, counts = _Sealer(out), {}
    with gzip.GzipFile(fileobj=sealer, mode="wb", compresslevel=6) as gz:
        def line(obj):
            gz.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode() + b"\n")

        with src_engine.connect() as conn:
            if src_engine.dialect.name == "postgresql":
                conn = conn.execution_options(isolation_level="REPEATABLE READ")
            else:
                conn.exec_driver_sql("BEGIN")
            present = set(inspect(conn).get_table_names())
            line({"campussphere_backup": 1, "made_at": datetime.utcnow().isoformat()})
            for t in _tables():
                if t.name not in present:
                    continue
                line({"table": t.name, "columns": [c.name for c in t.columns]})
                n = 0
                rows = conn.execution_options(stream_results=True, yield_per=1000).execute(select(t).order_by(*t.primary_key.columns))
                for row in rows:
                    line([_plain(v) for v in row])
                    n += 1
                counts[t.name] = n
            conn.rollback()
        line({"end": counts})
    sealer.finish()
    return sum(counts.values())


def read_backup(src: BinaryIO, secret: Optional[str] = None) -> Iterator[tuple[str, list, list]]:
    """Yields (table, columns, row). Raises BadBackup unless the whole file is intact and complete."""
    counts, table, columns, end = {}, None, [], None
    try:
        with gzip.GzipFile(fileobj=io.BufferedReader(_Opener(src, secret), BLOCK)) as gz:
            head = json.loads(gz.readline() or b"null")
            if not isinstance(head, dict) or head.get("campussphere_backup") != 1:
                raise BadBackup("This backup was made by a different version.")
            for raw in gz:
                item = json.loads(raw)
                if isinstance(item, list):
                    counts[table] += 1
                    yield table, columns, item
                elif "table" in item:
                    table, columns = item["table"], item["columns"]
                    counts[table] = 0
                else:
                    end = item["end"]
    except (EOFError, gzip.BadGzipFile, json.JSONDecodeError) as e:
        raise BadBackup(f"The backup is damaged: {e}") from None
    if end != counts:
        raise BadBackup("The backup is incomplete.")


def count_rows(src: BinaryIO, secret: Optional[str] = None) -> dict:
    counts = {}
    for table, _columns, _row in read_backup(src, secret):
        counts[table] = counts.get(table, 0) + 1
    return counts


def restore(src: BinaryIO, url: str, secret: Optional[str] = None) -> dict:
    """Put a backup into a new, empty database: all of it or nothing. Never touches one that has data."""
    count_rows(src, secret)                               # the whole file must be good before anything is written
    src.seek(0)
    dst, tables = create_engine(normalize_url(url)), {t.name: t for t in _tables()}
    try:
        with dst.connect() as c:
            existing = set(inspect(c).get_table_names())
            filled = [n for n in tables if n in existing and c.execute(select(1).select_from(tables[n]).limit(1)).first()]
        if filled:
            raise SystemExit(f"That database already has data ({', '.join(filled[:5])}...). Restore into a new, empty one.")
        Base.metadata.create_all(dst)
        done: dict = {}
        with dst.begin() as c:
            batch, current, names = [], None, []

            def flush():
                if batch:
                    c.execute(current.insert(), batch)
                    done[current.name] = done.get(current.name, 0) + len(batch)
                    batch.clear()

            for name, columns, row in read_backup(src, secret):
                if current is None or current.name != name:
                    flush()
                    if name not in tables:
                        raise SystemExit(f"This version of CampusSphere has no table called {name}. Use the version the backup was made with.")
                    current = tables[name]
                    names = [n for n in columns if n in current.c]
                    read = [(_reader(current.c[n]), isinstance(current.c[n].type, JSON)) for n in names]
                    if len(names) != len(columns):
                        raise SystemExit(f"{name}: this version has no column {set(columns) - set(names)}.")
                values = {}
                for n, v, (convert, is_json) in zip(names, row, read):
                    values[n] = convert(v) if convert and v is not None else v
                batch.append(values)
                if len(batch) >= 1000:
                    flush()
            flush()
            for t in tables.values():
                for col in t.columns:                     # an empty JSON field is "nothing", not the word null
                    if isinstance(col.type, JSON) and t.name in done:
                        c.execute(text(f'UPDATE "{t.name}" SET "{col.name}" = NULL WHERE CAST("{col.name}" AS VARCHAR(8)) = \'null\''))
                pk = list(t.primary_key.columns)
                if dst.dialect.name == "postgresql" and len(pk) == 1 and isinstance(pk[0].type, Integer):
                    seq = c.execute(text("SELECT pg_get_serial_sequence(:t, :c)"), {"t": t.name, "c": pk[0].name}).scalar()
                    if seq:                               # new rows continue after the restored ones
                        c.execute(text(f'SELECT setval(:s, coalesce((SELECT max("{pk[0].name}") FROM "{t.name}"), 0) + 1, false)'), {"s": seq})
            for name, n in done.items():
                if c.execute(select(func.count()).select_from(tables[name])).scalar() != n:
                    raise SystemExit(f"{name}: the row count doesn't match. Nothing was restored.")
        return done
    finally:
        dst.dispose()


# ── Making and keeping them ──────────────────────────────────────────────────
def make_backup() -> dict:
    """Make a backup, store it, then read the stored copy back and check every row is there."""
    k = storage.key("backups", f"campussphere-{campus_now():%Y%m%d-%H%M%S}.csbk")
    with tempfile.TemporaryFile() as f:
        rows = write_backup(engine, f)
        size = f.tell()
        f.seek(0)
        storage.backend().put_file(k, f, "application/octet-stream")
    try:
        if sum(count_rows(io.BytesIO(storage.read_bytes(k))).values()) != rows:
            raise BadBackup("The stored copy is missing rows.")
    except Exception:
        storage.delete(k)
        raise
    return {"file_key": k, "size": size, "rows": rows}


def _claim(db, day: str) -> bool:
    """Take today's backup job; False when it is done, or another server is on it."""
    from backend.app.models.system import BackupRunModel as Run
    if not db.query(Run).filter(Run.day == day).first():
        db.add(Run(day=day, status="running"))
        try:
            db.commit()
            return True
        except IntegrityError:
            db.rollback()
    now = datetime.utcnow()
    won = db.query(Run).filter(Run.day == day, Run.attempts < MAX_ATTEMPTS,
                               (Run.status == "failed") | ((Run.status == "running") & (Run.started_at < now - STALE))) \
        .update({"status": "running", "started_at": now, "attempts": Run.attempts + 1}, synchronize_session=False)
    db.commit()
    return won == 1


def run_daily() -> Optional[str]:
    """Today's backup, if it isn't made yet. Returns its status, or None when there was nothing to do."""
    from backend.app.models.system import BackupRunModel as Run
    day = campus_today().isoformat()
    with SessionLocal() as db:
        if not _claim(db, day):
            return None
        try:
            result = {"status": "ok", "error": None, **make_backup()}
        except Exception as e:  # noqa: BLE001  (recorded, shown to admins, tried again in an hour)
            result = {"status": "failed", "error": f"{type(e).__name__}: {e}"[:300]}
        db.query(Run).filter(Run.day == day).update({**result, "finished_at": datetime.utcnow()}, synchronize_session=False)
        db.commit()
        if result["status"] == "ok":                     # only a good new backup lets an old one go
            old = db.query(Run).filter(Run.status == "ok", Run.file_key.isnot(None)).order_by(Run.day.desc()).offset(KEEP).all()
            for run in old:
                try:
                    storage.delete(run.file_key)
                    run.file_key = None
                    db.commit()
                except Exception as e:  # noqa: BLE001
                    db.rollback()
                    print(f"⚠️  Could not delete an old backup: {e}")
        return result["status"]


def start_scheduler(delay: int = 90) -> None:
    """Check every hour whether today's backup is made. A free server sleeps when nobody uses it, so this also
    runs shortly after every start: a day the site is used always gets a backup."""
    def loop():
        time.sleep(delay)
        while True:
            try:
                status = run_daily()
                if status:
                    print(f"[backup] {status}")
            except Exception as e:  # noqa: BLE001
                print(f"[backup] failed: {e}")
            time.sleep(3600)

    threading.Thread(target=loop, daemon=True, name="backup").start()


# ── Command line ─────────────────────────────────────────────────────────────
def _open(name: str) -> BinaryIO:
    if Path(name).is_file():
        return open(name, "rb")
    return io.BytesIO(storage.read_bytes(storage.key(*name.split("/")) if "/" in name else storage.key("backups", name)))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Database backups")
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--make", action="store_true")
    what.add_argument("--list", action="store_true")
    what.add_argument("--check", metavar="FILE")
    what.add_argument("--restore", metavar="FILE")
    ap.add_argument("--to", help="the new, empty database (with --restore)")
    args = ap.parse_args(argv)
    if args.make:
        r = make_backup()
        print(f"Saved {r['file_key']}: {r['rows']:,} rows, {r['size'] / 1e6:.1f} MB, read back and checked.")
        return 0
    if args.list:
        print("\n".join(sorted(storage.backend().keys("backups/"))) or "No backups yet.")
        return 0
    if args.restore and not args.to:
        ap.error("--restore needs --to")
    secret = os.getenv("BACKUP_KEY") or settings.BACKUP_KEY or getpass.getpass("Backup key (Enter = this computer's own): ") or None
    try:
        with _open(args.check or args.restore) as f:
            counts = count_rows(f, secret) if args.check else restore(f, args.to, secret)
    except (BadBackup, FileNotFoundError) as e:
        print(f"Can't use it: {e}")
        return 1
    print(f"{'Good backup' if args.check else 'Restored'}: {sum(counts.values()):,} rows in {len(counts)} tables.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
