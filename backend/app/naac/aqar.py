"""
AQAR autopilot: the Annual Quality Assurance Report for each academic year, compiled from what CampusSphere already
holds instead of being typed up once a year.

  register   one row per academic year of the NAAC cycle: draft -> approved (IQAC) -> submitted (NAAC portal) ->
             published (college website; NAAC expects AQARs on the website). Due date: aqar_due_mmdd (default
             12-31) of the calendar year the academic year ends in; the IQAC can change it (College facts), since
             NAAC sets the deadline
  compile    Part A: the institution's profile (college facts), the IQAC's meetings, decisions and quality initiatives
             of the year, the statutory bodies' meetings. Part B: every NAAC metric for that year from the
             accreditation workspace (value, evidence, status), the Extended Profile, and the cross-portal check
  from records  where the workspace has no value for a metric but Institution records hold that year's figure
             (library, ICT, finance, audits), the figure is shown as a suggestion to confirm, not counted as ready
  completeness  quantitative metrics with a fileable value (ready / locked) and qualitative metrics with a write-up,
             as shares of each; the gaps list says exactly what is missing
  document   a Word file in AQAR order, editable by the IQAC; marked DRAFT while demonstration data exists
"""
from datetime import date, datetime
from io import BytesIO
from typing import Optional

from sqlalchemy.orm import Session

from backend.app.accreditation import catalog as C
from backend.app.accreditation import workspace as W
from backend.app.models.accreditation import InstitutionFactModel
from backend.app.models.institution import MeetingModel
from backend.app.models.naac import AqarModel
from backend.app.naac import consistency as X
from backend.app.student_services.workflow import academic_year

STATUSES = ("draft", "approved", "submitted", "published")
BODIES = {"iqac": "IQAC", "governing_body": "Governing Body", "academic_council": "Academic Council", "bos": "Board of Studies",
          "finance": "Finance Committee", "dab": "Department Advisory Board", "anti_ragging": "Anti-ragging Committee",
          "grievance": "Grievance Redressal Committee", "icc": "Internal Complaints Committee",
          "pac": "Programme Assessment Committee"}
PROFILE_FACTS = [("established", "Established"), ("affiliation", "Affiliating university"), ("autonomous", "Autonomy"),
                 ("iso", "Certification"), ("programmes", "Programmes"), ("intake", "Intake and faculty"),
                 ("naac_status", "NAAC accreditation"), ("nba_status", "NBA accreditation"), ("nirf_id", "NIRF / AISHE IDs"),
                 ("principal", "Head of the institution"), ("iqac", "IQAC")]


def facts(db: Session) -> dict:
    return {f.key: f for f in db.query(InstitutionFactModel)}


def due_date(db: Session, year: str) -> date:
    f = facts(db).get("aqar_due_mmdd")
    mm, dd = (12, 31)
    if f:
        try:
            mm, dd = (int(x) for x in f.value.split("-")[:2])
        except ValueError:
            pass
    return date(int(year[:4]) + 1, mm, dd)


def cycle_years(db: Session) -> list:
    """The completed academic years of the NAAC cycle, newest first."""
    return C.academic_years(C.NAAC_YEARS, academic_year())[1:]


def _completeness(rows: list) -> dict:
    qnm = [r for r in rows if r["kind"] == "QnM"]
    qlm = [r for r in rows if r["kind"] != "QnM"]
    q_ok = sum(r["status"] in ("ready", "locked") for r in qnm)
    l_ok = sum(bool((r["text"] or "").strip()) for r in qlm)
    total = len(qnm) + len(qlm)
    return {"quantitative": len(qnm), "quantitative_ready": q_ok, "qualitative": len(qlm), "qualitative_written": l_ok,
            "percent": round(100 * (q_ok + l_ok) / total) if total else 0}


def compile_aqar(db: Session, year: str, g: dict = None) -> dict:
    g = g or W.grid(db, "naac", "")
    if year not in g["years"]:
        raise ValueError(f"{year} is outside the NAAC cycle CampusSphere tracks ({g['years'][-1]} to {g['years'][0]})")
    gen = sorted(W.generated_areas(db))

    from backend.app.api.v1.endpoints.institution import KEYS
    from backend.app.models.institution import InstitutionStatModel
    recs = {}
    for st in db.query(InstitutionStatModel).filter(InstitutionStatModel.year == year):
        k = KEYS.get(st.key)
        if k and k[2] and (st.value is not None or st.text):
            recs[k[2]] = {"value": st.value, "text": st.text, "label": k[0], "demo": st.pilot_run is not None}

    def cell_rows(metrics):
        out = []
        for r in metrics:
            c = next((x for x in r["cells"] if x["year"] == year), None)
            row = {"code": r["code"], "title": r["title"], "kind": r["kind"], "unit": r["unit"],
                   "value": c["value"] if c else None, "text": c["text"] if c else None,
                   "evidence": c["evidence"] if c else 0, "status": c["status"] if c else "missing",
                   "origin": c["origin"] if c else None, "records": None}
            if row["status"] == "missing" and r["code"] in recs:
                row["records"] = recs[r["code"]]
            out.append(row)
        return out

    criteria = []
    every = []
    for c in g["criteria"]:
        rows = cell_rows(c["metrics"])
        every += rows
        criteria.append({"code": c["code"], "title": c["title"], "metrics": rows, "completeness": _completeness(rows)})
    profile = cell_rows(g["profile"])
    meetings = db.query(MeetingModel).filter(MeetingModel.year == year).order_by(MeetingModel.held_on).all()
    iqac = [m for m in meetings if m.body == "iqac"]
    decisions = [{"date": m.held_on.isoformat(), "text": d.get("text"), "owner": d.get("owner"), "status": d.get("status")}
                 for m in iqac for d in (m.decisions or [])]
    bodies = {}
    for m in meetings:
        b = bodies.setdefault(m.body, {"body": BODIES.get(m.body, m.body.replace("_", " ").title()), "meetings": 0, "with_minutes": 0})
        b["meetings"] += 1
        b["with_minutes"] += bool(m.minutes)
    fx = facts(db)
    prefilled = sum(1 for r in every + profile if r["records"])
    gaps = [f"{r['code']} {r['title']}" + (": figure in Institution records, confirm it in the workspace" if r["records"] else": value without evidence" if r["status"] == "needs_evidence" else
                                            ": rests on demonstration data" if r["status"] == "generated" else ": no value")
            for r in every + profile if r["kind"] == "QnM" and r["status"] not in ("ready", "locked", "live")]
    gaps.sort(key=lambda x: "Institution records" not in x)           # quickest wins first: figures already held
    gaps += [f"{r['code']} {r['title']}: write-up missing" for r in every if r["kind"] != "QnM" and not (r["text"] or "").strip()]
    if len(iqac) < 2:
        gaps.insert(0, f"Only {len(iqac)} IQAC meeting{'s' if len(iqac) != 1 else ''} recorded for {year} (NAAC expects the IQAC to meet regularly).")
    cons = X.compare(db, [year])
    reg = db.query(AqarModel).filter(AqarModel.year == year).first()
    return {
        "year": year, "generated_at": datetime.utcnow().isoformat(), "demo_data": gen + (["filings"] if cons["demo_data"] else []),
        "due": due_date(db, year).isoformat(), "register": register_row(db, year, reg),
        "profile_facts": [{"label": label, "value": fx[k].value, "verified": fx[k].verified} for k, label in PROFILE_FACTS if k in fx],
        "iqac": {"meetings": [{"date": m.held_on.isoformat(), "attendees": m.attendees, "agenda": m.agenda, "minutes": bool(m.minutes)} for m in iqac],
                 "decisions": decisions},
        "bodies": sorted(bodies.values(), key=lambda b: b["body"]),
        "criteria": criteria, "extended_profile": profile,
        "completeness": {**_completeness(every + profile), "from_records": prefilled},
        "consistency": {"counts": cons["counts"], "problems": [r for r in cons["rows"] if r["status"] in ("mismatch", "ours_missing")]},
        "gaps": gaps,
    }


def register_row(db: Session, year: str, reg: Optional[AqarModel] = None) -> dict:
    reg = reg if reg is not None else db.query(AqarModel).filter(AqarModel.year == year).first()
    due = due_date(db, year)
    today = date.today()
    status = reg.status if reg else "not_started"
    done = status in ("submitted", "published")
    return {"year": year, "status": status, "due": due.isoformat(), "days_left": (due - today).days,
            "overdue": not done and today > due, "approved_on": reg.approved_on.isoformat() if reg and reg.approved_on else None,
            "submitted_on": reg.submitted_on.isoformat() if reg and reg.submitted_on else None,
            "published_url": reg.published_url if reg else None, "notes": reg.notes if reg else None}


def register(db: Session) -> list:
    g = W.grid(db, "naac", "")
    out = []
    for y in cycle_years(db):
        row = register_row(db, y)
        row["completeness"] = compile_aqar(db, y, g)["completeness"]["percent"]
        out.append(row)
    return out


def set_status(db: Session, year: str, status: str, user: str, approved_on=None, submitted_on=None, published_url=None, notes=None) -> dict:
    if status not in STATUSES:
        raise ValueError("Unknown status")
    if status == "published" and not (published_url or "").startswith(("http://", "https://")):
        raise ValueError("A published AQAR needs the link where it is on the college website")
    reg = db.query(AqarModel).filter(AqarModel.year == year).first() or AqarModel(year=year)
    reg.status, reg.updated_by = status, user
    if approved_on:
        reg.approved_on = approved_on
    if submitted_on:
        reg.submitted_on = submitted_on
    if published_url is not None:
        reg.published_url = published_url or None
    if notes is not None:
        reg.notes = notes or None
    db.add(reg)
    db.commit()
    return register_row(db, year, reg)


# ── The Word document ────────────────────────────────────────────────────────────
def _val(r: dict) -> str:
    if r.get("records") and r["value"] is None:
        rec = r["records"]
        shown = f"{rec['value']:g}" if rec["value"] is not None else rec["text"]
        return f"{shown} (from Institution records: {rec['label']}; confirm)"
    if r["kind"] != "QnM":
        return (r["text"] or "").strip() or "[To be written by the criterion in-charge]"
    if r["value"] is not None:
        u = {"pct": "%", "lakh": " lakh"}.get(r["unit"], "")
        return f"{r['value']:g}{u}"
    return r["text"] or "—"


STATUS_LABEL = {"from_records": "From records (confirm)", "ready": "Ready", "locked": "Locked (IQAC)", "needs_evidence": "Needs evidence", "missing": "Missing",
                "generated": "Demonstration data", "live": "Live reading"}


def render_docx(a: dict) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, RGBColor

    from backend.app.student_services.pdf import COLLEGE_NAME

    doc = Document()
    st = doc.styles["Normal"]
    st.font.name, st.font.size = "Calibri", Pt(10)

    def table(head, rows, widths=None):
        t = doc.add_table(rows=1, cols=len(head))
        t.style = "Light Grid Accent 1"
        for i, h in enumerate(head):
            t.rows[0].cells[i].text = h
        for r in rows:
            cells = t.add_row().cells
            for i, v in enumerate(r):
                cells[i].text = "" if v is None else str(v)
        return t

    if a["demo_data"]:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run("DRAFT - CONTAINS DEMONSTRATION DATA - NOT FOR SUBMISSION TO NAAC")
        run.bold, run.font.color.rgb = True, RGBColor(0xB9, 0x1C, 0x1C)
    h = doc.add_heading(f"Annual Quality Assurance Report (AQAR) {a['year']}", 0)
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p = doc.add_paragraph(f"{COLLEGE_NAME} · compiled by CampusSphere on {a['generated_at'][:10]} · due {a['due']}")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    c = a["completeness"]
    doc.add_paragraph(f"Completeness: {c['percent']}% ({c['quantitative_ready']} of {c['quantitative']} quantitative metrics ready, "
                      f"{c['qualitative_written']} of {c['qualitative']} qualitative write-ups). Check every figure against the "
                      "current NAAC AQAR format before filing.")

    doc.add_heading("Part A · Details of the institution", 1)
    table(["Item", "Details", "Confirmed by IQAC"], [[f["label"], f["value"], "yes" if f["verified"] else "no"] for f in a["profile_facts"]])
    doc.add_heading("Internal Quality Assurance Cell", 2)
    iq = a["iqac"]
    if iq["meetings"]:
        table(["Date", "Attendees", "Agenda", "Minutes"], [[m["date"], m["attendees"], m["agenda"], "attached" if m["minutes"] else "missing"] for m in iq["meetings"]])
    else:
        doc.add_paragraph("No IQAC meetings recorded for this year.")
    if iq["decisions"]:
        doc.add_heading("Quality initiatives and decisions of the IQAC", 3)
        table(["Date", "Decision / initiative", "Owner", "Status"], [[d["date"], d["text"], d["owner"], d["status"]] for d in iq["decisions"]])
    doc.add_heading("Statutory bodies", 2)
    table(["Body", "Meetings", "With signed minutes"], [[b["body"], b["meetings"], b["with_minutes"]] for b in a["bodies"]])

    doc.add_heading("Extended Profile", 1)
    table(["Metric", "Title", "Value", "Evidence", "Status"],
          [[r["code"], r["title"], _val(r), r["evidence"], STATUS_LABEL["from_records"] if r["records"] else STATUS_LABEL.get(r["status"], r["status"])]
           for r in a["extended_profile"]])
    doc.add_heading("Part B · Criterion-wise", 1)
    for crit in a["criteria"]:
        cc = crit["completeness"]
        doc.add_heading(f"Criterion {crit['code']} · {crit['title']} ({cc['percent']}% complete)", 2)
        q = [r for r in crit["metrics"] if r["kind"] == "QnM"]
        if q:
            table(["Metric", "Title", "Value", "Evidence", "Status"],
                  [[r["code"], r["title"], _val(r), r["evidence"], STATUS_LABEL["from_records"] if r["records"] else STATUS_LABEL.get(r["status"], r["status"])]
                   for r in q])
        for r in crit["metrics"]:
            if r["kind"] != "QnM":
                doc.add_paragraph().add_run(f"{r['code']} {r['title']}").bold = True
                doc.add_paragraph(_val(r))
    doc.add_heading("Annexure · Data consistency with national portals", 1)
    if a["consistency"]["problems"]:
        table(["Figure", "Problem"], [[f"{r['label']} ({r['year']})", "; ".join(r["problems"]) or "Filed on a portal, not recorded in CampusSphere"]
                                      for r in a["consistency"]["problems"]])
    else:
        doc.add_paragraph("No discrepancies between CampusSphere and the figures recorded from AISHE / NIRF / AICTE for this year.")
    if a["gaps"]:
        doc.add_heading("Open items before filing", 1)
        for gap in a["gaps"]:
            doc.add_paragraph(gap, style="List Bullet")
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()
