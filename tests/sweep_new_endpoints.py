"""Every endpoint added for NBA SAR 2025 / OBE automation / the NAAC autopilot, called in-process on a throwaway
database (SQLite copy by default; SIM_PG_URL=postgresql://.../template_db for a PostgreSQL clone, as in production).
Reads, writes (AQAR status, portal filings, PO surveys, settings) and every export, checking status codes and
content types.

    python tests/sweep_new_endpoints.py
"""
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
PG = os.environ.get("SIM_PG_URL")
if PG:
    from sqlalchemy import create_engine as _ce, text as _t
    base, template = PG.rsplit("/", 1)
    SIM_DB = f"obe_sweep_{os.getpid()}"
    with _ce(f"{base}/postgres", isolation_level="AUTOCOMMIT").connect() as cx:
        cx.execute(_t(f'CREATE DATABASE {SIM_DB} TEMPLATE "{template}"'))
    URL = f"{base}/{SIM_DB}"
else:
    tmp = Path(tempfile.mkdtemp(prefix="obe-sweep-")) / "s.db"
    a, b = sqlite3.connect(ROOT / "campussphere.db"), sqlite3.connect(tmp)
    a.backup(b)
    a.close()
    b.close()
    URL = f"sqlite:///{tmp.as_posix()}"
os.environ.update({"DATABASE_URL": URL, "OBE_AUTOMATION": "0", "BACKGROUND_CRAWLS": "false", "WARM_UTILIZATION_MODEL": "false"})
os.chdir(ROOT)

import backend.app.main as main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend.app.core.security import create_access_token  # noqa: E402
from backend.app.db.session import SessionLocal, engine  # noqa: E402
from backend.app.models.campus import UserModel  # noqa: E402
from backend.app.models.obe import ObeCourseModel  # noqa: E402
from backend.app.obe import llm  # noqa: E402

assert "obe_sweep_" in str(engine.url) or "obe-sweep-" in str(engine.url)
print(f"Database: {engine.dialect.name}")
llm.available = lambda: False
db = SessionLocal()
admin = db.query(UserModel).filter(UserModel.email == "admin@suhruth.edu").first()
H = {"Authorization": "Bearer " + create_access_token(admin.id, {"role": admin.role, "tv": admin.token_version or 0})}
c = TestClient(main.app)
course = db.query(ObeCourseModel).filter(ObeCourseModel.programme == "IT", ObeCourseModel.year == "2025-26").first()
fails = []


def hit(method, path, want=200, ctype=None, **kw):
    r = c.request(method, "/api/v1" + path, headers=H, **kw)
    ok = r.status_code == want and (ctype is None or ctype in r.headers.get("content-type", ""))
    print(("PASS " if ok else "FAIL ") + f"{method} {path} -> {r.status_code}" + ("" if ok else f"  {r.text[:300]}"))
    if not ok:
        fails.append(path)
    return r


XL, PDF, DOCX = "spreadsheetml", "application/pdf", "wordprocessingml"
# NBA SAR 2025 + OBE
for fw, sc in (("nba", "it"), ("nba", "civil"), ("naac", "both")):
    hit("GET", f"/accreditation/report?framework={fw}&scope={sc}")
hit("GET", "/accreditation/report.pdf?framework=nba&scope=it", ctype=PDF)
hit("GET", "/accreditation/workspace?framework=nba&programme=IT")
hit("GET", "/accreditation/readiness?framework=nba&programme=IT")
hit("GET", "/accreditation/readiness?framework=naac")
hit("GET", "/accreditation/export/workbook?framework=naac", ctype=XL)
hit("GET", "/obe/framework?programme=IT")
hit("GET", "/obe/framework?programme=CIVIL")
hit("GET", "/obe/attainment?programme=IT&year=2024-25")
hit("GET", "/obe/quality?programme=IT&year=2025-26")
hit("GET", "/obe/po-surveys?programme=IT&year=2025-26")
hit("PUT", "/obe/po-surveys", json={"programme": "IT", "year": "2025-26", "rows": [{"outcome": "PO1", "source": "exit", "responses": 9, "mean": 4.2}]})
hit("PUT", "/obe/settings", json={"programme": "IT", "target_pct": 60, "level1_pct": 50, "level2_pct": 60, "level3_pct": 70,
                                  "internal_weight": 0.4, "direct_weight": 0.8, "po_target": 2, "po_direct_weight": 0.7})
hit("GET", "/obe/sar-tables.xlsx?programme=IT&year=2025-26", ctype=XL)
hit("GET", f"/obe/courses/{course.id}", )
hit("GET", f"/obe/courses/{course.id}/file.pdf", ctype=PDF)
hit("GET", f"/obe/courses/{course.id}/template", ctype=XL)
hit("PATCH", f"/obe/courses/{course.id}", json={"sdgs": [9], "cep": ["WP1"]})
hit("GET", f"/obe/courses/{course.id}/papers")
hit("GET", "/obe/drafts?status=all&programme=CIVIL")
hit("GET", "/obe/automation")
hit("PUT", "/obe/automation/settings", json={"review_days": 7})
hit("POST", "/obe/automation/run")
hit("GET", "/obe/syllabus")
hit("GET", "/obe/exam-cell/template?name=CIE-1&programme=IT&year=2025-26", ctype=XL)
hit("GET", "/obe/actions?programme=IT")
# NAAC autopilot
hit("GET", "/naac/access")
hit("GET", "/naac/binary")
r = hit("GET", "/naac/aqar")
y = r.json()["years"][-1]["year"]
hit("GET", f"/naac/aqar/{y}")
hit("GET", f"/naac/aqar/{y}/document", ctype=DOCX)
hit("PUT", f"/naac/aqar/{y}/status", json={"status": "submitted", "submitted_on": f"{int(y[:4]) + 1}-12-01"})
hit("PUT", f"/naac/aqar/{y}/status", json={"status": "published", "published_url": "https://example.org/aqar.pdf"})
hit("GET", "/naac/filings")
hit("PUT", "/naac/filings", json={"portal": "aicte", "year": y, "source": "sweep", "rows": [{"field": "teachers_fulltime", "value": 12345}]})
r = hit("GET", "/accreditation/readiness?framework=naac")
check = any(x["area"] == "Portals" for x in r.json()["checks"])
print(("PASS " if check else "FAIL ") + "portal mismatch shows in the NAAC DVV checks")
if not check:
    fails.append("dvv portals")
hit("GET", "/naac/binary")
db.close()
engine.dispose()
if PG:
    with _ce(f"{base}/postgres", isolation_level="AUTOCOMMIT").connect() as cx:
        cx.execute(_t(f"DROP DATABASE IF EXISTS {SIM_DB} WITH (FORCE)"))
print("\n" + ("ALL PASSED" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
