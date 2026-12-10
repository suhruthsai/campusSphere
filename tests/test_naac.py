"""NAAC autopilot: binary checklist and indicative maturity, AQAR register / compile / Word document / status rules,
portal filings (AISHE / NIRF / AICTE) and the One Nation One Data comparison, permissions.

    python tests/test_naac.py <db> <.env> <demo_accounts.local.txt>

Uses a throwaway figure (teachers on AICTE for the oldest year of the cycle) and the oldest year's AQAR register row,
and puts both back as they were afterwards."""
import io
import json
import os
import sqlite3
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
BASE = os.environ.get("CAMPUS_API", "http://127.0.0.1:8000").rstrip("/") + "/api/v1"
db_path, env, creds = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
admin_pw = next(l.split("=", 1)[1].strip() for l in env.read_text(encoding="utf-8").splitlines() if l.startswith("ADMIN_PASSWORD="))
lines = creds.read_text(encoding="utf-8").splitlines()
demo_pw = next(l.split(":", 1)[1].strip() for l in lines if l.startswith("password:"))
emails = {l.split()[0]: l.split()[1] for l in lines if l and not l.startswith(("#", "password")) and len(l.split()) == 2}
failures = []


def call(method, path, token=None, body=None, raw=False):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req) as r:
            data = r.read()
            return r.status, (data if raw else json.loads(data or b"null"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(info)[:300]}]" if info and not cond else ""))
    if not cond:
        failures.append(name)


def login(email, pw):
    return call("POST", "/auth/login", body={"email": email, "password": pw})[1]["access_token"]


con = sqlite3.connect(db_path)
admin = login("admin@suhruth.edu", admin_pw)
student = login(emails["student"], demo_pw)
teacher = login(emails["mentor"], demo_pw)
s, reg = call("GET", "/naac/aqar", admin)
check("AQAR register: the cycle's completed years", s == 200 and len(reg["years"]) == 5, s)
oldest = reg["years"][-1]["year"]
saved_reg = con.execute("SELECT status, approved_on, submitted_on, published_url, notes FROM aqar_reports WHERE year = ?", (oldest,)).fetchone()
saved_fil = con.execute("SELECT value, source, pilot_run FROM external_filings WHERE portal = 'aicte' AND year = ? AND field = 'teachers_fulltime'", (oldest,)).fetchone()
try:
    check("student can't open the autopilot -> 403", call("GET", "/naac/binary", student)[0] == 403)
    check("a teacher without accreditation roles can't -> 403", call("GET", "/naac/aqar", teacher)[0] == 403)
    check("due date: 31 December after the year ends", reg["years"][-1]["due"] == f"{int(oldest[:4]) + 1}-12-31", reg["years"][-1])

    s, a = call("GET", f"/naac/aqar/{oldest}", admin)
    check("AQAR compiled: 7 criteria, Extended Profile, IQAC, gaps", s == 200 and len(a["criteria"]) == 7 and a["extended_profile"]
          and "meetings" in a["iqac"] and isinstance(a["gaps"], list), s)
    c = a["completeness"]
    check("completeness counts every metric", c["quantitative"] + c["qualitative"] == sum(len(x["metrics"]) for x in a["criteria"]) + len(a["extended_profile"]), c)
    check("a bad year -> 422", call("GET", "/naac/aqar/2025", admin)[0] == 422)
    check("a year outside the cycle -> 422", call("GET", "/naac/aqar/1999-00", admin)[0] == 422)
    s, raw = call("GET", f"/naac/aqar/{oldest}/document", admin, raw=True)
    ok = s == 200 and raw[:2] == b"PK"
    if ok:
        xml = zipfile.ZipFile(io.BytesIO(raw)).read("word/document.xml").decode("utf-8")
        ok = f"(AQAR) {oldest}" in xml and "Part B" in xml
    check("AQAR Word document in AQAR order", ok)

    check("published without a link -> 422", call("PUT", f"/naac/aqar/{oldest}/status", admin, {"status": "published"})[0] == 422)
    check("teacher can't change the register -> 403", call("PUT", f"/naac/aqar/{oldest}/status", teacher, {"status": "draft"})[0] == 403)
    check("not a cycle year -> 422", call("PUT", "/naac/aqar/2030-31/status", admin, {"status": "draft"})[0] == 422)
    s, r = call("PUT", f"/naac/aqar/{oldest}/status", admin, {"status": "published", "submitted_on": f"{int(oldest[:4]) + 1}-11-30",
                                                             "published_url": "https://example.org/iqac/aqar.pdf"})
    check("AQAR published with its link", s == 200 and r["status"] == "published" and not r["overdue"], r)
    chk = {x["id"]: x for x in call("GET", "/naac/binary", admin)[1]["checks"]}
    check("binary checklist sees the filed AQAR", "1 of 5" in chk["aqar"]["detail"] or chk["aqar"]["status"] in ("partial", "pass"), chk["aqar"])

    # Portal filings: AICTE carries teachers; a mismatch with AISHE shows up in the comparison and in DVV
    check("a figure the portal doesn't carry -> 422", call("PUT", "/naac/filings", admin, {"portal": "aicte", "year": oldest,
          "rows": [{"field": "library_volumes", "value": 5}]})[0] == 422)
    check("an unknown figure -> 422", call("PUT", "/naac/filings", admin, {"portal": "aishe", "year": oldest, "rows": [{"field": "x", "value": 5}]})[0] == 422)
    check("teacher can't record filings -> 403", call("PUT", "/naac/filings", teacher, {"portal": "aishe", "year": oldest,
          "rows": [{"field": "teachers_fulltime", "value": 5}]})[0] == 403)
    s, d = call("PUT", "/naac/filings", admin, {"portal": "aicte", "year": oldest, "source": "test", "rows": [{"field": "teachers_fulltime", "value": 99999}]})
    check("AICTE figure recorded", s == 200, d)
    f = call("GET", "/naac/filings", admin)[1]
    row = next(r for r in f["rows"] if r["field"] == "teachers_fulltime" and r["year"] == oldest)
    check("filed value shown", row["filed"]["aicte"]["value"] == 99999, row)
    others = [p for p in row["filed"] if p != "aicte"]
    if others:
        check("portals disagreeing -> mismatch", row["status"] == "mismatch" and any("AICTE 99999" in p for p in row["problems"]), row)
        dvv = call("GET", "/accreditation/readiness?framework=naac", admin)[1]["checks"]
        check("the mismatch is a DVV finding", any(x["area"] == "Portals" and "99999" in x["message"] for x in dvv))
    else:
        check("filed but not in CampusSphere", row["status"] == "ours_missing", row)
    s, d = call("PUT", "/naac/filings", admin, {"portal": "aicte", "year": oldest, "rows": [{"field": "teachers_fulltime", "value": None}]})
    check("a figure removed", "aicte" not in next(r for r in call("GET", "/naac/filings", admin)[1]["rows"]
                                                  if r["field"] == "teachers_fulltime" and r["year"] == oldest)["filed"])
    m = call("GET", "/naac/binary", admin)[1]
    check("maturity: 7 criteria, a level 0-3 and the caveat", len(m["criteria"]) == 7 and 0 <= m["indicative_level"] <= 3 and "Indicative" in m["note"], m.get("why"))
finally:
    con.execute("DELETE FROM aqar_reports WHERE year = ?", (oldest,))
    if saved_reg:
        con.execute("INSERT INTO aqar_reports (year, status, approved_on, submitted_on, published_url, notes) VALUES (?, ?, ?, ?, ?, ?)", (oldest, *saved_reg))
    con.execute("DELETE FROM external_filings WHERE portal = 'aicte' AND year = ? AND field = 'teachers_fulltime'", (oldest,))
    if saved_fil:
        con.execute("INSERT INTO external_filings (portal, year, field, value, source, pilot_run) VALUES ('aicte', ?, 'teachers_fulltime', ?, ?, ?)", (oldest, *saved_fil))
    con.commit()
    con.close()

print("\n" + ("ALL PASSED" if not failures else f"{len(failures)} FAILED: {failures}"))
sys.exit(1 if failures else 0)
