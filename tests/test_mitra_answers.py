"""Mitra's steady answers: reading the college PDFs (with page numbers and scans), the fixed replies for fees,
placements and NIRF, saved answers, the number check, and staff corrections. In-process on a throwaway copy of the
database, with a stand-in for the AI, so it costs nothing and never varies.

    python tests/test_mitra_answers.py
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
TMP = Path(tempfile.mkdtemp(prefix="mitra-answers-"))
a, b = sqlite3.connect(ROOT / "campussphere.db"), sqlite3.connect(TMP / "s.db")
a.backup(b)
a.close()
b.close()
os.environ.update({"DATABASE_URL": f"sqlite:///{(TMP / 's.db').as_posix()}", "PRIVATE_UPLOADS_DIR": str(TMP / "up"),
                   "STORAGE_BACKEND": "local", "PAYMENT_MODE": "test", "OBE_AUTOMATION": "0",
                   "BACKGROUND_CRAWLS": "false", "WARM_UTILIZATION_MODEL": "false"})
os.chdir(ROOT)

import pymupdf  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import backend.app.main as main  # noqa: E402
from backend.app.api.v1.endpoints import guide  # noqa: E402
from backend.app.college_docs.scraper import college_key  # noqa: E402
from backend.app.core import storage  # noqa: E402
from backend.app.core.security import create_access_token  # noqa: E402
from backend.app.db.session import Base, SessionLocal, engine  # noqa: E402
from backend.app.knowledge import answers, documents, search, service  # noqa: E402
from backend.app.knowledge.crawler import Fetched  # noqa: E402
from backend.app.knowledge.questions import FIXED_QUESTIONS  # noqa: E402
from backend.app.models.campus import UserModel  # noqa: E402
from backend.app.models.college_docs import CollegeDocumentModel as Doc  # noqa: E402
from backend.app.models.knowledge import KbAnswerModel, KbChunkModel, KbDocumentModel as Kb  # noqa: E402

assert "mitra-answers-" in str(engine.url), "not the throwaway copy"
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


# ── 1. The PDFs, page by page ──
print("\n— Reading PDFs —")
pdf = pymupdf.open()
pdf.new_page().insert_text((72, 100), "MVSR Engineering College\nZephyr Robotics Club handbook for the year 2025-26.\nAll members sign this page.")
pdf.new_page().insert_text((72, 100), "The Zephyr Robotics Club meets in the Innovation Hall every Friday.\nThe faculty adviser is Dr. Test Person, phone 9000012345.\n"
                           "Membership costs 250 rupees for one semester.")
scan = pymupdf.open()
scan.new_page().insert_text((72, 120), "The Zephyr trophy cupboard is kept in the\nPrincipal office on the ground floor.\nAsk the office assistant for the key.", fontsize=20)
picture = scan[0].get_pixmap(dpi=150).tobytes("png")
page = pdf.new_page()
page.insert_image(page.rect, stream=picture)
data = pdf.tobytes()

db.query(Doc).update({"active": False})                    # only this test's file
db.query(Kb).filter(Kb.source == "college").delete()
doc = Doc(url="https://mvsrec.edu.in/images/zephyr.pdf", title="Zephyr Handbook 2025-26", category="policies", kind="file",
          host="mvsrec.edu.in", page_title="Clubs", page_url="https://mvsrec.edu.in", stored_name="zephyr.pdf",
          content_type="application/pdf", size_bytes=len(data), sha256="one", active=True)
db.add(doc)
db.commit()
storage.save_bytes(college_key("zephyr.pdf"), data, "application/pdf")
stats = documents.index_college_files(say=lambda *_: None)
row = db.query(Kb).filter(Kb.url == doc.url).first()
check("the college's PDF is read into Mitra's knowledge", stats["read"] == 1 and row and row.source == "college", stats)
check("its title says which page lists it", row.title == "Clubs: Zephyr Handbook 2025-26", row.title)
pages = {h for (h,) in db.query(KbChunkModel.heading).filter(KbChunkModel.document_id == row.id)}
check("each passage knows its page", {"Page 1", "Page 2"} <= pages, pages)
if documents.ocr_ready():
    check("a scanned page is read too", "Page 3" in pages and "trophy" in row.text, (pages, stats))
    check("the scan is counted", stats["scanned_pages"] == 1, stats)
else:
    check("without OCR the scan is skipped and marked for later", stats["missed_pages"] == 1 and row.content_hash.endswith("+scans"), stats)
again = documents.index_college_files(say=lambda *_: None)
check("a file already read is not read again", again["read"] == 0 and again["unchanged"] == 1, again)
check("a website crawl can't overwrite a document that was read", service.store(db, Fetched(doc.url, "x", "link", "only a name")) is False
      and db.get(Kb, row.id).kind == "pdf")
hit = search.current().search("Who is the faculty adviser of the Zephyr Robotics Club?", 3)[0]
check("search returns the page and the year", hit["page"] == 2 and hit["year"] == 2026 or hit["year"] == 2025 and hit["page"] == 2, hit)

# ── 2. Short names, newer documents ──
print("\n— Search rules —")
branch = search.query_tokens("Who is the HOD of IT?")
check("'IT' is the department", "itbranch" in branch, branch)
check("'it' the word is not", "itbranch" not in search.query_tokens("Is it open?"))
check("'it department' in small letters is the department", "itbranch" in search.query_tokens("it department hod"))
two = [{"id": i, "title": f"Club rules {y}", "url": f"https://x/{y}", "kind": "pdf", "heading": "Page 1", "checked_at": None,
        "text": f"Members of the club must attend {n} meetings every year."} for i, (y, n) in enumerate([(2016, "five"), (2025, "nine")])]
ix = search.Index(two)
check("the newer document comes first", ix.search("club meetings rules")[0]["year"] == 2025)
check("an old year is found when it is asked for", ix.search("club meetings rules 2016")[0]["year"] == 2016)

# ── 3. Fixed replies ──
print("\n— Fixed replies —")
for q, topic in FIXED_QUESTIONS:
    lang = guide.detect_lang(q)
    got = answers.fixed_reply(db, q, lang)
    check(f"{q} → {topic or 'the documents'}", (got or {}).get("topic") == topic, got)
ai.calls = 0
replies = {ask("What is the B.E. fee?")["reply"] for _ in range(3)}
check("the fee reply is word for word the same, without the AI", len(replies) == 1 and ai.calls == 0 and "9160123598" in replies.copy().pop(), replies)
check("and shows the official page", ask("What is the B.E. fee?")["sources"][0]["url"].startswith("https://drive.google.com"))
site = " ".join(re_ for (re_,) in db.query(Kb.text).filter(Kb.source == "site"))
for topic, f in answers.FIXED.items():
    check(f"the {topic} contact details are still on the college website", all(s in site for s in f["said"]), f["said"])
    check(f"the {topic} reply exists in three languages", set(f["reply"]) == {"en-IN", "hi-IN", "te-IN"})
service.store(db, Fetched("upload://exam-fee.pdf", "Exam fee notice 2026", "pdf", "Exam fee details " * 5), "upload")
db.commit()
check("an exam-fee upload doesn't switch the tuition reply off", answers.fixed_reply(db, "What is the B.E. fee?", "en-IN") is not None)
service.store(db, Fetched("upload://fees.pdf", "Fee structure 2026-27", "pdf", "## Page 1\nThe B.E. tuition fee for 2026-27 is Rs. 1,11,111 a year for category A students."), "upload")
db.commit()
search.rebuild(db)
ai.query, ai.script = "tuition fee", ["In 2026-27, the B.E. tuition fee is ₹1,11,111 a year. Please confirm it with the office."]
got = ask("What is the B.E. tuition fee?")
check("once the fee structure is uploaded, she answers from it", "1,11,111" in got["reply"], got)

# ── 4. Saved answers ──
print("\n— Saved answers —")
Q1 = "Who is the faculty adviser of the Zephyr Robotics Club?"
ai.query, ai.script, ai.calls = "zephyr adviser", ["The adviser is Dr. Test Person, phone 9000012345."], 0
first = ask(Q1)
check("the first answer comes from the document, with its page", "9000012345" in first["reply"] and first["sources"][0]["page"] == 2
      and first["sources"][0]["url"].endswith("#page=2"), first)
ai.script, used = ["Something else entirely."], ai.calls
same = [ask(q) for q in (Q1, "who is the faculty adviser of zephyr robotics club", "Please tell me: who is the faculty adviser of the Zephyr Robotics Club")]
check("the same question gets the same answer, without the AI", all(s == first for s in same) and ai.calls == used, same)
student = db.query(UserModel).filter(UserModel.role == "student", UserModel.status == "active").first()
student.must_change_password = False
db.commit()
who = {"Authorization": "Bearer " + create_access_token(student.id, {"tv": student.token_version or 0})}
check("a signed-in student gets the same answer as a visitor", ask(Q1, who=who) == first)
ai.seen.clear()
ai.query, ai.script = "zephyr meeting", ["It meets every Friday in the Innovation Hall."]
ask("When does the Zephyr Robotics Club meet?", who=who, before=[{"role": "user", "content": "SECRET-EARLIER"}, {"role": "assistant", "content": "ok"}])
sent = json.dumps(ai.seen, ensure_ascii=False)
check("a general question is asked without the person's name or earlier chat", "SECRET-EARLIER" not in sent and student.name not in sent)
for q in ("How many seats are there in IT?", "What was the college's NAAC CGPA and until when is it valid?", "Who is the principal?", "How do I get admission to B.E.?"):
    check(f"can be saved: {q}", answers.standalone(q))
for q in ("What is my attendance?", "What about the fee for it?", "Is IT-2A free now?", "Who teaches DBMS in IT 2A?", "How do I apply for a bonafide?"):
    check(f"never saved: {q}", not answers.standalone(q))
n = db.query(KbAnswerModel).count()
ai.query, ai.script = "zephyr", ["The club meets on Friday."]
ask("What does it do on that day?", before=[{"role": "user", "content": Q1}, {"role": "assistant", "content": first["reply"]}])
check("a follow-up question isn't saved", db.query(KbAnswerModel).count() == n)
ai.script = ["Yes, call Dr. Test Person on 9000012345."]
got = ask("Can they help me with that?", before=[{"role": "user", "content": Q1}, {"role": "assistant", "content": first["reply"]}])
check("a number from earlier in the chat may be repeated", "9000012345" in got["reply"], got)

# ── 5. The number check ──
print("\n— Number check —")
ai.query, ai.script, ai.seen = "zephyr membership", ["Membership costs 900 rupees.", "Membership costs 250 rupees for a semester."], []
got = ask("How much does Zephyr membership cost?")
check("a wrong number is caught and corrected before anyone sees it", "250" in got["reply"] and "900" not in got["reply"], got)
ai.script = ["There are 777 members.", "There are 778 members."]
got = ask("How many members does the Zephyr club have?")
check("a number she can't support is never said", got["reply"] == answers.NOT_SURE["en-IN"], got)
check("and that reply isn't saved", not db.query(KbAnswerModel).filter(KbAnswerModel.question.like("How many members%")).first())
check("phone numbers match with or without spaces", answers.unsupported_numbers("Call 90000 12345", ["9000012345"]) == [])
check("years and leading zeros are understood", answers.unsupported_numbers("In 2023-2024, from 7:30 to 07:00, CGPA 2.5", ["2023-24, 07:30 to 7:00 PM, 2.50"]) == [])
D = answers.unsupported_dates
letter = ["grade valid up to [unclear] 14, 2024 Date: July 15, 2019. Grant 15 - 06 - 2022, approved 28-Jun-2025, today is 24 December 2026"]
check("a month the scan doesn't show is caught", D("It is valid up to 14 December 2024.", letter) == ["14 December 2024"], D("It is valid up to 14 December 2024.", letter))
check("dates that are written there pass", D("On 15 July 2019, June 15, 2022, 28 June 2025 and in July 2019.", letter) == [], D("On 15 July 2019, June 15, 2022, 28 June 2025 and in July 2019.", letter))
check("a wrong month in Hindi or Telugu is caught", D("14 दिसंबर 2024", letter) and D("14 డిసెంబర్ 2024", letter))
check("the word 'may' is not a date", D("You may call 9000012345 and it may change.", letter) == [])
check("Hindi and Telugu digits are understood", answers.unsupported_numbers("२५० రూ ౨౫౦", ["250"]) == [])

# ── 6. When the documents change, and staff corrections ──
print("\n— Changes and corrections —")
admin = db.query(UserModel).filter(UserModel.role == "admin", UserModel.status == "active").first()
admin.must_change_password = False
db.commit()
boss = {"Authorization": "Bearer " + create_access_token(admin.id, {"tv": admin.token_version or 0})}
rows = client.get("/api/v1/knowledge/answers", headers=boss).json()
mine = next(r for r in rows if r["question"] == Q1)
check("staff see saved answers with how often they were given", mine["times"] >= 5 and mine["current"], mine)
check("students can't", client.get("/api/v1/knowledge/answers", headers=who).status_code == 403)
service.store(db, Fetched("https://mvsrec.edu.in/new", "New page", "html", "A new page about nothing in particular, long enough to keep."), "site")
db.commit()
search.rebuild(db)
ai.query, ai.script, ai.calls = "zephyr adviser", ["Dr. Test Person advises the club: 9000012345."], 0
got = ask(Q1)
check("when the documents change, the answer is worked out again", ai.calls > 0 and got["reply"].startswith("Dr. Test Person advises"), got)
r = client.put(f"/api/v1/knowledge/answers/{mine['id']}", headers=boss, json={"reply": "Please ask the club room."})
check("staff can correct an answer", r.status_code == 200 and r.json()["pinned"] and r.json()["by_name"] == admin.name, r.text)
service.store(db, Fetched("https://mvsrec.edu.in/new2", "Newer page", "html", "Another new page about nothing in particular, long enough."), "site")
db.commit()
search.rebuild(db)
check("a correction stays when the documents change", ask(Q1)["reply"] == "Please ask the club room.")
check("a student can't correct answers", client.put(f"/api/v1/knowledge/answers/{mine['id']}", headers=who, json={"reply": "hacked it"}).status_code == 403)
check("an answer can be forgotten", client.delete(f"/api/v1/knowledge/answers/{mine['id']}", headers=boss).status_code == 200
      and not any(r["id"] == mine["id"] for r in client.get("/api/v1/knowledge/answers", headers=boss).json()))
doc = db.get(Doc, doc.id)
doc.active = False
db.commit()
gone = documents.index_college_files(say=lambda *_: None)
check("a PDF the website drops is dropped here too", gone["removed"] == 1 and not db.query(Kb).filter(Kb.url == doc.url).first(), gone)

print(f"\n{'ALL PASSED' if not fails else str(len(fails)) + ' FAILED: ' + '; '.join(fails)}")
sys.exit(1 if fails else 0)
