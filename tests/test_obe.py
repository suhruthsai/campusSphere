"""Outcome-based education: course offerings, COs, CO-PO mapping, marks-sheet import (totals only), attainment
arithmetic, course-exit survey, permissions, attainment rules and closing-the-loop actions.

    python tests/test_obe.py <db> <.env> <demo_accounts.local.txt>

Works on a temporary course offering (TEST-OBE) of IT and removes it, its records and a test action afterwards."""
import io
import json
import os
import sqlite3
import sys
import urllib.error
import urllib.request
import uuid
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


def sheet(token, course_id, fields, filename, content):
    boundary = uuid.uuid4().hex
    body = b"".join(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode() for k, v in fields.items())
    body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
             "Content-Type: text/csv\r\n\r\n").encode() + content + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(f"{BASE}/obe/courses/{course_id}/assessments", method="POST", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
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
teacher = login(emails["mentor"], demo_pw)
teacher_id = call("GET", "/auth/me", teacher)[1]["id"]
course_id, action_id = None, None
had_outcomes = con.execute("SELECT COUNT(*) FROM obe_outcomes WHERE programme = 'IT'").fetchone()[0]
try:
    if not had_outcomes:      # the tests need IT's POs; add two if the programme has none
        for code in ("PO1", "PO2"):
            call("PUT", "/obe/outcomes", admin, {"programme": "IT", "kind": "PO", "code": code, "text": f"Test outcome {code}"})
    s, d = call("POST", "/obe/courses", admin, {"programme": "IT", "code": "TEST-OBE", "name": "OBE Test Course", "semester": 5,
                                                "year": "2025-26", "students": 4})
    course_id = d.get("id")
    check("course offering added", s == 200 and course_id, d)
    check("the same course twice in a year -> 409", call("POST", "/obe/courses", admin, {"programme": "IT", "code": "TEST-OBE", "name": "Duplicate",
                                                                                        "semester": 5, "year": "2025-26"})[0] == 409)
    check("a teacher can't add courses -> 403", call("POST", "/obe/courses", teacher, {"programme": "IT", "code": "TEST-T2", "name": "Teacher course",
                                                                                     "semester": 5, "year": "2025-26"})[0] == 403)
    s, d = call("PUT", f"/obe/courses/{course_id}/cos", admin, [{"code": "CO1", "text": "Explain the basics of testing", "bloom": "K2"},
                                                                {"code": "CO2", "text": "Apply testing to a small program", "bloom": "K3"}])
    check("COs saved", s == 200, d)
    check("duplicate CO codes -> 422", call("PUT", f"/obe/courses/{course_id}/cos", admin, [{"code": "CO1", "text": "aaaaa"}, {"code": "CO1", "text": "bbbbb"}])[0] == 422)
    s, d = call("PUT", f"/obe/courses/{course_id}/mapping", admin, [{"co": "CO1", "outcome": "PO1", "strength": 3},
                                                                    {"co": "CO2", "outcome": "PO1", "strength": 1},
                                                                    {"co": "CO2", "outcome": "PO2", "strength": 2}])
    check("mapping saved", s == 200, d)
    check("mapping to an unknown outcome -> 422", call("PUT", f"/obe/courses/{course_id}/mapping", admin, [{"co": "CO1", "outcome": "PO99", "strength": 1}])[0] == 422)
    s, raw = call("GET", f"/obe/courses/{course_id}/template", admin, raw=True)
    check("marks-sheet template is an Excel file", s == 200 and raw[:2] == b"PK")

    # 4 students; target 60%. Q1 (CO1, max 10): 9, 7, 5, AB -> 2 of 3 reach. Q2 (CO2, max 5): 3, 2, 4, 5 -> 3 of 4 reach (3/5 = 60%).
    csv = b"Roll No,Q1,Q2\nCO,CO1,CO2\nMax,10,5\nR1,9,3\nR2,7,2\nR3,5,4\nR4,AB,5\n"
    s, d = sheet(admin, course_id, {"name": "CIE-1", "kind": "internal"}, "cie1.csv", csv)
    check("CIE imported", s == 200 and "4 students" in d.get("message", ""), d)
    s, d = sheet(admin, course_id, {"name": "SEE", "kind": "external"}, "see.csv", b"Roll,Q1,Q2\nCO,CO1,CO2\nMax,20,20\nR1,15,5\nR2,12,14\nR3,13,13\nR4,4,16\n")
    check("SEE imported", s == 200, d)
    check("a question tagged to an unknown CO -> 422", sheet(admin, course_id, {"name": "bad", "kind": "internal"}, "bad.csv",
                                                            b"Roll,Q1\nCO,CO9\nMax,10\nR1,5\n")[0] == 422)
    check("a mark above the maximum -> 422", sheet(admin, course_id, {"name": "bad", "kind": "internal"}, "bad.csv",
                                                   b"Roll,Q1\nCO,CO1\nMax,10\nR1,11\n")[0] == 422)
    check("only totals stored (no student rows)", con.execute(
        "SELECT COUNT(*) FROM obe_questions q JOIN obe_assessments a ON a.id = q.assessment_id WHERE a.course_id = ?", (course_id,)).fetchone()[0] == 4)

    s, f = call("GET", f"/obe/courses/{course_id}", admin)
    cos = {c["code"]: c for c in f["attainment"]["cos"]}
    # CO1: CIE 2/3 = 66.7% -> level 2; SEE 12+ of 20 (60%): 15, 12, 13 reach, 4 not -> 3/4 = 75% -> level 3; direct 0.4*2 + 0.6*3 = 2.6
    check("CO1 CIE level 2 (66.7%)", cos["CO1"]["internal_level"] == 2 and cos["CO1"]["internal_pct"] == 66.7, cos["CO1"])
    check("CO1 SEE level 3 (75%)", cos["CO1"]["external_level"] == 3, cos["CO1"])
    check("CO1 direct = 0.4 x 2 + 0.6 x 3 = 2.6", cos["CO1"]["direct"] == 2.6, cos["CO1"])
    # CO2: CIE 3/4 = 75% -> 3; SEE: 5,14,13,16 of 20 -> 3/4 -> 3; direct 3
    check("CO2 direct 3.0", cos["CO2"]["direct"] == 3.0, cos["CO2"])
    s, d = call("PUT", f"/obe/courses/{course_id}/survey", admin, [{"co": "CO1", "responses": 4, "mean": 4.0}])
    f = call("GET", f"/obe/courses/{course_id}", admin)[1]
    co1 = next(c for c in f["attainment"]["cos"] if c["code"] == "CO1")
    # indirect 4/5 x 3 = 2.4; final 0.8 x 2.6 + 0.2 x 2.4 = 2.56
    check("CO1 with survey = 0.8 x 2.6 + 0.2 x 2.4 = 2.56", co1["attainment"] == 2.56, co1)
    # PO1 from this course: (2.56 x 3 + 3.0 x 1) / 4 = 2.67
    check("course's PO1 = (2.56x3 + 3x1) / 4 = 2.67", f["attainment"]["po"].get("PO1") == 2.67, f["attainment"]["po"])

    # Permissions: a teacher who isn't the coordinator can't edit; once coordinator, can
    check("non-coordinator can't import -> 403", sheet(teacher, course_id, {"name": "CIE-x", "kind": "internal"}, "x.csv", csv)[0] == 403)
    call("PATCH", f"/obe/courses/{course_id}", admin, {"coordinator": teacher_id})
    check("coordinator edits their course's COs", call("PUT", f"/obe/courses/{course_id}/cos", teacher,
                                                      [{"code": "CO1", "text": "Explain the basics of testing well"}, {"code": "CO2", "text": "Apply testing to a small program"}])[0] == 200)
    check("COs used in an assessment can't be dropped -> 409",
          call("PUT", f"/obe/courses/{course_id}/cos", admin, [{"code": "CO1", "text": "Only one CO now"}])[0] == 409)
    check("coordinator can't change programme rules -> 403", call("PUT", "/obe/settings", teacher, {"programme": "IT", "target_pct": 60, "level1_pct": 50,
          "level2_pct": 60, "level3_pct": 70, "internal_weight": 0.4, "direct_weight": 0.8, "po_target": 2})[0] == 403)
    check("levels must rise -> 422", call("PUT", "/obe/settings", admin, {"programme": "IT", "target_pct": 60, "level1_pct": 70,
          "level2_pct": 60, "level3_pct": 50, "internal_weight": 0.4, "direct_weight": 0.8, "po_target": 2})[0] == 422)

    s, att = call("GET", "/obe/attainment?programme=IT&year=2025-26", admin)
    check("programme attainment includes the course", s == 200 and any(c["id"] == course_id for c in att["courses"]), s)
    s, a = call("POST", "/obe/actions", admin, {"programme": "IT", "year": "2025-26", "outcome": "PO2", "attained": 1.8, "target": 2.0,
                                                 "observation": "Test observation", "action": "Test action taken"})
    action_id = a.get("id")
    check("action recorded", s == 200 and action_id, a)
    s, a = call("PATCH", f"/obe/actions/{action_id}", admin, {"status": "done", "result": "Rose to 2.1"})
    check("action closed with its effect", s == 200 and a["status"] == "done" and a["result"] == "Rose to 2.1", a)
    check("student can't see outcomes -> 403", call("GET", "/obe/attainment?programme=IT",
                                                    login(emails["student"], demo_pw))[0] == 403)

    # ── NBA SAR 2025: Bloom row, SDG / complex-problem tags, quality, PO surveys, exports, 12 -> 11 POs ──
    bloom_csv = b"Roll,Q1,Q2,Q3\nCO,CO1,CO2,CO2\nMax,10,10,20\nBloom level,K1,L3,\nR1,8,7,15\nR2,5,6,14\n"
    s, d = sheet(admin, course_id, {"name": "CIE-2", "kind": "internal"}, "cie2.csv", bloom_csv)
    check("sheet with a Bloom row imported (2 students, Bloom row not a student)", s == 200 and "2 students" in d.get("message", ""), d)
    check("a bad Bloom level -> 422", sheet(admin, course_id, {"name": "bad", "kind": "internal"}, "bad.csv",
                                           b"Roll,Q1\nCO,CO1\nMax,10\nBloom,K9\nR1,5\n")[0] == 422)
    f = call("GET", f"/obe/courses/{course_id}", admin)[1]
    qs = next(x for x in f["assessments"] if x["name"] == "CIE-2")["questions"]
    check("Bloom stored per question (L3 read as K3; blank stays untagged)", [q["bloom"] for q in qs] == ["K1", "K3", None], qs)
    # tagged marks: K1 10 + K3 10 = 20 -> K1 50%; tagged 20 of 70 marks in all (CIE-1 15, SEE 40, CIE-2 40) = 28.6%
    qual = f["quality"]
    check("Bloom mix: K1 50%, lower-order 50%", qual["bloom"]["K1"] == 50.0 and qual["lower_order_pct"] == 50.0, qual)
    check("share of marks tagged = 20 / 95 = 21.1%", qual["tagged_pct"] == 21.1, qual)
    check("bad SDG -> 422", call("PATCH", f"/obe/courses/{course_id}", admin, {"sdgs": [18]})[0] == 422)
    check("bad complex-problem attribute -> 422", call("PATCH", f"/obe/courses/{course_id}", admin, {"cep": ["WP9"]})[0] == 422)
    s, d = call("PATCH", f"/obe/courses/{course_id}", teacher, {"sdgs": [9, 4, 9], "cep": ["WP3", "WP1"]})
    check("the course coordinator tags SDGs and attributes", s == 200, d)
    q2 = call("GET", f"/obe/courses/{course_id}", admin)[1]["quality"]
    check("tags stored sorted and de-duplicated", q2["sdgs"] == [4, 9] and q2["cep"] == ["WP1", "WP3"], q2)
    check("coordinator can't reassign the course -> 403", call("PATCH", f"/obe/courses/{course_id}", teacher, {"students": 9})[0] == 403)
    s, fw = call("GET", "/obe/framework?programme=IT", admin)
    check("IT is on the 11 POs of SAR 2025", s == 200 and fw["set"] == "gapc4" and len(fw["wp"]) == 7 and len(fw["sdg"]) == 17, fw)
    s, q = call("GET", "/obe/quality?programme=IT&year=2025-26", admin)
    check("programme quality lists the course", s == 200 and any(r["id"] == course_id for r in q["rows"]), s)

    saved_po1 = con.execute("SELECT source, responses, mean, pilot_run FROM obe_po_surveys WHERE programme = 'IT' "
                            "AND year = '2025-26' AND outcome = 'PO1'").fetchall()     # restored afterwards
    s, d = call("PUT", "/obe/po-surveys", admin, {"programme": "IT", "year": "2025-26", "rows": [
        {"outcome": "PO1", "source": "exit", "responses": 10, "mean": 4.0}, {"outcome": "PO1", "source": "employer", "responses": 3, "mean": 3.0}]})
    check("PO survey saved", s == 200, d)
    check("PO survey for an unknown outcome -> 422", call("PUT", "/obe/po-surveys", admin, {"programme": "IT", "year": "2025-26",
          "rows": [{"outcome": "PO99", "source": "exit", "responses": 1, "mean": 3}]})[0] == 422)
    check("teacher can't record PO surveys -> 403", call("PUT", "/obe/po-surveys", teacher, {"programme": "IT", "year": "2025-26",
          "rows": [{"outcome": "PO1", "source": "exit", "responses": 1, "mean": 3}]})[0] == 403)
    att = call("GET", "/obe/attainment?programme=IT&year=2025-26", admin)[1]
    po1 = next(o for o in att["outcomes"] if o["code"] == "PO1")
    # each source's mean / 5 x 3, averaged over sources (exit 4.0 -> 2.4, employer 3.0 -> 1.8, plus any alumni row)
    sv = po1["surveys"]
    want = round(sum(x["mean"] / 5 * 3 for x in sv.values()) / len(sv), 2)
    check("PO1 survey rows as saved", sv["exit"]["mean"] == 4.0 and sv["employer"]["mean"] == 3.0, sv)
    check("PO1 indirect = mean of the sources on 0-3", po1["indirect"] == want, po1)
    check("PO1 final = 0.8 direct + 0.2 indirect", abs(po1["attainment"] - round(0.8 * po1["direct"] + 0.2 * want, 2)) <= 0.01, po1)
    check("a suggestion for every gap", len(att["suggestions"]) == len(att["gaps"]), att["suggestions"])
    s, raw = call("GET", "/obe/sar-tables.xlsx?programme=IT&year=2025-26", admin, raw=True)
    check("SAR 2025 tables workbook", s == 200 and raw[:2] == b"PK")
    s, raw = call("GET", f"/obe/courses/{course_id}/file.pdf", admin, raw=True)
    check("course file PDF", s == 200 and raw[:4] == b"%PDF")

    # 12 -> 11 POs on a throwaway programme: PO6 + PO7 on one CO merge (stronger wins), PO12 -> PO11
    for i in range(1, 13):
        call("PUT", "/obe/outcomes", admin, {"programme": "TESTP", "kind": "PO", "code": f"PO{i}", "text": f"Test outcome {i}"})
    tp = call("POST", "/obe/courses", admin, {"programme": "TESTP", "code": "TEST-ADOPT", "name": "Adopt test", "semester": 3, "year": "2025-26"})[1]["id"]
    call("PUT", f"/obe/courses/{tp}/cos", admin, [{"code": "CO1", "text": "A test course outcome"}])
    call("PUT", f"/obe/courses/{tp}/mapping", admin, [{"co": "CO1", "outcome": "PO6", "strength": 1}, {"co": "CO1", "outcome": "PO7", "strength": 3},
                                                       {"co": "CO1", "outcome": "PO12", "strength": 2}])
    check("throwaway programme on 12 POs", call("GET", "/obe/framework?programme=TESTP", admin)[1]["set"] == "legacy")
    tact = call("POST", "/obe/actions", admin, {"programme": "TESTP", "year": "2025-26", "outcome": "PO12", "observation": "PO12 and PO7 fell short",
                                                 "action": "Strengthen PO12 activities", "result": "PO12 rose; PO1 held"})[1]["id"]
    check("teacher can't move POs -> 403", call("POST", "/obe/outcomes/adopt-2025?programme=TESTP", teacher)[0] == 403)
    s, d = call("POST", "/obe/outcomes/adopt-2025?programme=TESTP", admin)
    check("adopted the 11 POs, one merge", s == 200 and d["changed"] and d["merged"] == 1, d)
    m = {x["outcome"]: x["strength"] for x in call("GET", f"/obe/courses/{tp}", admin)[1]["mapping"]}
    check("PO6 keeps the stronger (3); PO12 -> PO11", m == {"PO6": 3, "PO11": 2}, m)
    ta = next(x for x in call("GET", "/obe/actions?programme=TESTP", admin)[1] if x["id"] == tact)
    check("action re-pointed, its text renumbered", ta["outcome"] == "PO11" and ta["observation"] == "PO11 and PO6 fell short"
          and ta["result"] == "PO11 rose; PO1 held", ta)
    check("adopting twice changes nothing", call("POST", "/obe/outcomes/adopt-2025?programme=TESTP", admin)[1]["changed"] is False)
    call("DELETE", f"/obe/courses/{tp}", admin)
finally:
    con.execute("DELETE FROM obe_outcomes WHERE programme = 'TESTP'")
    con.execute("DELETE FROM obe_actions WHERE programme = 'TESTP'")
    con.execute("DELETE FROM obe_courses WHERE programme = 'TESTP'")
    if "saved_po1" in dir():
        con.execute("DELETE FROM obe_po_surveys WHERE programme = 'IT' AND year = '2025-26' AND outcome = 'PO1'")
        con.executemany("INSERT INTO obe_po_surveys (programme, year, outcome, source, responses, mean, pilot_run) "
                        "VALUES ('IT', '2025-26', 'PO1', ?, ?, ?, ?)", saved_po1)
    con.commit()
    if action_id:
        con.execute("DELETE FROM obe_actions WHERE id = ?", (action_id,))
        con.commit()
    if course_id:
        call("DELETE", f"/obe/courses/{course_id}", admin)
    if not had_outcomes:
        con.execute("DELETE FROM obe_outcomes WHERE programme = 'IT' AND text LIKE 'Test outcome%'")
        con.commit()
    left = con.execute("SELECT COUNT(*) FROM obe_courses WHERE code = 'TEST-OBE'").fetchone()[0]
    print(f"temporary course removed: {left == 0}")
    con.close()

print("\n" + ("ALL PASSED" if not failures else f"{len(failures)} FAILED: {failures}"))
sys.exit(1 if failures else 0)
