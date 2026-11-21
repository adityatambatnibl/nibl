"""
Create (or repair) ONE test login that is ADMIN in the portal and in every card:

    Portal  nibl_portal.public.users        is_admin, is_active
    OIPM    nibl_oipm.public.users          role admin, approved, active
    NPD     nibl_npd.apqp.user_apqp         role admin, approved, active, all permissions
    Drawing nibl_drawing.drawing.users      role admin, approved, active
    IT Supp nibl_ticketing.public.users     role ADMIN, APPROVED, active

The SAME user id (UUID) is used everywhere - that is how the cards recognise the person.
Safe to run again: it updates the existing rows instead of adding new ones.
Database settings are read from each application's backend .env (nothing is hard-coded).

Run:  scripts\\CREATE-TEST-ADMIN.bat   (uses the portal's Python environment)
"""
from __future__ import annotations

import getpass
import json
import sys
import uuid
from pathlib import Path
from urllib.parse import quote_plus

ROOT = Path(__file__).resolve().parents[2]

try:
    import psycopg2
    from passlib.context import CryptContext
except ImportError:
    sys.exit("Run this with the portal Python: portal\\backend\\venv\\Scripts\\python.exe (see CREATE-TEST-ADMIN.bat)")

PWD = CryptContext(schemes=["bcrypt"], deprecated="auto")      # same hashing as the portal
NPD_ALL_PERMISSIONS = ["dashboard_view", "apqp_view", "tracking_view", "analytics_view", "excel_export",
                       "attachment_upload", "apqp_edit", "tracking_edit", "timeline_create"]


def read_env(rel: str) -> dict:
    p = ROOT / rel
    out = {}
    if not p.exists():
        return out
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        t = line.strip()
        if t and not t.startswith("#") and "=" in t:
            k, v = t.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def dsn_from_keys(env: dict) -> str | None:
    if not env.get("DB_NAME"):
        return None
    return (f"postgresql://{quote_plus(env.get('DB_USER', 'postgres'))}:{quote_plus(env.get('DB_PASSWORD', ''))}"
            f"@{env.get('DB_HOST', '127.0.0.1')}:{env.get('DB_PORT', '5432')}/{env['DB_NAME']}")


def dsn_from_url(url: str | None) -> str | None:
    if not url:
        return None
    return url.replace("postgresql+asyncpg://", "postgresql://").replace("postgres+asyncpg://", "postgresql://")


def connect(dsn: str | None, label: str):
    if not dsn:
        print(f"   {label:<10} SKIPPED - database settings not found in its .env")
        return None
    try:
        c = psycopg2.connect(dsn)
        c.autocommit = False
        return c
    except Exception as e:  # noqa: BLE001
        print(f"   {label:<10} SKIPPED - cannot connect: {e}".splitlines()[0])
        return None


def table_exists(cur, qualified: str) -> bool:
    cur.execute("select to_regclass(%s) is not null", (qualified,))
    return cur.fetchone()[0]


def ask(prompt: str, default: str) -> str:
    v = input(f"{prompt} [{default}]: ").strip()
    return v or default


def main() -> None:
    print("Create one test login that is ADMIN in the portal and in all application cards.\n")
    email = ask("E-mail (must end with @nibl.in)", "test.admin@nibl.in").lower()
    full_name = ask("Full name", "Test Admin")
    code = ask("Employee code", "TESTADMIN")
    while True:
        password = getpass.getpass("Password (min 8 characters, typing is hidden): ")
        if len(password) >= 8 and password == getpass.getpass("Password again: "):
            break
        print("   Passwords are shorter than 8 characters or do not match - try again.")
    pw_hash = PWD.hash(password)
    first, _, last = full_name.partition(" ")

    portal_env = read_env("portal/backend/.env")
    oipm_env = read_env("applications/OIPM/backend/.env")
    npd_env = read_env("applications/NPD/backend/.env")
    draw_env = read_env("applications/AI-Drawing-Control/backend/.env")
    tick_env = read_env("applications/Ticketing/backend/.env")

    print()
    # ---------------------------------------------------------------- portal (the identity)
    con = connect(dsn_from_keys(portal_env), "Portal")
    if con is None:
        sys.exit("The portal database is required. Check portal\\backend\\.env.")
    with con, con.cursor() as cur:
        cur.execute("select id from users where lower(email)=%s", (email,))
        row = cur.fetchone()
        if row:
            uid = str(row[0])
            cur.execute("""update users set full_name=%s, password_hash=%s, is_admin=true, is_active=true,
                           updated_at=now(), password_changed_at=now() where id=%s""", (full_name, pw_hash, uid))
            action = "updated"
        else:
            cur.execute("select 1 from users where lower(employee_code)=%s", (code.lower(),))
            if cur.fetchone():
                sys.exit(f"Employee code {code} already belongs to another portal user - choose another code.")
            uid = str(uuid.uuid4())
            cur.execute("""insert into users (id, full_name, employee_code, email, password_hash, department, profile,
                           is_active, is_admin, created_at)
                           values (%s,%s,%s,%s,%s,'IT',%s::jsonb,true,true,now())""",
                        (uid, full_name, code, email, pw_hash, json.dumps({"role": "admin"})))
            action = "created"
    con.close()
    print(f"   {'Portal':<10} {action} - portal admin, user id {uid}")

    # ---------------------------------------------------------------- OIPM
    con = connect(dsn_from_keys(oipm_env), "OIPM")
    if con:
        with con, con.cursor() as cur:
            cur.execute("select id from users where id=%s", (uid,))
            if cur.fetchone():
                cur.execute("""update users set role='admin', registration_status='approved', is_active=true,
                               approved_at=coalesce(approved_at, now()), rejected_at=null, hod_id=null,
                               password_hash=%s, updated_at=now() where id=%s""", (pw_hash, uid))
                print(f"   {'OIPM':<10} updated - admin, approved")
            else:
                cur.execute("select id from users where lower(email)=%s", (email,))
                other = cur.fetchone()
                cur.execute("select 1 from users where employee_code=%s", (code,))
                if other or cur.fetchone():
                    print(f"   {'OIPM':<10} NOT DONE - this e-mail or employee code already has a different OIPM account."
                          " Use a new test e-mail / code.")
                else:
                    cur.execute("""insert into users (id, full_name, employee_code, email, password_hash, role,
                                   registration_status, is_active, approved_at, created_at, updated_at)
                                   values (%s,%s,%s,%s,%s,'admin','approved',true,now(),now(),now())""",
                                (uid, full_name, code, email, pw_hash))
                    print(f"   {'OIPM':<10} created - admin, approved")
        con.close()

    # ---------------------------------------------------------------- NPD
    con = connect(dsn_from_url(npd_env.get("SUPABASE_DB_URL")), "NPD")
    if con:
        with con, con.cursor() as cur:
            cur.execute("select id from apqp.user_apqp where id=%s or supabase_id=%s or lower(email)=%s",
                        (uid, uid, email))
            row = cur.fetchone()
            perms = json.dumps(NPD_ALL_PERMISSIONS)
            if row:
                cur.execute("""update apqp.user_apqp set role='admin', status='approved', is_active=true,
                               permissions=%s::jsonb, supabase_id=coalesce(supabase_id, %s),
                               approved_by='create_test_admin', approved_at=now(), updated_at=now() where id=%s""",
                            (perms, uid, row[0]))
                print(f"   {'NPD':<10} updated - admin, approved")
            else:
                cur.execute("""insert into apqp.user_apqp (id, supabase_id, name, email, password_hash, role, status,
                               permissions, is_active, approved_by, approved_at, created_at, department)
                               values (%s,%s,%s,%s,'','admin','approved',%s::jsonb,true,'create_test_admin',now(),now(),'IT')""",
                            (uid, uid, full_name, email, perms))
                print(f"   {'NPD':<10} created - admin, approved")
        con.close()

    # ---------------------------------------------------------------- Drawing Control
    con = connect(dsn_from_url(draw_env.get("DATABASE_URL")), "Drawing")
    if con:
        with con, con.cursor() as cur:
            cur.execute("select id from drawing.users where id=%s", (uid,))
            if cur.fetchone():
                cur.execute("""update drawing.users set role='admin', status='approved', is_active=true,
                               decided_by='create_test_admin', decided_at=now(), updated_at=now() where id=%s""", (uid,))
                print(f"   {'Drawing':<10} updated - admin, approved")
            else:
                cur.execute("select 1 from drawing.users where lower(email)=%s", (email,))
                if cur.fetchone():
                    print(f"   {'Drawing':<10} NOT DONE - this e-mail already has a different Drawing account. Use a new test e-mail.")
                else:
                    cur.execute("""insert into drawing.users (id, name, email, employee_code, department, role, status,
                                   is_active, decided_by, decided_at, created_at)
                                   values (%s,%s,%s,%s,'IT','admin','approved',true,'create_test_admin',now(),now())""",
                                (uid, full_name, email, code))
                    print(f"   {'Drawing':<10} created - admin, approved")
        con.close()

    # ---------------------------------------------------------------- IT Support (Ticketing)
    con = connect(dsn_from_keys(tick_env), "IT Support")
    if con:
        with con, con.cursor() as cur:
            if not table_exists(cur, "public.users"):
                print(f"   {'IT Support':<10} NOT DONE - its tables do not exist yet. Start the IT Support backend once"
                      " (START-DEV.bat), then run this script again.")
            else:
                cur.execute("select id from users where portal_id=%s or lower(email)=%s", (uid, email))
                row = cur.fetchone()
                if row:
                    cur.execute("""update users set portal_id=%s, role='ADMIN', status='APPROVED', active=true,
                                   updated_at=now() where id=%s""", (uid, row[0]))
                    print(f"   {'IT Support':<10} updated - ADMIN, approved")
                else:
                    cur.execute("""insert into users (portal_id, email, first_name, last_name, employee_code, department,
                                   designation, role, status, active, created_at, updated_at)
                                   values (%s,%s,%s,%s,%s,'IT','Test admin','ADMIN','APPROVED',true,now(),now())""",
                                (uid, email, first, last, code))
                    print(f"   {'IT Support':<10} created - ADMIN, approved")
        con.close()

    print(f"\nDone. Sign in at http://localhost:5173 with {email} and the password you typed.")
    print("All cards should show OPEN PROJECT. Delete or deactivate this login before going live (Portal -> Admin).")


if __name__ == "__main__":
    main()
