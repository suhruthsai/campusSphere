"""
Outcome-based education: programme outcomes, course files (COs, CO-PO mapping, assessments, course-exit survey,
attainment) and PO attainment with the actions that close the loop (NBA criteria 2, 3, 7; NAAC 2.6).

  who   the accreditation workspace's people see everything (IQAC, management, NBA coordinators, HODs);
        the programme's NBA coordinator, its HOD, the IQAC and admins edit outcomes, rules and actions;
        a course's coordinator (or anyone who manages the programme) edits that course's COs, mapping, marks, survey
"""
import io
from datetime import date
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.accreditation import workspace as W
from backend.app.core.security import get_current_user
from backend.app.db.session import get_db
from backend.app.models.campus import UserModel
from backend.app.models.obe import (
    ObeActionModel, ObeAssessmentModel, ObeCOModel, ObeCourseModel, ObeMappingModel, ObeOutcomeModel,
    ObePoSurveyModel, ObeQuestionModel, ObeSurveyModel,
)
from backend.app.models.services import RosterEntryModel
from backend.app.obe import attainment as A
from backend.app.obe import gapc as G
from backend.app.obe import reports as R
from backend.app.student_services.workflow import academic_year

router = APIRouter()
MAX_SHEET_BYTES = 5 * 1024 * 1024


def _access(db: Session, current: dict, programme: str) -> dict:
    a = W.access(db, current)
    manage = a["edit_all"] or programme in a["programmes"]
    return {"view": a["view"] or _coordinates_any(db, current), "manage": manage}


def _coordinates_any(db: Session, current: dict) -> bool:
    return db.query(ObeCourseModel.id).filter(ObeCourseModel.coordinator == current["sub"]).first() is not None


def _need(db: Session, current: dict, programme: str, what: str = "view") -> dict:
    a = _access(db, current, programme)
    if not a[what]:
        raise HTTPException(status_code=403, detail="Only the IQAC, the programme's NBA coordinator / HOD, course coordinators and management")
    return a


def _course(db: Session, course_id: int) -> ObeCourseModel:
    c = db.get(ObeCourseModel, course_id)
    if not c:
        raise HTTPException(status_code=404, detail="Course not found")
    return c


def _course_edit(db: Session, current: dict, c: ObeCourseModel) -> bool:
    return _access(db, current, c.programme)["manage"] or c.coordinator == current["sub"]


def _need_course_edit(db: Session, current: dict, c: ObeCourseModel):
    if not _course_edit(db, current, c):
        raise HTTPException(status_code=403, detail="Only this course's coordinator or the programme's NBA coordinator / HOD")


@router.get("/access", summary="What I can do with a programme's outcomes")
def access(programme: str = Query("IT", max_length=20), db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    a = W.access(db, current)
    return {**_access(db, current, programme.upper()), "my_courses": [c.id for c in db.query(ObeCourseModel).filter(
        ObeCourseModel.coordinator == current["sub"])], "coe": _is_coe(db, current), "iqac": a["edit_all"]}


# ── Programme outcomes ───────────────────────────────────────────────────────────
@router.get("/outcomes", summary="The programme's PEOs, POs and PSOs")
def outcomes(programme: str = Query("IT", max_length=20), db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    _need(db, current, programme.upper())
    rows = db.query(ObeOutcomeModel).filter(ObeOutcomeModel.programme == programme.upper()).order_by(ObeOutcomeModel.kind, ObeOutcomeModel.ord).all()
    return [{"id": o.id, "kind": o.kind, "code": o.code, "title": o.title, "text": o.text} for o in rows]


class OutcomeIn(BaseModel):
    programme: str = Field(..., max_length=20)
    kind: Literal["PEO", "PO", "PSO"]
    code: str = Field(..., pattern=r"^(PEO|PO|PSO)\d{1,2}$")
    title: Optional[str] = Field(None, max_length=120)
    text: str = Field(..., min_length=5, max_length=2000)


@router.put("/outcomes", summary="Add or reword a PEO / PO / PSO")
def save_outcome(body: OutcomeIn, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    prog = body.programme.upper()
    _need(db, current, prog, "manage")
    if not body.code.startswith(body.kind):
        raise HTTPException(status_code=422, detail="The code must start with its kind (PO1, PSO2, PEO3)")
    o = db.query(ObeOutcomeModel).filter(ObeOutcomeModel.programme == prog, ObeOutcomeModel.code == body.code).first()
    if not o:
        o = ObeOutcomeModel(programme=prog, code=body.code, kind=body.kind, ord=int("".join(ch for ch in body.code if ch.isdigit())))
        db.add(o)
    o.title, o.text = body.title, body.text.strip()
    db.commit()
    return {"message": f"{body.code} saved"}


@router.get("/framework", summary="The programme's PO set (11 POs of SAR 2025 or the older 12) and the SAR 2025 vocabulary")
def framework(programme: str = Query("IT", max_length=20), db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    _need(db, current, programme.upper())
    return {**G.po_framework(db, programme.upper()), "wp": G.WP, "bloom": G.BLOOM, "sdg": G.SDG,
            "survey_sources": list(G.SURVEY_SOURCES), "crosswalk": G.CROSSWALK}


@router.post("/outcomes/adopt-2025", summary="Move the programme to the 11 POs of NBA SAR 2025 (re-points every CO mapping)")
def adopt_2025(programme: str = Query(..., max_length=20), db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    prog = programme.upper()
    _need(db, current, prog, "manage")
    return G.adopt_2025(db, prog)


# ── Courses ──────────────────────────────────────────────────────────────────────
@router.get("/years", summary="Academic years with course offerings")
def years(programme: str = Query("IT", max_length=20), db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    _need(db, current, programme.upper())
    have = sorted({y for (y,) in db.query(ObeCourseModel.year).filter(ObeCourseModel.programme == programme.upper()).distinct()}, reverse=True)
    return {"years": have, "current": academic_year()}


@router.get("/courses", summary="Course offerings of a year with their CO attainment")
def courses(programme: str = Query("IT", max_length=20), year: Optional[str] = None, db: Session = Depends(get_db),
            current: dict = Depends(get_current_user)):
    prog = programme.upper()
    a = _need(db, current, prog)
    q = db.query(ObeCourseModel).filter(ObeCourseModel.programme == prog)
    if year:
        q = q.filter(ObeCourseModel.year == year)
    rows = q.order_by(ObeCourseModel.semester, ObeCourseModel.code).all()
    names = {u.id: u.name for u in db.query(UserModel).filter(UserModel.id.in_([c.coordinator for c in rows if c.coordinator]))}
    s = A.settings(db, prog)
    out = []
    for c in rows:
        att = A.course_attainment(db, c, s)
        out.append({"id": c.id, "code": c.code, "name": c.name, "semester": c.semester, "year": c.year, "kind": c.kind,
                    "coordinator": names.get(c.coordinator), "cos": len(att["cos"]), "assessments": att["assessments"],
                    "attainment": att["average"], "mapped": bool(att["po"]) or db.query(ObeMappingModel.id).filter(ObeMappingModel.course_id == c.id).first() is not None,
                    "can_edit": a["manage"] or c.coordinator == current["sub"]})
    return out


class CourseIn(BaseModel):
    programme: str = Field(..., max_length=20)
    code: str = Field(..., min_length=3, max_length=20)
    name: str = Field(..., min_length=2, max_length=120)
    semester: int = Field(..., ge=1, le=8)
    year: str = Field(..., pattern=r"^\d{4}-\d{2}$")
    kind: Literal["theory", "lab", "project"] = "theory"
    credits: Optional[float] = Field(None, ge=0, le=20)
    coordinator: Optional[str] = Field(None, max_length=60)
    students: Optional[int] = Field(None, ge=0, le=2000)


@router.post("/courses", summary="Add a course offering (programme's NBA coordinator / HOD / IQAC)")
def add_course(body: CourseIn, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    prog = body.programme.upper()
    _need(db, current, prog, "manage")
    if db.query(ObeCourseModel.id).filter(ObeCourseModel.programme == prog, ObeCourseModel.code == body.code.upper(),
                                          ObeCourseModel.year == body.year).first():
        raise HTTPException(status_code=409, detail="This course is already offered that year")
    if body.coordinator and not db.get(UserModel, body.coordinator):
        raise HTTPException(status_code=422, detail="Unknown course coordinator")
    c = ObeCourseModel(**body.model_dump(exclude={"programme", "code"}), programme=prog, code=body.code.upper())
    db.add(c)
    db.commit()
    return {"id": c.id, "message": f"{c.code} added for {c.year}"}


class CoursePatch(BaseModel):
    coordinator: Optional[str] = Field(None, max_length=60)
    students: Optional[int] = Field(None, ge=0, le=2000)
    sdgs: Optional[List[int]] = None                   # UN SDGs 1-17 the course addresses
    cep: Optional[List[str]] = None                    # complex-problem attributes WP1-WP7


@router.patch("/courses/{course_id}", summary="Change a course offering's coordinator, student count, SDGs or complex-problem attributes")
def update_course(course_id: int, body: CoursePatch, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    c = _course(db, course_id)
    if body.coordinator is not None or body.students is not None:
        _need(db, current, c.programme, "manage")
    else:
        _need_course_edit(db, current, c)              # the course coordinator tags their own course
    if body.sdgs is not None:
        if any(n not in G.SDG for n in body.sdgs):
            raise HTTPException(status_code=422, detail="SDGs are numbered 1-17")
        c.sdgs = ",".join(str(n) for n in sorted(set(body.sdgs))) or None
    if body.cep is not None:
        if any(w not in G.WP for w in body.cep):
            raise HTTPException(status_code=422, detail="Complex-problem attributes are WP1-WP7")
        c.cep = ",".join(sorted(set(body.cep), key=lambda w: int(w[2:]))) or None
    if body.coordinator is not None:
        if body.coordinator and not db.get(UserModel, body.coordinator):
            raise HTTPException(status_code=422, detail="Unknown course coordinator")
        c.coordinator = body.coordinator or None
    if body.students is not None:
        c.students = body.students
    db.commit()
    return {"message": "Saved"}


@router.delete("/courses/{course_id}", summary="Remove a course offering and its OBE records")
def delete_course(course_id: int, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    c = _course(db, course_id)
    _need(db, current, c.programme, "manage")
    asm = [a for (a,) in db.query(ObeAssessmentModel.id).filter(ObeAssessmentModel.course_id == c.id)]
    db.query(ObeQuestionModel).filter(ObeQuestionModel.assessment_id.in_(asm)).delete(synchronize_session=False)
    from backend.app.models.obe import ObeDraftModel, ObePaperModel
    for model in (ObeAssessmentModel, ObeSurveyModel, ObeMappingModel, ObeCOModel, ObeDraftModel, ObePaperModel):
        db.query(model).filter(model.course_id == c.id).delete(synchronize_session=False)
    db.delete(c)
    db.commit()
    return {"message": "Removed"}


@router.get("/courses/{course_id}", summary="The course file: COs, mapping, assessments, survey, attainment")
def course_file(course_id: int, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    c = _course(db, course_id)
    _need(db, current, c.programme)
    s = A.settings(db, c.programme)
    att = A.course_attainment(db, c, s)
    mapping = db.query(ObeMappingModel).filter(ObeMappingModel.course_id == c.id).all()
    outs = db.query(ObeOutcomeModel).filter(ObeOutcomeModel.programme == c.programme, ObeOutcomeModel.kind.in_(["PO", "PSO"])).order_by(
        ObeOutcomeModel.kind, ObeOutcomeModel.ord).all()
    assessments = []
    for asm in db.query(ObeAssessmentModel).filter(ObeAssessmentModel.course_id == c.id).order_by(ObeAssessmentModel.held_on, ObeAssessmentModel.id):
        qs = db.query(ObeQuestionModel).filter(ObeQuestionModel.assessment_id == asm.id).order_by(ObeQuestionModel.id).all()
        assessments.append({"id": asm.id, "name": asm.name, "kind": asm.kind, "held_on": asm.held_on.isoformat() if asm.held_on else None,
                            "students": asm.students, "source": asm.source,
                            "questions": [{"label": q.label, "co": q.co_code, "bloom": q.bloom, "max": q.max_marks, "attempted": q.attempted,
                                           "reached": q.reached, "mean": round(q.mean, 2) if q.mean is not None else None} for q in qs]})
    coord = db.get(UserModel, c.coordinator) if c.coordinator else None
    surveys = {x.co_code: {"responses": x.responses, "mean": x.mean} for x in db.query(ObeSurveyModel).filter(ObeSurveyModel.course_id == c.id)}
    return {"id": c.id, "programme": c.programme, "code": c.code, "name": c.name, "semester": c.semester, "year": c.year,
            "kind": c.kind, "credits": c.credits, "students": c.students, "coordinator": coord.name if coord else None,
            "outcomes": [{"code": o.code, "kind": o.kind, "title": o.title} for o in outs],
            "mapping": [{"co": m.co_code, "outcome": m.outcome, "strength": m.strength} for m in mapping],
            "assessments": assessments, "surveys": surveys, "attainment": att, "settings": A.settings_out(s),
            "quality": A.assessment_quality(db, c), "can_edit": _course_edit(db, current, c)}


@router.get("/courses/{course_id}/file.pdf", summary="The course file as a PDF (COs, articulation matrix, assessments, Bloom mix, attainment)")
def course_file_pdf(course_id: int, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    c = _course(db, course_id)
    _need(db, current, c.programme)
    coord = db.get(UserModel, c.coordinator) if c.coordinator else None
    pdf = R.course_file_pdf(db, c, coord.name if coord else None)
    return StreamingResponse(io.BytesIO(pdf), media_type="application/pdf",
                             headers={"Content-Disposition": f'attachment; filename="course-file-{c.code}-{c.year}.pdf"'})


class COIn(BaseModel):
    code: str = Field(..., pattern=r"^CO\d{1,2}$")
    text: str = Field(..., min_length=5, max_length=600)
    bloom: Optional[Literal["K1", "K2", "K3", "K4", "K5", "K6"]] = None


@router.put("/courses/{course_id}/cos", summary="Set the course's COs")
def save_cos(course_id: int, body: List[COIn], db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    c = _course(db, course_id)
    _need_course_edit(db, current, c)
    if not 1 <= len(body) <= 12 or len({x.code for x in body}) != len(body):
        raise HTTPException(status_code=422, detail="Give 1-12 COs with different codes")
    keep = {x.code for x in body}
    used = {q.co_code for q in db.query(ObeQuestionModel).join(ObeAssessmentModel).filter(ObeAssessmentModel.course_id == c.id)}
    if used - keep:
        raise HTTPException(status_code=409, detail=f"{', '.join(sorted(used - keep))} is tested in an imported assessment: remove that assessment first")
    db.query(ObeCOModel).filter(ObeCOModel.course_id == c.id, ObeCOModel.code.notin_(keep)).delete(synchronize_session=False)
    db.query(ObeMappingModel).filter(ObeMappingModel.course_id == c.id, ObeMappingModel.co_code.notin_(keep)).delete(synchronize_session=False)
    for x in body:
        co = db.query(ObeCOModel).filter(ObeCOModel.course_id == c.id, ObeCOModel.code == x.code).first() or ObeCOModel(course_id=c.id, code=x.code)
        co.text, co.bloom = x.text.strip(), x.bloom
        db.add(co)
    db.commit()
    return {"message": f"{len(body)} COs saved"}


class MapIn(BaseModel):
    co: str = Field(..., pattern=r"^CO\d{1,2}$")
    outcome: str = Field(..., pattern=r"^(PO|PSO)\d{1,2}$")
    strength: int = Field(..., ge=0, le=3)            # 0 clears the cell


@router.put("/courses/{course_id}/mapping", summary="Set the CO-PO / PSO mapping (1 low, 2 medium, 3 high; 0 clears)")
def save_mapping(course_id: int, body: List[MapIn], db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    c = _course(db, course_id)
    _need_course_edit(db, current, c)
    cos = {x.code for x in db.query(ObeCOModel).filter(ObeCOModel.course_id == c.id)}
    outs = {o.code for o in db.query(ObeOutcomeModel).filter(ObeOutcomeModel.programme == c.programme)}
    for m in body:
        if m.co not in cos or m.outcome not in outs:
            raise HTTPException(status_code=422, detail=f"{m.co} / {m.outcome} isn't a CO of this course / an outcome of {c.programme}")
    for m in body:
        row = db.query(ObeMappingModel).filter(ObeMappingModel.course_id == c.id, ObeMappingModel.co_code == m.co,
                                               ObeMappingModel.outcome == m.outcome).first()
        if m.strength == 0:
            if row:
                db.delete(row)
            continue
        row = row or ObeMappingModel(course_id=c.id, co_code=m.co, outcome=m.outcome)
        row.strength = m.strength
        db.add(row)
    db.commit()
    return {"message": "Mapping saved"}


@router.get("/courses/{course_id}/template", summary="A marks sheet for this course: questions row, CO row, maximum marks row, roll numbers")
def template(course_id: int, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    c = _course(db, course_id)
    _need(db, current, c.programme)
    from openpyxl import Workbook
    cos = [x.code for x in db.query(ObeCOModel).filter(ObeCOModel.course_id == c.id).order_by(ObeCOModel.code)] or ["CO1"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Marks"
    labels = [f"Q{i + 1}" for i in range(len(cos))]
    ws.append(["Roll No"] + labels)
    ws.append(["CO"] + cos)
    ws.append(["Max marks"] + [5] * len(cos))
    ws.append(["Bloom (K1-K6, optional)"] + [x.bloom or "" for x in db.query(ObeCOModel).filter(ObeCOModel.course_id == c.id).order_by(ObeCOModel.code)])
    rolls = []
    if c.year == academic_year() and c.semester:
        year_of_study = (c.semester + 1) // 2
        rolls = [r.roll_no for r in db.query(RosterEntryModel).filter(RosterEntryModel.department == c.programme,
                                                                      RosterEntryModel.year == year_of_study).order_by(RosterEntryModel.roll_no)]
    for r in rolls:
        ws.append([r])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{c.code}-{c.year}-marks-template.xlsx"'})


@router.post("/courses/{course_id}/assessments", summary="Import an assessment's marks sheet (only per-question totals are kept)")
def import_assessment(course_id: int, name: str = Form(..., min_length=2, max_length=60),
                      kind: Literal["internal", "external"] = Form("internal"), held_on: Optional[date] = Form(None),
                      file: UploadFile = File(...), db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    c = _course(db, course_id)
    _need_course_edit(db, current, c)
    data = file.file.read(MAX_SHEET_BYTES + 1)
    if len(data) > MAX_SHEET_BYTES:
        raise HTTPException(status_code=422, detail="Marks sheets must be 5 MB or smaller")
    cos = {x.code for x in db.query(ObeCOModel).filter(ObeCOModel.course_id == c.id)}
    if not cos:
        raise HTTPException(status_code=400, detail="Add the course's COs first")
    s = A.settings(db, c.programme)
    try:
        questions, students = A.read_marks_sheet(data, file.filename or "", cos, s.target_pct, _paper_for(db, c.id, name))
    except A.SheetError as e:
        raise HTTPException(status_code=422, detail=str(e))
    del data                                            # individual marks are not kept
    _store_assessment(db, c, name.strip(), kind, held_on, questions, students, file.filename or "", current["sub"])
    db.commit()
    return {"message": f"{name}: {len(questions)} questions from {students} students imported (totals only)",
            "attainment": A.course_attainment(db, c, s)}


@router.delete("/assessments/{assessment_id}", summary="Remove an imported assessment")
def delete_assessment(assessment_id: int, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    asm = db.get(ObeAssessmentModel, assessment_id)
    if not asm:
        raise HTTPException(status_code=404, detail="Not found")
    _need_course_edit(db, current, _course(db, asm.course_id))
    db.query(ObeQuestionModel).filter(ObeQuestionModel.assessment_id == asm.id).delete(synchronize_session=False)
    db.delete(asm)
    db.commit()
    return {"message": "Removed"}


class SurveyIn(BaseModel):
    co: str = Field(..., pattern=r"^CO\d{1,2}$")
    responses: int = Field(..., ge=0, le=5000)
    mean: float = Field(..., ge=1, le=5)


@router.put("/courses/{course_id}/survey", summary="Course-exit survey results per CO (mean rating 1-5)")
def save_survey(course_id: int, body: List[SurveyIn], db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    c = _course(db, course_id)
    _need_course_edit(db, current, c)
    cos = {x.code for x in db.query(ObeCOModel).filter(ObeCOModel.course_id == c.id)}
    for x in body:
        if x.co not in cos:
            raise HTTPException(status_code=422, detail=f"{x.co} isn't a CO of this course")
        row = db.query(ObeSurveyModel).filter(ObeSurveyModel.course_id == c.id, ObeSurveyModel.co_code == x.co).first() or \
            ObeSurveyModel(course_id=c.id, co_code=x.co)
        row.responses, row.mean = x.responses, x.mean
        db.add(row)
    db.commit()
    return {"message": "Survey saved"}


# ── Programme attainment, rules, actions ─────────────────────────────────────────
@router.get("/attainment", summary="PO / PSO attainment of a year, the courses behind it, and the gaps")
def attainment(programme: str = Query("IT", max_length=20), year: Optional[str] = None, db: Session = Depends(get_db),
               current: dict = Depends(get_current_user)):
    prog = programme.upper()
    _need(db, current, prog)
    if not year:
        have = sorted({y for (y,) in db.query(ObeCourseModel.year).filter(ObeCourseModel.programme == prog).distinct()}, reverse=True)
        done = [y for y in have if y < academic_year()]
        year = (done or have or [academic_year()])[0]
    return A.programme_attainment(db, prog, year)


def _default_year(db: Session, prog: str, year: Optional[str]) -> str:
    if year:
        return year
    have = sorted({y for (y,) in db.query(ObeCourseModel.year).filter(ObeCourseModel.programme == prog).distinct()}, reverse=True)
    done = [y for y in have if y < academic_year()]
    return (done or have or [academic_year()])[0]


@router.get("/quality", summary="Curriculum and assessment quality of a year: mapping, complex problems, SDGs, capstones, Bloom mix")
def quality(programme: str = Query("IT", max_length=20), year: Optional[str] = None, db: Session = Depends(get_db),
            current: dict = Depends(get_current_user)):
    prog = programme.upper()
    _need(db, current, prog)
    return A.programme_quality(db, prog, _default_year(db, prog, year))


@router.get("/sar-tables.xlsx", summary="SAR 2025 criteria 1 and 3 tables for a year (articulation matrices, attainment, coverage, actions)")
def sar_tables(programme: str = Query("IT", max_length=20), year: Optional[str] = None, db: Session = Depends(get_db),
               current: dict = Depends(get_current_user)):
    prog = programme.upper()
    _need(db, current, prog)
    y = _default_year(db, prog, year)
    data = R.sar_workbook(db, prog, y)
    return StreamingResponse(io.BytesIO(data), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="NBA-SAR-tables-{prog}-{y}.xlsx"'})


@router.get("/po-surveys", summary="Programme exit, alumni and employer survey results per PO / PSO for a year")
def po_surveys(programme: str = Query("IT", max_length=20), year: Optional[str] = None, db: Session = Depends(get_db),
               current: dict = Depends(get_current_user)):
    prog = programme.upper()
    _need(db, current, prog)
    y = _default_year(db, prog, year)
    return {"year": y, "rows": [{"outcome": x.outcome, "source": x.source, "responses": x.responses, "mean": x.mean}
                                for x in db.query(ObePoSurveyModel).filter(ObePoSurveyModel.programme == prog, ObePoSurveyModel.year == y)]}


class PoSurveyIn(BaseModel):
    outcome: str = Field(..., pattern=r"^(PO|PSO)\d{1,2}$")
    source: Literal["exit", "alumni", "employer"]
    responses: int = Field(..., ge=0, le=20000)
    mean: Optional[float] = Field(None, ge=1, le=5)     # None clears the row


class PoSurveysIn(BaseModel):
    programme: str = Field(..., max_length=20)
    year: str = Field(..., pattern=r"^\d{4}-\d{2}$")
    rows: List[PoSurveyIn] = Field(..., max_length=100)


@router.put("/po-surveys", summary="Record exit / alumni / employer survey results per PO / PSO (indirect attainment)")
def save_po_surveys(body: PoSurveysIn, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    prog = body.programme.upper()
    _need(db, current, prog, "manage")
    outs = {o.code for o in db.query(ObeOutcomeModel).filter(ObeOutcomeModel.programme == prog, ObeOutcomeModel.kind.in_(["PO", "PSO"]))}
    for r in body.rows:
        if r.outcome not in outs:
            raise HTTPException(status_code=422, detail=f"{r.outcome} isn't an outcome of {prog}")
    for r in body.rows:
        row = db.query(ObePoSurveyModel).filter(ObePoSurveyModel.programme == prog, ObePoSurveyModel.year == body.year,
                                                ObePoSurveyModel.outcome == r.outcome, ObePoSurveyModel.source == r.source).first()
        if r.mean is None:
            if row:
                db.delete(row)
            continue
        row = row or ObePoSurveyModel(programme=prog, year=body.year, outcome=r.outcome, source=r.source)
        row.responses, row.mean = r.responses, r.mean
        db.add(row)
    db.commit()
    return {"message": f"Survey results saved for {body.year}"}


class SettingsIn(BaseModel):
    programme: str = Field(..., max_length=20)
    target_pct: float = Field(..., ge=30, le=90)
    level1_pct: float = Field(..., ge=10, le=100)
    level2_pct: float = Field(..., ge=10, le=100)
    level3_pct: float = Field(..., ge=10, le=100)
    internal_weight: float = Field(..., ge=0, le=1)
    direct_weight: float = Field(..., ge=0, le=1)
    po_target: float = Field(..., ge=0.5, le=3)
    po_direct_weight: Optional[float] = Field(None, ge=0, le=1)


@router.put("/settings", summary="Set the programme's attainment rules")
def save_settings(body: SettingsIn, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    prog = body.programme.upper()
    _need(db, current, prog, "manage")
    if not body.level1_pct < body.level2_pct < body.level3_pct:
        raise HTTPException(status_code=422, detail="Levels must rise: level 1 < level 2 < level 3")
    s = A.settings(db, prog)
    for k in ("target_pct", "level1_pct", "level2_pct", "level3_pct", "internal_weight", "direct_weight", "po_target"):
        setattr(s, k, getattr(body, k))
    if body.po_direct_weight is not None:
        s.po_direct_weight = body.po_direct_weight
    s.updated_by = current["sub"]
    db.commit()
    return A.settings_out(s)


def _action_out(a: ObeActionModel) -> dict:
    return {"id": a.id, "year": a.year, "outcome": a.outcome, "attained": a.attained, "target": a.target,
            "observation": a.observation, "action": a.action, "responsible": a.responsible,
            "due": a.due.isoformat() if a.due else None, "status": a.status, "result": a.result}


@router.get("/actions", summary="Actions on POs / PSOs below target (closing the loop)")
def actions(programme: str = Query("IT", max_length=20), db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    _need(db, current, programme.upper())
    return [_action_out(a) for a in db.query(ObeActionModel).filter(ObeActionModel.programme == programme.upper())
            .order_by(ObeActionModel.year.desc(), ObeActionModel.outcome)]


class ActionIn(BaseModel):
    programme: str = Field(..., max_length=20)
    year: str = Field(..., pattern=r"^\d{4}-\d{2}$")
    outcome: str = Field(..., pattern=r"^(PO|PSO)\d{1,2}$")
    attained: Optional[float] = None
    target: Optional[float] = None
    observation: str = Field(..., min_length=5, max_length=2000)
    action: str = Field(..., min_length=5, max_length=2000)
    responsible: Optional[str] = Field(None, max_length=120)
    due: Optional[date] = None
    status: Literal["planned", "in_progress", "done"] = "planned"
    result: Optional[str] = Field(None, max_length=2000)


@router.post("/actions", summary="Record an action for a PO / PSO gap")
def add_action(body: ActionIn, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    _need(db, current, body.programme.upper(), "manage")
    a = ObeActionModel(**body.model_dump(exclude={"programme"}), programme=body.programme.upper(), created_by=current["sub"])
    db.add(a)
    db.commit()
    return _action_out(a)


class ActionPatch(BaseModel):
    status: Literal["planned", "in_progress", "done"]
    result: Optional[str] = Field(None, max_length=2000)


@router.patch("/actions/{action_id}", summary="Update an action's status and its effect")
def update_action(action_id: int, body: ActionPatch, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    a = db.get(ObeActionModel, action_id)
    if not a:
        raise HTTPException(status_code=404, detail="Not found")
    _need(db, current, a.programme, "manage")
    a.status, a.result = body.status, body.result if body.result is not None else a.result
    db.commit()
    return _action_out(a)


# ══ Zero-entry automation ══════════════════════════════════════════════════════════
from datetime import datetime  # noqa: E402

from collections import Counter  # noqa: E402

from backend.app.core.roles import user_roles  # noqa: E402
from backend.app.models.obe import ObeDraftModel, ObePaperModel, ObeSyllabusCourseModel  # noqa: E402
from backend.app.obe import automation as AU  # noqa: E402
from backend.app.obe import autodraft as AD  # noqa: E402
from backend.app.obe import syllabus as SY  # noqa: E402

MAX_PAPER_BYTES = 10 * 1024 * 1024


def _is_coe(db: Session, current: dict) -> bool:
    return bool(user_roles(db, current).get("coe"))


def _draft_out(db: Session, d: ObeDraftModel, current: dict) -> dict:
    c = db.get(ObeCourseModel, d.course_id)
    coord = db.get(UserModel, c.coordinator) if c and c.coordinator else None
    return {"id": d.id, "course": {"id": c.id, "code": c.code, "name": c.name, "programme": c.programme, "semester": c.semester,
                                   "year": c.year, "kind": c.kind, "coordinator": coord.name if coord else None} if c else None,
            "payload": d.payload, "source": d.source, "status": d.status, "note": d.note,
            "due_at": d.due_at.isoformat() if d.due_at else None, "created_at": d.created_at.isoformat() if d.created_at else None,
            "decided_by": d.decided_by, "can_edit": bool(c) and _course_edit(db, current, c),
            "outcomes": [{"code": o.code, "kind": o.kind, "title": o.title} for o in db.query(ObeOutcomeModel).filter(
                ObeOutcomeModel.programme == c.programme, ObeOutcomeModel.kind.in_(["PO", "PSO"])).order_by(ObeOutcomeModel.kind, ObeOutcomeModel.ord)] if c else []}


@router.get("/drafts", summary="Course set-ups drafted by CampusSphere, waiting for (or past) one-click approval")
def drafts(programme: Optional[str] = Query(None, max_length=20), mine: bool = False, status: str = Query("pending", max_length=20),
           db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    q = db.query(ObeDraftModel).join(ObeCourseModel, ObeCourseModel.id == ObeDraftModel.course_id)
    if status != "all":
        q = q.filter(ObeDraftModel.status == status)
    if programme:
        q = q.filter(ObeCourseModel.programme == programme.upper())
    if mine:
        q = q.filter(ObeCourseModel.coordinator == current["sub"])
    out = []
    for d in q.order_by(ObeDraftModel.due_at).limit(200):
        c = db.get(ObeCourseModel, d.course_id)
        if c.coordinator == current["sub"] or _access(db, current, c.programme)["view"]:
            out.append(_draft_out(db, d, current))
    return out


class DraftCO(BaseModel):
    code: str = Field(..., pattern=r"^CO\d{1,2}$")
    text: str = Field(..., min_length=5, max_length=600)
    bloom: Optional[Literal["K1", "K2", "K3", "K4", "K5", "K6"]] = None


class DraftEdit(BaseModel):
    cos: Optional[List[DraftCO]] = Field(None, max_length=12)
    mapping: Optional[List[MapIn]] = Field(None, max_length=200)
    sdgs: Optional[List[int]] = None
    cep: Optional[List[str]] = None


def _draft_for_edit(db: Session, current: dict, draft_id: int) -> tuple:
    d = db.get(ObeDraftModel, draft_id)
    if not d:
        raise HTTPException(status_code=404, detail="Draft not found")
    c = _course(db, d.course_id)
    _need_course_edit(db, current, c)
    return d, c


@router.post("/drafts/{draft_id}/approve", summary="Approve a drafted course set-up (optionally with edits): it becomes the course's COs, mapping and tags")
def approve_draft(draft_id: int, body: Optional[DraftEdit] = None, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    d, c = _draft_for_edit(db, current, draft_id)
    if d.status not in ("pending", "auto_applied", "approved"):
        raise HTTPException(status_code=409, detail="This draft was rejected or replaced")
    p = dict(d.payload)
    if body:
        if body.cos is not None:
            if not body.cos or len({x.code for x in body.cos}) != len(body.cos):
                raise HTTPException(status_code=422, detail="Give 1-12 COs with different codes")
            p["cos"] = [x.model_dump() for x in body.cos]
        if body.mapping is not None:
            p["mapping"] = [m.model_dump() for m in body.mapping if m.strength]
        if body.sdgs is not None:
            if any(n not in G.SDG for n in body.sdgs):
                raise HTTPException(status_code=422, detail="SDGs are numbered 1-17")
            p["sdgs"] = sorted(set(body.sdgs))
        if body.cep is not None:
            if any(w not in G.WP for w in body.cep):
                raise HTTPException(status_code=422, detail="Complex-problem attributes are WP1-WP7")
            p["cep"] = sorted(set(body.cep), key=lambda w: int(w[2:]))
    codes = {x["code"] for x in p["cos"]}
    outs = {o.code for o in db.query(ObeOutcomeModel).filter(ObeOutcomeModel.programme == c.programme)}
    bad = [m for m in p["mapping"] if m["co"] not in codes or m["outcome"] not in outs]
    if bad:
        raise HTTPException(status_code=422, detail=f"Mapping refers to {bad[0]['co']} / {bad[0]['outcome']}, which isn't a CO / outcome here")
    AU.approve(db, d, current["sub"], payload=p)
    return {"message": f"{c.code}: set-up approved", "course_id": c.id}


@router.post("/drafts/{draft_id}/reject", summary="Reject a draft (the coordinator sets the course up by hand, or asks for a new draft)")
def reject_draft(draft_id: int, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    d, c = _draft_for_edit(db, current, draft_id)
    if d.status != "pending":
        raise HTTPException(status_code=409, detail="Only a pending draft can be rejected")
    d.status, d.decided_by, d.decided_at = "rejected", current["sub"], datetime.utcnow()
    db.commit()
    return {"message": f"{c.code}: draft rejected"}


@router.post("/courses/{course_id}/draft", summary="Draft (or re-draft) a course's set-up now")
def redraft(course_id: int, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    c = _course(db, course_id)
    _need_course_edit(db, current, c)
    return _draft_out(db, AU.make_draft(db, c, AU.settings(db)), current)


# ── Question papers ──────────────────────────────────────────────────────────────
def _paper_out(p: ObePaperModel) -> dict:
    return {"id": p.id, "course_id": p.course_id, "name": p.name, "kind": p.kind, "questions": p.questions, "source": p.source,
            "tagged_by": p.tagged_by, "status": p.status, "created_at": p.created_at.isoformat() if p.created_at else None}


@router.get("/courses/{course_id}/papers", summary="The course's question papers, read and tagged by CampusSphere")
def papers(course_id: int, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    c = _course(db, course_id)
    if not (_access(db, current, c.programme)["view"] or _is_coe(db, current)):
        raise HTTPException(status_code=403, detail="Not allowed")
    return [_paper_out(p) for p in db.query(ObePaperModel).filter(ObePaperModel.course_id == c.id).order_by(ObePaperModel.created_at)]


@router.post("/courses/{course_id}/papers", summary="Upload a question paper (PDF, Word or text): questions, marks, CO and Bloom level are read automatically")
def upload_paper(course_id: int, name: str = Form(..., min_length=2, max_length=60), kind: Literal["internal", "external"] = Form("internal"),
                 file: UploadFile = File(...), db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    c = _course(db, course_id)
    if not (_course_edit(db, current, c) or _is_coe(db, current)):
        raise HTTPException(status_code=403, detail="Only the course coordinator, the programme's NBA coordinator / HOD or the Exam Cell")
    data = file.file.read(MAX_PAPER_BYTES + 1)
    if len(data) > MAX_PAPER_BYTES:
        raise HTTPException(status_code=422, detail="Question papers must be 10 MB or smaller")
    qs = AD.split_questions(AD.paper_text(data, file.filename or ""))
    if not qs:
        raise HTTPException(status_code=422, detail="No numbered questions found (expected 1. / Q1 / 1(a) numbering). Is the PDF scanned? Upload a text PDF or Word file.")
    try:
        tagged, by = AD.tag_questions(db, c, qs)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    p = db.query(ObePaperModel).filter(ObePaperModel.course_id == c.id, ObePaperModel.name == name.strip()).first() or \
        ObePaperModel(course_id=c.id, name=name.strip())
    p.kind, p.questions, p.source, p.tagged_by, p.status, p.created_by = kind, tagged, (file.filename or "")[:120], by, "tagged", current["sub"]
    db.add(p)
    db.commit()
    return _paper_out(p)


class PaperQ(BaseModel):
    label: str = Field(..., min_length=1, max_length=12)
    text: str = Field("", max_length=2000)
    max: Optional[float] = Field(None, gt=0, le=200)
    co: str = Field(..., pattern=r"^CO\d{1,2}$")
    bloom: Literal["K1", "K2", "K3", "K4", "K5", "K6"]


class PaperEdit(BaseModel):
    questions: List[PaperQ] = Field(..., min_length=1, max_length=80)
    approve: bool = True


@router.put("/papers/{paper_id}", summary="Correct a paper's tags and approve them")
def edit_paper(paper_id: int, body: PaperEdit, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    p = db.get(ObePaperModel, paper_id)
    if not p:
        raise HTTPException(status_code=404, detail="Not found")
    c = _course(db, p.course_id)
    if not (_course_edit(db, current, c) or _is_coe(db, current)):
        raise HTTPException(status_code=403, detail="Not allowed")
    cos = {x.code for x in db.query(ObeCOModel).filter(ObeCOModel.course_id == c.id)}
    for q in body.questions:
        if q.co not in cos:
            raise HTTPException(status_code=422, detail=f"{q.label}: {q.co} isn't a CO of this course")
    p.questions = [q.model_dump() for q in body.questions]
    p.status = "approved" if body.approve else "tagged"
    db.commit()
    return _paper_out(p)


@router.delete("/papers/{paper_id}", summary="Remove a question paper")
def delete_paper(paper_id: int, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    p = db.get(ObePaperModel, paper_id)
    if not p:
        raise HTTPException(status_code=404, detail="Not found")
    c = _course(db, p.course_id)
    if not (_course_edit(db, current, c) or _is_coe(db, current)):
        raise HTTPException(status_code=403, detail="Not allowed")
    db.delete(p)
    db.commit()
    return {"message": "Removed"}


def _paper_for(db: Session, course_id: int, name: str) -> Optional[list]:
    p = db.query(ObePaperModel).filter(ObePaperModel.course_id == course_id).all()
    hit = next((x for x in p if x.name.strip().lower() == name.strip().lower()), None)
    return hit.questions if hit else None


def _store_assessment(db: Session, c: ObeCourseModel, name: str, kind: str, held_on, questions: list, students: int, source: str, user: str):
    """Save an assessment's totals; a re-upload of the same assessment replaces it."""
    for old in db.query(ObeAssessmentModel).filter(ObeAssessmentModel.course_id == c.id, ObeAssessmentModel.name == name):
        db.query(ObeQuestionModel).filter(ObeQuestionModel.assessment_id == old.id).delete(synchronize_session=False)
        db.delete(old)
    db.flush()
    asm = ObeAssessmentModel(course_id=c.id, name=name, kind=kind, held_on=held_on, students=students, source=source[:120], imported_by=user)
    db.add(asm)
    db.flush()
    for q in questions:
        db.add(ObeQuestionModel(assessment_id=asm.id, label=q.label, co_code=q.co, max_marks=q.max_marks, bloom=q.bloom, attempted=q.attempted,
                                reached=q.reached, mean=q.total / q.attempted if q.attempted else None))


# ── Exam Cell: every course's marks in one workbook ──────────────────────────────
@router.get("/exam-cell/template", summary="A workbook for an assessment: one sheet per course (question labels from its tagged paper, roll numbers)")
def exam_cell_template(name: str = Query(..., min_length=2, max_length=60), year: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}$"),
                       programme: Optional[str] = Query(None, max_length=20), db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    if not (_is_coe(db, current) or W.access(db, current)["edit_all"]):
        raise HTTPException(status_code=403, detail="Only the Exam Cell, the IQAC and admins")
    from openpyxl import Workbook
    y = year or academic_year()
    q = db.query(ObeCourseModel).filter(ObeCourseModel.year == y)
    if programme:
        q = q.filter(ObeCourseModel.programme == programme.upper())
    wb = Workbook()
    wb.remove(wb.active)
    shared = Counter(code for (code,) in db.query(ObeCourseModel.code).filter(ObeCourseModel.year == y))
    for c in q.order_by(ObeCourseModel.programme, ObeCourseModel.semester, ObeCourseModel.code):
        paper = _paper_for(db, c.id, name)
        ws = wb.create_sheet((f"{c.code} {c.programme}" if shared[c.code] > 1 else c.code)[:31])
        labels = [x["label"] for x in paper] if paper else []
        ws.append(["Roll No"] + (labels or ["Q1", "Q2", "Q3"]))
        ws.append(["Max"] + ([x.get("max") or "" for x in paper] if paper else ["", "", ""]))
        if c.semester:
            for r in db.query(RosterEntryModel).filter(RosterEntryModel.department == c.programme, RosterEntryModel.year == (c.semester + 1) // 2) \
                    .order_by(RosterEntryModel.roll_no):
                ws.append([r.roll_no])
    if not wb.sheetnames:
        wb.create_sheet("No courses")
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="marks-{name}-{y}.xlsx"'})


@router.post("/exam-cell/marks", summary="Import an assessment's marks for many courses at once: one sheet per course code (marks only)")
def exam_cell_marks(name: str = Form(..., min_length=2, max_length=60), kind: Literal["internal", "external"] = Form("internal"),
                    year: Optional[str] = Form(None), held_on: Optional[date] = Form(None), file: UploadFile = File(...),
                    db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    if not (_is_coe(db, current) or W.access(db, current)["edit_all"]):
        raise HTTPException(status_code=403, detail="Only the Exam Cell, the IQAC and admins")
    data = file.file.read(20 * 1024 * 1024 + 1)
    if len(data) > 20 * 1024 * 1024:
        raise HTTPException(status_code=422, detail="The workbook must be 20 MB or smaller")
    if not (file.filename or "").lower().endswith(".xlsx") or data[:4] != b"PK\x03\x04":
        raise HTTPException(status_code=422, detail="Upload the marks as an .xlsx workbook, one sheet per course code")
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    y = year or academic_year()
    results = []
    for ws in wb.worksheets:
        c, err = AD.course_by_code(db, ws.title, y)
        if err:
            results.append({"sheet": ws.title, "ok": False, "message": err})
            continue
        cos = {x.code for x in db.query(ObeCOModel).filter(ObeCOModel.course_id == c.id)}
        if not cos:
            results.append({"sheet": ws.title, "ok": False, "message": "The course has no COs yet (its set-up draft is still pending)"})
            continue
        s = A.settings(db, c.programme)
        try:
            qs, students = A.read_marks_rows(list(ws.iter_rows(values_only=True)), cos, s.target_pct, _paper_for(db, c.id, name))
        except A.SheetError as e:
            results.append({"sheet": ws.title, "ok": False, "message": str(e)})
            continue
        _store_assessment(db, c, name.strip(), kind, held_on, qs, students, file.filename or "", current["sub"])
        db.commit()
        results.append({"sheet": ws.title, "ok": True, "course_id": c.id, "message": f"{len(qs)} questions, {students} students"})
    ok = sum(r["ok"] for r in results)
    return {"message": f"{name}: {ok} of {len(results)} courses imported (totals only)", "results": results}


# ── Syllabus index ───────────────────────────────────────────────────────────────
@router.post("/syllabus", summary="Upload a syllabus book (PDF): every course's official COs are indexed for set-up drafts")
def upload_syllabus(file: UploadFile = File(...), db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    a = W.access(db, current)
    if not (a["edit_all"] or a["programmes"]):
        raise HTTPException(status_code=403, detail="Only the IQAC, admins and HODs / NBA coordinators")
    data = file.file.read(40 * 1024 * 1024 + 1)
    if len(data) > 40 * 1024 * 1024 or data[:4] != b"%PDF":
        raise HTTPException(status_code=422, detail="Upload the syllabus as a PDF of at most 40 MB")
    n = SY.index_document(db, (file.filename or "uploaded syllabus")[:120], data)
    return {"message": f"{n} courses indexed from {file.filename}", "courses": n}


@router.get("/syllabus", summary="Courses in the syllabus index")
def syllabus_index(db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    if not W.access(db, current)["view"]:
        raise HTTPException(status_code=403, detail="Not allowed")
    return [{"code": r.code, "title": r.title, "cos": len(r.cos or []), "source": r.source}
            for r in db.query(ObeSyllabusCourseModel).order_by(ObeSyllabusCourseModel.code)]


# ── The automation engine ────────────────────────────────────────────────────────
@router.get("/automation", summary="The automation engine: settings, what it has done, the last runs")
def automation_status(db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    a = W.access(db, current)
    if not (a["view"] or _is_coe(db, current)):
        raise HTTPException(status_code=403, detail="Not allowed")
    return {**AU.status(db), "can_manage": a["edit_all"], "ai": __import__("backend.app.obe.llm", fromlist=["available"]).available()}


class AutomationSettingsIn(BaseModel):
    enabled: Optional[bool] = None
    sync_offerings: Optional[bool] = None
    auto_apply: Optional[bool] = None
    review_days: Optional[int] = Field(None, ge=1, le=60)
    surveys: Optional[bool] = None
    survey_before_end_days: Optional[int] = Field(None, ge=1, le=60)
    survey_open_days: Optional[int] = Field(None, ge=1, le=60)
    survey_late_days: Optional[int] = Field(None, ge=0, le=60)
    odd_sem_end: Optional[str] = Field(None, pattern=r"^(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")
    even_sem_end: Optional[str] = Field(None, pattern=r"^(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")
    auto_actions: Optional[bool] = None
    max_drafts_per_run: Optional[int] = Field(None, ge=1, le=500)


@router.put("/automation/settings", summary="Change the automation settings (IQAC / admins)")
def automation_settings(body: AutomationSettingsIn, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    if not W.access(db, current)["edit_all"]:
        raise HTTPException(status_code=403, detail="Only the IQAC Coordinator, the Principal and admins")
    return AU.save_settings(db, body.model_dump(exclude_none=True))


@router.post("/automation/run", summary="Run the automation now (it also runs by itself every day)")
def automation_run(db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    if not W.access(db, current)["edit_all"]:
        raise HTTPException(status_code=403, detail="Only the IQAC Coordinator, the Principal and admins")
    return AU.run(db, force=True)
