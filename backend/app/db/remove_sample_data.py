"""Remove all the generated sample data (attendance, placements, feedback, results, research...) before real use.

    python -m backend.app.db.remove_sample_data           only shows what would go; changes nothing
    python -m backend.app.db.remove_sample_data --yes     makes a backup, then removes it

Every generated row carries a hidden mark (pilot_run), and the invented Civil roll list is marked GENERATED, so
nothing real is touched. Accounts are never removed: students on official roll lists have placeholder email
addresses until they give a real one, and the demo accounts are listed for an admin to switch off.
It works on the database in DATABASE_URL.
"""
import argparse
import sys

from sqlalchemy import func, select

from backend.app.db import backup
from backend.app.db.generate_placeholder_roster import PLACEHOLDER_SOURCE
from backend.app.db.session import SessionLocal, engine
from backend.app.models.campus import UserModel
from backend.app.models.services import RosterEntryModel


def marked(db) -> dict:
    """{table: rows that carry the sample mark}"""
    out = {}
    for t in backup._tables():
        if "pilot_run" in t.c:
            n = db.execute(select(func.count()).select_from(t).where(t.c.pilot_run.isnot(None))).scalar()
            if n:
                out[t.name] = n
    n = db.query(RosterEntryModel).filter(RosterEntryModel.source.like(f"{PLACEHOLDER_SOURCE}%")).count()
    if n:
        out["student roll list (invented Civil students)"] = n
    return out


def remove(db) -> None:
    from backend.app.db import (generate_faculty_research, generate_feedback_results, generate_institution, generate_it_pilot,
                                generate_obe, generate_placements)
    for module in (generate_it_pilot, generate_placements, generate_obe, generate_feedback_results,
                   generate_faculty_research, generate_institution):
        module.remove(db)                                 # each knows its own rows and what hangs off them
    for t in reversed(backup._tables()):                  # anything else with the mark, children before parents
        if "pilot_run" in t.c:
            db.execute(t.delete().where(t.c.pilot_run.isnot(None)))
    db.query(RosterEntryModel).filter(RosterEntryModel.source.like(f"{PLACEHOLDER_SOURCE}%")).delete(synchronize_session=False)
    db.commit()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Remove the generated sample data")
    ap.add_argument("--yes", action="store_true", help="really remove it (a backup is made first)")
    args = ap.parse_args(argv)
    with SessionLocal() as db:
        found = marked(db)
        print(f"Database: {engine.url.render_as_string(hide_password=True)}")
        for name, n in found.items():
            print(f"  {name:<46}{n:>8,}")
        print(f"  {'total':<46}{sum(found.values()):>8,}")
        demo = [e for (e,) in db.query(UserModel.email).filter(UserModel.email.like("%@example.com"), UserModel.status == "active").order_by(UserModel.email)]
        if demo:
            print("Demo accounts still active (switch them off under Users before real use):\n  " + "\n  ".join(demo))
        if not args.yes:
            print("Nothing changed. Run again with --yes to remove it.")
            return 0
        print(f"Backup first: {backup.make_backup()['file_key']}")
        remove(db)
        left = marked(db)
        print("Removed. Nothing marked as sample data is left." if not left else f"STILL THERE: {left}")
        return 1 if left else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
