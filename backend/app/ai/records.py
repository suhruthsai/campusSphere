"""
Mitra and personal records. The server answers these itself, without the AI, so the figures are exactly those of the
Attendance page and nobody's record is sent out to answer them:

  - "What is my attendance?" (also in one subject, or "how many classes can I miss?"): the signed-in student's own;
  - "What are my marks?": a fixed reply, as the app doesn't show students their marks;
  - anyone else's attendance or marks: a fixed refusal, whoever asks.

Who the student is comes only from the login, never from a name or roll number in the question.
"""
import re

from sqlalchemy.orm import Session

_ATT = r"attendance|अटेंडेंस|अटेंडेन्स|उपस्थिति|हाज़िरी|हाजिरी|హాజరు|అటెండెన్స్"
# "marks", or "mark" as a noun ("my mid mark"): "mark it as signed" is not about marks
_MARKS = r"(?<!\bto )\bmarks\b(?!\s+(?:memo|sheet|list))|\b(?:my|what|exam|internal|external|mid|total|lab)\s+mark\b(?!\s+(?:memo|sheet|list))|\bcgpa\b|\bsgpa\b|\bgrades?\b|\bresults?\b|\bbacklogs?\b|मार्क्स|अंक\b|रिजल्ट|మార్కు|మార్క్స్|ఫలిత|రిజల్ట్"
_MINE = r"\b(my|mine)\b|\b(did|do|have|am|can|should|must|will)\s+i\b|मेरा|मेरी|मेरे|मुझे|\bनా\b|నా\s|నాకు|నేను"
_SKIP = r"how many (?:more )?classes (?:can|do|should|must) i\b|\bcan i (?:miss|skip|bunk)\b.*\bclass"

# Rules and procedures are questions for the documents (or the staff), not for the student's record
_ATT_GENERAL = r"\brules?\b|required|requirement|minimum|condonation|calculat|regulation|\bmark\s+(?:the\s+|my\s+)?attendance|wrong|mistake|correct|medical|\bcontact\b|\bwho (?:do|should|can)\b"
_MARKS_GENERAL = (r"admission|eligib|\bseats?\b|eamcet|eapcet|\becet\b|\bicet\b|\bjee\b|intermediate|\b10th\b|\b12th\b|\bssc\b|revaluation|photocopy|"
                  r"certificate|transcript|convert|calculat|\brules?\b|minimum|required|\bwhen\b|naac|college'?s")

_PEOPLE = r"student|friend|classmate|class ?mate|roommate|brother|sister|cousin|son|daughter|child|kid|ward|senior|junior|someone|somebody|another|other"
_RECORD = r"attendance|marks?|cgpa|sgpa|grades?|results?|backlogs?"
ROLL = r"\b\d{4}[- ]?\d{2}[- ]?\d{3}[- ]?\d{3}\b|\b\d{4}-\d{2}-\d{3}\b|\b[a-z]{3}-[a-z]{3,6}-\d{2}-\d{3}\b"
_SECTION = r"\b(?:it|cse|ece|eee|civil|mech|ce|me)[- ]?[1-4][- ]?[a-d]?\b"
# Words that are also somebody's name, beside "marks" or "attendance"
_ALSO_WORDS = {"grace", "are", "honey", "glory", "all", "and", "bala", "rank", "may", "any", "has", "lab", "one", "the", "good", "best", "full", "total",
               "sem", "low", "high", "pass", "min", "max", "exam", "show", "get", "see", "less", "more", "day", "new", "old", "out", "how", "give"}
# Capitalised words after "marks of ..." that are not people
_NOT_A_NAME = {"mvsr", "the", "college", "university", "osmania", "department", "civil", "mechanical", "electrical", "electronics", "computer",
               "information", "semester", "sem", "first", "second", "third", "fourth", "final", "internal", "external", "naac", "nba", "nirf",
               "it", "cse", "ece", "eee", "mba", "be", "me", "btech", "mtech", "all", "each", "every", "students", "engineering", "campus", "admission",
               "eamcet", "eapcet", "jee", "ssc", "inter", "mid", "lab", "today", "year", "class", "section", "what", "that", "who", "how", "where",
               "there", "let", "here", "when", "it's", "i", "ou", "cbse", "icse", "ug", "pg", "exam", "exams", "this", "last", "principal"}

OTHER = {
    "en-IN": "I can only show your own details, after you sign in as a student. I can't share another student's attendance or marks.",
    "hi-IN": "मैं सिर्फ़ आपकी अपनी जानकारी दिखा सकती हूँ, वह भी स्टूडेंट लॉगिन के बाद। किसी दूसरे स्टूडेंट की अटेंडेंस या मार्क्स मैं नहीं बता सकती।",
    "te-IN": "మీరు స్టూడెంట్‌గా లాగిన్ అయ్యాక మీ సొంత వివరాలు మాత్రమే చూపగలను. మరొక విద్యార్థి హాజరు లేదా మార్కులు చెప్పలేను.",
}
STAFF = {
    "en-IN": " Staff can see the sections they teach or manage on the Attendance page.",
    "hi-IN": " स्टाफ़ अपने सेक्शन की अटेंडेंस, अटेंडेंस पेज पर देख सकते हैं।",
    "te-IN": " సిబ్బంది తమ సెక్షన్ల హాజరును అటెండెన్స్ పేజీలో చూడవచ్చు.",
}
MARKS = {
    "en-IN": "I can't show marks here. Please check with your department or the Exam Branch.",
    "hi-IN": "मैं यहाँ मार्क्स नहीं दिखा सकती। कृपया अपने डिपार्टमेंट या एग्ज़ाम ब्रांच से पूछिए।",
    "te-IN": "మార్కులు ఇక్కడ చూపలేను. దయచేసి మీ డిపార్ట్‌మెంట్‌లో లేదా ఎగ్జామ్ బ్రాంచ్‌లో అడగండి.",
}
SIGN_IN = {
    "en-IN": "Please sign in as a student first. Then I can tell you your own attendance.",
    "hi-IN": "कृपया पहले स्टूडेंट के रूप में साइन इन कीजिए। फिर मैं आपकी अटेंडेंस बता सकती हूँ।",
    "te-IN": "ముందుగా స్టూడెంట్‌గా సైన్ ఇన్ చేయండి. అప్పుడు మీ హాజరు చెప్పగలను.",
}
NOT_STUDENT = {
    "en-IN": "I can only read out attendance for students.",
    "hi-IN": "मैं सिर्फ़ स्टूडेंट की अपनी अटेंडेंस बता सकती हूँ।",
    "te-IN": "విద్యార్థుల సొంత హాజరు మాత్రమే చెప్పగలను.",
}
NOT_READY = {
    "en-IN": "I can't find your attendance yet. Please check that your roll number is filled in on the Certificates page.",
    "hi-IN": "आपकी अटेंडेंस अभी नहीं मिल रही है। कृपया सर्टिफिकेट पेज पर देखिए कि आपका रोल नंबर भरा है या नहीं।",
    "te-IN": "మీ హాజరు ఇంకా కనిపించడం లేదు. సర్టిఫికెట్స్ పేజీలో మీ రోల్ నంబర్ నింపారో లేదో చూడండి.",
}
NONE_YET = {
    "en-IN": "No classes have been marked for you yet{where}.",
    "hi-IN": "आपकी अभी कोई क्लास मार्क नहीं हुई है{where}।",
    "te-IN": "మీకు ఇంకా ఏ క్లాస్ హాజరు నమోదు కాలేదు{where}.",
}
PAGE = {"title": "My attendance", "url": "/attendance"}


# Hindi and Telugu: the word before "attendance" / "marks" is a person unless it is one of these
_NOT_A_PERSON = (r"मेरी|मेरा|मेरे|अपनी|अपना|अपने|हमारी|हमारे|कुल|पूरी|न्यूनतम|कम|ज़्यादा|परीक्षा|एग्ज़ाम|एग्जाम|कॉलेज|सेमेस्टर|विषय|आज|कल|कितनी|कितने|और|में|क्लास|लैब|इंटरनल|मिड|"
                 r"నా|నాకు|మా|మొత్తం|కనీస|పరీక్ష|పరీక్షల|ఎగ్జామ్|కాలేజీ|సెమిస్టర్|సబ్జెక్ట్|ఈరోజు|నిన్న|ఎంత|ఎన్ని|మరియు|క్లాస్|ల్యాబ్|ఇంటర్నల్|మిడ్|తక్కువ|ఎక్కువ|నేను|లో")
_NATIVE_GENERAL = r"नियम|ज़रूरी|जरूरी|चाहिए|एडमिशन|प्रवेश|कैसे|నియమ|అవసరం|ఉండాలి|కావాలి|అడ్మిషన్|ఎలా"
_NATIVE = r"(?:अटेंडेंस|अटेंडेन्स|उपस्थिति|हाज़िरी|हाजिरी|मार्क्स|अंक|रिजल्ट|హాజరు|అటెండెన్స్|మార్కు|మార్క్స్|ఫలిత|రిజల్ట్)"


def _named_natively(q: str) -> bool:
    m = re.search(rf"([\u0900-\u097F]+|[\u0C00-\u0C7F]+)\s+(?:(?:की|का|के|యొక్క)\s+)?{_NATIVE}", q)
    return bool(m and not re.fullmatch(_NOT_A_PERSON, m.group(1)) and not re.search(rf"(?:^|\s)(?:मेरी|मेरा|मेरे|मुझे|నా|నాకు|నేను)(?:\s|$)", q)
                and not re.search(_NATIVE_GENERAL, q))


def _named(q: str, names: frozenset) -> bool:
    """A student's name from the class lists beside the record: "show ravi marks", "attendance of ravi", "is ravi detained"."""
    word = r"([a-z]{3,})"
    near = [w for pattern in (rf"\b{word}\s+(?:{word}\s+)?(?:{_RECORD})\b", rf"\b(?:{_RECORD})\s+(?:of|for)\s+{word}(?:\s+{word})?\b",
                              rf"\b(?:is|was|did|has)\s+{word}\s+(?:{word}\s+)?(?:detained|absent|pass(?:ed)?|fail(?:ed)?)\b")
            for m in re.finditer(pattern, q) for w in m.groups() if w]
    return any(w in names and w not in _ALSO_WORDS and w not in _NOT_A_NAME for w in near)


def _group(q: str) -> bool:
    """A list of students or a whole class: "who has the lowest attendance", "IT-2A attendance"."""
    if re.search(_ATT_GENERAL + r"|eligib|allowed|happens?\b|\bcontact\b|\bcan\b", q):
        return False
    return bool(re.search(rf"\b(?:which|list|names? of|show|give)\b.*\bstudents?\b.*(?:{_ATT}|\bmarks\b|\bbacklogs?\b)", q)
                or re.search(rf"\b(?:who|whose)\b.*\b(?:lowest|highest|less|low|below|short|poor|full)\b.*(?:{_ATT})", q)
                or re.search(rf"\bwho (?:is|are|was|were|got) (?:absent|detained)\b|{_SECTION}\s+(?:{_ATT}|\bmarks\b)|(?:{_ATT}|\bmarks)\s+(?:of|for)\s+(?:section\s+)?{_SECTION}", q))


def about_someone_else(question: str, names: frozenset = frozenset()) -> bool:
    q = question.lower().replace("’", "'")
    if not re.search(f"{_ATT}|{_MARKS}|\\bdetained\\b|\\babsent\\b", q):
        return False
    if _named(q, names) or _group(q) or _named_natively(q):
        return True
    if re.search(ROLL, q):
        return True
    # "the marks of the student", "my friend's attendance", "attendance of another student"
    if re.search(rf"\b(?:{_RECORD})\s+(?:of|for)\s+(?:the|a|an|my|our|this|that|any|one)?\s*(?:{_PEOPLE})\b", q):
        return True
    person = _PEOPLE.replace("|another|other", "")
    if re.search(rf"\b(?:{person})(?:'s|s')\s+(?:\w+\s+)?(?:{_RECORD})\b|\b(?:the|my|this|that|another|other|a)\s+(?:{person})\s+(?:{_RECORD})\b", q) \
            and not re.search(r"\brules?\b|polic|calculat", q):
        return True
    names = [m.group(1) for m in re.finditer(rf"\b([a-z]+)'s\s+(?:\w+\s+){{0,2}}(?:{_RECORD})\b", q)]
    names += [m.group(1).lower() for m in re.finditer(rf"\b(?:{_RECORD})\s+(?:of|for)\s+([A-Z][a-z]+)\b", question)]
    return any(n not in _NOT_A_NAME for n in names)


def _short(subject: str) -> str:
    """Database Management Systems → dbms"""
    return "".join(w[0] for w in re.findall(r"[A-Za-z]+", subject) if w.lower() not in ("and", "of", "the", "for", "in", "to")).lower()


def _subject(question: str, rows: list) -> dict | None:
    """The one subject the question names, in full or by its initials."""
    q = f" {re.sub(r'[^a-z0-9&]+', ' ', question.lower())} "
    plain = {r["subject"]: re.sub(r"[^a-z0-9&]+", " ", r["subject"].lower()).strip() for r in rows}
    found = [r for r in rows if f" {plain[r['subject']]} " in q]
    if found:
        return max(found, key=lambda r: len(r["subject"]))
    # Initials: in capitals ("OS", or "DS" for Data Structures using C), or three letters and more ("daa"), never "am" or "is"
    said = {w.lower() for w in re.findall(r"\b[A-Z]{2,}\b", question)}
    small = {w for w in q.split() if len(w) >= 3}
    found = [r for r in rows if _short(r["subject"]) in said | small] or [r for r in rows if any(_short(r["subject"]).startswith(w) for w in said)]
    return found[0] if len(found) == 1 else None


def _n(x: float) -> str:
    return f"{x:g}"


def say_attendance(report: dict, question: str, lang: str) -> str:
    o, target = report["overall"], report["rules"]["target_pct"]
    one = _subject(question, report["subjects"])
    r = one or o
    if r["pct"] is None:
        where = {"en-IN": f" in {one['subject']}", "hi-IN": f" ({one['subject']})", "te-IN": f" ({one['subject']})"}[lang] if one else ""
        return NONE_YET[lang].format(where=where)
    pct, name = _n(r["pct"]), one["subject"] if one else ""
    left = r.get("remaining")
    beyond = left is not None and r["need_for_target"] > left      # more classes than the semester has left
    if lang == "hi-IN":
        out = f"{name + ' में ' if one else ''}आपकी अटेंडेंस {pct}% है: {r['held']} में से {r['attended']} क्लास।"
        out += (f" {target}% पर वापस आने के लिए लगातार {r['need_for_target']} क्लास अटेंड कीजिए।" if r["need_for_target"] else
                f" {target}% से नीचे गए बिना आप {r['can_miss']} क्लास और छोड़ सकते हैं।")
    elif lang == "te-IN":
        out = f"{name + 'లో ' if one else ''}మీ హాజరు {pct}%: {r['held']} క్లాసుల్లో {r['attended']} హాజరయ్యారు."
        out += (f" {target}%కి తిరిగి రావాలంటే వరుసగా {r['need_for_target']} క్లాసులకు హాజరవ్వండి." if r["need_for_target"] else
                f" {target}% కంటే తగ్గకుండా ఇంకా {r['can_miss']} క్లాసులు మానవచ్చు.")
    else:
        times = lambda n: f"{n} class{'' if n == 1 else 'es'}"  # noqa: E731
        out = f"Your attendance{' in ' + name if one else ''} is {pct}%: you attended {r['attended']} of {times(r['held'])}."
        out += (f" Attend the next {times(r['need_for_target'])} in a row to get back to {target}%." if r["need_for_target"] else
                f" You can miss {r['can_miss']} more class{'' if r['can_miss'] == 1 else 'es'} without going below {target}%.")
    if beyond:
        best = _n(r["best_possible_pct"]) if r.get("best_possible_pct") is not None else pct
        out = out[:out.rindex({"en-IN": " Attend the next", "hi-IN": f" {target}% पर", "te-IN": f" {target}%కి"}[lang])]
        out += {"en-IN": f" Only {left} classes are left this semester, so the most you can reach is {best}%, below {target}%. Please speak to your department.",
                "hi-IN": f" इस सेमेस्टर में सिर्फ़ {left} क्लास बची हैं, इसलिए ज़्यादा से ज़्यादा {best}% हो सकती है, जो {target}% से कम है। कृपया अपने डिपार्टमेंट से बात कीजिए।",
                "te-IN": f" ఈ సెమిస్టర్‌లో {left} క్లాసులే మిగిలాయి, కాబట్టి గరిష్ఠంగా {best}% వరకే చేరగలరు, ఇది {target}% కంటే తక్కువ. దయచేసి మీ డిపార్ట్‌మెంట్‌తో మాట్లాడండి."}[lang]
    low = next((s for s in report["subjects"] if s["pct"] is not None), None)      # the report lists the lowest first
    if not one and low and low["pct"] < o["pct"]:
        out += {"en-IN": f" Your lowest subject is {low['subject']}, at {_n(low['pct'])}%.",
                "hi-IN": f" सबसे कम {low['subject']} में है, {_n(low['pct'])}%।",
                "te-IN": f" అన్నిటికంటే తక్కువ {low['subject']}లో, {_n(low['pct'])}%."}[lang]
    return out


def my_report(db: Session, current: dict) -> dict:
    """The signed-in student's own attendance, from the Attendance page's own function."""
    from backend.app.api.v1.endpoints.attendance import my_attendance
    return my_attendance(db, current)


def personal_reply(db: Session, current: dict | None, question: str, lang: str) -> dict | None:
    """{reply, sources} for a question about someone's attendance or marks, or None for every other question."""
    q = question.lower().replace("’", "'")
    role = (current or {}).get("role")
    from backend.app.ai.safety import student_words
    if about_someone_else(question, student_words(db) if db else frozenset()):
        staff = role in ("faculty", "staff", "admin")
        return {"reply": OTHER[lang] + (STAFF[lang] if staff else ""), "sources": []}
    mine = re.search(_MINE, q)
    asks_marks = bool(mine and re.search(_MARKS, q) and not re.search(_MARKS_GENERAL, q))
    # just "attendance?" or "show attendance", never "ravi attendance"
    bare = role == "student" and re.search(_ATT, q) and re.fullmatch(rf"(?:(?:show|check|view|see|please|overall|total|current|percentage|status|report|{_ATT})[\s?.!%]*)+", q.strip())
    asks_attendance = bool(((mine and re.search(_ATT, q)) or re.search(_SKIP, q) or bare) and not re.search(_ATT_GENERAL, q))
    if not (asks_marks or asks_attendance):
        return None
    said, sources = [], []
    if asks_attendance:
        if role != "student":
            said.append((NOT_STUDENT[lang] + STAFF[lang]) if role else SIGN_IN[lang])
        else:
            report = my_report(db, current)
            said.append(say_attendance(report, question, lang) if report["ready"] else NOT_READY[lang])
            sources = [PAGE] if report["ready"] else []
    if asks_marks:
        said.append(MARKS[lang])
    return {"reply": " ".join(said), "sources": sources}
