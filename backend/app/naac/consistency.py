"""
One Nation One Data guard: NAAC's binary accreditation cross-checks an institution's data against what it filed on
other national portals (AISHE, NIRF, AICTE) and flags discrepancies automatically. This module does the same check
first, so the IQAC finds and explains a mismatch before NAAC does.

  ours      the figure in CampusSphere: the value stored for the Extended Profile metric in the accreditation
            workspace, else the yearly figure in Institution records
  filed     what was typed in from each portal's filed return for that year (ExternalFilingModel)
  status    ok          every filed value agrees with ours (counts exactly; rupee figures within 1%)
            mismatch    a filed value differs from ours, or two portals disagree with each other
            ours_missing filed somewhere, but CampusSphere has no figure to compare
            not_filed   CampusSphere has a figure, no portal filing recorded
            empty       neither

Which portal carries which figure follows each portal's data-capture format as generally published; the IQAC should
confirm the mapping against the returns it actually files.
"""
from collections import defaultdict
from typing import Optional

from sqlalchemy.orm import Session

from backend.app.models.accreditation import AccrValueModel
from backend.app.models.institution import InstitutionStatModel
from backend.app.models.naac import ExternalFilingModel

PORTALS = {"aishe": "AISHE", "nirf": "NIRF", "aicte": "AICTE"}

# field -> label, unit, portals that carry it, where CampusSphere keeps it [(kind, key), ...] in order of preference
FIELDS = {
    "programmes_offered":    ("Programmes offered", "count", ("aishe", "aicte"), [("accr", "EP1.1")]),
    "students_enrolled":     ("Students enrolled (all years)", "count", ("aishe", "nirf", "aicte"), [("accr", "EP2.1")]),
    "final_year_students":   ("Outgoing / final-year students", "count", ("aishe", "nirf"), [("accr", "EP2.2")]),
    "students_appeared":     ("Students appeared in the examinations", "count", ("aishe",), [("accr", "EP2.3")]),
    "teachers_fulltime":     ("Full-time teachers", "count", ("aishe", "nirf", "aicte"), [("accr", "EP3.1")]),
    "sanctioned_posts":      ("Sanctioned teaching posts", "count", ("aicte",), [("accr", "EP3.2")]),
    "expenditure_nonsalary": ("Expenditure excluding salary (₹ lakh)", "lakh", ("nirf",), [("accr", "EP4.2"), ("stat", "expenditure_total")]),
    "computers":             ("Computers for academic use", "count", ("aishe", "nirf"), [("accr", "EP4.3"), ("stat", "computers")]),
    "library_volumes":       ("Library volumes", "count", ("aishe", "nirf"), [("stat", "library_volumes")]),
}
TOLERANCE = {"count": 0.0, "lakh": 0.01}


def _differs(a: float, b: float, unit: str) -> bool:
    tol = TOLERANCE.get(unit, 0.0)
    if tol == 0:
        return round(a) != round(b)
    return abs(a - b) > tol * max(abs(a), abs(b), 1e-9)


def ours(db: Session, years: list) -> dict:
    """(field, year) -> (value, where it came from)."""
    accr = {(v.code, v.year): v.value for v in db.query(AccrValueModel).filter(
        AccrValueModel.framework == "naac", AccrValueModel.programme == "", AccrValueModel.year.in_(years),
        AccrValueModel.value.isnot(None))}
    stat = {(s.key, s.year): s.value for s in db.query(InstitutionStatModel).filter(
        InstitutionStatModel.year.in_(years), InstitutionStatModel.value.isnot(None))}
    out = {}
    for field, (_l, _u, _p, sources) in FIELDS.items():
        for y in years:
            for kind, key in sources:
                v = accr.get((key, y)) if kind == "accr" else stat.get((key, y))
                if v is not None:
                    out[(field, y)] = (v, f"Workspace {key}" if kind == "accr" else "Institution records")
                    break
    return out


def compare(db: Session, years: list) -> dict:
    mine = ours(db, years)
    filed = defaultdict(dict)                       # (field, year) -> portal -> row
    for f in db.query(ExternalFilingModel).filter(ExternalFilingModel.year.in_(years)):
        filed[(f.field, f.year)][f.portal] = f
    rows, counts = [], defaultdict(int)
    for field, (label, unit, portals, _src) in FIELDS.items():
        for y in years:
            o = mine.get((field, y))
            got = filed.get((field, y), {})
            vals = {p: r.value for p, r in got.items()}
            problems = []
            if o is not None:
                for p, v in vals.items():
                    if _differs(o[0], v, unit):
                        problems.append(f"{PORTALS[p]} {v:g} vs CampusSphere {o[0]:g}")
            ps = sorted(vals)
            for i, a in enumerate(ps):
                for b in ps[i + 1:]:
                    if _differs(vals[a], vals[b], unit):
                        problems.append(f"{PORTALS[a]} {vals[a]:g} vs {PORTALS[b]} {vals[b]:g}")
            if problems:
                status = "mismatch"
            elif o is None and vals:
                status = "ours_missing"
            elif o is not None and not vals:
                status = "not_filed"
            elif o is None:
                status = "empty"
            else:
                status = "ok"
            counts[status] += 1
            rows.append({"field": field, "label": label, "unit": unit, "year": y, "portals": list(portals),
                         "ours": o[0] if o else None, "ours_source": o[1] if o else None,
                         "filed": {p: {"value": r.value, "source": r.source, "demo": r.pilot_run is not None} for p, r in got.items()},
                         "status": status, "problems": problems})
    demo = db.query(ExternalFilingModel.id).filter(ExternalFilingModel.pilot_run.isnot(None)).first() is not None
    return {"years": years, "portals": PORTALS, "fields": {k: {"label": v[0], "unit": v[1], "portals": list(v[2])} for k, v in FIELDS.items()},
            "rows": rows, "counts": dict(counts), "demo_data": demo}


def findings(db: Session, years: list) -> list:
    """DVV-style findings for readiness.dvv_checks: each mismatch is high, a figure filed but missing here is medium."""
    out = []
    for r in compare(db, years)["rows"]:
        if r["status"] == "mismatch":
            out.append(("high", f"{r['label']} {r['year']}: " + "; ".join(r["problems"]) + ".",
                        "Reconcile the figure with the filed return, or record why they differ (NAAC cross-checks portals)."))
        elif r["status"] == "ours_missing":
            out.append(("medium", f"{r['label']} {r['year']}: filed on {', '.join(PORTALS[p] for p in r['filed'])} but not recorded in CampusSphere.",
                        "Enter the figure in the workspace (Extended Profile) or Institution records."))
    return out


def upsert(db: Session, portal: str, year: str, field: str, value: Optional[float], source: Optional[str], user: str) -> Optional[ExternalFilingModel]:
    row = db.query(ExternalFilingModel).filter(ExternalFilingModel.portal == portal, ExternalFilingModel.year == year,
                                               ExternalFilingModel.field == field).first()
    if value is None:
        if row:
            db.delete(row)
        return None
    row = row or ExternalFilingModel(portal=portal, year=year, field=field)
    row.value, row.source, row.entered_by, row.pilot_run = value, source, user, None
    db.add(row)
    return row
