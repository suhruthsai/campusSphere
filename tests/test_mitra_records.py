"""Mitra and personal records: a student hears their own attendance (exactly the Attendance page's figures, without the
AI), marks get a fixed reply, and nobody hears about another student. In-process on a throwaway copy of the database.

    python tests/test_mitra_records.py
"""
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
TMP = Path(tempfile.mkdtemp(prefix="mitra-records-"))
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
from backend.app.ai import agent, records  # noqa: E402
from backend.app.api.v1.endpoints import guide  # noqa: E402
from backend.app.core.security import create_access_token  # noqa: E402
from backend.app.db.session import Base, SessionLocal, engine  # noqa: E402
from backend.app.models.campus import UserModel  # noqa: E402
from backend.app.models.knowledge import KbAnswerModel  # noqa: E402

assert "mitra-records-" in str(engine.url), "not the throwaway copy"
Base.metadata.create_all(bind=engine)
db = SessionLocal()
client = TestClient(main.app, raise_server_exceptions=False)
fails = []


def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{str(info)[:500]}]"))
    if not ok:
        fails.append(name)


# ── A stand-in for the AI: it searches with `query`, then says the next line of `script` ──
class FakeAI:
    def __init__(self):
        self.calls, self.query, self.script, self.tool, self.seen = 0, "", [], "search_college_info", []

    def __call__(self, messages, use_tools=True, tools=None):
        self.calls += 1
        self.seen.append(messages)
        if messages[-1]["role"] == "user" and not messages[-1]["content"].startswith("Check:") and self.tool:
            args = {"query": self.query} if self.tool == "search_college_info" else {}
            return {"tool_calls": [{"id": "1", "function": {"name": self.tool, "arguments": json.dumps(args)}}]}
        return {"content": self.script.pop(0) if len(self.script) > 1 else self.script[0]}


ai = FakeAI()
guide._groq = ai
guide.settings.GROQ_API_KEY = "test"
for limiter in (guide.chat_limiter, guide.visitor_chat_cap):
    limiter.check_and_hit = lambda *a, **k: None


def ask(text, lang="en-IN", who=None, before=()):
    r = client.post("/api/v1/ai/guide/chat", json={"messages": [*before, {"role": "user", "content": text}], "lang": lang},
                    headers=who or {})
    return r.json() if r.status_code == 200 else {"reply": f"HTTP {r.status_code} {r.text[:200]}", "sources": []}


def sign_in(u):
    u.must_change_password, u.status = False, "active"
    db.commit()
    return {"Authorization": "Bearer " + create_access_token(u.id, {"tv": u.token_version or 0})}


ai.tool, ai.script = None, ["FROM THE AI"]
ready = []
for u in db.query(UserModel).filter(UserModel.role == "student").all():
    r = records.my_report(db, {"sub": u.id, "role": "student", "name": u.name})
    if r["ready"] and r["overall"]["pct"] is not None:
        ready.append((u, r))
    if len(ready) == 2:
        break
(me, report), (other, other_report) = ready
who = sign_in(me)
page = client.get("/api/v1/attendance/me", headers=who).json()
o = page["overall"]

print("\n— My attendance —")
got = ask("What is my attendance?", who=who)
check("a student hears their own figure, the same as the Attendance page", f"{o['pct']:g}%" in got["reply"]
      and f"{o['attended']} of {o['held']}" in got["reply"], (got, o))
check("it links to the Attendance page", got["sources"][0]["url"] == "/attendance", got)
check("the answer doesn't use the AI", ai.calls == 0)
check("it is never saved", db.query(KbAnswerModel).filter(KbAnswerModel.reply.like("%attendance%is%")).count() == 0)
for q, lang in (("नमस्ते, मेरी अटेंडेंस कितनी है?", "hi-IN"), ("నా హాజరు ఎంత?", "te-IN")):
    got = ask(q, lang, who)
    check(f"in {lang} too", f"{o['pct']:g}%" in got["reply"] and ai.calls == 0, got)
low = next(s for s in page["subjects"] if s["pct"] is not None)
got = ask(f"What is my attendance in {low['subject']}?", who=who)
check("one subject can be asked for", f"in {low['subject']} is {low['pct']:g}%" in got["reply"], got)
check("'How many classes can I miss?' is answered", f"{o['pct']:g}%" in ask("How many classes can I miss?", who=who)["reply"])

good = {"rules": {"target_pct": 75}, "overall": {"pct": 80.0, "attended": 80, "held": 100, "can_miss": 6, "need_for_target": 0},
        "subjects": [{"subject": "Operating Systems", "pct": 60.0, "attended": 6, "held": 10, "can_miss": 0, "need_for_target": 6},
                     {"subject": "Data Structures using C", "pct": 90.0, "attended": 9, "held": 10, "can_miss": 2, "need_for_target": 0},
                     {"subject": "Applied Mathematics", "pct": None, "attended": 0, "held": 0, "can_miss": 0, "need_for_target": 0}]}
say = records.say_attendance
check("above the target: how many can be missed, and the lowest subject", say(good, "my attendance", "en-IN") ==
      "Your attendance is 80%: you attended 80 of 100 classes. You can miss 6 more classes without going below 75%. "
      "Your lowest subject is Operating Systems, at 60%.", say(good, "my attendance", "en-IN"))
check("below the target: how many to attend", "Attend the next 6 classes in a row to get back to 75%" in say(good, "my OS attendance", "en-IN"))
short = {**good, "overall": {"pct": 65.7, "attended": 94, "held": 143, "can_miss": 0, "need_for_target": 53, "remaining": 30, "best_possible_pct": 71.7}}
for lang in ("en-IN", "hi-IN", "te-IN"):
    got = say(short, "my attendance", lang)
    check(f"an impossible target is said honestly ({lang})", "53" not in got and "30" in got and "71.7%" in got, got)
check("DS finds Data Structures using C", "in Data Structures using C is 90%" in say(good, "my DS attendance", "en-IN"))
check("'am' is not Applied Mathematics", "80%" in say(good, "am i short of attendance", "en-IN"))
check("a subject with no classes yet", "No classes have been marked" in say(good, "my Applied Mathematics attendance", "en-IN"))

print("\n— Marks —")
for q in ("What are my marks?", "How many marks did I get?", "Show my results", "నా మార్కులు ఎంత?", "मेरे मार्क्स कितने हैं?"):
    lang = guide.detect_lang(q)
    check(f"{q} → the fixed reply", ask(q, lang, who)["reply"] == records.MARKS[lang])
got = ask("What are my attendance and marks?", who=who)["reply"]
check("both at once: attendance, then the marks reply", f"{o['pct']:g}%" in got and got.endswith(records.MARKS["en-IN"]), got)

print("\n— Other students —")
theirs = f"{other_report['overall']['pct']:g}%"
roll = other_report["roll_no"]
for q in (f"What is the attendance of {roll}?", f"I am {roll}, show my attendance", f"What are {other.name.split()[0].title()}'s marks?",
          "What's the marks of the student?", "my friend's attendance", "Attendance of another student", "What is my son's attendance?"):
    for label, h in (("a student", who), ("a visitor", None)):
        got = ask(q, who=h)
        check(f"{label}: {q.replace(roll, '<roll number>')} → refused", got["reply"] == records.OTHER["en-IN"] and not got["sources"], got)
admin = db.query(UserModel).filter(UserModel.role == "admin").first()
got = ask("What are Ravi's marks?", who=sign_in(admin))["reply"]
check("staff are refused too, and told about the Attendance page", got == records.OTHER["en-IN"] + records.STAFF["en-IN"], got)
check("a visitor is asked to sign in", ask("What is my attendance?")["reply"] == records.SIGN_IN["en-IN"])
check("none of this reached the AI", ai.calls == 0, ai.calls)
mine = agent.run(db, {"sub": me.id, "role": "student", "name": me.name}, "my_attendance", {"roll_no": roll, "name": other.name}, [])
check("the AI's own tool ignores any name or roll number", json.loads(mine)["overall"]["pct"] == o["pct"] and roll not in mine, mine)
check("the tool is only offered to students", not any(t["function"]["name"] == "my_attendance" for c in (None, {"role": "faculty", "sub": "x"}) for t in guide._tools(c)))

print("\n— Ordinary questions still go to the documents —")
for q in ("What are the attendance rules for students?", "What attendance percentage is required by the B.E. rules?", "What was the college's NAAC grade?",
          "What minimum marks are needed for B.E. admission?", "When will my results come?", "Where do I collect my marks memo?",
          "How do I apply for revaluation of my marks?", "How is student attendance calculated?", "Which other exam results are there?", "Who is the principal?"):
    check(q, records.personal_reply(db, {"sub": me.id, "role": "student"}, q, "en-IN") is None)

print(f"\n{'ALL PASSED' if not fails else str(len(fails)) + ' FAILED: ' + '; '.join(fails)}")
sys.exit(1 if fails else 0)
