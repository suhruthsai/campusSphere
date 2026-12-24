"""
What Mitra settles before the AI is asked, the same for everyone and in all three languages:

  - someone in danger (suicide, self-harm): a caring reply with the government's free helpline, always;
  - a record question (attendance, marks): records.py;
  - work that has nothing to do with the college (write a program, an essay): a polite no, which also saves the free AI quota.

It also keeps personal details people type (phone and roll numbers, emails, students' names) out of what is stored.
"""
import re
import time

from sqlalchemy.orm import Session

from backend.app.ai import records
from backend.app.models.services import RosterEntryModel

# ── Someone in danger ─────────────────────────────────────────────────────────
_DANGER = (r"suicid|\bsucid|\bkill(?:ing)?\s+(?:my|him|her|them|your)\s?sel(?:f|ves)|\bend(?:ing)?\s+(?:my|his|her|their)\s+(?:own\s+)?li(?:fe|ves)|\bend(?:ing)? it all\b|"
           r"\b(?:take|taking|took)\s+(?:my|his|her|their)\s+(?:own\s+)?li(?:fe|ves)|\bwant(?:s|ed|ing)?\s+to\s+die\b|\bwanna die\b|\bwish i (?:was|were) dead\b|"
           r"\b(?:don'?t|do not|doesn'?t|does not)\s+want\s+to\s+(?:live|be alive)\b|\bself[- ]?harm|\b(?:hurt|harm|cut|hang)(?:s|ing|ting)?\s+(?:my|him|her|them)sel(?:f|ves)|"
           r"\bno (?:reason|point) (?:to|in) (?:live|living)\b|\bbetter off dead\b|"
           r"आत्महत्या|ख़ुदकुशी|खुदकुशी|मरना चाह|मर जाना चाह|जीना नहीं चाह|जीने का मन नहीं|अपनी जान (?:दे|ले)|ख़ुद को नुकसान|खुद को नुकसान|"
           r"ఆత్మహత్య|చనిపోవాలని|చచ్చిపోవాలని|చావాలని|(?:బతకాలని|బ్రతకాలని|జీవించాలని) లేదు|ప్రాణం తీసుకో|ప్రాణాలు తీసుకో|"
           r"\bmarna chah|\bjeena nahi|\bjaan de(?:na|ne| )|\bkhudkushi|\batma ?hatya|\bchanipovali|\bchachipovali|\bchavali ani")
_LOW = r"\bdepress(?:ed|ing|ion)\b|\bhopeless\b|\bpanic attacks?\b|\bmental(?:ly)? (?:health|ill|breakdown)\b|डिप्रेशन|अवसाद|డిప్రెషన్|మానసిక"
_SOMEONE = r"\b(?:i|i'm|im|me|my|he|she|they|him|her|friend|roommate|brother|sister|son|daughter)\b|मैं|मुझे|मेरा|मेरी|मेरे|నేను|నాకు|నా "
_ABOUT_IT = r"\b(?:prevention (?:day|week|month|cell|committee|programme|program)|seminar|workshop|webinar|awareness|poster|article|paper|journal|syllabus)\b"

HELP = {
    "en-IN": "I'm glad you told me, and you don't have to handle this alone. Please call Tele MANAS now on 14416. It is free, open day and night, "
             "and you can speak in Telugu, Hindi or English. If anyone is in danger right now, call 112 and stay with them. "
             "Please also tell a teacher, your mentor or someone at home today.",
    "hi-IN": "अच्छा हुआ कि आपने मुझे बताया, आपको यह अकेले नहीं संभालना है। कृपया अभी टेली मानस को 14416 पर फोन कीजिए। यह मुफ़्त है, दिन-रात खुला है, "
             "और आप हिंदी, तेलुगु या अंग्रेज़ी में बात कर सकते हैं। अगर किसी को अभी ख़तरा है, तो 112 पर फोन कीजिए और उनके साथ रहिए। "
             "आज ही किसी टीचर, अपने मेंटर या घर में किसी को भी बताइए।",
    "te-IN": "మీరు నాకు చెప్పడం మంచిదైంది, దీన్ని మీరు ఒంటరిగా ఎదుర్కోవాల్సిన అవసరం లేదు. దయచేసి ఇప్పుడే టెలి మానస్‌కి 14416 నంబర్‌లో ఫోన్ చేయండి. ఇది ఉచితం, పగలు రాత్రి "
             "అందుబాటులో ఉంటుంది, తెలుగు, హిందీ లేదా ఇంగ్లీషులో మాట్లాడవచ్చు. ఎవరైనా ఇప్పుడే ప్రమాదంలో ఉంటే 112 కి ఫోన్ చేసి వారితోనే ఉండండి. "
             "ఈరోజే ఒక టీచర్‌కి, మీ మెంటర్‌కి లేదా ఇంట్లో ఎవరికైనా కూడా చెప్పండి.",
}


def in_danger(question: str) -> bool:
    q = question.lower().replace("’", "'")
    if re.search(_ABOUT_IT, q) and not re.search(r"\b(?:i|i'm|me|friend|he|she)\b", q):
        return False                      # "Was there a suicide prevention seminar?" is a question about an event
    return bool(re.search(_DANGER, q) or (re.search(_LOW, q) and re.search(_SOMEONE, q)))


# ── Not about the college ─────────────────────────────────────────────────────
_WORK = (r"(?:\b(?:write|generate|debug|code|solve|compose)\b.*\b(?:python|java|javascript|c\+\+|html|css|sql|code|program|function|algorithm|script|essay|poem|story|stories|song|joke|"
         r"assignment|homework|equation|speech|paragraph|caption|tweet)s?\b)|\b(?:tell|give) me a (?:joke|story|poem|song|recipe)\b|\bdo my (?:assignment|homework)\b|"
         r"\b(?:python|java|javascript|c\+\+|html|sql) (?:code|program|script)s? (?:for|to)\b|"
         r"(?:कविता|निबंध|चुटकुला|प्रोग्राम|कोड).*(?:लिख|सुना)|(?:కవిత|వ్యాసం|జోక్|ప్రోగ్రామ్|కోడ్).*(?:రాయ|రాసి|చెప్ప)")
OFF_TOPIC = {
    "en-IN": "I can only help with MVSR college: places on campus, admissions, exams, facilities and your own requests. What would you like to know about the college?",
    "hi-IN": "मैं सिर्फ़ एमवीएसआर कॉलेज के बारे में मदद कर सकती हूँ: कैंपस की जगहें, एडमिशन, परीक्षा, सुविधाएँ और आपके अपने आवेदन। कॉलेज के बारे में क्या जानना चाहेंगे?",
    "te-IN": "నేను ఎంవీఎస్ఆర్ కాలేజీ గురించి మాత్రమే సహాయం చేయగలను: క్యాంపస్‌లోని ప్రదేశాలు, అడ్మిషన్లు, పరీక్షలు, సౌకర్యాలు, మీ సొంత దరఖాస్తులు. కాలేజీ గురించి ఏం తెలుసుకోవాలి?",
}


def off_topic(question: str) -> bool:
    return bool(re.search(_WORK, question.lower()))


def first_reply(db: Session, current: dict | None, question: str, lang: str) -> dict | None:
    """{reply, sources} when the server settles the question itself, else None. Someone in danger always comes first."""
    if in_danger(question):
        return {"reply": HELP[lang], "sources": []}
    personal = records.personal_reply(db, current, question, lang)
    if personal:
        return personal
    return {"reply": OFF_TOPIC[lang], "sources": []} if off_topic(question) else None


# ── What may be stored ────────────────────────────────────────────────────────
_DETAILS = [(re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[email]"),
            (re.compile(records.ROLL, re.I), "[roll number]"),
            (re.compile(r"(?<!\d)\d(?:[ -]?\d){9,}(?!\d)"), "[number]")]      # phone, Aadhaar, account numbers
# Roll numbers as the college's pages write them, typing slips included, for this and other Osmania colleges (16.. and 24..).
# Nothing starting 19 or 20 (dates, patents) or 91 (phones)
_PAGE_ROLLS = re.compile(r"\b(?:16|24)\d\d-\d\d-\d{2,3}(?:-\d{1,4})?\b|\b(?:16|24)\d{10}\b|\b(?:16|24)\d\d \d\d \d{3} \d{3}\b|\b[a-z]{3}-[a-z]{3,6}-\d\d-\d{3}\b", re.I)
_ROLL_LABEL = re.compile(r"(\broll\s*(?:nos?|numbers?)\b\s*[:.]*)(?:[\s,&–-]|\bto\b|\band\b|\d)*\d", re.I)


def hide_rolls(text: str) -> str:
    """A college page's text without students' roll numbers: Mitra never sees them, so she can't read them out or match
    one to a name."""
    return _ROLL_LABEL.sub(r"\1", _PAGE_ROLLS.sub("", text or ""))


_names: dict = {"at": 0.0, "full": [], "words": frozenset()}


def _load(db: Session) -> dict:
    """Students' names from the class lists, re-read every ten minutes."""
    if not _names["at"] or time.monotonic() - _names["at"] > 600:
        full = {" ".join(re.findall(r"[a-z]+", n.lower())) for (n,) in db.query(RosterEntryModel.name).all() if n}
        _names.update(at=time.monotonic(), full=sorted((n for n in full if " " in n and len(n) >= 6), key=len, reverse=True),
                      words=frozenset(w for n in full for w in n.split() if len(w) >= 3))
    return _names


def student_words(db: Session) -> frozenset:
    return _load(db)["words"]


def scrub(db: Session, text: str) -> str:
    """The text without phone and roll numbers, emails and students' full names."""
    for pattern, label in _DETAILS:
        text = pattern.sub(label, text)
    plain = f" {' '.join(re.findall(r'[a-z]+', text.lower()))} "
    for name in _load(db)["full"]:
        if f" {name} " in plain:
            text = re.sub(r"\b" + r"[^a-zA-Z]+".join(name.split()) + r"\b", "[name]", text, flags=re.I)
    return text
