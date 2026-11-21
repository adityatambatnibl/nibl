"""
Create EVERY existing portal user in one application (default: IT Support / "ticketing").

New sign-ups are created in every application automatically when they register.
People who registered BEFORE an application was added only get created there the next
time they open the card page - this script does it for everybody at once.

It uses the portal's own code (project_service.provision_user), so it does exactly what a
sign-up does: the application creates the person as PENDING (or links an account it already
has with the same e-mail). Nobody is approved by this script - the application's admin
approves in that application (IT Support -> Users & Approvals). Safe to run again.

Run:  scripts\\SYNC-USERS-TO-APP.bat            (IT Support)
      scripts\\SYNC-USERS-TO-APP.bat npd        (any id from shared/configuration/projects.json)
The application's backend must be running.
"""
from __future__ import annotations

import asyncio
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "portal" / "backend"
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)                       # the portal reads its .env from here

from app.db.database import SessionLocal          # noqa: E402
from app.db.models import import_all_models       # noqa: E402
from app.models.user import PortalUser            # noqa: E402
from app.services import project_service          # noqa: E402


async def main(project_id: str) -> int:
    import_all_models()
    project = project_service.get_project(project_id)
    if not project:
        ids = ", ".join(p["id"] for p in project_service.registry())
        print(f"Unknown application '{project_id}'. Known: {ids}")
        return 1
    if project.get("status", "active") != "active":
        print(f"{project['name']} is not active in projects.json - nothing to do.")
        return 1

    with SessionLocal() as db:
        users = db.query(PortalUser).filter(PortalUser.is_active.is_(True)).order_by(PortalUser.full_name).all()
        print(f"Creating {len(users)} active portal user(s) in {project['name']} ...")
        results = Counter()
        for i, u in enumerate(users, 1):
            status = (await project_service.provision_user(db, u, only=project_id)).get(project_id, "skipped")
            results[status] += 1
            if status != "done":
                print(f"   {status:<8} {u.email}")
            if i == 3 and results["pending"] == 3:
                print(f"\n{project['name']} is not reachable - start its backend (START-DEV.bat) and run this again.")
                return 1

    print(f"\nDone: {results['done']} ok, {results['pending']} not reachable (retried automatically every 5 min), "
          f"{results['failed']} refused by the application.")
    print(f"New people are PENDING - approve them in {project['name']} (IT Support: Users & Approvals).")
    return 0 if not results["failed"] else 2


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "ticketing")))
