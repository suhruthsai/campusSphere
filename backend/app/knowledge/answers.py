"""
Steady answers for Mitra's college questions.

  1. Fixed replies: things the college's readable documents don't state (this year's fee, placement and NIRF figures),
     and the founding year, which the website states but search can't pick out.
     The reply is always the same, says so honestly, and gives the official page and phone number. Once an admin uploads
     a document on the subject, Mitra answers from that instead.
  2. Saved answers: a question that stands on its own ("Who is the IT HOD?") is answered once from the documents and
     saved. The same question gets the same answer until the documents change. Staff can correct one, and it then stays.
  3. The number check: every number in a new answer must appear in the passages it came from.

Nothing personal is ever saved: questions about "my ..." and live data (classes now, certificate requests) skip this.
"""
import re
import unicodedata
from datetime import datetime

from backend.app.knowledge import search
from backend.app.models.knowledge import KbAnswerModel, KbDocumentModel

SITE = "https://mvsrec.edu.in/index.php?id={}&option=com_content&view=article"

# ── 1. Fixed replies ──────────────────────────────────────────────────────────
_OTHER_FEES = (r"hostel|mess|exam|supple|revaluation|photo ?copy|transport|bus\b|bonafide|certificate|transcript|memo|\bnoc\b|\btc\b|"
               r"\bpay\b|\bpaid\b|\bdues?\b|deadline|last date|concession|waiver|paying|payment|online|refund|reimburse|scholar|crt|alumni|library|fine|"
               r"हॉस्टल|छात्रावास|मेस|परीक्षा|एग्जाम|बस|भुगतान|ऑनलाइन|जमा|छात्रवृत्ति|सर्टिफिकेट|वापस|"
               r"హాస్టల్|మెస్|పరీక్ష|ఎగ్జామ్|బస్|బస్సు|చెల్లించ|కట్ట|ఆన్‌లైన్|స్కాలర్|సర్టిఫికెట్|రీఫండ్")
# "When was the college established?": every word must be one of these, so a department, the library, the society or
# "when does the college start today?" never gets the college's founding year
_FOUNDED = re.compile(r"\b(?:established|establishment|founded|founding|inception|estd|set up)\b|\b(?:was|did|year)\b.*\b(?:start|started|begin|began)\b|"
                      r"\bhow old\b|स्थाप|शुरू हु|స్థాప|ప్రారంభమై|ప్రారంభించారు|మొదలైం")
_FOUNDED_WORDS = set("""when was is the a in which what year date of how old did do you know tell me please can hi hello hey mitra our your this s
    mvsr mvsrec maturi venkata subba rao engineering college institute institution campus been has since first
    established establishment founded founding foundation inception estd set up started start begin began
    कॉलेज कालेज महाविद्यालय एमवीएसआर इंजीनियरिंग की का को कब किस साल वर्ष सन में यह इस स्थापना स्थापित शुरू हुई हुआ थी था गया किया
    కాలేజీ కాలేజ్ కళాశాల కాలేజీని కళాశాలను ఎంవీఎస్ఆర్ ఇంజనీరింగ్ ఇంజినీరింగ్ ఈ ఏ ఎప్పుడు సంవత్సరం సంవత్సరంలో స్థాపించారు స్థాపించబడింది స్థాపన
    జరిగింది ప్రారంభమైంది ప్రారంభించారు మొదలైంది""".split())


def _asks_founding_year(q: str) -> bool:
    words = re.sub(r"[\s?!.,;:।\"'’()\-–—/&]+", " ", unicodedata.normalize("NFC", q)).split()
    return bool(_FOUNDED.search(q)) and not re.search(r"this year|इस साल|इस वर्ष|ఈ సంవత్సరం", q) and set(words) <= _FOUNDED_WORDS and bool(
        set(words) & {"college", "institute", "institution", "campus", "mvsr", "mvsrec", "कॉलेज", "कालेज", "महाविद्यालय", "एमवीएसआर",
                      "కాలేజీ", "కాలేజ్", "కళాశాల", "కాలేజీని", "కళాశాలను", "ఎంవీఎస్ఆర్"})


FIXED = {
    "founded": {                                     # on the website, but its search words are on nearly every page
        "asks": _asks_founding_year,
        "covered_by": r"college profile|history of the college",
        "reply": {
            "en-IN": "MVSR Engineering College was established in 1981 by the Matrusri Education Society.",
            "hi-IN": "एमवीएसआर इंजीनियरिंग कॉलेज की स्थापना 1981 में मातृश्री एजुकेशन सोसाइटी ने की थी।",
            "te-IN": "ఎంవీఎస్ఆర్ ఇంజనీరింగ్ కాలేజీని 1981లో మాతృశ్రీ ఎడ్యుకేషన్ సొసైటీ స్థాపించింది."},
        "sources": [("College Profile", SITE.format(648)), ("Executive Council", SITE.format(136))],
        "said": ["was established in 1981 with affiliation to Osmania University", "MVSR Engineering College in 1981"],
    },
    "fees": {
        "asks": lambda q: re.search(r"\bfees?\b|tuition|फीस|फ़ीस|शुल्क|ఫీజు|ఫీజ", q) and not re.search(_OTHER_FEES, q),
        "covered_by": r"\bfees?\b|tuition",
        "reply": {
            "en-IN": "I don't have a confirmed fee for this year. The college website links a fee structure for 2023-24, which is on your screen. "
                     "For the current fee, please call the fee office at 9160123598 between 11 AM and 3 PM.",
            "hi-IN": "इस साल की पक्की फीस की जानकारी मेरे पास नहीं है। कॉलेज की वेबसाइट पर 2023-24 की फीस का दस्तावेज़ है, जिसका लिंक आपकी स्क्रीन पर है। "
                     "अभी की फीस जानने के लिए कृपया सुबह 11 से दोपहर 3 बजे के बीच 9160123598 पर फोन कीजिए।",
            "te-IN": "ఈ సంవత్సరం ఫీజు గురించి ఖచ్చితమైన సమాచారం నా దగ్గర లేదు. కాలేజీ వెబ్‌సైట్‌లో 2023-24 ఫీజుల పత్రం ఉంది, దాని లింక్ మీ స్క్రీన్‌పై ఉంది. "
                     "ప్రస్తుత ఫీజు కోసం దయచేసి ఉదయం 11 నుంచి మధ్యాహ్నం 3 గంటల మధ్య 9160123598 కి ఫోన్ చేయండి."},
        "sources": [("Fee structure 2023-24", "https://drive.google.com/file/d/1W7DN7oZSE6-_oFwYWiZKylQYC2Yv3HCc/view"),
                    ("Pay Fee Online", SITE.format(1112))],
        "said": ["9160123598", "11AM to 3PM"],       # tests check that these are still on the college website
    },
    "nirf": {
        "asks": lambda q: re.search(r"\bnirf\b|एनआईआरएफ|ఎన్ఐఆర్ఎఫ్", q),
        "covered_by": r"\bnirf\b",
        "reply": {
            "en-IN": "I don't have the college's NIRF figures. The college's NIRF page is on your screen, and it links the report the college submitted.",
            "hi-IN": "कॉलेज के NIRF के आँकड़े मेरे पास नहीं हैं। कॉलेज का NIRF पेज आपकी स्क्रीन पर है, जहाँ कॉलेज की रिपोर्ट का लिंक है।",
            "te-IN": "కాలేజీ NIRF వివరాలు నా దగ్గర లేవు. కాలేజీ NIRF పేజీ లింక్ మీ స్క్రీన్‌పై ఉంది, అందులో కాలేజీ సమర్పించిన నివేదిక లింక్ ఉంది."},
        "sources": [("NIRF", SITE.format(1803)), ("NIRF Engineering", "https://drive.google.com/file/d/1jMk80nnMPF8U4VG-53Gy42JQBjoNlyx3/view")],
        "said": [],
    },
    "placements": {
        "asks": lambda q: re.search(r"placement|placed|package|\bctc\b|\blpa\b|प्लेसमेंट|पैकेज|ప్లేస్|ప్యాకేజ", q)
        and re.search(r"how many|number of|percent|%|highest|average|median|lowest|maximum|minimum|statistic|figure|record|data|package|\bctc\b|\blpa\b|salary|"
                      r"कितन|सबसे|औसत|पैकेज|ఎంత|ఎన్ని|అత్యధిక|సగటు|ప్యాకేజ", q),
        "covered_by": r"placement",
        "reply": {
            "en-IN": "I don't have confirmed placement figures. The college's year-wise placements page is on your screen. "
                     "You can also call the Placement Cell at 9885921778.",
            "hi-IN": "प्लेसमेंट के पक्के आँकड़े मेरे पास नहीं हैं। कॉलेज का साल के हिसाब से प्लेसमेंट वाला पेज आपकी स्क्रीन पर है। "
                     "आप प्लेसमेंट सेल को 9885921778 पर फोन भी कर सकते हैं।",
            "te-IN": "ప్లేస్‌మెంట్ల ఖచ్చితమైన లెక్కలు నా దగ్గర లేవు. సంవత్సరాల వారీగా ప్లేస్‌మెంట్ల పేజీ లింక్ మీ స్క్రీన్‌పై ఉంది. "
                     "ప్లేస్‌మెంట్ సెల్‌కి 9885921778 నంబర్‌లో ఫోన్ కూడా చేయవచ్చు."},
        "sources": [("Year wise Placements", SITE.format(1319)), ("Placements", SITE.format(678))],
        "said": ["9885921778"],
    },
}


def fixed_reply(db, question: str, lang: str) -> dict | None:
    q = question.lower()
    for topic, f in FIXED.items():
        if f["asks"](q):
            titles = [t.lower() for (t,) in db.query(KbDocumentModel.title).filter(KbDocumentModel.source == "upload").all()]
            if any(re.search(f["covered_by"], t) and not (topic == "fees" and re.search(_OTHER_FEES, t)) for t in titles):
                return None               # a real document is here now: answer from it
            return {"topic": topic, "reply": f["reply"][lang], "sources": [{"title": t, "url": u} for t, u in f["sources"]]}
    return None


# ── 2. Saved answers ──────────────────────────────────────────────────────────
_ASKS = re.compile(r"\?|^\W*(?:please\W+|kindly\W+)?(who|what|when|where|which|why|how|is|are|does|do|did|can|has|have|tell|list|name|give|explain|show)\b|"
                   r"क्या|कौन|कब|कहाँ|कहां|कितन|कैसे|किस|बताइए|బతా|ఏమి|ఏంటి|ఎవరు|ఎప్పుడు|ఎక్కడ|ఎంత|ఎన్ని|ఎలా|ఏ |ఉందా|ఉన్నాయా|చెప్పండి", re.I)
# "How do I ..." is a general question; "my", "I am" and the rest are about the person asking
_GENERAL = re.compile(r"\b(how|where|when|what|who|which\s+\w+|whom)\s+(do|can|should|must|will|would)\s+(i|we)\b|\b(can|should|do|could)\s+(i|we)\b|"
                      r"\btell me\b|\bgive me\b|\bshow me\b|\b(is|are|was|were)\s+there\b", re.I)
_PERSONAL = re.compile(r"\b(i|me|my|mine|we|our|myself|i'm|am)\b|मेरा|मेरी|मेरे|मुझे|हमारे|నా |నాకు|నేను|మా |మాకు", re.I)
_FOLLOW_UP = re.compile(r"\b(it|its|that|this|these|those|they|them|their|he|she|his|her|him|there|same|again|more|else|above|previous|other one)\b|"
                        r"^\W*(and|also|but|then|so|what about|how about|ok|okay|yes|no)\b|वह|वो|यह|ये |उस|इस|वहाँ|वहां|और |అది|ఇది|అక్కడ|దాని|దీని|అతను|ఆమె|మరి ", re.I)
_LIVE = re.compile(r"\b(now|today|tonight|tomorrow|yesterday|currently|class(es)?|periods?|free|time ?tables?|sections?|substitut\w*|teach\w*|rooms?|absent|present|notices?|drives?|marks|results?|login|password|locker|"
                   r"bonafide|noc|certificates?|request|status|apply|submit|approv\w*|transcripts?|memo|tc)\b|\b\d\s?-?[a-d]\b|"
                   r"अभी|आज|कल|कक्षा|क्लास|बोनाफाइड|सर्टिफिकेट|ఇప్పుడు|ఈరోజు|ఈ రోజు|రేపు|క్లాస్|తరగతి|బోనఫైడ్|సర్టిఫికెట్", re.I)
_FILLER = {"a", "an", "the", "please", "tell", "me", "give", "can", "you", "could", "of", "for", "mvsr", "college", "engineering", "campus", "our",
           "is", "are", "at", "in", "here", "mitra", "hi", "hello", "hey", "about", "to", "know", "want"}


_PRONOUN = {"it", "its", "they", "them", "their", "he", "she", "his", "her", "him"}


def _follows_up(text: str) -> bool:
    """Does it lean on an earlier message? "What was the NAAC grade and when is it valid?" doesn't: "it" is explained."""
    for m in _FOLLOW_UP.finditer(text):
        before = [w for w in re.findall(r"\w+", text[:m.start()].lower()) if w not in search.STOPWORDS and w not in search.GENERIC]
        if m.group().strip().lower() not in _PRONOUN or len(set(before)) < 2:
            return True
    return False


def standalone(question: str) -> bool:
    """A general question that means the same whoever asks it and whatever was said before."""
    q = search._names(question.strip())           # "IT" the branch is not the word "it"
    rest = _GENERAL.sub(" ", q)
    return (len(q.split()) >= 3 and bool(_ASKS.search(q)) and not _PERSONAL.search(rest) and not _follows_up(rest)
            and not _LIVE.search(rest))


def key(question: str, lang: str) -> str:
    """The question without case, punctuation and polite words, so small differences find the same answer."""
    text = search._names(unicodedata.normalize("NFC", question.replace("’", "'"))).lower()
    words = re.sub(r"[\s?!.,;:।\"'()\-–—/&]+", " ", text).split()
    kept = [w for w in words if w not in _FILLER] or words
    return f"{lang}|{' '.join(kept)}"[:400]


def lookup(db, question: str, lang: str) -> KbAnswerModel | None:
    row = db.query(KbAnswerModel).filter(KbAnswerModel.key == key(question, lang)).first()
    if row is None or not (row.pinned or row.kb_version == search.current().version):
        return None
    row.times = (row.times or 0) + 1
    db.commit()
    return row


def save(db, question: str, lang: str, reply: str, stops: list, sources: list) -> None:
    """Keep this answer. Failing to save must never lose the answer itself."""
    try:
        k = key(question, lang)
        row = db.query(KbAnswerModel).filter(KbAnswerModel.key == k).first()
        if row and row.pinned:
            return
        if row is None:
            row = KbAnswerModel(key=k, times=1)
            db.add(row)
        row.question, row.lang, row.reply, row.stops, row.sources = question[:500], lang, reply, stops, sources
        row.kb_version, row.updated_at = search.current().version, datetime.utcnow()
        db.commit()
    except Exception:  # noqa: BLE001 — two people asked at the same moment
        db.rollback()


# ── 3. The number check ───────────────────────────────────────────────────────
def _digits(text: str) -> str:
    return "".join(str(unicodedata.digit(c)) if c.isdigit() and unicodedata.digit(c, None) is not None else c for c in text)


def _plain(number: str) -> str:
    """1,20,000 → 120000, 07 → 7, 2.50 → 2.5"""
    n = number.replace(",", "").strip(".")
    if "." in n:
        n = n.rstrip("0").rstrip(".")
    return n.lstrip("0") or "0"


_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def unsupported_numbers(reply: str, evidence: list) -> list:
    """Numbers of two digits or more in the reply that the evidence doesn't contain, as whole numbers: 900 is not
    supported by the phone number 9000012345."""
    said = re.sub(r"[‐‑–—]", "-", _digits(" ".join(evidence)))
    known = {_plain(n) for n in _NUMBER.findall(said)}
    known |= {y[:2] + short for y, short in re.findall(r"\b((?:19|20)\d\d)\s?-\s?(\d\d)\b", said)}    # 2023-24 → 2024
    joined = re.sub(r"[\s\-,]", "", said)                    # long numbers may be written in groups: 90000 12345
    text = re.sub(r"[‐‑–—]", "-", _digits(reply))
    text = re.sub(r"\d(?:[ -]?\d){9,}", lambda m: re.sub(r"[ -]", "", m.group()), text)
    return [n for n in _NUMBER.findall(text) if len(re.sub(r"\D", "", n)) >= 2 and _plain(n) not in known
            and not (len(re.sub(r"\D", "", n)) >= 8 and re.sub(r"\D", "", n) in joined)]


_MONTHS = [("jan", "जनवरी", "జనవరి"), ("feb", "फरवरी", "ఫిబ్రవరి"), ("mar", "मार्च", "మార్చి"), ("apr", "अप्रैल", "ఏప్రిల్"),
           ("may", "मई", "మే"), ("jun", "जून", "జూన్"), ("jul", "जुलाई", "జూలై"), ("aug", "अगस्त", "ఆగస్టు"),
           ("sep", "सितंबर", "సెప్టెంబర్"), ("oct", "अक्टूबर", "అక్టోబర్"), ("nov", "नवंबर", "నవంబర్"), ("dec", "दिसंबर", "డిసెంబర్")]
_MONTH = [rf"(?:\b{en}[a-z]*|{hi}|{te})" for en, hi, te in _MONTHS]


def unsupported_dates(reply: str, evidence: list) -> list:
    """Dates like "14 December 2024" whose month the evidence doesn't give beside the same day or year."""
    text, said = _digits(reply), _digits(" ".join(evidence))
    wrong = []
    for number, month in enumerate(_MONTH, 1):
        for m in re.finditer(rf"(?:(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?[\s,\-]+)?({month})\.?(?:[\s,\-]+(\d{{1,2}})(?!\d)(?:st|nd|rd|th)?)?(?:[\s,\-]+(\d{{4}}))?", text, re.I):
            day, year = m.group(1) or m.group(3), m.group(4)
            if not (day or year):
                continue                       # "in July" alone, or the word "may"
            digits = "|".join(rf"(?<!\d)0?{int(d)}(?!\d)" for d in (day, year) if d)
            near = re.search(rf"(?:{digits})\W{{0,4}}(?:st|nd|rd|th|of|\W){{0,3}}{month}|{month}\W{{0,4}}(?:\d{{1,2}}\W{{1,3}})?(?:{digits})", said, re.I)
            d, y = (rf"0?{int(day)}" if day else r"\d{1,2}"), (rf"(?:{year}|{year[2:]})" if year else r"\d{2,4}")
            full_year = year or r"20\d\d"        # kept outside the f-string: Python 3.11 (the live server) allows no backslash there
            written = re.search(rf"(?<!\d){d}\s?[-./]\s?0?{number}\s?[-./]\s?{y}(?!\d)|{full_year}-0?{number}-{d}(?!\d)", said)
            if not near and not written:
                wrong.append(m.group().strip())
    return wrong


def unsupported(reply: str, evidence: list) -> list:
    return unsupported_dates(reply, evidence) + unsupported_numbers(reply, evidence)


NOT_SURE = {
    "en-IN": "I couldn't confirm that from the college's documents. Please check the page on your screen, or call the college office.",
    "hi-IN": "मैं इसे कॉलेज के दस्तावेज़ों से पक्का नहीं कर सकी। कृपया स्क्रीन पर दिया गया पेज देखिए, या कॉलेज ऑफिस को फोन कीजिए।",
    "te-IN": "కాలేజీ పత్రాల్లో దీన్ని నిర్ధారించుకోలేకపోయాను. దయచేసి మీ స్క్రీన్‌పై ఉన్న పేజీ చూడండి, లేదా కాలేజీ ఆఫీస్‌కి ఫోన్ చేయండి.",
}
