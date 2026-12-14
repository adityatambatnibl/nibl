"""
DPR upload -> Employee IDs -> both reports -> approval (reply "ok" by mail OR the Approve button) -> HODs.
The calculation is the unchanged EMP AND MAC engine (app/../engine).
"""
from __future__ import annotations

import hashlib
import hmac
import html as _h
import logging
import shutil
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.db import now
from app.models import Approval, OperatorHistory, Upload
from app.services import kv, mailer, remarks, workers
from app.settings import settings
from engine import calc, config, norms, readers, report_machine, report_operator

log = logging.getLogger("der.reports")
VIEW = ["row", "entry_no", "shift", "section", "machine_no", "machine_name", "item_no", "item_name", "op_no", "good", "ng",
        "run_min", "emp_id", "emp_name", "remark", "changed"]


# ── upload ────────────────────────────────────────────────────────────────
def _folder(u: Upload) -> Path:
    return config.UPLOAD_DIR / u.folder


def _parsed(u: Upload) -> tuple[pd.DataFrame, pd.DataFrame]:
    f = _folder(u)
    return pd.read_pickle(f / "dpr.pkl"), pd.read_pickle(f / "stops.pkl")


def new_upload(db: Session, user, dpr_name: str, dpr_bytes: bytes, stop_name: str, stop_bytes: bytes) -> Upload:
    folder = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    n = 1
    while (config.UPLOAD_DIR / folder).exists():                 # two uploads in the same second never share a folder
        n += 1; folder = datetime.now().strftime("%Y-%m-%d_%H%M%S") + f"_{n}"
    f = config.UPLOAD_DIR / folder
    f.mkdir(parents=True, exist_ok=True)
    dp, sp = f / Path(dpr_name).name, f / Path(stop_name).name
    dp.write_bytes(dpr_bytes); sp.write_bytes(stop_bytes)
    try:
        dpr = readers.read_dpr(dp); stops = readers.read_stops(sp)
        has_remarks = bool(dpr.attrs.get("remark_column"))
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
    rd = readers.report_date(dpr, stops)
    notes = []
    if len(dates) > 1:
        notes.append(f"The DPR contains {len(dates)} dates ({', '.join(dates)}); the report is made for the date with most entries.")
    linked = stops[(stops["date"] == rd) | stops.cap.isin(dpr.loc[dpr["date"] == rd, "entry_no"])]
    if not len(linked):
        sd = sorted({x.strftime("%d-%b-%Y") for x in stops["date"].dropna().unique()})
        notes.append(f"The stop code report has NO stop lines for {rd:%d-%b-%Y}"
                     + (f" (it is for {', '.join(sd)})" if sd else " (it is empty)")
                     + " - downtime will show 0 and utilisation 100%. Check that you uploaded the right stop code file.")
    age = (date.today() - rd).days
    if age > 3:
        notes.append(f"The DPR is for {rd:%d-%b-%Y} - {age} days old. Check that this is the right DPR.")
    elif age < 0:
        notes.append(f"The DPR date {rd:%d-%b-%Y} is in the future. Check the Posting Date in the DPR.")
    sent = db.query(Approval).filter(Approval.report_date == rd, Approval.status == "sent").first()
    if sent:
        notes.append(f"Reports for {rd:%d-%b-%Y} were ALREADY SENT{f" ({sent.decided_at:%d-%b-%Y %H:%M})" if sent.decided_at else ""} - approving again sends them a second time.")
    if not has_remarks:
        notes.append("The DPR has no 'Remarks' column - casual / contract Worker IDs were not read from it.")
    edits, unmatched = remark_edits(db, dpr)
    if edits:
        notes.append(f"{len(edits)} row(s) got the Worker ID from the remark column of the DPR.")
    if unmatched:
        notes.append(f"{len(unmatched)} remark(s) do not match any worker in the Worker master: "
                     + ", ".join(sorted({r for _, r in unmatched})) + " - those rows keep the NAV Employee ID.")
    u = Upload(by_email=user.email, by_name=user.name, report_date=rd, folder=folder,
               dpr_file=dp.name, stop_file=sp.name, status="open", edits=edits, undo=[], note="\n".join(notes))
    db.add(u); db.commit()
    workers.remember_nav(db, dpr)
    return u


def date_mismatch(dpr: pd.DataFrame, stops: pd.DataFrame) -> str:
    """'' when the stop code report belongs to the DPR's date; otherwise the message. An empty stop report is allowed
    (a day without stops); a stop report that only has OTHER dates is not."""
    if not len(stops):
        return ""
    rd = readers.report_date(dpr, stops)
    linked = stops[(stops["date"] == rd) | stops.cap.isin(dpr.loc[dpr["date"] == rd, "entry_no"])]
    if len(linked):
        return ""
    sd = sorted({x.strftime("%d-%b-%Y") for x in stops["date"].dropna().unique()})
    return (f"The DPR is for {rd:%d-%b-%Y} but the stop code report is for {', '.join(sd)}. "
            "Both must be for the same date - please send / upload the stop code report of the DPR date.")


def remark_edits(db: Session, dpr: pd.DataFrame) -> tuple[dict, list]:
    """Rows whose 'remarks' cell holds a casual / contract Worker ID (cv1, CV0001 ...) -> that worker.
    Returns (edits {row: [worker_id, name]}, unmatched [(row, remark)])."""
    if "remark" not in dpr.columns:
        return {}, []
    idx = remarks.worker_index(db)
    edits, unmatched = {}, []
    for r in dpr[dpr["remark"].fillna("") != ""].itertuples():
        m = remarks.match(idx, r.remark)
        if m:
            edits[str(r.row)] = [m[0], m[1]]
        else:
            unmatched.append((int(r.row), str(r.remark)))
    return edits, unmatched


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
    if "remark" not in d.columns:          # uploads made before the remark column existed
        d["remark"] = ""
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


CHOICES = {
    "ok": ("Report is OK", "send it to the report recipients", "#1E7B3A"),
    "data": ("Report is NOT OK - issue in the DATA", "write the reason; it goes to the DPR filler", "#B42318"),
    "format": ("Report is NOT OK - issue in the FORMATTING", "write the reason; it goes to the developer", "#8A5A00"),
}


def review_token(ref: str) -> str:
    """Secret per report, so the links in the approval mail work without signing in (and cannot be guessed)."""
    return hmac.new(settings.PORTAL_JWT_SECRET.encode(), f"der-review:{ref}".encode(), hashlib.sha256).hexdigest()[:40]


def review_url(ref: str, choice: str = "") -> str:
    base = settings.APP_BASE_URL.rstrip("/")
    return f"{base}/api/review/{ref}?t={review_token(ref)}" + (f"&c={choice}" if choice else "")


def _checklist(ref, to, cc) -> str:
    """Approval checklist at the top of the [APPROVAL] mail: three choices; each opens a small DER page with the
    reason box (mail programs cannot run forms, so the reason is typed on that page)."""
    rows = "".join(
        f"<tr><td style='padding:5px 0'><a href='{review_url(ref, k)}' style='display:block;text-decoration:none;border:1px solid {c};"
        f"border-left:6px solid {c};border-radius:6px;padding:9px 12px;color:#222;font-family:Arial;font-size:13px'>"
        f"<span style='display:inline-block;width:16px;height:16px;border:2px solid {c};border-radius:3px;vertical-align:middle;margin-right:8px'></span>"
        f"<b style='color:{c}'>{n}.&nbsp; {t}</b> &nbsp;&ndash;&nbsp; {h}</a></td></tr>"
        for n, (k, (t, h, c)) in enumerate(CHOICES.items(), 1))
    return (f"<div style='font-family:Arial;border:2px solid #C1081A;border-radius:10px;padding:12px 16px;margin-bottom:16px;background:#FFF8F8'>"
            f"<div style='font-size:15px;font-weight:bold;color:#C1081A;margin-bottom:4px'>APPROVAL CHECKLIST &ndash; click one</div>"
            f"<div style='font-size:12px;color:#555;margin-bottom:6px'>If OK, this report goes to &nbsp;To: {', '.join(to) or '-'} &nbsp;|&nbsp; Cc: {', '.join(cc) or '-'}"
            f" &nbsp;(the recipients in DER Settings at the moment you click OK)</div>"
            f"<table width='100%' cellpadding='0' cellspacing='0'>{rows}</table>"
            f"<div style='font-size:12px;color:#555;margin-top:8px'><b>Reason:</b> for choice 2 or 3 the page that opens asks for the reason "
            f"(one line is enough) before anything is sent.</div>"
            f"<div style='font-size:11px;color:#888;margin-top:6px'>Reference {ref}. You can also decide in DER &rarr; Reports.</div></div>")


def _notes_box(note: str) -> str:
    """'Points to check' (multiple dates, empty stop file, old DPR, already sent, remarks ...) - shown at the top of the
    [RAW FILES] and [APPROVAL] mails so the approver sees them even when the DPR came by mail."""
    if not (note or "").strip():
        return ""
    items = [x.strip() for x in note.split("\n") if x.strip()]
    return ("<div style='font-family:Arial;font-size:13px;border:1px solid #F3D38A;border-left:6px solid #B7791F;background:#FFF9EC;"
            "border-radius:8px;padding:10px 14px;margin-bottom:14px'><b style='color:#8A5A00'>Points to check before approving</b><ul style='margin:6px 0 0 18px;padding:0'>"
            + "".join(f"<li>{_h.escape(x)}</li>" for x in items) + "</ul></div>")


def submit(db: Session, u: Upload, user) -> dict:
    if u.status != "open":
        raise HTTPException(400, "This upload was already submitted.")
    if not config.NORMS_FILE.exists():
        raise HTTPException(400, "There is no Final Norms file yet - ask the DER admin to upload it in Settings, then submit again.")
    d = current(db, u)
    _, stops = _parsed(u)
    bad_date = date_mismatch(d, stops)
    if bad_date:
        raise HTTPException(400, bad_date)
    changed = d[d.emp_id != d.orig_emp_id]
    note = ""
    if len(changed):
        note = (f"<p>Employee IDs changed (remark column of the DPR / set in DER by {user.name}):</p>" + changed[["entry_no", "shift", "machine_no", "item_no", "orig_emp_id", "emp_id", "emp_name"]]
                .rename(columns={"entry_no": "Entry No.", "shift": "Shift", "machine_no": "Machine", "item_no": "Part No.", "orig_emp_id": "Was",
                                 "emp_id": "Now ID", "emp_name": "Now Name"}).to_html(index=False, border=1))
        changed.drop(columns=["row"]).to_excel(_folder(u) / "employee_changes.xlsx", index=False)
    if "remark" in d.columns:
        idx = remarks.worker_index(db)
        bad = d[(d["remark"].fillna("") != "") & d["remark"].map(lambda x: remarks.match(idx, x) is None)]
        if len(bad):
            note += ("<p style='color:#B42318'><b>Remark IDs NOT found in the Worker master</b> (these rows keep the NAV Employee ID - "
                     "please check the ID or add the worker in DER &rarr; Worker master):</p>"
                     + bad[["entry_no", "shift", "machine_no", "item_no", "emp_id", "emp_name", "remark"]]
                     .rename(columns={"entry_no": "Entry No.", "shift": "Shift", "machine_no": "Machine", "item_no": "Part No.",
                                      "emp_id": "NAV Employee ID", "emp_name": "NAV Name", "remark": "Remark (not found)"}).to_html(index=False, border=1))
    # Build first: if the reports cannot be made, nothing is mailed and the upload stays open.
    B = build(db, d.drop(columns=["row", "orig_emp_id", "orig_emp_name", "remark"], errors="ignore"), stops)
    rc = kv.recipients(db)
    check = _notes_box(u.note)
    raw = (f"<html><body style='font-family:Arial'><p>Raw DPR and stop code report for <b>{u.report_date:%d-%b-%Y}</b> as uploaded in DER by "
           f"{u.by_name} ({u.at.astimezone():%d-%b-%Y %H:%M}).</p>{check}{note}<p>– DER (Employee &amp; Machine Efficiency)</p></body></html>")
    mailer.send(rc.get("raw_files") or rc["approver"], [], f"[RAW FILES] DPR + Stop code report – {u.report_date:%d-%b-%Y}", raw,
                [_folder(u) / u.dpr_file, _folder(u) / u.stop_file])
    refs = []
    for rp in B["reports"]:
        ref = f"{rp['kind']}-{B['rd']:%Y%m%d}-{datetime.now():%H%M%S}"
        if db.get(Approval, ref):                                  # two submits in the same second
            ref += f"-{u.id}"
        final_html = B["out"] / f"final_{ref}.html"; final_html.write_text(rp["html"], encoding="utf-8")
        db.query(Approval).filter(Approval.kind == rp["kind"], Approval.report_date == B["rd"], Approval.status == "pending") \
            .update({Approval.status: "replaced"})
        mailer.send(rc["approver"], [], f"[APPROVAL] {rp['subject']} [{ref}]",
                    rp["html"].replace("<body>", "<body>" + _checklist(ref, rp["to"], rp["cc"]) + check, 1), [rp["xlsx"]], B["out"])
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
    # The recipients are taken from Settings at the moment of approval (not from when the report was made),
    # so a person added in Settings while the report waited for approval also gets it.
    rc = kv.recipients(db)
    to, cc = (rc["operator_to"], rc["operator_cc"]) if a.kind == "R1" else (rc["machine_to"], rc["machine_cc"])
    if not to:
        raise HTTPException(400, "No 'To' recipient for this report - add one in DER -> Settings -> Mail recipients.")
    a.to_list, a.cc_list = list(to), [x for x in cc if x not in to]
    html = config.from_db(a.html_path).read_text(encoding="utf-8")
    mailer.send(a.to_list, a.cc_list, a.subject, html, [config.from_db(a.xlsx_path)])
    a.status, a.decided_by, a.decided_at, a.decided_via = "sent", by, now(), via
    db.commit()
    log.info("Approved (%s) and sent: %s", via, a.ref)


def _issue_mail(a: Approval, title: str, reason: str, by: str, extra: str) -> str:
    return (f"<html><body style='font-family:Arial;font-size:13px;color:#333'>"
            f"<div style='border:1px solid #D9DDE3;border-left:6px solid #B42318;padding:12px 16px;max-width:680px'>"
            f"<div style='font-size:16px;font-weight:bold;color:#B42318'>{_h.escape(title)}</div>"
            f"<p><b>Report:</b> {_h.escape(a.subject)}<br><b>Report date:</b> {a.report_date:%d-%b-%Y}<br><b>Reference:</b> {a.ref}<br>"
            f"<b>Marked by:</b> {_h.escape(by)} on {datetime.now():%d-%b-%Y %H:%M}</p>"
            f"<p style='background:#FFF4F2;border:1px solid #F1C4BE;padding:10px 12px'><b>Reason:</b> {_h.escape(reason)}</p>"
            f"<p>{extra}</p><p>The report was NOT sent to the HODs. The report as made is attached.</p>"
            f"<p>&ndash; DER (Employee &amp; Machine Efficiency)</p></div></body></html>")


def decide(db: Session, ref: str, choice: str, reason: str, by: str, via: str) -> dict:
    """One approval decision: ok -> report to its recipients; data -> DPR filler; format -> developer."""
    a = db.get(Approval, ref)
    if not a:
        raise HTTPException(404, "Report not found.")
    if a.status != "pending":
        raise HTTPException(400, "This report was already decided or replaced by a newer version.")
    if choice not in CHOICES:
        raise HTTPException(400, "Choose 1, 2 or 3.")
    reason = (reason or "").strip()
    if choice == "ok":
        send_approved(db, a, by, via)
        from app.services import intake as _intake
        _intake.event(db, "decision", f"{'Report 1' if a.kind == 'R1' else 'Report 2'} approved (OK) - sent to {', '.join(a.to_list + a.cc_list)}")
        return {"message": f"{a.subject} sent to {', '.join(a.to_list + a.cc_list)}."}
    if len(reason) < 3:
        raise HTTPException(400, "Please write the reason.")
    rc = kv.recipients(db)
    files = [config.from_db(a.xlsx_path)]
    if choice == "data":
        up = db.get(Upload, a.upload_id) if a.upload_id else None
        to = list(dict.fromkeys(rc["dpr_filler"] + ([up.by_email] if up and up.by_email else [])))
        cfg = kv.intake(db)
        extra = ("Please correct the data (NAV entries / Worker IDs in the remark column) and <b>mail the corrected DPR and stop code "
                 f"report again to {settings.MAIL_USER}</b> today before {cfg.get('end')} - DER reads it again automatically. "
                 "Or upload both files in DER &rarr; DPR upload and submit. A new approval mail is made automatically.")
        subject, status = f"[DATA ISSUE] {a.subject}", "data_issue"
        title = "Report NOT approved - issue in the DATA"
    else:
        to = rc["developer"]
        extra = "Please correct the report formatting in DER. The HTML report is attached as well, to see the problem."
        subject, status = f"[FORMATTING ISSUE] {a.subject}", "format_issue"
        title = "Report NOT approved - issue in the FORMATTING"
        files.append(config.from_db(a.html_path))
    if not to:
        raise HTTPException(400, "No recipient set for this case - add one in DER -> Settings -> Mail recipients.")
    mailer.send(to, [], subject, _issue_mail(a, title, reason, by, extra), [f for f in files if Path(f).exists()])
    a.status, a.decided_by, a.decided_at, a.decided_via, a.reason = status, by, now(), via, reason
    db.commit()
    from app.services import intake as _intake
    _intake.event(db, "decision", f"{'Report 1' if a.kind == 'R1' else 'Report 2'} NOT OK - "
                  f"{'data issue' if status == 'data_issue' else 'formatting issue'} ({reason}) - mail sent to {', '.join(to)}")
    if status == "data_issue":
        from app.services import intake
        intake.reopen_today(db)
    log.info("Approval %s: %s by %s (%s) - %s", a.ref, status, by, via, reason)
    return {"message": f"Marked as '{CHOICES[choice][0]}'. Mail sent to {', '.join(to)}."}


def approve(db: Session, ref: str, user) -> dict:
    return decide(db, ref, "ok", "", user.email, "button")


def approvals(db: Session, limit: int = 200) -> list[dict]:
    return [dict(ref=a.ref, kind=a.kind, report_date=a.report_date.isoformat(), subject=a.subject, status=a.status,
                 to=a.to_list, cc=a.cc_list, requested_at=a.requested_at.isoformat(), requested_by=a.requested_by,
                 decided_by=a.decided_by, decided_at=a.decided_at.isoformat() if a.decided_at else None, decided_via=a.decided_via,
                 summary=a.summary, xlsx=Path(a.xlsx_path).name, reason=a.reason or "")
            for a in db.query(Approval).order_by(Approval.requested_at.desc()).limit(limit)]
