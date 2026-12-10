"""
NBA SAR 2025 vocabulary: the 11 programme outcomes of the Graduate Attributes and Professional Competencies (GAPC
v4.0, the Washington Accord's), the attributes of complex engineering problems and activities, Bloom's levels, the UN
Sustainable Development Goals, and the move from the older 12 POs to the 11.

  12 -> 11     old PO6 (engineer and society) and PO7 (environment and sustainability) become PO6 "The engineer and
               the world"; old PO8-PO12 move up one (ethics PO7, team work PO8, communication PO9, project management
               PO10, life-long learning PO11). PO1-PO5 keep their numbers. When two old POs land on one new PO, a CO's
               mapping keeps the stronger of the two strengths.

The PO wording below paraphrases GAPC v4.0; the programme's DAB / PAC may reword it under Outcomes (the code and
the order are what the mapping and attainment depend on).
"""
from sqlalchemy.orm import Session

PO_2025 = [
    ("PO1", "Engineering knowledge",
     "Apply knowledge of mathematics, natural science, computing, engineering fundamentals and an engineering "
     "specialisation to develop solutions to complex engineering problems."),
    ("PO2", "Problem analysis",
     "Identify, formulate, review research literature and analyse complex engineering problems, reaching "
     "substantiated conclusions with consideration for sustainable development."),
    ("PO3", "Design / development of solutions",
     "Design creative solutions for complex engineering problems and design systems, components or processes that "
     "meet identified needs, with consideration for public health and safety, whole-life cost, net zero carbon, "
     "culture, society and environment."),
    ("PO4", "Conduct investigations of complex problems",
     "Conduct investigations of complex engineering problems using research-based knowledge and methods, including "
     "design of experiments, modelling, analysis and interpretation of data, to provide valid conclusions."),
    ("PO5", "Engineering tool usage",
     "Create, select and apply appropriate techniques, resources and modern engineering and IT tools, including "
     "prediction and modelling, recognising their limitations, to solve complex engineering problems."),
    ("PO6", "The engineer and the world",
     "Analyse and evaluate societal and environmental aspects while solving complex engineering problems, for their "
     "impact on sustainability with reference to economy, health, safety, legal framework, culture and environment."),
    ("PO7", "Ethics",
     "Apply ethical principles and commit to professional ethics, human values, diversity and inclusion, and adhere "
     "to national and international laws."),
    ("PO8", "Individual and collaborative team work",
     "Function effectively as an individual, and as a member or leader in diverse and multidisciplinary teams."),
    ("PO9", "Communication",
     "Communicate effectively and inclusively within the engineering community and society at large: write effective "
     "reports and design documentation, make presentations, considering cultural, language and learning differences."),
    ("PO10", "Project management and finance",
     "Apply knowledge and understanding of engineering management principles and economic decision-making to one's "
     "own work, as a member and leader in a team, and to manage projects in multidisciplinary environments."),
    ("PO11", "Life-long learning",
     "Recognise the need for, and have the preparation and ability for, independent and life-long learning, "
     "adaptability to new and emerging technologies, and critical thinking in the broadest context of technological change."),
]

# old code -> new code (12 POs -> 11)
CROSSWALK = {"PO1": "PO1", "PO2": "PO2", "PO3": "PO3", "PO4": "PO4", "PO5": "PO5", "PO6": "PO6", "PO7": "PO6",
             "PO8": "PO7", "PO9": "PO8", "PO10": "PO9", "PO11": "PO10", "PO12": "PO11"}

# Range of attributes of complex engineering problems (WP) and activities (EA)
WP = {
    "WP1": "Depth of knowledge (in-depth engineering knowledge, WK3-WK5, WK8)",
    "WP2": "Range of conflicting requirements",
    "WP3": "Depth of analysis required (no obvious solution, abstract thinking, originality)",
    "WP4": "Familiarity of issues (infrequently encountered)",
    "WP5": "Extent of applicable codes (outside standards and codes)",
    "WP6": "Extent of stakeholder involvement and conflicting requirements",
    "WP7": "Interdependence (high-level problems with many component parts)",
}
BLOOM = {"K1": "Remember", "K2": "Understand", "K3": "Apply", "K4": "Analyse", "K5": "Evaluate", "K6": "Create"}
LOWER_ORDER = ("K1", "K2")
SDG = {
    1: "No poverty", 2: "Zero hunger", 3: "Good health and well-being", 4: "Quality education", 5: "Gender equality",
    6: "Clean water and sanitation", 7: "Affordable and clean energy", 8: "Decent work and economic growth",
    9: "Industry, innovation and infrastructure", 10: "Reduced inequalities", 11: "Sustainable cities and communities",
    12: "Responsible consumption and production", 13: "Climate action", 14: "Life below water", 15: "Life on land",
    16: "Peace, justice and strong institutions", 17: "Partnerships for the goals",
}
SURVEY_SOURCES = ("exit", "alumni", "employer")


def parse_list(value: str | None) -> list[str]:
    return [x.strip() for x in (value or "").split(",") if x.strip()]


def po_framework(db: Session, programme: str) -> dict:
    """Which PO set the programme uses: 'gapc4' (11 POs, SAR 2025) or 'legacy' (12 POs)."""
    from backend.app.models.obe import ObeOutcomeModel
    codes = {c for (c,) in db.query(ObeOutcomeModel.code).filter(ObeOutcomeModel.programme == programme,
                                                                   ObeOutcomeModel.kind == "PO")}
    legacy = "PO12" in codes
    return {"set": "legacy" if legacy else "gapc4", "pos": len(codes),
            "label": "12 POs (pre-2025 SAR)" if legacy else "11 POs (SAR 2025, GAPC v4.0)", "can_adopt": legacy}


def adopt_2025(db: Session, programme: str) -> dict:
    """Move a programme from the 12 POs to the 11: reword the POs, and re-point every CO mapping and action."""
    from backend.app.models.obe import (ObeActionModel, ObeCourseModel, ObeMappingModel, ObeOutcomeModel,
                                        ObePoSurveyModel)
    if po_framework(db, programme)["set"] != "legacy":
        return {"changed": False, "message": f"{programme} already uses the 11 POs"}
    old = db.query(ObeOutcomeModel).filter(ObeOutcomeModel.programme == programme, ObeOutcomeModel.kind == "PO").all()
    pilot = next((o.pilot_run for o in old if o.pilot_run), None)
    for o in old:
        db.delete(o)
    db.flush()
    for i, (code, title, text) in enumerate(PO_2025, 1):
        db.add(ObeOutcomeModel(programme=programme, kind="PO", code=code, title=title, text=text, ord=i, pilot_run=pilot))
    course_ids = [c for (c,) in db.query(ObeCourseModel.id).filter(ObeCourseModel.programme == programme)]
    moved = merged = 0
    for cid in course_ids:
        best = {}
        rows = db.query(ObeMappingModel).filter(ObeMappingModel.course_id == cid).all()
        for m in rows:
            new = CROSSWALK.get(m.outcome, m.outcome)
            key = (m.co_code, new)
            if key in best:
                merged += 1
            best[key] = max(best.get(key, 0), m.strength)
            db.delete(m)
        db.flush()
        for (co, out), strength in best.items():
            db.add(ObeMappingModel(course_id=cid, co_code=co, outcome=out, strength=strength))
            moved += 1
    import re
    renumber = lambda text: re.sub(r"\bPO(\d{1,2})\b", lambda m: CROSSWALK.get(m.group(0), m.group(0)), text) if text else text  # noqa: E731
    for a in db.query(ObeActionModel).filter(ObeActionModel.programme == programme):
        a.outcome = CROSSWALK.get(a.outcome, a.outcome)
        a.observation, a.action, a.result = renumber(a.observation), renumber(a.action), renumber(a.result)
    keep, seen = [], set()
    for s in db.query(ObePoSurveyModel).filter(ObePoSurveyModel.programme == programme).order_by(ObePoSurveyModel.id).all():
        key = (s.year, CROSSWALK.get(s.outcome, s.outcome), s.source)
        if key in seen:
            db.delete(s)               # old PO6 and PO7 both surveyed: keep the first
        else:
            seen.add(key)
            keep.append((s, key[1]))
    db.flush()                         # deletes first, so the renames below can't collide
    for s, new in keep:
        s.outcome = new
    db.commit()
    return {"changed": True, "mappings": moved, "merged": merged,
            "message": f"{programme} now uses the 11 POs of SAR 2025: {moved} CO mappings re-pointed "
                       f"({merged} merged where old PO6 and PO7 met)"}
