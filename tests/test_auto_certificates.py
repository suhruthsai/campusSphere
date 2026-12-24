"""Automatic certificates: the checks, the three routes (issued at once, HOD only, full), the Principal's switch, the
one-time parent / gender question, cancelling a certificate, bulk approval, reminders and Mitra. In-process on a
throwaway copy of the database.

    python tests/test_auto_certificates.py
"""
import json
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
TMP = Path(tempfile.mkdtemp(prefix="auto-cert-"))
a, b = sqlite3.connect(ROOT / "campussphere.db"), sqlite3.connect(TMP / "s.db")
a.backup(b)
a.close()
b.close()
os.environ.update({"DATABASE_URL": f"sqlite:///{(TMP / 's.db').as_posix()}", "PRIVATE_UPLOADS_DIR": str(TMP / "up"),
                   "STORAGE_BACKEND": "local", "PAYMENT_MODE": "test", "OBE_AUTOMATION": "0",
                   "BACKGROUND_CRAWLS": "false", "WARM_UTILIZATION_MODEL": "false"})
os.chdir(ROOT)

from fastapi.testclient import TestClient  # noqa: E402

import backend.app.main as main  # noqa: E402
from backend.app.ai import agent, brief  # noqa: E402
from backend.app.api.v1.endpoints import attendance as att  # noqa: E402
from backend.app.core.campus_time import campus_today  # noqa: E402
from backend.app.core.security import create_access_token  # noqa: E402
from backend.app.db.session import SessionLocal, engine  # noqa: E402
from backend.app.models.campus import UserModel  # noqa: E402
from backend.app.models.leaving import DocumentFeeModel, ExitModel  # noqa: E402
from backend.app.models.services import (  # noqa: E402
    ApproverAssignmentModel, DocumentRequestModel as R, RosterEntryModel, ServiceSettingModel, StudentProfileModel as P,
)

assert "auto-cert-" in str(engine.url), "not the throwaway copy"
db = SessionLocal()
client = TestClient(main.app, raise_server_exceptions=False)
fails = []


def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{str(info)[:400]}]"))
    if not ok:
        fails.append(name)


def auth(u):
    u.must_change_password, u.status = False, "active"
    db.commit()
    return {"Authorization": "Bearer " + create_access_token(u.id, {"tv": u.token_version or 0})}


def call(method, path, who=None, **kw):
    r = client.request(method, "/api/v1" + path, headers=who or {}, **kw)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, r.content


holder = lambda role, dept=None: db.get(UserModel, db.query(ApproverAssignmentModel).filter(  # noqa: E731
    ApproverAssignmentModel.role == role, ApproverAssignmentModel.department == dept).first().user_id)
principal, hod_it, hod_cse = holder("principal"), holder("hod", "IT"), holder("hod", "CSE")
prin_h, hod_h, cse_h = auth(principal), auth(hod_it), auth(hod_cse)
admin = auth(db.query(UserModel).filter(UserModel.role == "admin").first())
db.query(ServiceSettingModel).delete()
db.query(DocumentFeeModel).filter(DocumentFeeModel.doc_type.in_(["bonafide", "noc"])).delete()

# IT students with a matching roll-list row, no personal details, no leaving record and no real requests of their own
norm = lambda s: "".join(c for c in s.lower() if "a" <= c <= "z")  # noqa: E731
busy = {x for (x,) in db.query(R.student_id)} | {x for (x,) in db.query(ExitModel.user_id)}
pool = [(u, p) for u, p, e in db.query(UserModel, P, RosterEntryModel).filter(P.user_id == UserModel.id, RosterEntryModel.roll_no == P.roll_no,
        P.department == "IT", P.parent_name.is_(None), P.gender.is_(None)).order_by(P.roll_no) if u.id not in busy and norm(u.name) == norm(e.name)]
(s1, p1), (s2, p2), (s3, p3), (s4, p4), (s5, p5), (s6, p6) = pool[:6]
h1, h2, h3, h4, h5, h6 = (auth(s) for s in (s1, s2, s3, s4, s5, s6))
me = {"parent_name": "Test Parent", "gender": "female"}
bon = {"doc_type": "bonafide", "purpose": "Bank account opening"}
new = lambda who, body, **more: call("POST", "/services/requests", who, json={**body, **more})  # noqa: E731
peek = lambda who, body: call("POST", "/services/requests/check", who, json=body)  # noqa: E731
total = lambda: db.query(R).count()  # noqa: E731

# ── 1. The switch: off at first; only the Principal or an admin ──
before = total()
s, d = peek(h1, bon)
check("off at first: an everyday bonafide needs only the HOD", s == 200 and d["auto"]["route"] == "one" and [x["label"] for x in d["steps"]] == ["HOD"], (s, d))
check("the preview creates nothing and doesn't need the parent's name", total() == before)
flip = lambda who, on: call("PUT", "/services/auto-issue", who, json={"enabled": on})  # noqa: E731
check("students and HODs can't switch it", [flip(h, True)[0] for h in (h1, hod_h)] == [403, 403])
s, d = flip(prin_h, True)
check("the Principal switches it on, by name", s == 200 and d["enabled"] and d["by_name"] == principal.name and d["by_role"] == "Principal", d)

# ── 2. Issued at once ──
s, d = new(h1, bon)
check("parent's name and gender are asked first", s == 400 and "parent's name and gender" in d["detail"], (s, d))
s, d = new(h1, bon, parent_name=" a ", gender="female")
check("a one-letter parent's name isn't enough", s == 400, (s, d))
s, c1 = new(h1, bon, **me)
check("issued at once with no approver", s == 200 and c1["status"] == "approved" and c1["steps"] == [] and c1["issued_at"] and c1["verify_code"]
      and c1["ref_no"].startswith("MVSR/BON/"), (s, c1))
check("a parent's name nobody confirmed is left off", c1["student"]["parent_name"] is None and c1["auto"]["notes"], c1["auto"])
s, prof = call("GET", "/services/me/profile", h1)
check("the answers are remembered", prof["complete"] and prof["parent_name"] == "Test Parent" and prof["gender"] == "female", prof)
s, pdf = call("GET", f"/services/requests/{c1['id']}/pdf", h1)
check("the PDF downloads", s == 200 and pdf[:4] == b"%PDF", s)
(TMP / "instant.pdf").write_bytes(pdf)
from pypdf import PdfReader  # noqa: E402

text = lambda raw: "\n".join(pg.extract_text() for pg in PdfReader(__import__("io").BytesIO(raw)).pages)  # noqa: E731
t = text(pdf)
check("the PDF says no person approved it, and who switched the rule on", "ISSUED AUTOMATICALLY" in t and principal.name in t
      and "Digitally approved by" not in t and "PRINCIPAL" not in t and "Test Parent" not in t, t)
s, v = call("GET", f"/services/verify/{c1['verify_code']}")
check("the QR page: valid and automatic", v["valid"] and v["automatic"] and v["approved_by"] == [], v)
s, d = new(h1, bon)
check("a double click doesn't issue a second one", s == 409 and c1["ref_no"] in d["detail"], (s, d))
db.expire_all()
db.get(R, c1["id"]).issued_at = datetime.utcnow() - timedelta(days=2)
db.commit()
s, d = new(h1, bon)
check("the same certificate again goes to people", s == 200 and d["status"] == "in_review" and d["auto"]["route"] == "full"
      and any(c1["ref_no"] in (c["note"] or "") for c in d["auto"]["checks"] if not c["ok"]), (s, d))
s, d = new(h1, {"doc_type": "bonafide", "purpose": "Education loan"})
check("another purpose is issued at once, without asking again", s == 200 and d["status"] == "approved", (s, d))
db.get(RosterEntryModel, p2.roll_no).father_name = "TEST PARENT"
db.commit()
s, d = new(h2, bon, **me)
check("a parent's name the college has is printed", d["student"]["parent_name"] == "Test Parent" and not d["auto"].get("notes"), d)

# ── 3. A failed check never rejects: it goes to people ──
FULL = ["mentor", "hod", "principal"]
roles = lambda d: [x["role"] for x in d["steps"]]  # noqa: E731


def bad(d):
    return [c["note"] for c in d["auto"]["checks"] if not c["ok"]]


s, d = new(h3, {"doc_type": "bonafide", "purpose": "Other", "details": {"purpose_details": "Visa letter"}}, **me)
check("an unusual purpose takes the full route", s == 200 and roles(d) == FULL and d["auto"]["route"] == "full" and not bad(d), (s, d))
real_name, s3.name = s3.name, "Someone Else"
db.commit()
s, d = peek(h3, bon)
check("a name that differs from the roll list", d["auto"]["route"] == "full" and "name is different" in bad(d)[0], d)
s3.name, real_year = real_name, p3.year
p3.year = 2 if real_year != 2 else 3
db.commit()
s, d = peek(h3, bon)
check("a year that differs from the roll list", d["auto"]["route"] == "full" and "doesn't match" in bad(d)[0], d)
p3.year = real_year
leaving = ExitModel(user_id=s3.id, reason="Discontinued", leaving_date=campus_today(), department="IT")
db.add(leaving)
db.commit()
s, d = peek(h3, bon)
check("a student who is leaving", d["auto"]["route"] == "full" and "Leaving" in bad(d)[0], d)
db.delete(leaving)
db.add(DocumentFeeModel(doc_type="bonafide", amount=50))
db.commit()
s, d = peek(h3, bon)
check("with a fee, the HOD confirms it", d["auto"]["route"] == "one" and d["amount"] == 50, d)
db.query(DocumentFeeModel).filter(DocumentFeeModel.doc_type == "bonafide").delete()
db.commit()

# ── 4. NOCs ──
day = lambda n: (campus_today() + timedelta(days=n)).isoformat()  # noqa: E731
noc = lambda purpose, start=None, end=None: {"doc_type": "noc", "purpose": purpose, "details": {"organization": "Acme",  # noqa: E731
                                             **({"from_date": day(start), "to_date": day(end)} if start is not None else {})}}
real_report, pct = att.student_report, [90.0]
att.student_report = lambda *a: {"overall": {"pct": pct[0], "held": 0}, "rules": {"target_pct": 75}}
for name, body, want in (("passport", noc("Passport"), "one"), ("entrance exam", noc("Higher studies / entrance exam"), "one"),
                         ("3-day hackathon", noc("Hackathon / competition", 2, 4), "one"), ("4-day hackathon", noc("Hackathon / competition", 2, 5), "full"),
                         ("internship", noc("Internship", 5, 60), "full"), ("part-time work", noc("Part-time work", 5, 60), "full")):
    s, d = peek(h4, body)
    check(f"NOC, {name}: {want}", s == 200 and d["auto"]["route"] == want and not bad(d), (s, d))
s, d = peek(h4, noc("Hackathon / competition", -2, 0))
check("an NOC for dates already past", d["auto"]["route"] == "full" and "already passed" in bad(d)[0], d)
s, d = peek(h4, noc("Internship", 1, 500))
check("an NOC longer than a year", "more than a year" in bad(d)[0], d)
for value, words in ((74.9, "below 75%"), (None, "No attendance")):
    pct[0] = value
    s, d = peek(h4, noc("Passport"))
    check(f"attendance {value}: full route", d["auto"]["route"] == "full" and words in bad(d)[0], d)
pct[0] = 75.0
s, d = peek(h4, noc("Passport"))
check("exactly 75% is enough", d["auto"]["route"] == "one", d)
att.student_report = real_report
s, d = peek(h4, noc("Passport"))
check("the real attendance record is read", s == 200 and any("ttendance" in (c["note"] or "") for c in d["auto"]["checks"]), (s, d))
att.student_report = lambda *a: {"overall": {"pct": 90.0, "held": 0}, "rules": {"target_pct": 75}}
s, n1 = new(h4, noc("Passport"), **me)
check("one approval: it goes straight to the HOD", s == 200 and roles(n1) == ["hod"] and n1["current_approver"] == hod_it.name, (s, n1))
s, d = call("POST", f"/services/requests/{n1['id']}/approve", hod_h, json={})
check("the HOD's approval issues it", s == 200 and d["status"] == "approved", (s, d))
t = text(call("GET", f"/services/requests/{n1['id']}/pdf", h4)[1])
check("its PDF is signed as the HOD, not the Principal", "HEAD OF THE DEPARTMENT, IT" in t and hod_it.name in t and "PRINCIPAL" not in t, t)

# ── 5. Cancelling a certificate ──
revoke = lambda who, i, why="Issued by mistake": call("POST", f"/services/requests/{i}/revoke", who, json={"reason": why})  # noqa: E731
check("not by the student or another department's HOD", [revoke(h, c1["id"])[0] for h in (h1, cse_h)] == [403, 403])
check("a reason is needed", revoke(hod_h, c1["id"], " no ")[0] == 422)
locker = lambda: [i["ref"] for i in call("GET", "/locker", h1)[1]["items"]]  # noqa: E731
check("before: it's in the student's locker", f"req:{c1['id']}" in locker())
s, d = revoke(hod_h, c1["id"])
check("the student's HOD cancels it", s == 200 and d["status"] == "revoked" and d["revoked"]["by_name"] == hod_it.name, (s, d))
s, v = call("GET", f"/services/verify/{c1['verify_code']}")
check("the QR page says it was cancelled", v == {"valid": False, "revoked": True}, v)
check("no more PDF, and gone from the locker", call("GET", f"/services/requests/{c1['id']}/pdf", h1)[0] == 400 and f"req:{c1['id']}" not in locker())
check("not twice, and not one still in review", revoke(hod_h, c1["id"])[0] == 400 and revoke(admin, db.query(R).filter(R.status == "in_review").first().id)[0] == 400)
items = call("GET", "/ai/brief", h1)[1]["items"]
check("the student is told", any("cancelled by the college" in i["text"] for i in items), items)

# ── 6. Several at once, only at one's own desk ──
mine = [new(h, noc("Higher studies / entrance exam"), **me)[1]["id"] for h in (h4, h5, h6)]
other = db.query(R).filter(R.status == "in_review").all()
other = next(r.id for r in other if r.steps[r.current_step]["approver_id"] not in (hod_it.id, principal.id))
s, d = call("POST", "/services/approvals/bulk-approve", hod_h, json={"ids": mine + [mine[0], other, 999999]})
check("three approved together, the rest refused", s == 200 and d["approved"] == 3 and [r["ok"] for r in d["results"]] == [True] * 3 + [False] * 2, (s, d))
s, d = call("POST", "/services/approvals/bulk-approve", admin, json={"ids": [other]})
check("an admin can't bulk-approve at other people's desks", d["approved"] == 0, d)
check("at most 50 at a time", call("POST", "/services/approvals/bulk-approve", hod_h, json={"ids": list(range(51))})[0] == 422)

# ── 7. Reminders and the HOD's alert ──
r = db.get(R, other)
db.query(R).filter(R.status == "in_review", R.id != other).update({"status": "cancelled"}, synchronize_session=False)
r.student = {**r.student, "department": "IT"}
who = db.get(UserModel, r.steps[r.current_step]["approver_id"])


def lines(user, hours):
    db.query(R).filter(R.id == other).update({"step_since": datetime.utcnow() - timedelta(hours=hours)}, synchronize_session=False)
    db.commit()
    db.expire_all()
    return {i["kind"]: i for i in brief._faculty(db, {"sub": user.id, "role": user.role, "name": user.name})}


check("23 h: a plain line for the approver", lines(who, 23)["approvals"]["tone"] == "info")
check("25 h: the approver is reminded, the HOD isn't told yet", lines(who, 25)["approvals"]["tone"] == "warn" and "stuck" not in lines(hod_it, 25))
got = lines(hod_it, 49)
check("49 h: the HOD is told who has it", "stuck" in got and who.name in got["stuck"]["text"], got)
check("another department's HOD isn't", "stuck" not in lines(hod_cse, 49))
s, o = call("GET", "/services/approvals/overview", hod_h)
check("the HOD's page lists it", s == 200 and [x["id"] for x in o["late"]] == [other] and not o["can_switch"], o.get("late"))
check("the HOD sees only the department's certificates", o["issued"] and all(x["student"]["department"] == "IT" for x in o["issued"]))
s, o = call("GET", f"/services/approvals/overview?search={p4.roll_no}", prin_h)
check("the Principal can search and switch", o["can_switch"] and o["issued"] and all(x["student"]["roll_no"] == p4.roll_no for x in o["issued"]), o)
check("others see nothing there", call("GET", "/services/approvals/overview", h1)[1]["oversees"] is False)

# ── 8. Mitra ──
cur = {"sub": s6.id, "role": "student", "name": s6.name}
p6.parent_name = p6.gender = None
db.commit()
ask = {"doc_type": "bonafide", "purpose": "Passport application"}
out = json.loads(agent.prepare(db, cur, ask, []))
check("Mitra asks for what is missing", not out["prepared"] and "parent's name and gender" in out["problem"], out)
props, n = [], total()
out = json.loads(agent.prepare(db, cur, {**ask, **me}, props))
check("then prepares it and says it will be issued at once", out["prepared"] and "issued at once" in out["first_desk"] and total() == n, out)
s, d = call("POST", "/ai/guide/confirm", h6, json={"token": props[0]["token"]})
check("one tap on Confirm issues it", s == 200 and d["status"] == "approved", (s, d))
check("confirming twice doesn't issue two", call("POST", "/ai/guide/confirm", h6, json={"token": props[0]["token"]})[0] == 409)

# ── 9. Switching off, and other documents ──
flip(admin, False)
s, d = peek(h5, bon)
check("switched off: back to the HOD", d["auto"]["route"] == "one", d)
check("certificates already issued stay valid", call("GET", f"/services/verify/{d and db.query(R).filter(R.student_id == s6.id, R.doc_type == 'bonafide').first().verify_code}")[1]["valid"])
s, d = peek(h5, {"doc_type": "moi", "purpose": "Employment"})
check("other documents keep their own approvers", s == 200 and d["auto"] is None and [x["label"] for x in d["steps"]] == ["HOD", "Principal"], (s, d))
s, d = peek(h5, {"doc_type": "tc", "purpose": "Employment"})
check("a TC still needs no-dues first", s == 400 and "no-dues" in d["detail"], (s, d))

db.close()
print(f"\nPDF: {TMP / 'instant.pdf'}\n" + ("ALL PASSED" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
