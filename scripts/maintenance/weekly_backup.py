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
        DER/database/nibl_der.sql              DER/files/...         (norms, uploads, reports)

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


def find_pg_dump(pg_bin: str | None) -> str:
    cands = [str(Path(pg_bin) / "pg_dump.exe")] if pg_bin else []
    cands += sorted(glob.glob(r"C:\Program Files\PostgreSQL\*\bin\pg_dump.exe"), reverse=True)
    cands += [shutil.which("pg_dump") or ""]
    for c in cands:
        if c and Path(c).exists():
            return c
    raise RuntimeError("pg_dump.exe not found (give --pg-bin <PostgreSQL bin folder>).")


def db_exists(psql: str, conn: dict, db: str) -> bool:
    r = subprocess.run([psql, "-U", conn["user"], "-h", conn["host"], "-p", conn["port"], "-d", "postgres", "-tAc",
                        f"select 1 from pg_database where datname='{db}'"], capture_output=True, text=True,
                       env={**os.environ, "PGPASSWORD": conn["password"]}, timeout=60)
    return r.stdout.strip() == "1"


def build_zip(work: Path, zip_path: Path, pg_dump: str, conn: dict) -> tuple[list[str], list[str]]:
    """Returns (summary lines, problems). Problems do not stop the backup of the other projects."""
    summary, problems = [], []
    psql = str(Path(pg_dump).with_name("psql.exe" if pg_dump.lower().endswith(".exe") else "psql"))
    stamp = datetime.now()
    top = f"NIBL_Weekly_Backup_{stamp:%Y-%m-%d}"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as z:
        for name, env_file, key, data_dir in PROJECTS:
            env = read_env(ROOT / env_file)
            db = db_name(env.get(key, "")) or DEFAULT_DB.get(name, "")
            installed = (ROOT / env_file).exists() or (data_dir and (ROOT / data_dir).exists())
            if not installed:
                continue
            # database -> plain SQL text
            if db:
                exists = db_exists(psql, conn, db) if Path(psql).exists() else True   # no psql: let pg_dump report it
                if not exists:
                    if name != "IT-Support":
                        problems.append(f"{name}: database {db} not found")
                else:
                    sql = work / f"{db}.sql"
                    r = subprocess.run([pg_dump, "-U", conn["user"], "-h", conn["host"], "-p", conn["port"], "-Fp",
                                        "--no-owner", "--encoding=UTF8", "-f", str(sql), db],
                                       capture_output=True, text=True, env={**os.environ, "PGPASSWORD": conn["password"]}, timeout=3600)
                    if r.returncode != 0 or not sql.exists():
                        problems.append(f"{name}: pg_dump of {db} failed: {r.stderr.strip()[:500]}")
                    else:
                        z.write(sql, f"{top}/{name}/database/{db}.sql")
                        summary.append(f"{name}: database {db} ({sql.stat().st_size / 1048576:.1f} MB as SQL text)")
                        sql.unlink()
            # files
            if data_dir and (ROOT / data_dir).exists():
                n, size = 0, 0
                for f in sorted((ROOT / data_dir).rglob("*")):
                    if not f.is_file():
                        continue
                    try:
                        z.write(f, f"{top}/{name}/files/{f.relative_to(ROOT / data_dir).as_posix()}")
                        n += 1; size += f.stat().st_size
                    except OSError as exc:        # e.g. an Excel file open on the server
                        problems.append(f"{name}: could not read {f.relative_to(ROOT)} ({exc})")
                summary.append(f"{name}: {n} files ({size / 1048576:.1f} MB) from {data_dir.replace('/', chr(92))}")
        readme = (f"NIBL weekly backup - {stamp:%d-%b-%Y %H:%M} - server {socket.gethostname()}\r\n\r\n"
                  "One folder per project:\r\n  <Project>/database/<db>.sql   PostgreSQL data as SQL text\r\n"
                  "  <Project>/files/...           files the application stored (images, PDF, Excel ...)\r\n\r\n"
                  "Restore a database: create an empty database, then\r\n"
                  "  psql -U postgres -h 127.0.0.1 -d <db> -f <db>.sql\r\n"
                  "Restore files: copy <Project>/files/* back into applications\\<Project>\\data\\\r\n"
                  "Passwords (.env files) are not in this backup on purpose.\r\n\r\n" + "\r\n".join(summary))
        z.writestr(f"{top}/README.txt", readme)
    return summary, problems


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
    a = ap.parse_args()
    out_dir = Path(a.backup_dir) / "weekly"
    out_dir.mkdir(parents=True, exist_ok=True)
    log_file = out_dir / "weekly_backup.log"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(log_file, encoding="utf-8"), logging.StreamHandler(sys.stdout)])
    start = datetime.now()
    problems: list[str] = []
    try:
        log.info("Weekly backup started (%s)", ROOT)
        p = read_env(ROOT / "portal/backend/.env")
        conn = dict(user=p.get("DB_USER") or "postgres", host=p.get("DB_HOST") or "127.0.0.1", port=p.get("DB_PORT") or "5432",
                    password=p.get("DB_PASSWORD", ""))
        pg_dump = find_pg_dump(a.pg_bin)
        full = out_dir / f"NIBL_Weekly_Backup_{start:%Y-%m-%d_%H%M}.zip"
        with tempfile.TemporaryDirectory(dir=out_dir) as tmp:
            summary, problems = build_zip(Path(tmp), full, pg_dump, conn)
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
