"""
NIBL weekly backup by mail - every Saturday 11:00 (Windows task "NIBL-Weekly-Backup-Mail",
installed by scripts\\DEPLOY-SERVER.bat).

One zip with a folder per project:

    NIBL_Weekly_Backup_<date>/
        README.txt
        Portal/database/nibl_portal.sql
        OIPM/database/nibl_oipm.sql            OIPM/files/...        (images, PDFs, Excel ... from applications\\OIPM\\data)
        NPD/database/...                       NPD/files/...
        AI-Drawing-Control/database/...        AI-Drawing-Control/files/...
        IT-Support/database/...                IT-Support/files/...  (only when installed)
        DER/database/nibl_der.sql              DER/files/...         (norms, uploads, DPR mails, reports)
        Code/...                               the program files of NIBL-PORTAL (no passwords, no venv / node_modules)

  * database = plain-text SQL (pg_dump), restore with:  psql -U postgres -d <empty db> -f <file>.sql
  * .env files (passwords) are NEVER put in the zip.
  * The full zip is always kept on the server: <BackupDir>\\weekly\\ (newest 8 kept).
  * Mail attachments are limited (Gmail: 25 MB). When the zip is bigger it is mailed as several
    smaller zips ("part 1 of 3" ...), each one a normal zip with the same folder names. A single file
    bigger than one part is not mailed (it is listed in the mail) - it is in the zip on the server.
  * Any problem -> an error mail with the log to the error address (yash.davkhar@nibl.in).

Run by hand (as Administrator):
    portal\\backend\\venv\\Scripts\\python.exe scripts\\maintenance\\weekly_backup.py --backup-dir D:\\NIBL-BACKUPS
    add --no-mail to only build the zip.
    add --check   to only test that every database can be dumped (nothing is zipped or mailed).
"""
from __future__ import annotations

import argparse
import glob
import html
import logging
import os
import re
import shutil
import smtplib
import socket
import subprocess
import sys
import tempfile
import traceback
import urllib.parse
import zipfile
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TO = ["yash.davkhar@nibl.in", "aditya.tambat@nibl.in", "it@nibl.in"]
ERROR_TO = ["yash.davkhar@nibl.in"]
PART_MB = 18          # raw size per mail; base64 makes it ~24 MB, under Gmail's 25 MB
KEEP = 8

# folder name in the zip -> (.env file, key with the database, data folder)
PROJECTS = [
    ("Portal", "portal/backend/.env", "DB_NAME", None),
    ("OIPM", "applications/OIPM/backend/.env", "DB_NAME", "applications/OIPM/data"),
    ("NPD", "applications/NPD/backend/.env", "SUPABASE_DB_URL", "applications/NPD/data"),
    ("AI-Drawing-Control", "applications/AI-Drawing-Control/backend/.env", "DATABASE_URL", "applications/AI-Drawing-Control/data"),
    ("IT-Support", "applications/Ticketing/backend/.env", "DB_NAME", "applications/Ticketing/data"),
    ("DER", "applications/DER/backend/.env", "DATABASE_URL", "applications/DER/data"),
]
DEFAULT_DB = {"Portal": "nibl_portal", "OIPM": "nibl_oipm", "NPD": "nibl_npd", "AI-Drawing-Control": "nibl_drawing", "DER": "nibl_der"}

log = logging.getLogger("weekly-backup")


def read_env(path: Path) -> dict:
    out = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        t = line.strip()
        if not t or t.startswith("#") or "=" not in t:
            continue
        k, v = t.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def db_name(value: str) -> str:
    m = re.search(r"/([^/?]+)(\?|$)", value or "")
    return m.group(1) if m and "://" in (value or "") else (value or "")


def url_conn(value: str) -> dict | None:
    """postgresql+psycopg2://user:pass@host:port/db -> connection dict (None when it is not a postgres URL)."""
    if "://" not in (value or "") or not value.split("://", 1)[0].startswith("postgres"):
        return None
    u = urllib.parse.urlsplit(value.replace("postgresql+psycopg2://", "postgresql://").replace("postgresql+asyncpg://", "postgresql://"))
    return dict(user=urllib.parse.unquote(u.username or "postgres"), password=urllib.parse.unquote(u.password or ""),
                host=u.hostname or "127.0.0.1", port=str(u.port or 5432))


def _ver(path: str) -> tuple:
    m = re.search(r"PostgreSQL[\\/](\d+)(?:\.(\d+))?", path)
    return (int(m.group(1)), int(m.group(2) or 0)) if m else (0, 0)


def find_pg_dump(pg_bin: str | None) -> str:
    """pg_dump of the RUNNING PostgreSQL server first (an older or newer pg_dump can fail with 'version mismatch')."""
    cands = [str(Path(pg_bin) / "pg_dump.exe")] if pg_bin else []
    try:                                                    # Windows service "postgresql-x64-16" -> its bin folder
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services") as root:
            i = 0
            while True:
                try:
                    name = winreg.EnumKey(root, i); i += 1
                except OSError:
                    break
                if name.lower().startswith("postgresql"):
                    with winreg.OpenKey(root, name) as k:
                        img = str(winreg.QueryValueEx(k, "ImagePath")[0])
                    m = re.search(r'"?([^"]+\\bin)\\pg_ctl\.exe', img, re.I)
                    if m:
                        cands.insert(0, str(Path(m.group(1)) / "pg_dump.exe"))
    except Exception:
        pass
    cands += sorted(glob.glob(r"C:\Program Files\PostgreSQL\*\bin\pg_dump.exe"), key=_ver, reverse=True)   # 16 before 9.6
    cands += [shutil.which("pg_dump") or ""]
    for c in cands:
        if c and Path(c).exists():
            return c
    raise RuntimeError("pg_dump.exe not found (give --pg-bin <PostgreSQL bin folder>).")


def _psql(pg_dump: str) -> str:
    return str(Path(pg_dump).with_name("psql.exe" if pg_dump.lower().endswith(".exe") else "psql"))


def _run_psql(psql: str, conn: dict, db: str, sql: str) -> subprocess.CompletedProcess:
    return subprocess.run([psql, "-U", conn["user"], "-h", conn["host"], "-p", conn["port"], "-d", db, "-tAc", sql],
                          capture_output=True, text=True, env={**os.environ, "PGPASSWORD": conn["password"]}, timeout=60)


def candidate_conns(env: dict, key: str) -> list[dict]:
    """Who to log in as: the project's own database URL first, then the portal DB_* account, then every other
    project's URL (all projects normally share one PostgreSQL)."""
    out = []
    own = url_conn(env.get(key, "")) or url_conn(env.get("DATABASE_URL", ""))
    if own:
        out.append(own)
    p = read_env(ROOT / "portal/backend/.env")
    if p.get("DB_PASSWORD") or p.get("DB_USER"):
        out.append(dict(user=p.get("DB_USER") or "postgres", host=p.get("DB_HOST") or "127.0.0.1", port=p.get("DB_PORT") or "5432",
                        password=p.get("DB_PASSWORD", "")))
    for _, f, k, _ in PROJECTS:
        c = url_conn(read_env(ROOT / f).get(k, ""))
        if c:
            out.append(c)
    seen, uniq = set(), []
    for c in out:
        t = (c["user"], c["host"], c["port"], c["password"])
        if t not in seen:
            seen.add(t); uniq.append(c)
    return uniq


def connect_for(psql: str, conns: list[dict], db: str) -> tuple[dict | None, str]:
    """The first login that can open database `db` -> (conn, ''), or (None, the last error)."""
    err = "no database login found in the .env files"
    for c in conns:
        try:
            r = _run_psql(psql, c, db, "select 1")
        except Exception as exc:
            err = str(exc); continue
        if r.returncode == 0 and r.stdout.strip() == "1":
            return c, ""
        err = (r.stderr or r.stdout).strip()[:300]
    return None, err


def dump_db(pg_dump: str, conn: dict, db: str, sql: Path) -> str:
    """Plain SQL text dump; '' when OK, otherwise the error."""
    r = subprocess.run([pg_dump, "-U", conn["user"], "-h", conn["host"], "-p", conn["port"], "-Fp", "--no-owner",
                        "--encoding=UTF8", "-f", str(sql), db],
                       capture_output=True, text=True, env={**os.environ, "PGPASSWORD": conn["password"]}, timeout=3600)
    if r.returncode != 0 or not sql.exists():
        return f"pg_dump failed: {(r.stderr or r.stdout).strip()[:500]}"
    with open(sql, "r", encoding="utf-8", errors="replace") as f:
        head = f.read(4000)
    if "PostgreSQL database dump" not in head:
        return "pg_dump wrote an empty / unknown file"
    return ""


def table_count(psql: str, conn: dict, db: str) -> str:
    try:
        r = _run_psql(psql, conn, db, "select count(*) from information_schema.tables where table_schema not in ('pg_catalog','information_schema')")
        return r.stdout.strip() if r.returncode == 0 else "?"
    except Exception:
        return "?"


def data_folder(name: str, env: dict, default: str | None) -> Path | None:
    if name == "DER" and env.get("STORAGE_DIR"):                  # DER may keep its data elsewhere (STORAGE_DIR in its .env)
        p = Path(env["STORAGE_DIR"])
        return p if p.is_absolute() else (ROOT / "applications/DER/backend" / p).resolve()
    return (ROOT / default) if default else None


# program files: everything except passwords, installed packages, data (already in the project folders), logs and builds
CODE_SKIP_DIRS = {"venv", ".venv", "node_modules", "__pycache__", ".git", "data", "logs", "target", ".local-pgsql", "tools",
                  "dist", "build", ".pytest_cache", ".mypy_cache"}
CODE_SKIP_FILES = re.compile(r"(^\.env$|^\.env\.(?!example)|\.(log|pyc|dump|zip|rar|7z)$|token.*\.json$|credentials.*\.json$|"
                             r"^deploy-config\.ps1$|^deploy-state\.json$)", re.I)
CODE_MAX_FILE = 20 * 1048576


def add_code(z: zipfile.ZipFile, top: str) -> str:
    n, size = 0, 0
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in CODE_SKIP_DIRS and not d.startswith("code-before-")]
        for fn in filenames:
            f = Path(dirpath) / fn
            if CODE_SKIP_FILES.search(fn):
                continue
            try:
                st = f.stat()
                if st.st_size > CODE_MAX_FILE:
                    continue
                z.write(f, f"{top}/Code/{f.relative_to(ROOT).as_posix()}")
                n += 1; size += st.st_size
            except OSError:
                continue
    return f"Code: {n} program files ({size / 1048576:.1f} MB) - no passwords (.env), no venv / node_modules"


def build_zip(work: Path, zip_path: Path, pg_dump: str) -> tuple[list[str], list[str]]:
    """Returns (summary lines, problems). Problems do not stop the backup of the other projects."""
    summary, problems = [], []
    psql = _psql(pg_dump)
    stamp = datetime.now()
    top = f"NIBL_Weekly_Backup_{stamp:%Y-%m-%d}"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as z:
        for name, env_file, key, data_dir in PROJECTS:
            env = read_env(ROOT / env_file)
            db = db_name(env.get(key, "")) or DEFAULT_DB.get(name, "")
            folder = data_folder(name, env, data_dir)
            installed = (ROOT / env_file).exists() or (folder is not None and folder.exists())
            if not installed:
                continue
            # database -> plain SQL text
            if db:
                conn, err = connect_for(psql, candidate_conns(env, key), db) if Path(psql).exists() else (None, "psql.exe not found")
                if conn is None:
                    if name != "IT-Support":
                        problems.append(f"{name}: cannot open database {db}: {err}")
                else:
                    sql = work / f"{db}.sql"
                    e = dump_db(pg_dump, conn, db, sql)
                    if e:
                        problems.append(f"{name}: database {db}: {e}")
                    else:
                        z.write(sql, f"{top}/{name}/database/{db}.sql")
                        summary.append(f"{name}: database {db} - {table_count(psql, conn, db)} tables "
                                       f"({sql.stat().st_size / 1048576:.1f} MB as SQL text)")
                    sql.unlink(missing_ok=True)
            # files
            if folder is not None and folder.exists():
                n, size = 0, 0
                for f in sorted(folder.rglob("*")):
                    if not f.is_file():
                        continue
                    try:
                        z.write(f, f"{top}/{name}/files/{f.relative_to(folder).as_posix()}")
                        n += 1; size += f.stat().st_size
                    except OSError as exc:        # e.g. an Excel file open on the server
                        problems.append(f"{name}: could not read {f} ({exc})")
                summary.append(f"{name}: {n} files ({size / 1048576:.1f} MB) from {folder}")
        summary.append(add_code(z, top))
        readme = (f"NIBL weekly backup - {stamp:%d-%b-%Y %H:%M} - server {socket.gethostname()}\r\n\r\n"
                  "One folder per project:\r\n  <Project>/database/<db>.sql   PostgreSQL data as SQL text\r\n"
                  "  <Project>/files/...           files the application stored (images, PDF, Excel ...)\r\n"
                  "  Code/...                      the program files (passwords / .env are NOT included)\r\n\r\n"
                  "Restore a database: create an empty database, then\r\n"
                  "  psql -U postgres -h 127.0.0.1 -d <db> -f <db>.sql\r\n"
                  "Restore files: copy <Project>/files/* back into applications\\<Project>\\data\\\r\n"
                  "Passwords (.env files) are not in this backup on purpose.\r\n\r\n" + "\r\n".join(summary))
        z.writestr(f"{top}/README.txt", readme)
    return summary, problems


def check_only(pg_dump: str) -> int:
    """--check: dump every database into a temp folder (nothing kept, nothing mailed) and print the result."""
    psql, bad = _psql(pg_dump), 0
    print(f"pg_dump: {pg_dump}")
    with tempfile.TemporaryDirectory() as tmp:
        for name, env_file, key, data_dir in PROJECTS:
            env = read_env(ROOT / env_file)
            db = db_name(env.get(key, "")) or DEFAULT_DB.get(name, "")
            folder = data_folder(name, env, data_dir)
            if not ((ROOT / env_file).exists() or (folder is not None and folder.exists())) or not db:
                continue
            conn, err = connect_for(psql, candidate_conns(env, key), db)
            if conn is None:
                if name == "IT-Support":
                    continue
                print(f"  FAIL  {name:<20} {db}: {err}"); bad += 1; continue
            sql = Path(tmp) / f"{db}.sql"
            e = dump_db(pg_dump, conn, db, sql)
            if e:
                print(f"  FAIL  {name:<20} {db}: {e}"); bad += 1
            else:
                print(f"  OK    {name:<20} {db}: {table_count(psql, conn, db)} tables, {sql.stat().st_size / 1048576:.1f} MB SQL "
                      f"(login {conn['user']}@{conn['host']}:{conn['port']})")
            sql.unlink(missing_ok=True)
    return 1 if bad else 0


def split_zip(full: Path, out_dir: Path, part_bytes: int) -> tuple[list[Path], list[str]]:
    """Split the full zip into self-contained zips of at most part_bytes (by compressed size)."""
    with zipfile.ZipFile(full) as z:
        infos = z.infolist()
        too_big = [i.filename for i in infos if i.compress_size > part_bytes]
        groups, cur, cur_size = [], [], 0
        for i in infos:
            if i.filename in too_big:
                continue
            if cur and cur_size + i.compress_size > part_bytes:
                groups.append(cur); cur, cur_size = [], 0
            cur.append(i); cur_size += i.compress_size
        if cur:
            groups.append(cur)
        parts = []
        for k, g in enumerate(groups, 1):
            p = out_dir / f"{full.stem}_part{k}of{len(groups)}.zip"
            with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as o:
                for i in g:
                    with z.open(i) as src, o.open(i.filename, "w", force_zip64=True) as dst:
                        shutil.copyfileobj(src, dst, 1024 * 1024)
            parts.append(p)
    return parts, too_big


def smtp_settings() -> dict:
    p = read_env(ROOT / "portal/backend/.env")
    if p.get("SMTP_HOST") and p.get("SMTP_USERNAME") and p.get("SMTP_PASSWORD"):
        return dict(host=p["SMTP_HOST"], port=int(p.get("SMTP_PORT") or 587), user=p["SMTP_USERNAME"], password=p["SMTP_PASSWORD"],
                    tls=p.get("SMTP_USE_TLS", "true").lower() in ("1", "true", "yes", "on"), sender=p.get("SMTP_FROM_EMAIL") or p["SMTP_USERNAME"])
    d = read_env(ROOT / "applications/DER/backend/.env")          # fallback: the DER Gmail account
    if d.get("MAIL_USER") and d.get("MAIL_PASSWORD"):
        return dict(host=d.get("SMTP_HOST", "smtp.gmail.com"), port=int(d.get("SMTP_PORT") or 587), user=d["MAIL_USER"],
                    password=d["MAIL_PASSWORD"].replace(" ", ""), tls=True, sender=d["MAIL_USER"])
    raise RuntimeError("No mail account found (SMTP_* in portal\\backend\\.env or MAIL_USER in DER .env).")


def send(to: list[str], subject: str, body_html: str, attachments=()) -> None:
    s = smtp_settings()
    msg = EmailMessage()
    msg["From"] = f"NIBL Application Portal <{s['sender']}>"
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg.set_content("Please open this mail in an HTML-capable mail client.")
    msg.add_alternative(body_html, subtype="html")
    for a in attachments:
        msg.add_attachment(Path(a).read_bytes(), maintype="application", subtype="zip", filename=Path(a).name)
    with smtplib.SMTP(s["host"], s["port"], timeout=300) as c:
        if s["tls"]:
            c.starttls()
        c.login(s["user"], s["password"])
        c.send_message(msg)


def body(title: str, intro: str, rows: list[str], foot: str) -> str:
    li = "".join(f"<tr><td style='padding:6px 10px;border:1px solid #D9DDE3;font-size:12.5px'>{html.escape(r)}</td></tr>" for r in rows)
    return (f"<html><body style='margin:0;background:#EEF1F5;font-family:Arial,Helvetica,sans-serif'>"
            f"<table width='100%' cellpadding='0' cellspacing='0' style='padding:22px 0'><tr><td align='center'>"
            f"<table width='680' cellpadding='0' cellspacing='0' style='background:#fff;border:1px solid #D9DDE3;border-top:5px solid #C8102E'>"
            f"<tr><td style='padding:18px 22px'><div style='font-size:20px;font-weight:bold;color:#C8102E'>{html.escape(title)}</div>"
            f"<p style='font-size:13px;color:#333;line-height:1.5'>{intro}</p>"
            f"<table width='100%' cellpadding='0' cellspacing='0' style='border-collapse:collapse;margin:8px 0 14px'>{li}</table>"
            f"<p style='font-size:12px;color:#6B6B6B;line-height:1.5'>{foot}</p>"
            f"<p style='font-size:12.5px;color:#333'>Thank you<br><b>AI Team - Production</b><br>"
            f"<span style='color:#6B6B6B;font-size:11px'>NRB Industrial Bearings Ltd - Shendra</span></p></td></tr></table>"
            f"</td></tr></table></body></html>")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backup-dir", default=r"D:\NIBL-BACKUPS")
    ap.add_argument("--pg-bin")
    ap.add_argument("--no-mail", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if a.check:
        return check_only(find_pg_dump(a.pg_bin))
    out_dir = Path(a.backup_dir) / "weekly"
    out_dir.mkdir(parents=True, exist_ok=True)
    log_file = out_dir / "weekly_backup.log"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(log_file, encoding="utf-8"), logging.StreamHandler(sys.stdout)])
    start = datetime.now()
    problems: list[str] = []
    try:
        log.info("Weekly backup started (%s)", ROOT)
        pg_dump = find_pg_dump(a.pg_bin)
        log.info("pg_dump: %s", pg_dump)
        full = out_dir / f"NIBL_Weekly_Backup_{start:%Y-%m-%d_%H%M}.zip"
        with tempfile.TemporaryDirectory(dir=out_dir) as tmp:
            summary, problems = build_zip(Path(tmp), full, pg_dump)
        size_mb = full.stat().st_size / 1048576
        log.info("Zip ready: %s (%.1f MB)", full, size_mb)
        for x in problems:
            log.warning(x)

        # keep the newest KEEP full zips (part files are temporary)
        olds = sorted(out_dir.glob("NIBL_Weekly_Backup_*.zip"), key=lambda f: f.stat().st_mtime, reverse=True)
        for f in [f for f in olds if "_part" not in f.stem][KEEP:]:
            f.unlink(missing_ok=True); log.info("removed old backup %s", f.name)

        if not a.no_mail:
            DS = f"{start:%d-%b-%Y}"
            foot = (f"Server: {socket.gethostname()} &nbsp;|&nbsp; The full zip is also kept on the server in "
                    f"{html.escape(str(out_dir))} (newest {KEEP}). Database files are plain SQL text; passwords are not included. "
                    f"This mail is sent automatically every Saturday at 11:00.")
            if full.stat().st_size <= PART_MB * 1048576:
                send(TO, f"NIBL Weekly Backup | {DS} | all projects", body(
                    f"Weekly Backup - {DS}", f"The weekly backup of all NIBL projects is attached (<b>{full.name}</b>, {size_mb:.1f} MB). "
                    "Each project has its own folder with its database (SQL) and its files.", summary, foot), [full])
                log.info("Mailed %s to %s", full.name, ", ".join(TO))
            else:
                parts, too_big = split_zip(full, out_dir, PART_MB * 1048576)
                try:
                    for k, part in enumerate(parts, 1):
                        intro = (f"The weekly backup is {size_mb:.1f} MB - too big for one mail, so it comes in <b>{len(parts)} mails</b>. "
                                 f"This is <b>part {k} of {len(parts)}</b> ({part.stat().st_size / 1048576:.1f} MB). Every part is a normal zip "
                                 "with the same project folders - unzip all parts into one folder to get the full backup.")
                        rows = summary if k == 1 else [f"Part {k} of {len(parts)}"]
                        if k == 1 and too_big:
                            rows = rows + [f"Not mailed (bigger than {PART_MB} MB, only in the zip on the server): {x}" for x in too_big]
                        send(TO, f"NIBL Weekly Backup | {DS} | part {k} of {len(parts)}", body(f"Weekly Backup - {DS}", intro, rows, foot), [part])
                        log.info("Mailed part %s of %s", k, len(parts))
                finally:
                    for part in parts:
                        part.unlink(missing_ok=True)
                if too_big:
                    problems.append("Not mailed (too big, only on the server): " + ", ".join(too_big))
        if problems:
            raise RuntimeError("Backup finished with problems:\n" + "\n".join(problems))
        log.info("Weekly backup OK in %s", datetime.now() - start)
        return 0
    except Exception as exc:
        log.exception("Weekly backup FAILED")
        try:
            tail = log_file.read_text(encoding="utf-8", errors="replace")[-8000:]
            send(ERROR_TO, f"[NIBL Weekly Backup] ERROR | {start:%d-%b-%Y %H:%M}", body(
                "Weekly Backup - ERROR", f"The weekly backup on <b>{html.escape(socket.gethostname())}</b> had a problem: "
                f"<b>{html.escape(str(exc)[:800])}</b>", [],
                "<b>Log:</b><pre style='white-space:pre-wrap;font-size:11px;background:#F6F6F6;border:1px solid #DDD;padding:8px'>"
                + html.escape(traceback.format_exc()[-3000:] + "\n----\n" + tail) + "</pre>"))
        except Exception:
            log.exception("Could not send the error mail either - see %s", log_file)
        return 1


if __name__ == "__main__":
    sys.exit(main())
