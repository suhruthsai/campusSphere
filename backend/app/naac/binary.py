"""
Binary accreditation and maturity readiness (NAAC's framework announced in 2025: Accredited / Not Accredited first,
then Maturity-Based Graded Levels 1-5).

NAAC's data-capture format (DCF) for the new framework was not public in full when this was written, so these are
CampusSphere's checks of what the framework is described as relying on (regular quality assurance, annual AQARs,
data consistent with national portals, evidence behind every figure). They are an early warning, not NAAC's method:

  checklist   pass / partial / fail per check, with the fix; "ready" means no check fails
  maturity    per NAAC criterion: how much of it is fileable (readiness estimate) and whether its quantitative
              metrics improved over the cycle (latest stored value above the earliest). An INDICATIVE level:
                1  the checklist passes
                2  and at least 3 criteria show improvement in most of their tracked metrics
                3  and every criterion is at least 70% fileable
                4-5 need expert panels and national / international benchmarking: not estimated here
"""
from collections import defaultdict

from sqlalchemy.orm import Session

from backend.app.accreditation import catalog as C
from backend.app.accreditation import readiness as R
from backend.app.accreditation import workspace as W
from backend.app.models.accreditation import AccrValueModel, InstitutionFactModel
from backend.app.models.institution import MeetingModel
from backend.app.models.naac import AqarModel, ExternalFilingModel
from backend.app.naac import aqar as Q
from backend.app.naac import consistency as X

STATUTORY = {"governing_body": "Governing Body", "academic_council": "Academic Council", "finance": "Finance Committee"}
# Metrics where a lower value is better (none of the tracked NAAC QnM metrics today; kept for when one is added)
LOWER_IS_BETTER = set()


def _c(cid, title, status, detail, fix=None, area="Quality assurance"):
    return {"id": cid, "title": title, "status": status, "detail": detail, "fix": fix, "area": area}


def checklist(db: Session, est: dict = None) -> list:
    years = Q.cycle_years(db)
    out = []
    meet = defaultdict(lambda: defaultdict(int))
    for m in db.query(MeetingModel).filter(MeetingModel.year.in_(years)):
        meet[m.year][m.body] += 1
    thin = [y for y in years if meet[y]["iqac"] < 2]
    out.append(_c("iqac", "IQAC functioning every year", "pass" if not thin else "fail" if len(thin) == len(years) else "partial",
                  f"IQAC meetings per year: " + ", ".join(f"{y} {meet[y]['iqac']}" for y in years),
                  None if not thin else f"Record the IQAC's meetings (at least two a year) for {', '.join(thin)}."))
    missing = [f"{STATUTORY[b]} {y}" for y in years for b in STATUTORY if not meet[y][b]]
    out.append(_c("bodies", "Statutory bodies meet every year", "pass" if not missing else "partial",
                  "Governing Body, Academic Council and Finance Committee meetings recorded in every year of the cycle."
                  if not missing else f"No meeting recorded: {', '.join(missing[:6])}{'…' if len(missing) > 6 else ''}.",
                  None if not missing else "Record the meetings with their minutes under Institution records."))
    reg = {r.year: r for r in db.query(AqarModel).filter(AqarModel.year.in_(years))}
    filed = [y for y in years if reg.get(y) and reg[y].status in ("submitted", "published")]
    out.append(_c("aqar", "An AQAR filed for every year", "pass" if len(filed) == len(years) else "fail" if not filed else "partial",
                  f"{len(filed)} of {len(years)} AQARs submitted" + (f"; missing {', '.join(y for y in years if y not in filed)}." if len(filed) < len(years) else "."),
                  None if len(filed) == len(years) else "Compile each year's AQAR under NAAC autopilot → AQAR, approve it in the IQAC and file it.", "AQAR"))
    pub = [y for y in years if reg.get(y) and reg[y].status == "published" and reg[y].published_url]
    out.append(_c("aqar_web", "AQARs published on the college website", "pass" if len(pub) == len(years) else "fail" if not pub else "partial",
                  f"{len(pub)} of {len(years)} published with a link.", None if len(pub) == len(years) else
                  "Publish each filed AQAR on the IQAC page and record its link.", "AQAR"))
    fil = defaultdict(set)
    for f in db.query(ExternalFilingModel).filter(ExternalFilingModel.year.in_(years)):
        fil[f.portal].add(f.year)
    no_aishe = [y for y in years if y not in fil["aishe"]]
    out.append(_c("aishe", "AISHE returns recorded for the cycle", "pass" if not no_aishe else "fail" if len(no_aishe) == len(years) else "partial",
                  "AISHE figures recorded for every year." if not no_aishe else f"No AISHE figures recorded for {', '.join(no_aishe)}.",
                  None if not no_aishe else "Type in the key figures of each year's AISHE return (NAAC autopilot → Portal check).", "Data"))
    out.append(_c("nirf", "NIRF participation (latest year)", "pass" if years[0] in fil["nirf"] else "fail",
                  f"NIRF figures recorded for {years[0]}." if years[0] in fil["nirf"] else f"No NIRF figures recorded for {years[0]}.",
                  None if years[0] in fil["nirf"] else "Record the NIRF data submitted for the latest year.", "Data"))
    cmp = X.compare(db, years)
    mism, agree, theirs = cmp["counts"].get("mismatch", 0), cmp["counts"].get("ok", 0), cmp["counts"].get("ours_missing", 0)
    if not (mism or agree or theirs):          # nothing filed on any portal yet: say so instead of "0 agree, 0 disagree"
        out.append(_c("consistency", "Data consistent with AISHE / NIRF / AICTE", "partial",
                      "Nothing to compare yet: no figures filed on AISHE, NIRF or AICTE are recorded here.",
                      "Record the figures the college filed on each portal (Portal check); CampusSphere then compares them with its own.", "Data"))
    else:
        out.append(_c("consistency", "Data consistent with AISHE / NIRF / AICTE", "pass" if not mism and agree else "fail" if mism else "partial",
                      f"{agree} figures agree, {mism} disagree, {theirs} filed but not recorded here.",
                      None if not mism else "Reconcile each mismatch (Portal check) before NAAC's automatic cross-verification finds it.", "Data"))
    est = est or R.estimate(db, "naac")
    pct = round(100 * est["fileable"] / est["max"]) if est["max"] else 0
    out.append(_c("evidence", "Figures backed by evidence", "pass" if pct >= 70 else "partial" if pct >= 40 else "fail",
                  f"{pct}% of NAAC's quantitative weight is fileable now (value with evidence, or live records).",
                  None if pct >= 70 else "Attach evidence to the workspace's values; see Readiness for the list.", "Evidence"))
    gen = sorted(W.generated_areas(db))                # includes "portal filings" when demo returns are loaded
    out.append(_c("real_data", "No demonstration data", "pass" if not gen else "fail",
                  "All figures rest on real records." if not gen else f"Demonstration data loaded: {', '.join(gen)}.",
                  None if not gen else "Remove the generated pilot data before preparing the submission.", "Data"))
    fx = {f.key: f for f in db.query(InstitutionFactModel)}
    unconf = [label for k, label in Q.PROFILE_FACTS if k in fx and not fx[k].verified]
    out.append(_c("profile", "Institution profile confirmed", "pass" if not unconf else "partial",
                  "Every profile fact is confirmed by the IQAC." if not unconf else f"Not confirmed: {', '.join(unconf)}.",
                  None if not unconf else "Confirm the college facts in the accreditation workspace.", "Profile"))
    return out


def maturity(db: Session) -> dict:
    live = W.live_metrics(db, "naac", "")              # computed once: the grid and the estimate both need it
    g = W.grid(db, "naac", "", live=live)
    full = R.estimate(db, "naac", g=g, live=live)
    est = {c["code"]: c for c in full["criteria"]}
    stored = defaultdict(dict)
    for v in db.query(AccrValueModel).filter(AccrValueModel.framework == "naac", AccrValueModel.programme == "",
                                              AccrValueModel.value.isnot(None)):
        stored[v.code][v.year] = v.value
    crits = []
    for c in g["criteria"]:
        tracked = improving = 0
        for r in c["metrics"]:
            ys = stored.get(r["code"], {})
            if r["kind"] != "QnM" or len(ys) < 2:
                continue
            first, last = ys[min(ys)], ys[max(ys)]
            tracked += 1
            improving += (last < first) if r["code"] in LOWER_IS_BETTER else (last > first)
        e = est.get(c["code"], {})
        crits.append({"code": c["code"], "title": c["title"], "fileable_pct": e.get("fileable_pct", 0),
                      "tracked": tracked, "improving": improving,
                      "improving_mostly": tracked > 0 and improving / tracked >= 0.5})
    checks = checklist(db, full)
    binary_ready = not any(x["status"] == "fail" for x in checks)
    level, why = 0, "The binary checklist has failing checks."
    if binary_ready:
        level, why = 1, "The binary checklist passes."
        if sum(c["improving_mostly"] for c in crits) >= 3:
            level, why = 2, "At least three criteria improved over the cycle."
            if all(c["fileable_pct"] >= 70 for c in crits):
                level, why = 3, "And every criterion is at least 70% fileable."
    return {"binary_ready": binary_ready, "checks": checks, "criteria": crits, "indicative_level": level, "why": why,
            "note": "Indicative only: CampusSphere's own reading of the published descriptions of NAAC's binary and "
                    "maturity-based framework, whose full data-capture format and level rules were not public. Levels 4 "
                    "and 5 need expert panels and national / international benchmarking and are not estimated."}
