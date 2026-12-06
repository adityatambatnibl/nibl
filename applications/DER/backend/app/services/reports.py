"""
DPR upload -> Employee IDs -> both reports -> approval (reply "ok" by mail OR the Approve button) -> HODs.
The calculation is the unchanged EMP AND MAC engine (app/../engine).
"""
from __future__ import annotations

import email
import imaplib
import logging
import re
import shutil
from datetime import date, datetime
from email.header import decode_header
from email.utils import parseaddr
from pathlib import Path

import pandas as pd
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.db import now
from app.models import Approval, OperatorHistory, Upload
from app.services import kv, mailer, workers
from app.settings import settings
from engine import calc, config, norms, readers, report_machine, report_operator

log = logging.getLogger("der.reports")
VIEW = ["row", "entry_no", "shift", "section", "machine_no", "machine_name", "item_no", "item_name", "op_no", "good", "ng",
        "run_min", "emp_id", "emp_name", "changed"]


# ── upload ────────────────────────────────────────────────────────────────
def _folder(u: Upload) -> Path:
    return config.UPLOAD_DIR / u.folder


def _parsed(u: Upload) -> tuple[pd.DataFrame, pd.DataFrame]:
    f = _folder(u)
    return pd.read_pickle(f / "dpr.pkl"), pd.read_pickle(f / "stops.pkl")


def new_upload(db: Session, user, dpr_name: str, dpr_bytes: bytes, stop_name: str, stop_bytes: bytes) -> Upload:
    folder = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    f = config.UPLOAD_DIR / folder
    f.mkdir(parents=True, exist_ok=True)
    dp, sp = f / Path(dpr_name).name, f / Path(stop_name).name
    dp.write_bytes(dpr_bytes); sp.write_bytes(stop_bytes)
    try:
        dpr = readers.read_dpr(dp); stops = readers.read_stops(sp)
    except Exception as exc:
        shutil.rmtree(f, ignore_errors=True)
        from app.services import alerts
        alerts.alert("Uploaded DPR / stop code file could not be read", exc,
                     f"Uploaded by {user.name} ({user.email}): {Path(dpr_name).name} + {Path(stop_name).name}. The uploader saw the message on screen.")
        raise HTTPException(400, f"Could not read the files: {exc}")
    dpr = dpr.reset_index(drop=True)
    dpr.insert(0, "row", range(1, len(dpr) + 1))
    dpr["orig_emp_id"], dpr["orig_emp_name"] = dpr.emp_id, dpr.emp_name
    dpr.to_pickle(f / "dpr.pkl"); stops.to_pickle(f / "stops.pkl")
    dates = sorted({str(x) for x in dpr["date"].dropna().unique()})
    u = Upload(by_email=user.email, by_name=user.name, report_date=readers.report_date(dpr, stops), folder=folder,
               dpr_file=dp.name, stop_file=sp.name, status="open", edits={}, undo=[],
               note=(f"The DPR contains {len(dates)} dates ({', '.join(dates)}); the report is made for the date with most entries."
                     if len(dates) > 1 else ""))
    db.add(u); db.commit()
    workers.remember_nav(db, dpr)
    return u


def current(db: Session, u: Upload) -> pd.DataFrame:
    dpr, _ = _parsed(u)
    for row, (eid, name) in (u.edits or {}).items():
        m = dpr["row"] == int(row)
        dpr.loc[m, "emp_id"], dpr.loc[m, "emp_name"] = eid, name
    return dpr


_sec_cache: dict = {}


def _sections() -> dict:
    p = config.NORMS_FILE
    key = (str(p), p.stat().st_mtime if p.exists() else 0)
    if key not in _sec_cache:
        _sec_cache.clear()
        try:
            _sec_cache[key] = norms.load(p)[1]
        except Exception:
            _sec_cache[key] = {}
    return _sec_cache[key]


def upload_view(db: Session, u: Upload) -> dict:
    d = current(db, u)
    _, stops = _parsed(u)
    sm = _sections()
    d["section"] = [sm.get(norms.mkey(m), wc) for m, wc in zip(d.machine_no, d.work_center)]
    d["changed"] = (d.emp_id != d.orig_emp_id).map({True: "Yes", False: ""})
    rows = []
    for r in d[VIEW].itertuples(index=False):
        rows.append([None if (isinstance(x, float) and pd.isna(x)) else (int(x) if isinstance(x, float) and x.is_integer() else
                     (x.item() if hasattr(x, "item") else (str(x) if hasattr(x, "isoformat") else x))) for x in r])
    return dict(id=u.id, status=u.status, report_date=u.report_date.isoformat() if u.report_date else None, at=u.at.isoformat(),
                by=u.by_name, dpr_file=u.dpr_file, stop_file=u.stop_file, note=u.note, columns=VIEW, rows=rows,
                kpi=dict(rows=len(d), without_id=int((d.emp_id == "").sum()), stops=len(stops), changed=int((d.changed == "Yes").sum())),
                undo=[x["what"] for x in (u.undo or [])][::-1],
                already_sent=bool(db.query(Approval).filter(Approval.report_date == u.report_date, Approval.status == "sent").first()))


def assign(db: Session, u: Upload, rows: list[int], emp_id: str | None, who: str) -> dict:
    if u.status != "open":
        raise HTTPException(400, "This upload was already submitted. Upload the files again to make a new version.")
    d = current(db, u)
    m = d["row"].isin(rows)
    if not m.any():
        raise HTTPException(400, "Tick at least one row.")
    before = {str(r.row): [r.emp_id, r.emp_name] for r in d[m].itertuples()}
    edits = dict(u.edits or {})
    if emp_id is None:                              # restore the NAV value
        for r in d[m].itertuples():
            edits.pop(str(r.row), None)
        what = f"restore original ID on {int(m.sum())} row(s)"
    else:
        opt = next((o for o in workers.employee_options(db) if o["id"] == emp_id), None)
        if not opt:
            raise HTTPException(400, "Unknown employee.")
        for r in d[m].itertuples():
            edits[str(r.row)] = [opt["id"], opt["name"]]
        what = f"{opt['id']} - {opt['name']} on row(s) {', '.join(map(str, sorted(rows)))}"
    u.undo = (u.undo or []) + [{"what": what, "before": before, "edits_before": u.edits or {}}]
    u.edits = edits
    db.commit()
    return {"message": ("Original Employee ID restored on " if emp_id is None else "Set ") + what}


def undo(db: Session, u: Upload) -> dict:
    if not u.undo:
        raise HTTPException(400, "Nothing to undo.")
    st = list(u.undo); last = st.pop()
    u.edits, u.undo = last["edits_before"], st
    db.commit()
    return {"message": f"Undone: {last['what']}"}


# ── reports ───────────────────────────────────────────────────────────────
def _history(db: Session, rd: date, daily: pd.DataFrame) -> pd.DataFrame:
    db.query(OperatorHistory).filter(OperatorHistory.day == rd).delete()
    for r in daily.itertuples():
        db.add(OperatorHistory(day=rd, emp_id=str(r.emp_id), earned_h=float(r.earned_h), count_h=float(r.count_h)))
    db.commit()
    h = pd.DataFrame([(x.day, x.emp_id, x.earned_h / x.count_h * 100 if x.count_h else None)
                      for x in db.query(OperatorHistory).filter(OperatorHistory.day <= rd)], columns=["day", "emp_id", "p"])
    return h.pivot_table(index="emp_id", columns="day", values="p", aggfunc="first") if len(h) else pd.DataFrame()


def _labeller(dpr: pd.DataFrame):
    names = norms.machine_names()
    nav = dpr[dpr.machine_name.astype(str).str.strip() != ""].groupby("machine_no").machine_name.agg(lambda x: x.mode().iloc[0])
    for m, nm in nav.items():
        names[norms.mkey(m)] = str(nm).strip()
    count = pd.Series([n.upper() for n in names.values()]).value_counts()

    def label(m):
        nm = names.get(norms.mkey(m))
        return str(m) if not nm else (f"{nm} ({m})" if count.get(nm.upper(), 0) > 1 else nm)
    return label


def build(db: Session, dpr: pd.DataFrame, stops: pd.DataFrame) -> dict:
    if not config.NORMS_FILE.exists():
        raise HTTPException(400, "The Final Norms file is missing - an admin must upload it under Settings.")
    rd = readers.report_date(dpr, stops)
    N, md = norms.load(config.NORMS_FILE)
    d, s = calc.prepare(dpr, stops, N, md, rd, _labeller(dpr))
    R1 = calc.operator_report(d, s, _history(db, rd, calc.daily_operator_productivity(d)))
    R2 = calc.machine_report(d, s)
    out = config.OUTPUT_DIR / rd.isoformat(); out.mkdir(parents=True, exist_ok=True)
    x1 = out / f"Report1_Operator_Productivity_till_{rd:%d-%m-%Y}.xlsx"
    x2 = out / f"Report2_Machine_Productivity_Downtime_till_{rd:%d-%m-%Y}.xlsx"
    locked = [n for n, ok in (("Report 1 all-days file", report_operator.build_excel(R1, rd, x1)),
                              ("Report 2 all-days file", report_machine.build_excel(R2, rd, x2))) if not ok]
    ds = rd.strftime("%d-%b-%Y")
    rc = kv.recipients(db)
    return dict(rd=rd, out=out, locked=locked, R1=R1, R2=R2, reports=[
        dict(kind="R1", subject=f"Report 1 – Operator-wise Productivity – {ds}", html=report_operator.build_html(R1, rd), xlsx=x1,
             to=rc["operator_to"], cc=rc["operator_cc"], summary={"plant_productivity": round(float(R1["plant"]), 1) if pd.notna(R1["plant"]) else None}),
        dict(kind="R2", subject=f"Report 2 – Machine-wise Productivity with Downtime – {ds}", html=report_machine.build_html(R2, rd), xlsx=x2,
             to=rc["machine_to"], cc=rc["machine_cc"], summary={"plant_utilisation": round(float(R2["plant_util"]), 1) if pd.notna(R2["plant_util"]) else None}),
    ])


def _banner(ref, to, cc) -> str:
    link = f"{settings.APP_BASE_URL.rstrip('/')}/reports"
    return (f"<div style='font-family:Arial;border:2px solid #C1081A;border-radius:10px;padding:10px 14px;margin-bottom:14px;background:#FFF5F5'>"
            f"<b style='color:#C1081A'>APPROVAL NEEDED</b> – reply <b>ok</b> to this mail, or press <b>Approve &amp; send</b> in DER "
            f"(<a href='{link}'>{link}</a>), to send this report to:<br>To: {', '.join(to) or '-'}<br>Cc: {', '.join(cc) or '-'}<br>"
            f"<span style='font-size:11px;color:#666'>Reference {ref}. Any other reply is ignored; upload again in DER to correct and resend.</span></div>")


def submit(db: Session, u: Upload, user) -> dict:
    if u.status != "open":
        raise HTTPException(400, "This upload was already submitted.")
    if not config.NORMS_FILE.exists():
        raise HTTPException(400, "There is no Final Norms file yet - ask the DER admin to upload it in Settings, then submit again.")
    d = current(db, u)
    _, stops = _parsed(u)
    changed = d[d.emp_id != d.orig_emp_id]
    note = ""
    if len(changed):
        note = (f"<p>Employee IDs set in DER by {user.name}:</p>" + changed[["entry_no", "shift", "machine_no", "item_no", "orig_emp_id", "emp_id", "emp_name"]]
                .rename(columns={"entry_no": "Entry No.", "shift": "Shift", "machine_no": "Machine", "item_no": "Part No.", "orig_emp_id": "Was",
                                 "emp_id": "Now ID", "emp_name": "Now Name"}).to_html(index=False, border=1))
        changed.drop(columns=["row"]).to_excel(_folder(u) / "employee_changes.xlsx", index=False)
    # Build first: if the reports cannot be made, nothing is mailed and the upload stays open.
    B = build(db, d.drop(columns=["row", "orig_emp_id", "orig_emp_name"]), stops)
    rc = kv.recipients(db)
    raw = (f"<html><body style='font-family:Arial'><p>Raw DPR and stop code report for <b>{u.report_date:%d-%b-%Y}</b> as uploaded in DER by "
           f"{u.by_name} ({u.at.astimezone():%d-%b-%Y %H:%M}).</p>{note}<p>– DER (Employee &amp; Machine Efficiency)</p></body></html>")
    mailer.send(rc["approver"], [], f"[RAW FILES] DPR + Stop code report – {u.report_date:%d-%b-%Y}", raw,
                [_folder(u) / u.dpr_file, _folder(u) / u.stop_file])
    refs = []
    for rp in B["reports"]:
        ref = f"{rp['kind']}-{B['rd']:%Y%m%d}-{datetime.now():%H%M%S}"
        final_html = B["out"] / f"final_{ref}.html"; final_html.write_text(rp["html"], encoding="utf-8")
        db.query(Approval).filter(Approval.kind == rp["kind"], Approval.report_date == B["rd"], Approval.status == "pending") \
            .update({Approval.status: "replaced"})
        mailer.send(rc["approver"], [], f"[APPROVAL] {rp['subject']} [{ref}]",
                    rp["html"].replace("<body>", "<body>" + _banner(ref, rp["to"], rp["cc"]), 1), [rp["xlsx"]], B["out"])
        db.add(Approval(ref=ref, kind=rp["kind"], report_date=B["rd"], subject=rp["subject"], html_path=config.to_rel(final_html),
                        xlsx_path=config.to_rel(rp["xlsx"]), to_list=rp["to"], cc_list=rp["cc"], status="pending", requested_by=user.email,
                        upload_id=u.id, summary=rp["summary"]))
        refs.append(ref)
    u.status, u.submitted_at = "submitted", now()
    db.commit()
    if B["locked"]:
        mailer.send(rc["admin"], [], "[DER] All-days Excel file was open – not updated",
                    "<p>Open in Excel while the report was made: " + ", ".join(B["locked"]) + ". The mailed copy has all days; it catches up with the next report.</p>")
    return {"message": f"Reports for {B['rd']:%d-%b-%Y} sent for approval to {', '.join(rc['approver'])}.", "refs": refs}


def send_approved(db: Session, a: Approval, by: str, via: str) -> None:
    html = config.from_db(a.html_path).read_text(encoding="utf-8")
    mailer.send(a.to_list, a.cc_list, a.subject, html, [config.from_db(a.xlsx_path)])
    a.status, a.decided_by, a.decided_at, a.decided_via = "sent", by, now(), via
    db.commit()
    log.info("Approved (%s) and sent: %s", via, a.ref)


def approve(db: Session, ref: str, user) -> dict:
    a = db.get(Approval, ref)
    if not a or a.status != "pending":
        raise HTTPException(400, "This report is not waiting for approval (already sent or replaced by a newer version).")
    send_approved(db, a, user.email, "button")
    return {"message": f"{a.subject} sent to {', '.join(a.to_list + a.cc_list)}."}


def _dec(v) -> str:
    return "".join(p.decode(e or "utf-8", errors="replace") if isinstance(p, bytes) else p for p, e in decode_header(v or ""))


def _reply_text(msg) -> str:
    part = next((x for x in msg.walk() if x.get_content_type() == "text/plain" and x.get_content_disposition() != "attachment"), None) \
        or next((x for x in msg.walk() if x.get_content_type() == "text/html"), None)
    if part is None:
        return ""
    t = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", errors="replace")
    if part.get_content_type() == "text/html":
        t = re.sub(r"<[^>]+>", "\n", t)
    lines = []
    for line in t.splitlines():
        if line.strip().startswith(">") or re.match(r"^\s*On .+wrote:\s*$", line) or line.strip().startswith("-----Original"):
            break
        lines.append(line)
    return " ".join(" ".join(lines).split())


def check_mail_approvals(db: Session) -> int:
    """Reply "ok" from an approver to an [APPROVAL] mail -> send that report (checked every minute while something waits)."""
    waiting = db.query(Approval).filter(Approval.status == "pending").all()
    if not waiting or not settings.MAIL_USER or settings.DRY_RUN:
        return 0
    words = [w.strip() for w in settings.APPROVAL_WORDS.split(",")]
    approvers = [x.lower() for x in kv.recipients(db)["approver"]]
    sent = 0
    with imaplib.IMAP4_SSL(settings.IMAP_HOST) as imap:
        imap.login(settings.MAIL_USER, settings.MAIL_PASSWORD.replace(" ", ""))
        for a in waiting:
            since = a.requested_at.astimezone().strftime("%d-%b-%Y")
            hit = None
            for box in ("INBOX", '"[Gmail]/All Mail"'):
                if imap.select(box, readonly=True)[0] != "OK":
                    continue
                st, data = imap.search(None, "SUBJECT", f'"{a.ref}"', "SINCE", since)
                for mid in (data[0].split() if st == "OK" else []):
                    st, md = imap.fetch(mid, "(RFC822)")
                    msg = email.message_from_bytes(md[0][1])
                    frm = parseaddr(msg.get("From"))[1].lower()
                    first = re.sub(r"[^a-z]", "", (_reply_text(msg).split() or [""])[0].lower())
                    if frm in approvers and _dec(msg.get("Subject")).lower().lstrip().startswith(("re:", "re ")) and first in words:
                        hit = frm; break
                if hit:
                    break
            if hit:
                send_approved(db, a, hit, "mail"); sent += 1
    return sent


def approvals(db: Session, limit: int = 200) -> list[dict]:
    return [dict(ref=a.ref, kind=a.kind, report_date=a.report_date.isoformat(), subject=a.subject, status=a.status,
                 to=a.to_list, cc=a.cc_list, requested_at=a.requested_at.isoformat(), requested_by=a.requested_by,
                 decided_by=a.decided_by, decided_at=a.decided_at.isoformat() if a.decided_at else None, decided_via=a.decided_via,
                 summary=a.summary, xlsx=Path(a.xlsx_path).name)
            for a in db.query(Approval).order_by(Approval.requested_at.desc()).limit(limit)]
