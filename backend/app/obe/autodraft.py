"""
Zero-entry course set-up and question tagging.

  set-up draft  COs: the official ones from the syllabus index when the course is found there, else drafted by the
                language model from the course title, kind and syllabus content, else from rule templates. Bloom level
                of each CO from its action verb. CO-PO / PSO mapping, SDGs and complex-problem attributes (WP1-WP7):
                the language model, else rules (by course kind and keywords). Every value is validated against the
                programme's real outcomes before it is stored.
  question paper  questions split from the paper's text (Q1 / 1. / (a) numbering, marks in brackets); each tagged
                with the CO it tests (the language model, else the CO whose wording overlaps most) and its Bloom level
                (from its verbs). Marks sheets then need roll numbers and marks only.
"""
import re
from typing import Optional

from sqlalchemy.orm import Session

from backend.app.models.obe import ObeCOModel, ObeCourseModel, ObeOutcomeModel
from backend.app.obe import gapc as G
from backend.app.obe import llm
from backend.app.obe import syllabus as S

# Bloom's revised taxonomy: action verbs per level (the usual lists in NBA / AICTE OBE guides)
VERBS = {
    "K6": "create design develop construct formulate compose plan invent devise generate build propose integrate synthesize",
    "K5": "evaluate assess justify judge critique appraise compare recommend defend validate select prioritize argue",
    "K4": "analyse analyze examine differentiate distinguish categorize investigate infer debug test diagnose "
          "deconstruct organize relate inspect",
    "K3": "apply solve use implement compute calculate demonstrate determine execute operate illustrate estimate "
          "modify practice simulate draw write measure perform program communicate prepare conduct",
    "K2": "explain describe discuss summarize interpret outline paraphrase illustrate understand comprehend identify classify "
          "report review express locate convert",
    "K1": "define list name recall state label recognize memorize reproduce enumerate what who when",
}
_VERB_LEVEL = {}
for lvl in ("K1", "K2", "K3", "K4", "K5", "K6"):          # higher levels overwrite shared verbs
    for v in VERBS[lvl].split():
        _VERB_LEVEL[v] = lvl


def first_verb_level(text: str) -> Optional[str]:
    words = re.findall(r"[a-z]+", (text or "").lower())
    if not words:
        return None
    return _VERB_LEVEL.get(words[0]) or (_VERB_LEVEL.get(words[0][:-1]) if words[0].endswith("s") else None)


def bloom_of(text: str, default: str = "K2") -> str:
    words = re.findall(r"[a-z]+", (text or "").lower())
    if not words:
        return default
    first = _VERB_LEVEL.get(words[0]) or (_VERB_LEVEL.get(words[0].rstrip("s")) if words[0].endswith("s") else None)
    if first:
        return first
    found = [_VERB_LEVEL[w] for w in words[:12] if w in _VERB_LEVEL]
    return max(found) if found else default


def _outcomes(db: Session, programme: str) -> list:
    return db.query(ObeOutcomeModel).filter(ObeOutcomeModel.programme == programme, ObeOutcomeModel.kind.in_(["PO", "PSO"])) \
        .order_by(ObeOutcomeModel.kind, ObeOutcomeModel.ord).all()


def _ensure_outcomes(db: Session, programme: str) -> list:
    """A programme with no POs gets the 11 POs of SAR 2025 (the PSOs stay the DAB's to write)."""
    outs = _outcomes(db, programme)
    if not any(o.kind == "PO" for o in outs):
        for i, (code, title, text) in enumerate(G.PO_2025, 1):
            db.add(ObeOutcomeModel(programme=programme, kind="PO", code=code, title=title, text=text, ord=i))
        db.commit()
        outs = _outcomes(db, programme)
    return outs


# ── Rule fallbacks ───────────────────────────────────────────────────────────────
THEORY = [("K2", "Explain the fundamental concepts, terminology and principles of {s}."),
          ("K3", "Apply the core methods of {s} to solve standard engineering problems."),
          ("K4", "Analyse problems in {s} and select suitable techniques."),
          ("K5", "Evaluate alternative solutions in {s} against given requirements."),
          ("K6", "Design a small solution or case study that applies {s} end to end.")]
LAB = [("K3", "Implement the experiments of {s} using appropriate tools."),
       ("K4", "Analyse and interpret the results of the experiments of {s}."),
       ("K3", "Use modern tools and instruments relevant to {s}."),
       ("K6", "Develop a mini project that integrates the skills of {s}.")]
PROJECT = [("K4", "Identify and analyse a real-world problem through a literature survey."),
           ("K6", "Design and develop a solution that meets the stated requirements."),
           ("K5", "Evaluate the solution through testing and analysis of results."),
           ("K3", "Work in a team and communicate the work through a report and presentation.")]
# Bloom level of a CO -> POs it typically serves (strength)
RULE_MAP = {"K1": {"PO1": 2}, "K2": {"PO1": 3, "PO2": 1}, "K3": {"PO1": 2, "PO2": 2, "PO5": 1},
            "K4": {"PO2": 3, "PO4": 2}, "K5": {"PO3": 2, "PO4": 2, "PO11": 1}, "K6": {"PO3": 3, "PO5": 2, "PO11": 1}}
PROJECT_EXTRA = {"PO6": 2, "PO7": 1, "PO8": 3, "PO9": 3, "PO10": 2}
SDG_RULES = [("energy|power|electric|solar|renewable", [7, 13]), ("water|hydraul|environment|waste|sanitation", [6, 11, 13]),
             ("structur|construct|transport|highway|survey|concrete|building", [9, 11]), ("health|bio|medical", [3]),
             ("data|machine learning|artificial|intelligen|software|comput|program|network|cloud", [9]),
             ("security|cyber|law|ethic", [16]), ("management|economics|entrepreneur|finance|accounting", [8]),
             ("communication|english|education", [4])]
CEP_RULES = [("project|pw", ["WP1", "WP2", "WP3", "WP6", "WP7"]), ("design", ["WP1", "WP2", "WP3"]),
             ("machine learning|artificial|data", ["WP1", "WP3"]), ("system|distributed|cloud|network", ["WP2", "WP7"])]


def _rule_tags(name: str, kind: str) -> tuple:
    low = name.lower()
    sdgs = sorted({n for pat, ns in SDG_RULES if re.search(pat, low) for n in ns})
    cep = sorted({w for pat, ws in CEP_RULES if re.search(pat, low) or (pat.startswith("project") and kind == "project") for w in ws},
                 key=lambda w: int(w[2:]))
    return sdgs, cep


def _rule_mapping(cos: list, outs: list, kind: str) -> list:
    pos = {o.code for o in outs}
    psos = [o.code for o in outs if o.kind == "PSO"]
    out = []
    for i, co in enumerate(cos):
        m = dict(RULE_MAP.get(co["bloom"], {"PO1": 2}))
        if kind == "project":
            m.update(PROJECT_EXTRA)
        if kind == "lab":
            m["PO5"] = max(m.get("PO5", 0), 3)
        if psos:
            m[psos[i % len(psos)]] = 2
        out += [{"co": co["code"], "outcome": k, "strength": v} for k, v in m.items() if k in pos]
    return out


# ── The draft ────────────────────────────────────────────────────────────────────
SETUP_SYSTEM = ("You are an NBA (India) outcome-based-education expert helping an engineering college fill a course file "
                "for the SAR 2025 format. Be accurate and conservative: map a CO to an outcome only when the CO clearly "
                "addresses it.")


def draft_setup(db: Session, course: ObeCourseModel, background: bool = False) -> dict:
    """background: raise llm.RateLimited when the model is out of quota (the engine retries later), instead of
    falling back to rule templates."""
    outs = _ensure_outcomes(db, course.programme)
    syl = S.lookup(db, course.code)
    sources = []
    cos = []
    if syl and len(syl.cos or []) >= 3:
        cos = [{"code": f"CO{i}", "text": t, "bloom": bloom_of(t)} for i, t in enumerate(syl.cos[:6], 1)]
        sources.append("syllabus")
    outcome_list = "\n".join(f"{o.code}: {o.title or ''} - {o.text}" for o in outs)
    prompt = (f"Course: {course.code} {course.name}\nKind: {course.kind} (semester {course.semester}, programme {course.programme})\n"
              + (f"Syllabus content: {syl.content[:2500]}\n" if syl and syl.content else "")
              + ("Course outcomes (fixed, from the approved syllabus):\n" + "\n".join(f"{c['code']}: {c['text']}" for c in cos) + "\n" if cos else
                 f"Write {4 if course.kind != 'theory' else 5} course outcomes, each one measurable sentence starting with a Bloom action verb.\n")
              + f"Programme outcomes:\n{outcome_list}\n"
              "Return JSON: {\"cos\": [{\"code\": \"CO1\", \"text\": \"...\", \"bloom\": \"K1-K6\"}], "
              "\"mapping\": [{\"co\": \"CO1\", \"outcome\": \"PO1\", \"strength\": 1-3}], "
              "\"sdgs\": [UN SDG numbers 1-17 the course genuinely addresses, may be empty], "
              "\"cep\": [complex engineering problem attributes WP1-WP7 the course exercises, may be empty]}. "
              "Map each CO to 2-5 outcomes, strength 3 only for a central link.")
    ai = llm.ask_json(SETUP_SYSTEM, prompt, raise_on_limit=background)
    valid_out = {o.code for o in outs}
    if ai and not cos:
        got = [c for c in (ai.get("cos") or []) if isinstance(c, dict) and len(str(c.get("text", ""))) >= 15][:6]
        cos = [{"code": f"CO{i}", "text": str(c["text"]).strip()[:600],
                "bloom": first_verb_level(str(c["text"])) or (c.get("bloom") if c.get("bloom") in G.BLOOM else bloom_of(str(c["text"])))}
               for i, c in enumerate(got, 1)]
        if cos:
            sources.append("ai")
    if not cos:
        tpl = PROJECT if course.kind == "project" else LAB if course.kind == "lab" else THEORY
        cos = [{"code": f"CO{i}", "text": t.format(s=course.name), "bloom": b} for i, (b, t) in enumerate(tpl, 1)]
        sources.append("rules")
    co_codes = {c["code"] for c in cos}
    mapping = []
    if ai:
        seen = set()
        for m in ai.get("mapping") or []:
            try:
                co, o, s = str(m["co"]).upper().replace(" ", ""), str(m["outcome"]).upper().replace(" ", ""), int(m["strength"])
            except (KeyError, TypeError, ValueError):
                continue
            if co in co_codes and o in valid_out and 1 <= s <= 3 and (co, o) not in seen:
                seen.add((co, o))
                mapping.append({"co": co, "outcome": o, "strength": s})
    if len({m["co"] for m in mapping}) < len(cos):           # a CO left unmapped: fill those from rules
        have = {m["co"] for m in mapping}
        mapping += [m for m in _rule_mapping([c for c in cos if c["code"] not in have], outs, course.kind)]
        if "ai" in sources or "syllabus" in sources:
            sources.append("rules")
    rs, rc = _rule_tags(course.name, course.kind)
    sdgs = sorted({int(n) for n in (ai.get("sdgs") or []) if str(n).isdigit() and int(n) in G.SDG}) if ai else rs
    cep = sorted({str(w).upper() for w in (ai.get("cep") or []) if str(w).upper() in G.WP}, key=lambda w: int(w[2:])) if ai else rc
    if ai and "ai" not in sources:
        sources.append("ai")
    return {"cos": cos, "mapping": mapping, "sdgs": sdgs, "cep": cep, "source": "+".join(dict.fromkeys(sources)),
            "syllabus": syl.source if syl else None}


def apply_setup(db: Session, course: ObeCourseModel, payload: dict) -> None:
    """Write a set-up draft to the course: COs, mapping, SDGs, attributes. COs already tested in an imported
    assessment are kept (their wording updated)."""
    from backend.app.models.obe import ObeAssessmentModel, ObeMappingModel, ObeQuestionModel
    keep = {c["code"] for c in payload["cos"]}
    used = {q.co_code for q in db.query(ObeQuestionModel).join(ObeAssessmentModel).filter(ObeAssessmentModel.course_id == course.id)}
    db.query(ObeCOModel).filter(ObeCOModel.course_id == course.id, ObeCOModel.code.notin_(keep | used)).delete(synchronize_session=False)
    for c in payload["cos"]:
        row = db.query(ObeCOModel).filter(ObeCOModel.course_id == course.id, ObeCOModel.code == c["code"]).first() or \
            ObeCOModel(course_id=course.id, code=c["code"])
        row.text, row.bloom = c["text"], c.get("bloom")
        db.add(row)
    db.query(ObeMappingModel).filter(ObeMappingModel.course_id == course.id).delete(synchronize_session=False)
    for m in payload["mapping"]:
        db.add(ObeMappingModel(course_id=course.id, co_code=m["co"], outcome=m["outcome"], strength=m["strength"]))
    course.sdgs = ",".join(str(n) for n in payload.get("sdgs") or []) or None
    course.cep = ",".join(payload.get("cep") or []) or None


# ── Question papers ──────────────────────────────────────────────────────────────
# A paper's text comes either as lines ("1. Define X. [2M]") or, from a table, one cell per line
# ("1" / "Define X." / "CO1" / "L1" / "2"). Both are read as a stream of tokens.
NUM_ALONE = re.compile(r"^(?:Q\.?\s*(?:No\.?)?\s*)?(\d{1,2})\s*[.):]?\s*(?:\(?([a-h])\)|([a-h])[.)])?$", re.I)
NUM_TEXT = re.compile(r"^(?:Q\.?\s*(?:No\.?)?\s*)?(\d{1,2})\s*[.):]?\s*(?:\(?([a-h])\)\s*|([a-h])[.)]\s*)?(?=[A-Za-z(])", re.I)
SUB_ALONE = re.compile(r"^\(?([a-h]|i{1,3}|iv|v|vi)\)$|^([a-h])[.)]$", re.I)
SUB_TEXT = re.compile(r"^\(?([a-h]|i{1,3}|iv|v|vi)\)\s+(?=\S)|^([a-h])[.)]\s+(?=[A-Z])", re.I)
CO_CELL = re.compile(r"^CO\s*-?\s*(\d{1,2})$", re.I)
BL_CELL = re.compile(r"^(?:BL|L|K)\s*-?\s*([1-6])$", re.I)
MARK_CELL = re.compile(r"^(\d{1,2}(?:\.\d)?)\s*(?:M|Marks?)?$", re.I)
TAIL = re.compile(r"\s*(?:[\[(]\s*(\d{1,2}(?:\.\d)?)\s*(?:M|Marks?)?\s*[\])]|\b(\d{1,2})\s*M(?:arks?)?)\s*$", re.I)
TAIL_META = re.compile(r"\s+(CO\s*-?\s*\d{1,2})\s+((?:BL|L|K)\s*-?\s*[1-6])\s+(\d{1,2}(?:\.\d)?)\s*$", re.I)
CO_IN_TEXT = re.compile(r"[\[(]?\bCO\s*-?\s*(\d{1,2})\b[\])]?", re.I)
BL_IN_TEXT = re.compile(r"[\[(]?\b(?:BL|L|K)\s*-?\s*([1-6])\b[\])]?\s*$", re.I)
SKIP = re.compile(r"^(Q\.?\s*No\.?|S\.?\s*No\.?|Questions?|CO|BL|Bloom'?s?(\s+level)?|Marks?|Max\.?\s*Marks.*|PART\s*[-–]?\s*[A-C].*|"
                  r"SECTION.*|Answer\s+(all|any).*|Note.*|Time.*|Duration.*|OR|\(OR\)|Max.*)$", re.I)


def _digits(x: str) -> str:
    return re.sub(r"\D", "", x)


def split_questions(text: str) -> list:
    """[{label, text, max, co_printed, bloom_printed}] from a question paper's text (lines or table cells)."""
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    qs, cur, num, expect = [], None, None, 1

    def start(n, sub, body=""):
        nonlocal cur, num, expect
        if n:
            num = n
            expect = int(n) + 1
        cur = {"label": f"Q{num}{(sub or '').lower()}", "text": body, "max": None, "co": None, "bloom": None}
        qs.append(cur)

    def is_label(i: int) -> bool:
        return i < len(lines) and bool(NUM_ALONE.match(lines[i]) or SUB_ALONE.match(lines[i]) or NUM_TEXT.match(lines[i])
                                       or SUB_TEXT.match(lines[i]) or lines[i].upper() in ("OR", "(OR)"))

    for i, line in enumerate(lines):
        if cur and cur["text"]:
            m = CO_CELL.match(line)
            if m:
                cur["co"] = f"CO{int(m.group(1))}"
                continue
            m = BL_CELL.match(line)
            if m:
                cur["bloom"] = f"K{m.group(1)}"
                continue
            m = MARK_CELL.match(line)
            if m and cur["max"] is None and float(m.group(1)) <= 50:
                # a bare number after a question is its marks when the question carries CO / BL cells, or when
                # another label, a CO / BL cell (or the end) follows; otherwise it is the next question's number
                nxt = lines[i + 1] if i + 1 < len(lines) else ""
                if cur["co"] or cur["bloom"] or not nxt or is_label(i + 1) or CO_CELL.match(nxt) or BL_CELL.match(nxt) \
                        or int(float(m.group(1))) != expect:
                    cur["max"] = float(m.group(1))
                    continue
        if SKIP.match(line):
            continue
        m = NUM_ALONE.match(line)
        if m:
            start(m.group(1), m.group(2) or m.group(3))
            continue
        m = NUM_TEXT.match(line)
        if m:
            start(m.group(1), m.group(2) or m.group(3), line[m.end():])
            continue
        m = SUB_ALONE.match(line)
        if m and num:
            start(None, m.group(1) or m.group(2))
            continue
        m = SUB_TEXT.match(line)
        if m and num:
            start(None, m.group(1) or m.group(2), line[m.end():])
            continue
        if cur:
            cur["text"] = (cur["text"] + " " + line).strip()
    out = []
    for q in qs:
        t = re.sub(r"\s+", " ", q["text"]).strip()
        mx, co, bl = q["max"], q["co"], q["bloom"]
        m = TAIL_META.search(t)
        if m:
            co = co or f"CO{int(_digits(m.group(1)))}"
            bl, mx = bl or f"K{_digits(m.group(2))}", mx or float(m.group(3))
            t = t[:m.start()]
        for _ in range(4):                                  # trailing tags in any order: [5M] (CO3) [BL2]
            m = TAIL.search(t)
            if m:
                mx = mx or float(m.group(1) or m.group(2))
                t = t[:m.start()].rstrip()
                continue
            m = re.search(r"[\[(]\s*CO\s*-?\s*(\d{1,2})\s*[\])]\s*$|\bCO\s*-?\s*(\d{1,2})\s*$", t, re.I)
            if m:
                co = co or f"CO{int(m.group(1) or m.group(2))}"
                t = t[:m.start()].rstrip()
                continue
            m = re.search(r"[\[(]\s*(?:BL|L|K)\s*-?\s*([1-6])\s*[\])]\s*$|\bBL\s*-?\s*([1-6])\s*$", t, re.I)
            if m:
                bl = bl or f"K{m.group(1) or m.group(2)}"
                t = t[:m.start()].rstrip()
                continue
            break
        m = CO_IN_TEXT.search(t)
        if m:
            co = co or f"CO{int(m.group(1))}"
            t = CO_IN_TEXT.sub("", t)
        t = t.strip(" ,;:-")
        if len(t) >= 8:
            out.append({"label": q["label"], "text": t, "max": mx, "co_printed": co, "bloom_printed": bl})
    labels = {q["label"] for q in out}
    return [q for q in out if not (re.fullmatch(r"Q\d+", q["label"]) and any(l.startswith(q["label"]) and l != q["label"] for l in labels))]


def _overlap(a: str, b: str) -> float:
    stop = set("the a an of and or to in for on with using by from is are be as at this that its their into".split())
    wa = {w for w in re.findall(r"[a-z]{3,}", a.lower()) if w not in stop}
    wb = {w for w in re.findall(r"[a-z]{3,}", b.lower()) if w not in stop}
    return len(wa & wb) / (len(wa | wb) or 1)


def tag_questions(db: Session, course: ObeCourseModel, questions: list) -> tuple:
    """Each question gets a CO and a Bloom level. A CO printed on the paper wins; then the language model; then
    wording overlap with the COs. Returns (questions, tagged_by)."""
    cos = db.query(ObeCOModel).filter(ObeCOModel.course_id == course.id).order_by(ObeCOModel.code).all()
    if not cos:
        raise ValueError("The course has no COs yet: approve its set-up first")
    codes = {c.code for c in cos}
    ai = llm.ask_json(SETUP_SYSTEM, "Course outcomes:\n" + "\n".join(f"{c.code}: {c.text}" for c in cos) +
                      "\nQuestions:\n" + "\n".join(f"{q['label']}: {q['text'][:400]}" for q in questions) +
                      "\nReturn JSON {\"tags\": [{\"label\": \"Q1a\", \"co\": \"CO1\", \"bloom\": \"K1-K6\"}]} with one entry per question.")
    ai_tags = {str(t.get("label")): t for t in (ai or {}).get("tags", []) if isinstance(t, dict)} if ai else {}
    out = []
    for q in questions:
        t = ai_tags.get(q["label"], {})
        co = q.get("co_printed") if q.get("co_printed") in codes else str(t.get("co", "")).upper().replace(" ", "")
        if co not in codes:
            co = max(cos, key=lambda c: _overlap(q["text"], c.text)).code
        bloom = q.get("bloom_printed") or first_verb_level(q["text"]) or (t.get("bloom") if t.get("bloom") in G.BLOOM else bloom_of(q["text"]))
        out.append({"label": q["label"], "text": q["text"], "max": q.get("max"), "co": co, "bloom": bloom})
    return out, ("ai" if ai_tags else "rules")


def paper_text(data: bytes, filename: str) -> str:
    name = (filename or "").lower()
    if name.endswith(".pdf"):
        return S.pdf_text(data)
    if name.endswith(".docx"):
        import io

        from docx import Document
        return "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)
    return data.decode("utf-8", errors="replace")


def course_by_code(db: Session, code: str, year: str) -> tuple:
    """A workbook sheet's course: "U21PC501IT", or "U21OE611CE IT" when several programmes offer the code.
    Returns (course, error)."""
    parts = code.strip().upper().split()
    q = db.query(ObeCourseModel).filter(ObeCourseModel.code == parts[0], ObeCourseModel.year == year)
    if len(parts) > 1:
        q = q.filter(ObeCourseModel.programme == parts[1])
    hits = q.all()
    if not hits:
        return None, f"No course {' '.join(parts)} offered in {year}"
    if len(hits) > 1:
        return None, f"{parts[0]} is offered by {', '.join(sorted(h.programme for h in hits))}: name the sheet '{parts[0]} {hits[0].programme}'"
    return hits[0], None
