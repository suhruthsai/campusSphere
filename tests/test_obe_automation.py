"""Zero-entry OBE: syllabus index (official COs), set-up drafts and one-click approval, rejection, question-paper
reading and tagging, marks-only sheets, the Exam Cell's one-workbook import, programme-exit surveys on POs, the
automation engine's status / settings / run, permissions.

    python tests/test_obe_automation.py <db> <.env> <demo_accounts.local.txt>

Works on a throwaway course U99PC999IT (IT, 2025-26) with a throwaway syllabus entry, and removes both."""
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
CODE = "U99PC999IT"


def call(method, path, token=None, body=None, raw=False):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            data = r.read()
            return r.status, (data if raw else json.loads(data or b"null"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def multipart(path, token, fields, filename, content, ctype="application/octet-stream"):
    boundary = uuid.uuid4().hex
    body = b"".join(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode() for k, v in fields.items())
    body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
             f"Content-Type: {ctype}\r\n\r\n").encode() + content + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(BASE + path, method="POST", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(info)[:300]}]" if info and not cond else ""))
    if not cond:
        failures.append(name)


def login(email, pw):
    return call("POST", "/auth/login", body={"email": email, "password": pw})[1]["access_token"]


def syllabus_pdf() -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 800
    for line in [CODE, "Automation Testing", "Core", "Course Objectives: Students will be able to", "1. Learn testing.",
                 "Course Outcomes: On successful completion of the course, students will be able to",
                 "1. Explain the principles and terminology of software testing.",
                 "2. Apply black-box testing techniques to design test cases.",
                 "3. Analyse test results to locate defects in programs.",
                 "4. Design an automated test suite for a small application.",
                 "UNIT - I", "Introduction to testing, faults and failures."]:
        c.drawString(40, y, line)
        y -= 18
    c.showPage()
    c.save()
    return buf.getvalue()


con = sqlite3.connect(db_path)
admin = login("admin@suhruth.edu", admin_pw)
teacher = login(emails["mentor"], demo_pw)
teacher_id = call("GET", "/auth/me", teacher)[1]["id"]
course_id = form_id = None
try:
    s, a = call("GET", "/obe/automation", admin)
    check("automation status", s == 200 and "settings" in a and "runs" in a, s)
    check("bad semester end -> 422", call("PUT", "/obe/automation/settings", admin, {"odd_sem_end": "13-40"})[0] == 422)
    check("teacher can't change settings -> 403", call("PUT", "/obe/automation/settings", teacher, {"review_days": 3})[0] == 403)
    check("teacher can't run the engine -> 403", call("POST", "/obe/automation/run", teacher)[0] == 403)

    s, d = multipart("/obe/syllabus", admin, {}, "test-syllabus.pdf", syllabus_pdf(), "application/pdf")
    check("syllabus PDF indexed", s == 200 and d["courses"] >= 1, d)
    row = next((r for r in call("GET", "/obe/syllabus", admin)[1] if r["code"] == CODE), None)
    check("syllabus index has the course with 4 official COs", row and row["cos"] == 4, row)
    check("a non-PDF syllabus -> 422", multipart("/obe/syllabus", admin, {}, "x.txt", b"hello")[0] == 422)

    s, d = call("POST", "/obe/courses", admin, {"programme": "IT", "code": CODE, "name": "Automation Testing", "semester": 5, "year": "2025-26",
                                                "students": 3, "coordinator": teacher_id})
    course_id = d.get("id")
    check("throwaway course added", s == 200 and course_id, d)
    s, dr = call("POST", f"/obe/courses/{course_id}/draft", teacher)
    check("coordinator asks for a draft", s == 200 and dr["status"] == "pending", s)
    p = dr["payload"]
    check("draft starts from the official syllabus COs", "syllabus" in dr["source"] and [c["text"] for c in p["cos"]][0].startswith("Explain the principles"), dr["source"])
    check("Bloom from the verbs: K2 K3 K4 K6", [c["bloom"] for c in p["cos"]] == ["K2", "K3", "K4", "K6"], [c["bloom"] for c in p["cos"]])
    outs = {o["code"] for o in dr["outcomes"]}
    check("every CO mapped, only to real outcomes", {m["co"] for m in p["mapping"]} == {c["code"] for c in p["cos"]}
          and all(m["outcome"] in outs and 1 <= m["strength"] <= 3 for m in p["mapping"]), p["mapping"][:3])
    check("someone else's course: can't approve -> 403", call("POST", f"/obe/drafts/{dr['id']}/approve", login(emails["student"], demo_pw), {})[0] == 403)
    check("approval with a mapping to an unknown outcome -> 422", call("POST", f"/obe/drafts/{dr['id']}/approve", teacher,
          {"mapping": [{"co": "CO1", "outcome": "PO99", "strength": 2}]})[0] == 422)
    s, d = call("POST", f"/obe/drafts/{dr['id']}/approve", teacher, {"sdgs": [4, 9], "cep": ["WP3"]})
    check("one-click approval (with tag edits)", s == 200, d)
    f = call("GET", f"/obe/courses/{course_id}", admin)[1]
    check("COs, mapping and tags written to the course", len(f["attainment"]["cos"]) == 4 and f["mapping"] and f["quality"]["sdgs"] == [4, 9]
          and f["quality"]["cep"] == ["WP3"], f["quality"])
    pend = call("GET", f"/obe/drafts?status=approved&mine=true", teacher)[1]
    check("approved draft listed under my courses", any(x["id"] == dr["id"] for x in pend))
    s, dr2 = call("POST", f"/obe/courses/{course_id}/draft", teacher)
    check("re-draft", s == 200 and dr2["status"] == "pending")
    check("reject a draft", call("POST", f"/obe/drafts/{dr2['id']}/reject", teacher)[0] == 200)
    check("a rejected draft can't be approved -> 409", call("POST", f"/obe/drafts/{dr2['id']}/approve", teacher, {})[0] == 409)

    paper = (b"CIE-1   Max Marks: 20\nPART A\n1. Define software testing and list its goals. [2M]\n"
             b"2. Explain the difference between a fault and a failure. (3 Marks)\nPART B\n"
             b"3. (a) Design black-box test cases for a login form. [5M]\n   (b) Analyse the defects in the given program. [5M]\n"
             b"4. Write test cases for a sorting function CO2 [5]\n")
    s, pp = multipart(f"/obe/courses/{course_id}/papers", teacher, {"name": "CIE-1", "kind": "internal"}, "cie1.txt", paper, "text/plain")
    check("question paper read: 5 questions with marks", s == 200 and [q["label"] for q in pp["questions"]] == ["Q1", "Q2", "Q3a", "Q3b", "Q4"]
          and [q["max"] for q in pp["questions"]] == [2, 3, 5, 5, 5], pp if s != 200 else [q["label"] for q in pp["questions"]])
    if s == 200:
        tags = {q["label"]: q for q in pp["questions"]}
        check("Bloom from each question's verb", [tags[k]["bloom"] for k in ("Q1", "Q2", "Q3a", "Q3b")] == ["K1", "K2", "K6", "K4"], tags)
        check("a CO printed on the paper wins", tags["Q4"]["co"] == "CO2", tags["Q4"])
        qs = [{**q, "co": "CO1" if q["label"] == "Q1" else q["co"]} for q in pp["questions"]]
        check("tags corrected and approved", call("PUT", f"/obe/papers/{pp['id']}", teacher, {"questions": qs})[1]["status"] == "approved")
        check("a tag to an unknown CO -> 422", call("PUT", f"/obe/papers/{pp['id']}", teacher,
              {"questions": [{**qs[0], "co": "CO9"}]})[0] == 422)
    check("a paper with no numbered questions -> 422", multipart(f"/obe/courses/{course_id}/papers", teacher, {"name": "X"}, "x.txt", b"no questions here")[0] == 422)

    # Marks only: CO / Bloom / max come from the tagged paper
    sheet = b"Roll,Q1,Q2,Q3a,Q3b,Q4\nR1,2,3,5,4,5\nR2,1,1,2,5,3\nR3,AB,3,4,1,5\n"
    s, d = multipart(f"/obe/courses/{course_id}/assessments", teacher, {"name": "CIE-1", "kind": "internal"}, "m.csv", sheet, "text/csv")
    check("marks-only sheet imported using the paper", s == 200 and "3 students" in d.get("message", ""), d)
    q = {x["label"]: x for x in next(a for a in call("GET", f"/obe/courses/{course_id}", admin)[1]["assessments"] if a["name"] == "CIE-1")["questions"]}
    check("CO and Bloom taken from the paper", q["Q1"]["co"] == "CO1" and q["Q4"]["co"] == "CO2" and q["Q3a"]["bloom"] == "K6", q)
    # Q1 max 2, target 60% -> 1.2: R1 2 reaches, R2 1 doesn't, R3 absent -> 1 of 2
    check("totals computed against the paper's maximum marks", q["Q1"]["attempted"] == 2 and q["Q1"]["reached"] == 1, q["Q1"])
    check("marks-only sheet for an untagged assessment -> 422", multipart(f"/obe/courses/{course_id}/assessments", teacher,
          {"name": "CIE-9", "kind": "internal"}, "m.csv", sheet, "text/csv")[0] == 422)

    # Exam Cell: one workbook, a sheet per course
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = CODE
    for r in (["Roll No", "Q1", "Q2", "Q3a", "Q3b", "Q4"], ["Max", 2, 3, 5, 5, 5], ["R1", 2, 3, 5, 5, 5], ["R2", 2, 2, 4, 4, 4]):
        ws.append(r)
    wb.create_sheet("U00XX000ZZ").append(["Roll No", "Q1"])
    buf = io.BytesIO()
    wb.save(buf)
    check("teacher isn't the Exam Cell -> 403", multipart("/obe/exam-cell/marks", teacher, {"name": "CIE-1", "year": "2025-26"}, "w.xlsx", buf.getvalue())[0] == 403)
    s, d = multipart("/obe/exam-cell/marks", admin, {"name": "CIE-1", "kind": "internal", "year": "2025-26"}, "w.xlsx", buf.getvalue())
    res = {r["sheet"]: r for r in d.get("results", [])} if s == 200 else {}
    check("Exam Cell workbook: the course imported, an unknown code reported", res.get(CODE, {}).get("ok") and res.get("U00XX000ZZ", {}).get("ok") is False, d)
    n = con.execute("SELECT COUNT(*), MAX(students) FROM obe_assessments WHERE course_id = ? AND name = 'CIE-1'", (course_id,)).fetchone()
    check("re-import replaces the assessment (one CIE-1, now 2 students)", n == (1, 2), n)
    s, raw = call("GET", "/obe/exam-cell/template?name=CIE-1&programme=IT&year=2025-26", admin, raw=True)
    check("Exam Cell template workbook", s == 200 and raw[:2] == b"PK")

    s, fm = call("POST", "/feedback/forms", admin, {"kind": "programme_exit", "programme": "IT", "year": "2025-26"})
    form_id = fm.get("id")
    check("programme-exit survey: one rating per PO / PSO", s == 200 and form_id, fm)
    s, log = call("POST", "/obe/automation/run", admin)
    check("engine run: every step, no errors", s == 200 and not log["errors"] and {"syllabi", "drafts", "surveys", "actions"} <= set(log["steps"]), log)
finally:
    if form_id:
        call("DELETE", f"/feedback/forms/{form_id}", admin)
    if course_id:
        call("DELETE", f"/obe/courses/{course_id}", admin)
    con.execute("DELETE FROM obe_syllabus_courses WHERE code = ?", (CODE,))
    con.commit()
    left = con.execute("SELECT COUNT(*) FROM obe_courses WHERE code = ?", (CODE,)).fetchone()[0] + \
        con.execute("SELECT COUNT(*) FROM obe_drafts WHERE course_id = ?", (course_id or -1,)).fetchone()[0]
    print(f"throwaway course removed: {left == 0}")
    con.close()

print("\n" + ("ALL PASSED" if not failures else f"{len(failures)} FAILED: {failures}"))
sys.exit(1 if failures else 0)
