"""DPR by mail: every day between `start` and `end` (Settings, default 09:00-17:30) DER reads the DER mailbox
(MAIL_USER) for a mail from one of the DPR senders (Settings, default jagdish.jadhav@nibl.in and yash.davkhar@nibl.in) received TODAY that has both
the DPR and the stop code report attached. Older mails of the same thread are ignored (only today's mails count).

    found  -> exactly what a manual upload + submit does: Worker IDs from the remark column, [RAW FILES] mail with the
              changes and the remark IDs that were not found, both reports for approval (checklist mail).
              No more checking that day.
    "data issue" on a report -> the day is opened again, so a corrected mail the same day is picked up.
    nothing by `end` -> one mail "no DPR received" to the "no_dpr" recipients (just after `end`).
"""
from __future__ import annotations

import email
import imaplib
import logging
import shutil
import threading
import time
from datetime import date, datetime
from email.header import decode_header
from email.utils import parseaddr
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.services import alerts, kv, mailer
from app.settings import settings
from engine import config, readers

log = logging.getLogger("der.intake")
IST = ZoneInfo(settings.SCHEDULER_TIMEZONE)
CHECK_EVERY_SECONDS = 5            # mailbox looked at every 5 s inside the window (one kept-open connection, no new login each time)
RELOGIN_SECONDS = 20 * 60          # fresh login every 20 minutes (Gmail closes idle connections)
_conn = {"imap": None, "at": 0.0}
_busy = {"on": False}
_watch_logged: dict[str, bool] = {}            # day -> the "started watching" timeline line was written
_seen: dict[str, set] = {}       # day -> mailbox UIDs that are not a DPR mail (kept in memory; a restart looks once more)
_lock = threading.Lock()
_last = {"at": 0.0}


def _now() -> datetime:
    return datetime.now(IST)


def _hm(s: str, default: str) -> tuple[int, int]:
    try:
        h, m = (int(x) for x in str(s or default).split(":"))
        return h, m
    except ValueError:
        h, m = (int(x) for x in default.split(":"))
        return h, m


def _state(db: Session) -> dict:
    st = kv.get(db, "intake_state", {}) or {}
    st.setdefault("done", {})            # day -> {"at", "subject", "upload_id"}
    st.setdefault("ids", [])             # processed Message-IDs (newest 300)
    st.setdefault("no_dpr", [])          # days the "no DPR" mail was sent
    st.setdefault("last", {})            # last check: at, result
    return st


def _save(db: Session, st: dict) -> None:
    st["ids"] = st["ids"][-300:]
    st["no_dpr"] = st["no_dpr"][-60:]
    st["done"] = dict(sorted(st["done"].items())[-60:])
    kv.put(db, "intake_state", st)


def _dec(v) -> str:
    return "".join(p.decode(e or "utf-8", errors="replace") if isinstance(p, bytes) else p for p, e in decode_header(v or ""))


def event(db: Session, kind: str, text: str) -> None:
    """Today's timeline for the Mail tracker (Settings). Kept 7 days."""
    try:
        day = _now().date().isoformat()
        ev = kv.get(db, "intake_events", {}) or {}
        ev.setdefault(day, []).append({"at": _now().isoformat(), "kind": kind, "text": text})
        ev[day] = ev[day][-200:]
        kv.put(db, "intake_events", dict(sorted(ev.items())[-7:]))
    except Exception:
        log.exception("Could not write the mail tracker event")


def reopen_today(db: Session) -> None:
    """A report of today's mail was marked 'data issue': a corrected mail today is read again."""
    st = _state(db)
    if st["done"].pop(_now().date().isoformat(), None) is not None:
        _save(db, st)
        event(db, "reopen", "Data issue in today's report - watching the inbox again for a corrected DPR mail")
        log.info("Mail intake opened again for today (data issue)")


def _still_done(db: Session, st: dict, tkey: str) -> bool:
    """Today's mail counts as 'done' only while one of its reports is waiting for approval or was sent.
    When every report of it was marked NOT OK (data or formatting issue, in the mail or in DER) the day is open again."""
    info = st["done"].get(tkey)
    if not info:
        return False
    from app.models import Approval
    rows = db.query(Approval).filter(Approval.upload_id == info.get("upload_id")).all()
    if rows and not any(a.status in ("pending", "sent") for a in rows):
        st["done"].pop(tkey, None)
        st["last"] = {"at": _now().isoformat(), "result": "today's reports were marked NOT OK - waiting for a corrected mail"}
        event(db, "reopen", "All of today's reports were marked NOT OK - watching the inbox again for a corrected DPR mail")
        _save(db, st)
        return False
    return True


def status(db: Session) -> dict:
    cfg, st = kv.intake(db), _state(db)
    now = _now(); today = now.date().isoformat()
    _still_done(db, st, today)
    sh, sm = _hm(cfg.get("start"), "09:00"); eh, em = _hm(cfg.get("end"), "17:30")
    start = now.replace(hour=sh, minute=sm, second=0, microsecond=0); end = now.replace(hour=eh, minute=em, second=0, microsecond=0)
    events = (kv.get(db, "intake_events", {}) or {}).get(today, [])
    done = st["done"].get(today)
    if not cfg.get("enabled", True):
        phase = "off"
    elif _busy["on"]:
        phase = "processing"
    elif done:
        from app.models import Approval
        rows = db.query(Approval).filter(Approval.upload_id == done.get("upload_id")).all()
        phase = "approved" if rows and all(a.status == "sent" for a in rows) else "approval"
    elif today in st["no_dpr"]:
        phase = "no_dpr"
    elif now < start:
        phase = "before"
    elif now > end:
        phase = "after"
    else:
        phase = "watching"
    # the watch counts from the start time, or from the last time the day was opened again
    since = start
    for e in events:
        if e["kind"] == "reopen":
            since = max(since, datetime.fromisoformat(e["at"]))
    return dict(config=cfg, mailbox=settings.MAIL_USER, today=today, done_today=done,
                no_dpr_sent_today=today in st["no_dpr"], last=st["last"], recent=dict(list(st["done"].items())[-7:]),
                now=now.isoformat(), start=start.isoformat(), end=end.isoformat(), phase=phase, watching_since=since.isoformat(),
                last_check=datetime.fromtimestamp(_last["at"], IST).isoformat() if _last["at"] else None,
                check_every=CHECK_EVERY_SECONDS, events=events)


def _attachments(msg, folder: Path) -> list[Path]:
    out = []
    for part in msg.walk():
        fn = _dec(part.get_filename())
        if fn and fn.lower().endswith((".xlsx", ".xlsm")):
            folder.mkdir(parents=True, exist_ok=True)
            p = folder / Path(fn).name
            if p.exists():                                    # two attachments with the same name: keep both
                p = folder / f"{p.stem}_{len(out) + 1}{p.suffix}"
            p.write_bytes(part.get_payload(decode=True) or b"")
            out.append(p)
    return out


def _classify(files: list[Path]) -> tuple[Path | None, Path | None]:
    """Which attachment is the DPR and which the stop code report - by content, not by file name."""
    dpr = stop = None
    for f in files:
        if dpr is None:
            try:
                readers.read_dpr(f); dpr = f; continue
            except Exception:
                pass
        if stop is None:
            try:
                readers.read_stops(f); stop = f
            except Exception:
                pass
    return dpr, stop


def _close() -> None:
    c = _conn["imap"]
    _conn["imap"] = None
    if c is not None:
        try:
            c.logout()
        except Exception:
            pass


def _mailbox():
    """The kept-open INBOX connection; a new login only when it is older than RELOGIN_SECONDS or broken.
    (A login every few seconds would make Gmail block the account - one connection asked every 5 s is fine.)"""
    c = _conn["imap"]
    if c is not None and time.time() - _conn["at"] < RELOGIN_SECONDS:
        try:
            if c.noop()[0] == "OK":          # NOOP also tells the server to show newly arrived mails
                return c
        except Exception:
            pass
    _close()
    c = imaplib.IMAP4_SSL(settings.IMAP_HOST, timeout=60)
    c.login(settings.MAIL_USER, settings.MAIL_PASSWORD.replace(" ", ""))
    c.select("INBOX", readonly=True)
    _conn["imap"], _conn["at"] = c, time.time()
    return c


def check(db: Session, force: bool = False) -> dict:
    """Run by the scheduler every minute (and by 'Check mail now' with force=True)."""
    if not _lock.acquire(blocking=False):
        return {"message": "A mail check is already running."}
    try:
        return _check(db, force)
    finally:
        _lock.release()


def _check(db: Session, force: bool) -> dict:
    cfg = kv.intake(db)
    now = _now(); today = now.date(); tkey = today.isoformat()
    st = _state(db)
    if not cfg.get("enabled", True) and not force:
        return {"message": "The mail check is switched off in Settings."}
    sh, sm = _hm(cfg.get("start"), "09:00"); eh, em = _hm(cfg.get("end"), "17:30")
    start = now.replace(hour=sh, minute=sm, second=0, microsecond=0)
    end = now.replace(hour=eh, minute=em, second=0, microsecond=0)
    if _still_done(db, st, tkey) and not force:
        _close()
        return {"message": "Today's DPR mail was already processed."}
    if now > end and not force:
        _close()
        return _no_dpr(db, st, cfg, today)
    if now < start and not force:
        return {"message": f"The mail check starts at {cfg.get('start')}."}
    if not force and not _watch_logged.get(tkey):
        _watch_logged[tkey] = True
        if not any(e["kind"] == "watch" for e in (kv.get(db, "intake_events", {}) or {}).get(tkey, [])):
            event(db, "watch", f"Started watching the inbox {settings.MAIL_USER} for the DPR mail "
                               f"({', '.join(cfg.get('senders') or [])}) until {cfg.get('end')}")
    if not force and time.time() - _last["at"] < CHECK_EVERY_SECONDS:
        return {"message": "Checked a moment ago."}
    _last["at"] = time.time()
    if not settings.MAIL_USER or not settings.MAIL_PASSWORD:
        raise RuntimeError("MAIL_USER / MAIL_PASSWORD are not set in applications\\DER\\backend\\.env - DER cannot read the mailbox.")
    senders = [str(x).strip().lower() for x in (cfg.get("senders") or []) if str(x).strip()]
    if not senders:
        return {"message": "No DPR sender e-mail in Settings."}
    sender = " / ".join(senders)
    if _still_done(db, st, tkey):
        return {"message": f"Today's DPR mail was already processed ('{st['done'][tkey].get('subject') or '(no subject)'}') and its "
                           "reports are waiting for approval or were sent. Mark them NOT OK (data or formatting issue) to read a new mail today."}

    found = None
    imap = _mailbox()
    for k in [k for k in list(_seen) + list(_watch_logged) if k != tkey]:   # keep only today's (no slow memory growth)
        _seen.pop(k, None); _watch_logged.pop(k, None)
    seen = _seen.setdefault(tkey, set())          # UIDs already looked at today (not a DPR mail) - never downloaded again
    if imap:
        uids = set()
        for snd in senders:
            stt, data = imap.uid("SEARCH", None, "FROM", f'"{snd}"', "SINCE", today.strftime("%d-%b-%Y"))
            if stt == "OK" and data and data[0]:
                uids |= set(data[0].split())
        for uid in sorted(uids - seen, key=int, reverse=True):                 # newest first, only new ones
            # 1. headers only (small) - most mails are decided here without downloading attachments
            stt, hd = imap.uid("FETCH", uid, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID FROM DATE SUBJECT X-NIBL-DER)])")
            if stt != "OK" or not hd or not isinstance(hd[0], tuple):
                continue
            h = email.message_from_bytes(hd[0][1])
            msg_id = (h.get("Message-ID") or f"uid-{uid.decode()}").strip()
            frm = parseaddr(h.get("From"))[1].lower()
            subject = _dec(h.get("Subject")).strip()
            try:                                                               # only mails written today count
                sent_day = email.utils.parsedate_to_datetime(h.get("Date")).astimezone(IST).date()
            except Exception:
                sent_day = today
            if (msg_id in st["ids"] or frm not in senders or sent_day != today or h.get("X-NIBL-DER")
                    or subject.startswith(("[RAW FILES]", "[APPROVAL]", "[DATA ISSUE]", "[FORMATTING ISSUE]", "[DER", "[TEST"))):
                seen.add(uid)                                                  # DER's own mails / older mails / other senders
                continue
            # 2. full mail (with the attachments)
            stt, md = imap.uid("FETCH", uid, "(BODY.PEEK[])")
            if stt != "OK" or not md or not isinstance(md[0], tuple):
                continue
            msg = email.message_from_bytes(md[0][1])
            folder = config.UPLOAD_DIR / "_mail" / f"{now:%Y-%m-%d_%H%M%S}_{uid.decode()}"
            files = _attachments(msg, folder)
            dpr, stop = _classify(files) if files else (None, None)
            if dpr and stop:
                found = (msg_id, subject or "(no subject)", frm, dpr, stop, h.get("Date"))
                break
            seen.add(uid)
            shutil.rmtree(folder, ignore_errors=True)                          # not a DPR mail: keep nothing
            log.info("Mail '%s' from %s has %s Excel attachment(s) but not both DPR and stop code report - skipped",
                     subject, frm, len(files))
            old_xls = [_dec(p.get_filename()) for p in msg.walk() if _dec(p.get_filename()).lower().endswith(".xls")]
            event(db, "skipped", f"Mail '{subject or '(no subject)'}' from {frm} has no DPR + stop code report pair "
                                 f"({len(files)} Excel file(s)) - ignored, still watching"
                                 + (f". Old Excel 97-2003 (.xls) file(s) {', '.join(old_xls)} cannot be read - save them as .xlsx" if old_xls else ""))
    if not found:
        if force or now.isoformat()[:16] != str(st["last"].get("at", ""))[:16]:     # saved once a minute, not every 5 s
            st["last"] = {"at": now.isoformat(), "result": f"no new mail from {sender} with both reports yet"}
            _save(db, st)
        return {"message": f"No NEW mail from {sender} with the DPR and the stop code report today. "
                           "A mail that was already read is not read twice - send the (corrected) files in a new mail or a reply."}

    msg_id, subject, frm, dpr, stop, sent = found
    event(db, "arrived", f"DPR mail arrived: '{subject}' from {frm}")
    event(db, "extract", f"Extracting attachments - DPR: {dpr.name} | Stop code report: {stop.name}")
    from app.services import reports
    st["ids"].append(msg_id)
    st["last"] = {"at": now.isoformat(), "result": f"processing '{subject}'"}
    _save(db, st)                                                    # never read the same mail twice
    user = SimpleNamespace(name=f"DPR mail ({frm})", email=frm)
    try:
        bad_date = reports.date_mismatch(readers.read_dpr(dpr), readers.read_stops(stop))
    except Exception:
        bad_date = ""
    if bad_date:                    # wrong pair: tell the sender, keep checking for a corrected mail today
        event(db, "datebad", f"{bad_date} Sender informed - watching the inbox again")
        rc = kv.recipients(db)
        to = list(dict.fromkeys([frm] + (rc.get("raw_files") or [])))
        mailer.send(to, [], f"[DER] DPR and stop code report are not for the same date - {today:%d-%b-%Y}",
                    "<html><body style='font-family:Arial;font-size:13px;color:#333'><div style='border:1px solid #D9DDE3;"
                    "border-left:6px solid #B42318;padding:12px 16px;max-width:640px'><div style='font-size:16px;font-weight:bold;color:#B42318'>"
                    f"Reports not generated - dates do not match</div><p>Mail <b>{subject}</b> from {frm}:</p><p>{bad_date}</p>"
                    f"<p>Please mail the DPR and the stop code report of the <b>same date</b> again to {settings.MAIL_USER} "
                    f"before {cfg.get('end')} - DER reads it automatically.</p><p>&ndash; DER (Employee &amp; Machine Efficiency)</p></div></body></html>",
                    [dpr, stop])
        st = _state(db)
        st["last"] = {"at": now.isoformat(), "result": f"'{subject}': {bad_date}"}
        _save(db, st)
        log.info("DPR mail '%s' not used: %s", subject, bad_date)
        return {"message": f"Mail '{subject}' not used: {bad_date} The sender was informed; DER keeps checking for a corrected mail."}
    try:
        _busy["on"] = True
        u = reports.new_upload(db, user, dpr.name, dpr.read_bytes(), stop.name, stop.read_bytes())
        event(db, "read", f"Read the DPR for {u.report_date:%d-%b-%Y}" + (" - " + u.note.replace("\n", " · ") if u.note else ""))
        event(db, "build", "Calculating Report 1 (operator-wise) and Report 2 (machine-wise)")
        res = reports.submit(db, u, user)
        rc = kv.recipients(db)
        event(db, "rawmail", f"[RAW FILES] mail sent to {', '.join(rc.get('raw_files') or rc['approver'])}")
        event(db, "approval", f"Both reports sent for approval to {', '.join(rc['approver'])} - waiting for the checklist")
    except Exception as exc:
        db.rollback()
        event(db, "failed", f"Could not process '{subject}': {getattr(exc, 'detail', None) or exc}")
        st = _state(db)
        st.setdefault("failed", {})[tkey] = f"'{subject}': {getattr(exc, 'detail', None) or exc}"
        st["last"] = {"at": now.isoformat(), "result": f"FAILED '{subject}': {getattr(exc, 'detail', None) or exc}"}
        _save(db, st)
        raise
    finally:
        _busy["on"] = False
    st = _state(db)
    st["done"][tkey] = {"at": now.isoformat(), "subject": subject, "upload_id": u.id, "report_date": u.report_date.isoformat()}
    st["last"] = {"at": now.isoformat(), "result": f"processed '{subject}' -> upload {u.id}"}
    _save(db, st)
    log.info("DPR mail '%s' from %s processed: upload %s, %s", subject, frm, u.id, res.get("message"))
    return {"message": f"Mail '{subject}' from {frm} processed: {res.get('message')}" + (f" Note: {u.note}" if u.note else "")}


def _no_dpr(db: Session, st: dict, cfg: dict, today: date) -> dict:
    tkey = today.isoformat()
    if tkey in st["no_dpr"]:
        return {"message": "The 'no DPR' mail was already sent today."}
    if not any(e["kind"] == "watch" for e in (kv.get(db, "intake_events", {}) or {}).get(tkey, [])):
        # DER was not running during today's check window (e.g. installed / updated after the end time):
        # nobody was watching, so no "No DPR" mail - it would be wrong.
        return {"message": "The mail check did not run today (DER started after the end time) - no 'No DPR' mail."}
    to = kv.recipients(db).get("no_dpr") or []
    sender = " or ".join(cfg.get("senders") or []) or "-"
    body = ("<html><body style='font-family:Arial;font-size:13px;color:#333'>"
            "<div style='border:1px solid #D9DDE3;border-left:6px solid #B42318;padding:12px 16px;max-width:640px'>"
            "<div style='font-size:16px;font-weight:bold;color:#B42318'>No DPR received today - reports not generated</div>"
            + (f"<p>A mail was received from <b>{sender}</b> today but could NOT be processed: <b>{st['failed'][tkey]}</b></p>"
               if tkey in st.get("failed", {}) else
               "<p>Today's DPR mail was received, but its reports were marked <b>NOT OK</b> and no corrected DPR mail arrived "
               f"before {cfg.get('end')}.</p>"
               if any(e["kind"] == "reopen" for e in (kv.get(db, "intake_events", {}) or {}).get(tkey, [])) else
               f"<p>No mail with the <b>DPR</b> and the <b>stop code report</b> was received from <b>{sender}</b> today "
               f"({today:%d-%b-%Y}) between {cfg.get('start')} and {cfg.get('end')}.</p>")
            + "<p>That is why the operator-wise and machine-wise productivity reports could not be generated today.</p>"
            + f"<p>To make them: mail both files to {settings.MAIL_USER} and press <b>Check mail now</b> in DER &rarr; Settings, "
            "or upload them in DER &rarr; DPR upload.</p><p>&ndash; DER (Employee &amp; Machine Efficiency)</p></div></body></html>")
    if to:
        rejected = any(e["kind"] == "reopen" for e in (kv.get(db, "intake_events", {}) or {}).get(tkey, []))
        mailer.send(to, [], f"[DER] {'No corrected DPR' if rejected else 'No DPR received'} today - {today:%d-%b-%Y} - reports not generated", body)
    st["no_dpr"].append(tkey)
    event(db, "no_dpr", f"{cfg.get('end')} passed - no DPR mail received. 'No DPR' mail sent to {', '.join(to) or 'nobody'}")
    st["last"] = {"at": _now().isoformat(), "result": "no DPR mail received today - 'no DPR' mail sent"}
    _save(db, st)
    log.info("No DPR mail today - 'no DPR' mail sent to %s", ", ".join(to) or "nobody (no recipients)")
    return {"message": "No DPR today - 'no DPR' mail sent."}


def job(db: Session) -> None:
    """Scheduler entry (every minute). Errors go to the error alert mail (at most once an hour)."""
    try:
        check(db)
    except Exception as exc:
        _close()
        log.exception("DPR mail check failed")
        alerts.alert("DPR mail check failed", exc, "DER could not read the DPR mail. It tries again every few minutes until the end of the window.")


def job_runner() -> None:
    from app.db import SessionLocal
    with SessionLocal() as db:
        job(db)
