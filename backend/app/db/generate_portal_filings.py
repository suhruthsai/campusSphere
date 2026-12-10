"""
Generate demonstration figures "as filed" on AISHE, NIRF and AICTE for the NAAC cycle, so the One Nation One Data
check (NAAC autopilot -> Portal check) has something to compare:

  agreeing   computers, library volumes and expenditure match Institution records (to the 1% allowed for rupees)
  mismatch   one deliberate disagreement: the 2024-25 AISHE return counts 40 more computers than Institution records,
             and NIRF's 2023-24 expenditure differs by about 6%, the kind of slip NAAC's cross-check flags
  filed only students and teachers are filed but not yet recorded in CampusSphere's workspace (Extended Profile)

The figures are invented, not MVSR's filed returns. Every row carries pilot_run = RUN, so `--remove` deletes exactly
this data; the checks then show what the IQAC has really recorded.

Usage (from the project root):
    python backend/app/db/generate_portal_filings.py            # (re)generate; removes an earlier run first
    python backend/app/db/generate_portal_filings.py --remove
"""
import argparse
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import backend.app.main  # noqa: E402,F401  (every table registered and migrated, like the server)
from backend.app.db.session import SessionLocal  # noqa: E402
from backend.app.models.institution import InstitutionStatModel  # noqa: E402
from backend.app.models.naac import ExternalFilingModel  # noqa: E402
from backend.app.naac import aqar as Q  # noqa: E402

RUN = "naac-filings-2026"
rng = random.Random(2026)


def main():
    ap = argparse.ArgumentParser(description="Generate (or remove) demonstration portal filings")
    ap.add_argument("--remove", action="store_true")
    args = ap.parse_args()
    db = SessionLocal()
    try:
        n = db.query(ExternalFilingModel).filter(ExternalFilingModel.pilot_run == RUN).delete(synchronize_session=False)
        db.commit()
        if args.remove:
            print(f"Removed {n} demonstration portal filings")
            return
        years = Q.cycle_years(db)
        stats = {(s.key, s.year): s.value for s in db.query(InstitutionStatModel).filter(InstitutionStatModel.value.isnot(None))}
        added = 0

        def add(portal, year, field, value):
            nonlocal added
            db.add(ExternalFilingModel(portal=portal, year=year, field=field, value=round(value, 2),
                                       source=f"Demonstration {portal.upper()} return {year}", entered_by="generator", pilot_run=RUN))
            added += 1

        for i, y in enumerate(years):
            comp, vols, exp = stats.get(("computers", y)), stats.get(("library_volumes", y)), stats.get(("expenditure_total", y))
            enrolled = 4000 + 60 * (len(years) - i) + rng.randint(-30, 30)
            teachers = 210 + 4 * (len(years) - i) + rng.randint(-3, 3)
            if comp:
                add("aishe", y, "computers", comp + (40 if y == "2024-25" else 0))
                add("nirf", y, "computers", comp)
            if vols:
                add("aishe", y, "library_volumes", vols)
            if exp:
                add("nirf", y, "expenditure_nonsalary", exp * (1.06 if y == "2023-24" else 1.0))
            for portal in ("aishe", "nirf", "aicte"):
                add(portal, y, "students_enrolled", enrolled)
                add(portal, y, "teachers_fulltime", teachers)
        db.commit()
        print(f"{added} demonstration portal filings for {', '.join(years)}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
