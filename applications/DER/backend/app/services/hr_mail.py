"""Daily HR mail (default 09:30): what changed YESTERDAY in the worker master. Attachment only when workers were added."""
from __future__ import annotations

import html
import logging
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.services import kv, mailer, workers
from app.settings import settings
from engine import config

log = logging.getLogger("der.hrmail")
RED, DARK, GREY = "#C8102E", "#333333", "#6B6B6B"


def _e(x):
    return html.escape("" if x is None else str(x))


BORDER = "#D9DDE3"
BADGE = {"Added": ("#E6F4EA", "#1E6B3A"), "Deleted": ("#FDE8E8", "#B42318"), "Updated": ("#E8EFFA", "#2F5D9E"),
         "Renamed": ("#FFF4D6", "#8A5A00"), "Merged": ("#FFF4D6", "#8A5A00")}


def _cell(col, val):
    """Action column = small coloured label; everything else plain text."""
    if col == "Action" and val in BADGE:
        bg, fg = BADGE[val]
        return (f'<span style="display:inline-block;background:{bg};color:{fg};border:1px solid {fg}33;border-radius:10px;'
                f'padding:2px 9px;font-size:11.5px;font-weight:bold">{_e(val)}</span>')
    return _e(val)


def _table(cols, rows, widths=None):
    # Every cell has its own border (Outlook / Gmail ignore table radius + overflow), one header colour for all columns.
    # A style attribute must stay valid CSS: Gmail drops the WHOLE attribute if one declaration is broken.
    def w(i):
        return f"width:{widths[i]};" if widths and widths[i] else ""
    th = "".join(f'<th align="left" style="{w(i)}background:{RED};color:#FFFFFF;font-size:12px;font-weight:bold;text-align:left;'
                 f'padding:9px 10px;border:1px solid #A50D26;white-space:nowrap">{_e(c)}</th>' for i, c in enumerate(cols))
    body = []
    for i, r in enumerate(rows):
        bg = r.get("_bg") or ("#FFFFFF" if i % 2 == 0 else "#F7F8FA")
        body.append("<tr>" + "".join(
            f'<td style="background:{bg};font-size:12.5px;color:{DARK};padding:8px 10px;border:1px solid {BORDER};vertical-align:top;'
            f'{"font-weight:bold;" if j == 0 else ""}">{_cell(c, r.get(c, ""))}</td>' for j, c in enumerate(cols)) + "</tr>")
    return (f'<table width="100%" cellpadding="0" cellspacing="0" border="0" style="border-collapse:collapse;border:1px solid {BORDER}">'
            f'<tr>{th}</tr>{"".join(body)}</table>')


def _section(icon, title, inner, foot=""):
    f = (f'<tr><td style="background:#FAFAFA;color:{DARK};font-size:12.5px;font-weight:bold;text-align:right;padding:9px 14px;'
         f'border-top:1px solid {BORDER}">{foot}</td></tr>') if foot else ""
    return (f'<table width="100%" cellpadding="0" cellspacing="0" border="0" style="border-collapse:collapse;border:1px solid {BORDER};'
            f'background:#FFFFFF;margin:0 0 18px">'
            f'<tr><td style="background:#F4F5F7;border-bottom:1px solid {BORDER};border-left:4px solid {RED};padding:11px 14px;'
            f'font-size:14.5px;font-weight:bold;color:{DARK}">{_e(title)}</td></tr>'
            f'<tr><td style="padding:14px">{inner}</td></tr>{f}</table>')


def _empty(text):
    return (f'<div style="background:#F7F7F7;border:1px dashed #D0D0D0;border-radius:8px;padding:14px;text-align:center;'
            f'color:{GREY};font-size:13px">{_e(text)}</div>')


def _kpis(items):
    cells = "".join(
        f'<td valign="top" style="width:25%;padding:0 5px;vertical-align:top"><table width="100%" cellpadding="0" cellspacing="0" border="0" style="border-collapse:collapse;'
        f'border:1px solid {BORDER};border-top:3px solid {c};background:#FFFFFF"><tr><td align="center" valign="middle" style="padding:12px 8px;height:62px">'
        f'<div style="font-size:24px;font-weight:bold;color:{c}">{_e(v)}</div>'
        f'<div style="font-size:10.5px;color:{GREY};text-transform:uppercase;letter-spacing:.5px;margin-top:3px">{_e(l)}</div>'
        f'</td></tr></table></td>'
        for l, v, c in items)
    return f'<table width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 18px"><tr>{cells}</tr></table>'


def build(db: Session, day: date):
    DS = day.strftime("%d-%b-%Y")
    allw = workers.list_workers(db)
    new = [w for w in allw if w["added_on"] and datetime.fromisoformat(w["added_on"]).astimezone().date() == day]
    lg = workers.change_log(db, day)[::-1]
    flagged = [w for w in new if w["shared_aadhaar"]]
    k = _kpis([("New workers added", len(new), RED), ("Changes logged", len(lg), "#2F5D9E"),
               ("Total workers now", len(allw), "#3F4A5A"), ("Aadhaar flagged", len(flagged), "#C55A11")])
    new_rows = [{"Worker ID": w["worker_id"], "Name": w["name"], "Contractor": w["contractor"], "Department": w["section"],
                 "Aadhaar No": w["aadhaar"], "Added by": w["added_by"], "Remark": w["remark_full"],
                 "_bg": "#FCE4D6" if w["shared_aadhaar"] else None} for w in new]
    sec_new = _section("👷", f"New casual / contract workers added – {DS}",
                       _table(["Worker ID", "Name", "Contractor", "Department", "Aadhaar No", "Added by", "Remark"], new_rows)
                       if new_rows else _empty(f"No casual worker added on {DS}."),
                       (f"New workers added = {len(new)}" + (f" &nbsp;|&nbsp; Same Aadhaar No flagged = {len(flagged)}" if flagged else ""))
                       if new_rows else "")
    log_rows = [{"Time": datetime.fromisoformat(r["at"]).astimezone().strftime("%H:%M"), "By": r["who"], "Area": r["area"],
                 "Action": r["action"], "ID / Name": r["rec_id"]} for r in lg]
    counts = {}
    for r in lg:
        counts[r["action"]] = counts.get(r["action"], 0) + 1
    sec_log = _section("📝", f"All changes in the master – {DS}",
                       _table(["Time", "By", "Area", "Action", "ID / Name"], log_rows,
                              ["60px", "", "130px", "80px", "120px"]) if log_rows else _empty(f"No changes on {DS}."),
                       " &nbsp;|&nbsp; ".join(f"{a} = {n}" for a, n in counts.items()) if log_rows else "")
    attach = workers.export_excel(db, new_on=day) if new else None
    note = (f'<div style="background:#F4F4F4;border-left:4px solid {RED};border-radius:6px;padding:10px 14px;margin:0 0 18px;'
            f'font-size:12px;color:{GREY};line-height:1.5"><b style="color:{DARK}">Note:</b> This mail is generated automatically every day '
            f'by a scheduled task of the AI automation (DER – Worker master). It lists what was added, changed or deleted '
            f'on {DS}. Please do not reply to this mail; for any data issue contact the AI Engineer – Production.</div>')
    att_line = (f'<p style="font-size:12.5px;color:{DARK};margin:0 0 6px">The attached Excel has the full worker list – '
                f'<span style="background:#E2EFDA;padding:1px 6px;border-radius:4px">green</span> = added on {DS}, '
                f'<span style="background:#FCE4D6;padding:1px 6px;border-radius:4px">orange</span> = same Aadhaar No as another worker.</p>'
                if attach else f'<p style="font-size:12.5px;color:{GREY};margin:0 0 6px">No sheet attached – no worker was added on {DS}.</p>')
    body = f"""<html><body style="margin:0;padding:0;background:#EEF1F5">
<table width="100%" cellpadding="0" cellspacing="0" style="background:#EEF1F5;padding:24px 0;font-family:Arial,Helvetica,sans-serif"><tr><td align="center">
<table width="700" cellpadding="0" cellspacing="0" style="max-width:700px;background:#FFFFFF;border-radius:14px;border-top:6px solid {RED};
box-shadow:0 2px 10px rgba(0,0,0,.06)"><tr><td style="padding:22px 24px 8px;text-align:center">
<img src="cid:nrbhead" width="150" alt="NRB INDUSTRIAL" style="display:block;margin:0 auto 10px;width:150px;height:auto;border:0">
<div style="font-size:22px;font-weight:bold;color:{RED}">Contract &amp; Casual Workers – Daily Update</div>
<div style="font-size:12px;color:{GREY};margin-top:4px">Changes on <b>{DS}</b> &nbsp;·&nbsp; Generated on {datetime.now():%d-%b-%Y %I:%M %p}</div>
</td></tr><tr><td style="padding:16px 24px 6px">
{note}{k}{sec_new}{sec_log}{att_line}
</td></tr><tr><td style="padding:10px 24px 22px;font-size:12.5px;color:{DARK}">Thank you<br><b>AI Team – Production</b><br>
<span style="color:{GREY};font-size:11px">NRB Industrial Bearings Ltd · Shendra</span></td></tr></table>
</td></tr></table></body></html>"""
    subject = f"NIBL Contract & Casual Workers – Daily Update | {DS}" + (f" | {len(new)} new" if new else "")
    return subject, body, attach, len(new)


def send_for(db: Session, day: date) -> bool:
    """Send the HR mail about `day` once (marker in settings_kv)."""
    to = kv.recipients(db)["hr_daily"]
    sent = kv.get(db, "hr_mail_sent", []) or []
    if not to or day.isoformat() in sent:
        return False
    subject, body, attach, n = build(db, day)
    out = config.OUTPUT_DIR / "hr_daily"; out.mkdir(parents=True, exist_ok=True)
    files = []
    if attach:
        f = out / f"Contract_Casual_Workers_{day:%d-%m-%Y}.xlsx"; f.write_bytes(attach); files = [f]
    mailer.send(to, [], subject, body, files, out, inline={"nrbhead": config.HEAD_LOGO})
    kv.put(db, "hr_mail_sent", (sent + [day.isoformat()])[-400:])
    log.info("HR daily mail for %s sent (%d new worker(s))", day, n)
    return True


def daily(db: Session) -> bool:
    return send_for(db, date.today() - timedelta(days=1))
