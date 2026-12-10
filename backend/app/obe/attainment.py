"""
Attainment of course outcomes (COs) and programme outcomes (POs / PSOs), the way NBA's SAR asks for it.

  question     a student 'reaches' a question when they score at least target_pct (60%) of its marks
  CO, per kind share of students reaching the CO's questions (all internal assessments together; the SEE apart)
               -> level 3 at >= level3_pct (70%), 2 at >= level2_pct (60%), 1 at >= level1_pct (50%), else 0
  direct       internal_weight x CIE level + (1 - internal_weight) x SEE level (whichever exists if one is missing)
  indirect     course-exit survey: mean rating 1-5 scaled to 0-3 (mean / 5 x 3)
  CO           direct_weight x direct + (1 - direct_weight) x indirect (direct only without a survey)
  PO / PSO     over every mapped CO: sum(CO level x strength) / sum(strength); a course's own contribution likewise
  PO indirect  programme exit, alumni and employer surveys: mean rating 1-5 scaled to 0-3, averaged over sources
  PO / PSO     po_direct_weight (0.8) x direct + the rest x indirect (direct only without surveys)
  gap          a PO / PSO below po_target (2.0) needs an action (NBA SAR 2025 criterion 8.1); CampusSphere suggests
               where to act: the courses that map the outcome most strongly and attain it least
  quality      each question's Bloom level (optional 4th header row): the share of marks on lower-order questions
               (K1-K2) and the COs a course never assesses (NBA SAR 2025 criterion 3.1)

Marks sheets (import): row 1 question labels, row 2 the CO each tests, row 3 its maximum marks, optionally a row
whose first cell starts with "Bloom" giving each question's level (K1-K6 or L1-L6), then one row per student: roll
number and marks (blank or AB = not attempted). Only totals per question are kept.
"""
import csv
import re
import io
from collections import defaultdict
from dataclasses import dataclass
from typing import Optional

from sqlalchemy.orm import Session

from backend.app.models.obe import (
    ObeAssessmentModel, ObeCOModel, ObeCourseModel, ObeMappingModel, ObeOutcomeModel, ObePoSurveyModel,
    ObeQuestionModel, ObeSettingsModel, ObeSurveyModel,
)
from backend.app.obe.gapc import BLOOM, LOWER_ORDER, parse_list


def settings(db: Session, programme: str) -> ObeSettingsModel:
    s = db.get(ObeSettingsModel, programme)
    if not s:
        s = ObeSettingsModel(programme=programme)
        db.add(s)
        db.commit()
        db.refresh(s)
    return s


def settings_out(s: ObeSettingsModel) -> dict:
    out = {k: getattr(s, k) for k in ("programme", "target_pct", "level1_pct", "level2_pct", "level3_pct",
                                      "internal_weight", "direct_weight", "po_target")}
    out["po_direct_weight"] = s.po_direct_weight if s.po_direct_weight is not None else 0.8
    return out


def level(pct: Optional[float], s: ObeSettingsModel) -> Optional[int]:
    if pct is None:
        return None
    return 3 if pct >= s.level3_pct else 2 if pct >= s.level2_pct else 1 if pct >= s.level1_pct else 0


def _r(x, n=2):
    return round(x, n) if x is not None else None


# ── One course ───────────────────────────────────────────────────────────────────
def course_attainment(db: Session, course: ObeCourseModel, s: Optional[ObeSettingsModel] = None) -> dict:
    s = s or settings(db, course.programme)
    cos = db.query(ObeCOModel).filter(ObeCOModel.course_id == course.id).order_by(ObeCOModel.code).all()
    assessments = db.query(ObeAssessmentModel).filter(ObeAssessmentModel.course_id == course.id).all()
    kind_of = {a.id: a.kind for a in assessments}
    tally = defaultdict(lambda: {"internal": [0, 0], "external": [0, 0]})     # co -> kind -> [reached, attempted]
    for q in db.query(ObeQuestionModel).filter(ObeQuestionModel.assessment_id.in_(list(kind_of))).all():
        t = tally[q.co_code][kind_of[q.assessment_id]]
        t[0] += q.reached
        t[1] += q.attempted
    surveys = {x.co_code: x for x in db.query(ObeSurveyModel).filter(ObeSurveyModel.course_id == course.id)}
    out = []
    for co in cos:
        t = tally.get(co.code)
        pct_i = 100 * t["internal"][0] / t["internal"][1] if t and t["internal"][1] else None
        pct_e = 100 * t["external"][0] / t["external"][1] if t and t["external"][1] else None
        li, le = level(pct_i, s), level(pct_e, s)
        if li is not None and le is not None:
            direct = s.internal_weight * li + (1 - s.internal_weight) * le
        else:
            direct = li if li is not None else le
        sv = surveys.get(co.code)
        indirect = sv.mean / 5 * 3 if sv and sv.mean else None
        if direct is not None and indirect is not None:
            final = s.direct_weight * direct + (1 - s.direct_weight) * indirect
        else:
            final = direct if direct is not None else indirect
        out.append({"code": co.code, "text": co.text, "bloom": co.bloom,
                    "internal_pct": _r(pct_i, 1), "internal_level": li, "external_pct": _r(pct_e, 1), "external_level": le,
                    "direct": _r(direct), "survey_mean": _r(sv.mean) if sv and sv.mean else None, "indirect": _r(indirect),
                    "attainment": _r(final)})
    mapping = db.query(ObeMappingModel).filter(ObeMappingModel.course_id == course.id).all()
    co_level = {c["code"]: c["attainment"] for c in out}
    contrib = defaultdict(lambda: [0.0, 0])
    for m in mapping:
        if co_level.get(m.co_code) is not None:
            contrib[m.outcome][0] += co_level[m.co_code] * m.strength
            contrib[m.outcome][1] += m.strength
    po = {k: _r(v[0] / v[1]) for k, v in contrib.items() if v[1]}
    measured = [c["attainment"] for c in out if c["attainment"] is not None]
    return {"cos": out, "po": po, "average": _r(sum(measured) / len(measured)) if measured else None,
            "measured": len(measured), "assessments": len(assessments)}


# ── The programme ────────────────────────────────────────────────────────────────
def programme_attainment(db: Session, programme: str, year: str) -> dict:
    """Every PO / PSO for an academic year, from all its course offerings, with the courses behind each."""
    s = settings(db, programme)
    outcomes = db.query(ObeOutcomeModel).filter(ObeOutcomeModel.programme == programme,
                                                ObeOutcomeModel.kind.in_(["PO", "PSO"])).order_by(ObeOutcomeModel.kind, ObeOutcomeModel.ord).all()
    courses = db.query(ObeCourseModel).filter(ObeCourseModel.programme == programme, ObeCourseModel.year == year).all()
    total = defaultdict(lambda: [0.0, 0])
    per_course = []
    for c in courses:
        a = course_attainment(db, c, s)
        mapping = db.query(ObeMappingModel).filter(ObeMappingModel.course_id == c.id).all()
        co_level = {x["code"]: x["attainment"] for x in a["cos"]}
        for m in mapping:
            if co_level.get(m.co_code) is not None:
                total[m.outcome][0] += co_level[m.co_code] * m.strength
                total[m.outcome][1] += m.strength
        per_course.append({"id": c.id, "code": c.code, "name": c.name, "semester": c.semester, "po": a["po"],
                           "average": a["average"], "measured": a["measured"], "cos": len(a["cos"])})
    surveys = defaultdict(dict)                         # outcome -> source -> (mean, responses)
    for sv in db.query(ObePoSurveyModel).filter(ObePoSurveyModel.programme == programme, ObePoSurveyModel.year == year):
        if sv.mean:
            surveys[sv.outcome][sv.source] = (sv.mean, sv.responses)
    w = settings_out(s)["po_direct_weight"]
    rows = []
    for o in outcomes:
        v = total.get(o.code)
        direct = _r(v[0] / v[1]) if v and v[1] else None
        src = surveys.get(o.code, {})
        indirect = _r(sum(m / 5 * 3 for m, _ in src.values()) / len(src)) if src else None
        if direct is not None and indirect is not None:
            att = _r(w * direct + (1 - w) * indirect)
        else:
            att = direct if direct is not None else indirect
        rows.append({"code": o.code, "kind": o.kind, "title": o.title, "direct": direct, "indirect": indirect,
                     "surveys": {k: {"mean": m, "responses": n} for k, (m, n) in src.items()},
                     "attainment": att, "target": s.po_target, "met": att is not None and att >= s.po_target,
                     "courses": sum(1 for pc in per_course if o.code in pc["po"])})
    per_course.sort(key=lambda x: (x["semester"] or 0, x["code"]))
    gaps = [r for r in rows if r["attainment"] is not None and not r["met"]]
    return {"programme": programme, "year": year, "settings": settings_out(s), "outcomes": rows,
            "courses": per_course, "gaps": gaps, "suggestions": suggest_actions(db, gaps, per_course, s)}


def suggest_actions(db: Session, gaps: list, per_course: list, s: ObeSettingsModel) -> list:
    """For each PO / PSO below target: the courses that map it most strongly and attain it least, i.e. where an
    intervention moves the programme's figure most. A draft for the DAB / PAC, not a decision."""
    out = []
    for g in gaps:
        cands = []
        for pc in per_course:
            v = pc["po"].get(g["code"])
            if v is None:
                continue
            strength = db.query(ObeMappingModel.strength).filter(ObeMappingModel.course_id == pc["id"],
                                                                 ObeMappingModel.outcome == g["code"]).all()
            weight = sum(x for (x,) in strength)
            cands.append({"id": pc["id"], "code": pc["code"], "name": pc["name"], "attainment": v, "weight": weight,
                          "impact": round(weight * max(0.0, s.po_target - v), 2)})
        cands.sort(key=lambda c: -c["impact"])
        top = [c for c in cands if c["impact"] > 0][:3]
        if g.get("indirect") is not None and g.get("direct") is not None and g["indirect"] < g["direct"] - 0.3:
            why = (f"Students and stakeholders rate {g['code']} lower ({g['indirect']:.2f}) than the marks show "
                   f"({g['direct']:.2f}): check how the outcome is taught and communicated, not only assessed.")
        elif top:
            why = (f"{g['code']} {g['title'] or ''} is at {g['attainment']:.2f} against {g['target']}. The courses that "
                   f"weigh most on it and fall short: " + "; ".join(f"{c['name']} ({c['attainment']:.2f})" for c in top) + ".")
        else:
            why = f"{g['code']} is at {g['attainment']:.2f} against {g['target']}, and few courses map it: add it to more courses' CO mapping."
        action = ("Add activities, assignments and assessment questions that exercise "
                  f"{g['code']} in {', '.join(c['code'] for c in top) or 'the mapped courses'}, review next year's attainment, "
                  "and record the effect.")
        out.append({"outcome": g["code"], "title": g["title"], "attainment": g["attainment"], "target": g["target"],
                    "observation": why, "action": action, "courses": top})
    return out


# ── Assessment quality (Bloom's levels, CO coverage) ────────────────────────────
def assessment_quality(db: Session, course: ObeCourseModel) -> dict:
    """Share of marks per Bloom level over the course's assessments, lower-order share, COs never assessed."""
    cos = [c for (c,) in db.query(ObeCOModel.code).filter(ObeCOModel.course_id == course.id)]
    asm = {a.id: a for a in db.query(ObeAssessmentModel).filter(ObeAssessmentModel.course_id == course.id)}
    marks = defaultdict(float)
    assessed = set()
    total = untagged = 0.0
    per_asm = defaultdict(lambda: defaultdict(float))
    for q in db.query(ObeQuestionModel).filter(ObeQuestionModel.assessment_id.in_(list(asm))):
        total += q.max_marks
        assessed.add(q.co_code)
        if q.bloom:
            marks[q.bloom] += q.max_marks
            per_asm[q.assessment_id][q.bloom] += q.max_marks
        else:
            untagged += q.max_marks
    tagged = total - untagged
    lower = sum(marks[k] for k in LOWER_ORDER)
    return {"bloom": {k: _r(100 * marks[k] / tagged, 1) if tagged else 0 for k in BLOOM},
            "tagged_pct": _r(100 * tagged / total, 1) if total else None,
            "lower_order_pct": _r(100 * lower / tagged, 1) if tagged else None,
            "higher_order_pct": _r(100 * (tagged - lower) / tagged, 1) if tagged else None,
            "unassessed_cos": sorted(set(cos) - assessed), "marks": total,
            "sdgs": [int(x) for x in parse_list(course.sdgs) if x.isdigit()], "cep": parse_list(course.cep)}


def programme_quality(db: Session, programme: str, year: str) -> dict:
    """Criterion 1.4-1.6 / 2.3 / 3.1 for a year: mapping coverage, complex problems, SDGs, capstones, Bloom mix."""
    courses = db.query(ObeCourseModel).filter(ObeCourseModel.programme == programme, ObeCourseModel.year == year).all()
    mapped = cep = sdg = tagged_courses = 0
    sdgs, low, unassessed, rows = set(), [], 0, []
    bloom = defaultdict(float)
    for c in courses:
        q = assessment_quality(db, c)
        m = db.query(ObeMappingModel.id).filter(ObeMappingModel.course_id == c.id).first() is not None
        mapped += m
        cep += bool(q["cep"])
        sdg += bool(q["sdgs"])
        sdgs.update(q["sdgs"])
        unassessed += len(q["unassessed_cos"])
        if q["tagged_pct"]:
            tagged_courses += 1
            for k, v in q["bloom"].items():
                bloom[k] += v
            if q["lower_order_pct"] is not None and q["lower_order_pct"] > 60:
                low.append(c.code)
        rows.append({"id": c.id, "code": c.code, "name": c.name, "semester": c.semester, "kind": c.kind, "mapped": m,
                     **{k: q[k] for k in ("sdgs", "cep", "lower_order_pct", "tagged_pct", "unassessed_cos")}})
    n = len(courses) or 1
    return {"programme": programme, "year": year, "courses": len(courses),
            "mapped_pct": round(100 * mapped / n), "cep_courses": cep, "sdg_courses": sdg, "sdgs": sorted(sdgs),
            "capstones": sum(1 for c in courses if c.kind == "project"),
            "capstones_cep": sum(1 for c in courses if c.kind == "project" and parse_list(c.cep)),
            "bloom": {k: _r(v / tagged_courses, 1) for k, v in bloom.items()} if tagged_courses else {},
            "bloom_tagged_courses": tagged_courses, "lower_order_heavy": low, "unassessed_cos": unassessed,
            "rows": sorted(rows, key=lambda r: (r["semester"] or 0, r["code"]))}


# ── Marks sheet ──────────────────────────────────────────────────────────────────
class SheetError(ValueError):
    pass


@dataclass
class SheetQuestion:
    label: str
    co: str
    max_marks: float
    bloom: Optional[str] = None
    attempted: int = 0
    reached: int = 0
    total: float = 0.0


def _rows(data: bytes, filename: str) -> list:
    name = (filename or "").lower()
    if name.endswith(".csv"):
        text = data.decode("utf-8-sig", errors="replace")
        return [[c.strip() for c in r] for r in csv.reader(io.StringIO(text))]
    if name.endswith(".xlsx") and data[:4] == b"PK\x03\x04":
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        return [["" if v is None else str(v).strip() for v in r] for r in ws.iter_rows(values_only=True)]
    raise SheetError("Upload the marks sheet as .xlsx or .csv")


def _norm_label(x: str) -> str:
    return re.sub(r"[\s.()]", "", str(x or "")).upper().lstrip("Q").lower()


def read_marks_sheet(data: bytes, filename: str, cos: set, target_pct: float, paper: Optional[list] = None) -> tuple[list, int]:
    """(questions with totals, students) from a marks sheet. Individual marks are read here and not kept.

    Two layouts. Full: questions row, CO row, maximum-marks row, optional Bloom row, then students. Marks only (the
    Exam Cell's): questions row, optional "Max" row, then students; each question's CO, Bloom level and (without a
    Max row) its maximum marks come from the course's tagged question paper for the assessment."""
    return read_marks_rows(_rows(data, filename), cos, target_pct, paper)


def read_marks_rows(rows: list, cos: set, target_pct: float, paper: Optional[list] = None) -> tuple[list, int]:
    rows = [[("" if c is None else str(c).strip()) for c in r] for r in rows]
    rows = [r for r in rows if any(c for c in r)]
    if len(rows) < 2:
        raise SheetError("The sheet needs a questions row and at least one student")
    by_label = {_norm_label(q["label"]): q for q in (paper or [])}
    full = (rows[1][0] if rows[1] else "").strip().lower().startswith("co")
    labels = rows[0]
    qs = []
    if full:
        if len(rows) < 4:
            raise SheetError("The sheet needs 3 header rows (questions, COs, maximum marks) and at least one student")
        co_row, max_row = rows[1], rows[2]
        for i in range(1, len(labels)):
            if not labels[i]:
                continue
            co = (co_row[i] if i < len(co_row) else "").upper().replace(" ", "")
            if co not in cos:
                raise SheetError(f"Question {labels[i]}: '{co or 'blank'}' is not one of this course's COs ({', '.join(sorted(cos))})")
            try:
                mx = float(max_row[i])
            except (ValueError, IndexError):
                raise SheetError(f"Question {labels[i]}: the maximum marks must be a number")
            if mx <= 0:
                raise SheetError(f"Question {labels[i]}: the maximum marks must be more than 0")
            pq = by_label.get(_norm_label(labels[i]))
            qs.append((i, SheetQuestion(labels[i], co, mx, bloom=pq.get("bloom") if pq else None)))
        first_student = 3
        if (rows[3][0] if rows[3] else "").lower().startswith("bloom"):
            first_student = 4
            for i, q in qs:
                raw = (rows[3][i] if i < len(rows[3]) else "").upper().replace(" ", "")
                if not raw:
                    continue
                k = "K" + raw[1:] if raw[:1] in ("K", "L") else raw
                if k not in BLOOM:
                    raise SheetError(f"Question {q.label}: Bloom level '{raw}' should be K1-K6 (or L1-L6)")
                q.bloom = k
            if len(rows) < 5:
                raise SheetError("The sheet has no student rows after the Bloom row")
    else:
        if not paper:
            raise SheetError("This sheet has no CO row: add one, or tag the assessment's question paper first so "
                             "CampusSphere knows each question's CO")
        max_row = rows[1] if (rows[1][0] if rows[1] else "").strip().lower().startswith("max") else None
        first_student = 2 if max_row else 1
        for i in range(1, len(labels)):
            if not labels[i]:
                continue
            pq = by_label.get(_norm_label(labels[i]))
            if not pq:
                raise SheetError(f"Question {labels[i]} is not on the tagged question paper ({', '.join(q['label'] for q in paper)})")
            if pq["co"] not in cos:
                raise SheetError(f"Question {labels[i]}: the paper tags it {pq['co']}, which is not one of this course's COs")
            try:
                mx = float(max_row[i]) if max_row else float(pq.get("max") or 0)
            except (ValueError, IndexError):
                raise SheetError(f"Question {labels[i]}: the maximum marks must be a number")
            if mx <= 0:
                raise SheetError(f"Question {labels[i]}: no maximum marks (add a Max row, or the marks on the paper)")
            qs.append((i, SheetQuestion(labels[i], pq["co"], mx, bloom=pq.get("bloom"))))
    if not qs:
        raise SheetError("No questions found in the first row")
    if len(rows) <= first_student:
        raise SheetError("The sheet has no student rows")
    students = 0
    for r in rows[first_student:]:
        if not (r[0] if r else ""):
            continue
        students += 1
        for i, q in qs:
            cell = r[i] if i < len(r) else ""
            if cell in ("", "AB", "ab", "-", "NA"):
                continue
            try:
                v = float(cell)
            except ValueError:
                raise SheetError(f"Student {r[0]}, question {q.label}: '{cell}' is not a mark")
            if v < 0 or v > q.max_marks:
                raise SheetError(f"Student {r[0]}, question {q.label}: {v} is outside 0-{q.max_marks:g}")
            q.attempted += 1
            q.total += v
            q.reached += v >= q.max_marks * target_pct / 100 - 1e-9
    return [q for _, q in qs], students
