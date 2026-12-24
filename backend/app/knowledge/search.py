"""
Keyword search (BM25) over the knowledge base chunks, held in memory and rebuilt after each crawl.

Mitra writes the search query in English (she translates Telugu / Hindi questions first). College words
people use interchangeably are expanded ("stay" also finds "hostel") at a lower weight than the words
actually asked, words true of nearly every page ("college", "campus") count little, and a page's title and
heading count extra, so "transport" finds the Transport page before a passing mention. Passages with the
same text (one article under two menus) are indexed once.
"""
import hashlib
import math
import re
import threading
from collections import Counter
from datetime import datetime
from functools import lru_cache
from urllib.parse import unquote

STOPWORDS = set("""a an and are as at be by can do does for from get got how i if in into is it its me my of on or
our please tell that the their there these this to was what when where which who why will with you your about
any many much given are i'm we us he she they them his her him also than then""".split())

# Words people use for the same thing at a college (query side only)
SYNONYMS = {
    "fee": ["fees", "tuition", "payment"], "fees": ["fee", "tuition"], "pay": ["payment", "fee"],
    "hostel": ["accommodation", "boarding", "stay"], "stay": ["hostel", "accommodation"], "accommodation": ["hostel"],
    "bus": ["transport", "transportation", "route"], "transport": ["bus", "transportation"],
    "placement": ["placements", "recruitment", "companies", "package", "training"], "job": ["placement", "recruitment"],
    "salary": ["package", "ctc", "placement"], "package": ["ctc", "salary", "placement"],
    "admission": ["admissions", "eapcet", "counselling", "eligibility", "seats"], "join": ["admission", "admissions"],
    "eapcet": ["eamcet", "admission", "counselling"], "eamcet": ["eapcet", "admission"],
    "scholarship": ["scholarships", "epass", "reimbursement"], "reimbursement": ["scholarship", "epass"],
    "exam": ["examination", "examinations", "exams"], "result": ["results", "marks", "memo"],
    "marks": ["memo", "result", "grade"], "timetable": ["time", "table", "schedule"], "schedule": ["timetable"],
    "principal": ["director", "head"], "hod": ["head", "department"], "contact": ["phone", "email", "address"],
    "phone": ["contact", "ph", "mobile"], "address": ["contact", "location"], "location": ["address", "nadergul"],
    "canteen": ["food", "cafeteria"], "food": ["canteen", "mess"], "sports": ["games", "physical", "ground"],
    "library": ["books", "reading"], "ragging": ["anti", "antiragging"], "complaint": ["grievance", "redressal"],
    "cutoff": ["rank", "closing", "eapcet"], "rank": ["cutoff", "nirf", "ranking"], "ranking": ["nirf", "rank"],
    "accreditation": ["nba", "naac", "aicte"], "seats": ["intake", "admission"], "intake": ["seats"],
    "cse": ["computer", "science"], "ece": ["electronics", "communication"], "eee": ["electrical"],
    "mech": ["mechanical"], "civil": ["civil"], "it": ["information", "technology"],
    "centre": ["center"], "center": ["centre"], "supplementary": ["supple", "suppl"], "supply": ["supple"],
    "reach": ["address", "location", "route", "transport"], "directions": ["address", "route", "location"],
    "mba": ["business", "management"], "pg": ["m.e", "m.tech", "postgraduate"], "ug": ["b.e", "undergraduate"],
    "audit": ["audited", "accounts"], "warden": ["hostel"], "college": [],
    "founded": ["founder", "established", "society"], "founder": ["society", "established"], "runs": ["society", "management"],
    "revaluation": ["rv", "photocopy", "recounting"], "photocopy": ["rv", "revaluation"],
    "research": ["development", "consultancy", "grants"], "video": ["tour", "virtual"], "tour": ["virtual", "video"],
}
# A best score below this means the website most likely has no answer (the weakest correct match on the
# question bank scores ~3.3, tests/eval_knowledge.py). It marks questions as unanswered for the admin page and
# hides weak source links; a strong score is no proof of an answer, so Mitra still judges the passages.
ANSWERED_SCORE = 3.0
# Words that mean the same here, not just something related: nearly as good as the word itself
SAME = {"seats": ["intake"], "seat": ["intake"], "intake": ["seats"], "valid": ["validity"], "validity": ["valid"], "upto": ["validity"],
        "hod": ["head"], "timings": ["hours"], "timing": ["hours"], "needed": ["required"], "required": ["needed"],
        "centre": ["center"], "center": ["centre"], "eapcet": ["eamcet"], "eamcet": ["eapcet"]}
SAME_WEIGHT = 0.8
# Question words that ask for a kind of fact
ASKS_FOR = {"when": ["date", "upto"], "who": ["name"]}
SYNONYM_WEIGHT = 0.35        # an expanded word counts a third of a word the person actually used
# Words true of nearly every page of a college website: they shouldn't decide the ranking
GENERIC = {"college", "campus", "mvsr", "engineering", "student", "offer", "available", "provide", "facility",
           "information", "detail", "contact", "institute"}
GENERIC_WEIGHT = 0.3


@lru_cache(maxsize=50000)
def stem(word: str) -> str:
    """A light English stemmer: enough to match fee/fees, admission/admissions, placed/placement."""
    for suffix, keep in (("ies", "y"), ("ings", ""), ("ing", ""), ("ments", "ment"), ("ed", ""), ("es", ""), ("s", "")):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)] + keep
    return word


# "IT" the branch, not the word "it"; and B.E. / B.Tech, M.E. / M.Tech, which are the same degree in different words
_SHORT = re.compile(r"\b(?:I\.?T|b\.?\s?tech|m\.?\s?tech|[bm]\.\s?e|BE|ME)\b\.?", re.I)
_IT_AFTER = re.compile(r"\s+(?:dept|department|branch|block|hod|head|students?|faculty|syllabus|labs?|courses?|seats?|intake|placements?|"
                       r"cut-?off|engineering|time-?table|semester|sem)\b", re.I)
_IT_BEFORE = re.compile(r"\b(?:(?:hod|head|department|branch) of|seats in|cse and|civil and|civil &|b\.?\s?tech|b\.e\.?)\s+$", re.I)
_VERB_AFTER = re.compile(r"\s+(?:IS|WAS|HAS|WILL|SHALL|MAY|CAN)\b")          # a shouted "IT IS NOTIFIED"
_VERB_BEFORE = re.compile(r"\b(?:TO|CAN|WILL|SHALL|MAY|MUST|NOT|TELL|GIVE|SHOW)\s+$", re.I)


def _expand(m: re.Match) -> str:
    word, whole = re.sub(r"[.\s]", "", m.group()), m.string
    before, after = whole[max(0, m.start() - 20):m.start()], whole[m.end():m.end() + 20]
    low = word.lower()
    if low == "it":
        branch = (word == "IT" and not _VERB_AFTER.match(after)) or _IT_AFTER.match(after) or _IT_BEFORE.search(before)
        return " itbranch " if branch else m.group()
    if low in ("be", "me") and "." not in m.group() and (word != low.upper() or _VERB_BEFORE.search(before)):
        return m.group()
    return " bedegree " if low[0] == "b" else " medegree "


# A branch written in full also counts as its short name, so "ECE" finds "Electronics & Communication Engineering"
_BRANCHES = [(re.compile(r"\belectronics\s+(?:and|&)\s+communications?\b", re.I), " ece"),
             (re.compile(r"\bcomputer\s+science\s+(?:and|&)\s+engineering\b", re.I), " cse"),
             (re.compile(r"\belectrical\s+(?:and|&)\s+electronics\b", re.I), " eee"),
             (re.compile(r"\bph\.\s?d\b", re.I), " phd")]


def _names(text: str) -> str:
    """Short names a word search would lose ("IT", "B.E.") written as words of their own."""
    text = _SHORT.sub(_expand, text)
    for pattern, short in _BRANCHES:
        text = pattern.sub(lambda m, short=short: m.group() + short, text)
    return re.sub(r"\binformation\s+technology\b", " itbranch ", text, flags=re.I) if "echnology" in text or "ECHNOLOGY" in text else text


def tokens(text: str) -> list:
    text = _names(text)
    return [stem(w) for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOPWORDS and (len(w) > 1 or w.isdigit())]


def asked_groups(query: str) -> list:
    """The things a question asks about, each as the set of words that would satisfy it ("seats" or "intake")."""
    groups = []
    for w in re.findall(r"[a-z0-9]+", _names(query).lower()):
        if w in STOPWORDS or w in GENERIC or stem(w) in GENERIC:
            continue
        group = {stem(w)} | {t for s in SAME.get(w, []) for t in tokens(s)}
        if not any(group & g for g in groups):
            groups.append(group)
    return groups


def query_tokens(query: str) -> dict:
    """{token: weight}: the words asked (generic ones count less), then their synonyms at a lower weight."""
    words = [w for w in re.findall(r"[a-z0-9]+", _names(query).lower()) if w not in STOPWORDS]
    out = {}
    for w in words:
        t = stem(w)
        out[t] = max(out.get(t, 0), GENERIC_WEIGHT if w in GENERIC or t in GENERIC else 1.0)
    for w in words:
        for t in (t for s in SAME.get(w, []) for t in tokens(s)):
            out[t] = max(out.get(t, 0), SAME_WEIGHT)
    for w in re.findall(r"[a-z]+", query.lower()):
        for t in (t for s in ASKS_FOR.get(w, []) for t in tokens(s)):
            out.setdefault(t, SYNONYM_WEIGHT)
    for w in words:
        for syn in SYNONYMS.get(w, []):
            for t in tokens(syn):
                out.setdefault(t, SYNONYM_WEIGHT)
    return out


# Old syllabi and question papers answer few questions, and an older document loses to a newer one that says the same
ARCHIVE = re.compile(r"old syllab|non[- ]?cbcs|question[- ]paper|/images/computers/", re.I)
YEAR = re.compile(r"(?<!\d)(19[89]\d|20[0-4]\d)(?!\d)")


def doc_year(title: str, url: str = "") -> int | None:
    """The year a document says it is for: the latest in its title, else in its file name."""
    limit = datetime.utcnow().year + 1
    for text in (title or "", unquote((url or "").rsplit("/", 1)[-1]) if "/images/" in (url or "") else ""):
        years = [int(y) for y in YEAR.findall(text) if int(y) <= limit]
        if years:
            return max(years)
    return None


def page_of(heading: str | None) -> int | None:
    m = re.fullmatch(r"Page (\d+)", heading or "")
    return int(m.group(1)) if m else None


title_tokens = lru_cache(maxsize=4000)(lambda title: tuple(tokens(title)))      # one title, many passages


class Index:
    """BM25 (k1 1.4, b 0.75) over chunks: each chunk is title + heading (counted twice) + text."""

    def __init__(self, chunks: list, version: str = ""):
        # chunks: dicts with id, title, url, kind, heading, text, checked_at
        self.version = version           # changes whenever the documents do: saved answers belong to one version
        seen, unique = set(), []
        for c in chunks:                 # the same passage under two menus / titles: index it once
            key = hash(re.sub(r"\s+", " ", c["text"].lower()).strip())
            if key not in seen:
                seen.add(key)
                unique.append(c)
        self.chunks = chunks = unique
        self.postings: dict = {}         # token -> [(chunk number, times)]: only passages with a word are scored
        self.lengths, self.weight = [], []
        now = datetime.utcnow().year
        for i, c in enumerate(chunks):
            c["page"], c["year"] = page_of(c.get("heading")), doc_year(c["title"], c["url"])
            # Title and heading count extra, except for documents known by name only (their text is the name)
            boost = "" if c["kind"] == "link" else f"{c['title']} {'' if c['page'] else c.get('heading') or ''}"
            tf = Counter(tokens(c["text"]))
            for t in title_tokens(boost):
                tf[t] += 2
            for t, f in tf.items():
                self.postings.setdefault(t, []).append((i, f))
            self.lengths.append(sum(tf.values()))
            old = 0.6 if ARCHIVE.search(f"{c['title']} {c['url']}") else 1.0
            if c["kind"] in ("pdf", "scan") and not c["year"]:
                old *= 0.85                  # a web page is kept up to date; an undated PDF may not be
            self.weight.append(old * (1 - 0.03 * min(10, max(0, now - c["year"]))) if c["year"] else old)
        n = max(1, len(chunks))
        self.idf = {t: math.log(1 + (n - len(p) + 0.5) / (len(p) + 0.5)) for t, p in self.postings.items()}
        self.avg = (sum(self.lengths) / n) if chunks else 1

    def search(self, query: str, k: int = 5) -> list:
        q = query_tokens(query)
        if not q or not self.chunks:
            return []
        k1, b = 1.4, 0.75
        def points(t):
            return ((i, q[t] * self.idf[t] * f * (k1 + 1) / (f + k1 * (1 - b + b * self.lengths[i] / self.avg)))
                    for i, f in self.postings.get(t, ()))

        scores, met = {}, Counter()
        groups = asked_groups(query)
        for group in groups:                 # "seats" and "intake" are one thing asked: the better match counts, once
            best: dict = {}
            for t in sorted(group & q.keys()):
                for i, s in points(t):
                    best[i] = max(best.get(i, 0.0), s)
            for i, s in best.items():
                scores[i] = scores.get(i, 0.0) + s
                met[i] += 1
        for t in q.keys() - set().union(*groups):
            for i, s in points(t):
                scores[i] = scores.get(i, 0.0) + s
        if len(groups) > 1:                  # a passage about everything asked beats one that repeats a single word
            for i in scores:
                scores[i] *= 0.5 + 0.5 * met[i] / len(groups)
        asked = set(YEAR.findall(query))     # asked about a year: that year's documents are the right ones, however old
        ranked = sorted(((s * (1.25 if asked and str(self.chunks[i]["year"]) in asked else self.weight[i]), -i)
                         for i, s in scores.items()), reverse=True)
        out, per_doc = [], Counter()
        for score, i in ranked:
            c = self.chunks[-i]
            if per_doc[c["url"]] >= (2 if k < 7 else 3):     # one long document must not fill the list
                continue
            per_doc[c["url"]] += 1
            out.append({**c, "score": round(score, 2)})
            if len(out) >= k:
                break
        return out


_index = Index([])
_lock = threading.Lock()


def current() -> Index:
    return _index


def rebuild(db) -> int:
    """Load every chunk from the database into a fresh index (swapped in atomically)."""
    from backend.app.models.knowledge import KbChunkModel, KbDocumentModel
    global _index
    # Each document once, and never its full text: joining it to every passage took over 1 GB of memory
    D, C = KbDocumentModel, KbChunkModel
    docs = {i: {"title": t, "url": u, "kind": k, "checked_at": at.isoformat() if at else None}
            for i, t, u, k, at in db.query(D.id, D.title, D.url, D.kind, D.checked_at)}
    chunks = [{"id": i, "heading": h, "text": t, **docs[d]}
              for i, d, h, t in db.query(C.id, C.document_id, C.heading, C.text).order_by(C.id).yield_per(1000) if d in docs]
    said = "".join(sorted(h or "" for (h,) in db.query(D.content_hash).all()))
    fresh = Index(chunks, hashlib.sha256(said.encode()).hexdigest()[:16])
    with _lock:
        _index = fresh
    return len(chunks)
