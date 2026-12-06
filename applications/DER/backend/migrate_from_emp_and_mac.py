"""
One-time copy of everything from the old Streamlit system (D:\\EMP AND MAC) into DER.

    venv\\Scripts\\python.exe migrate_from_emp_and_mac.py --source "D:\\EMP AND MAC"            (copies)
    venv\\Scripts\\python.exe migrate_from_emp_and_mac.py --source "D:\\EMP AND MAC" --dry-run  (only shows what it would do)

The old folder is ONLY READ - nothing in it is changed or deleted.
Safe to run again: rows / files that are already in DER are skipped (DER's version is kept).

Copied:
  data\\workers_master.xlsx      -> workers (incl. Aadhaar, remarks, added by / on)
  data\\nav_employees.csv        -> nav_employees   (+ data\\nav_deleted.csv -> marked deleted)
  data\\master_lists.json        -> list_values (departments, contractors) + every value used by a worker
  data\\master_changes_log.csv   -> change_log
  data\\operator_history.csv     -> operator_history (REPEAT flag keeps working from day one)
  data\\pending_approvals.json   -> approvals (paths moved to DER's data\\reports)
  data\\hr_mail_*.sent           -> HR mail already sent for those days
  recipients.py                 -> mail recipients (only if DER has none saved yet)
  NIBL_Final_Norms IMPROVED.xlsx -> data\\norms\\NIBL_Final_Norms.xlsx (only if DER has none)
  assets\\*.png                  -> data\\assets
  output\\*                      -> data\\reports        (all-days Excel files, every report day)
  screen_uploads\\*, inbox\\*     -> data\\uploads\\_emp_and_mac\\...
"""
from __future__ import annotations

import argparse
import ast
import json
import shutil
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.db import Base, SessionLocal, engine          # noqa: E402
from app.models import (Approval, ChangeLog, ListValue, NavEmployee, OperatorHistory, SettingKV, Worker)  # noqa: E402
from app.services.workers import aadhaar_clean         # noqa: E402
from engine import config                              # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
stats: dict[str, list] = {}


def note(key, n=1, skip=0):
    s = stats.setdefault(key, [0, 0]); s[0] += n; s[1] += skip


def ts(v):
    v = str(v or "").strip()
    for f in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(v, f).replace(tzinfo=IST)
        except ValueError:
            pass
    return None


def s(v) -> str:
    return "" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v).strip()


def copy_tree(src: Path, dst: Path, key: str, dry: bool):
    if not src.exists():
        return
    for f in src.rglob("*"):
        if f.is_file():
            t = dst / f.relative_to(src)
            if t.exists():
                note(key, 0, 1); continue
            if not dry:
                t.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(f, t)
            note(key)


def files(src: Path, dry: bool):
    norms = src / "NIBL_Final_Norms IMPROVED.xlsx"
    if norms.exists():
        if config.NORMS_FILE.exists():
            note("Final Norms file", 0, 1)
        else:
            if not dry:
                config.NORMS_FILE.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(norms, config.NORMS_FILE)
            note("Final Norms file")
    for f in (src / "assets").glob("*.png") if (src / "assets").exists() else []:
        t = config.DATA / "assets" / f.name
        if t.exists():
            note("logos", 0, 1)
        else:
            if not dry:
                t.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(f, t)
            note("logos")
    copy_tree(src / "output", config.OUTPUT_DIR, "report files (output -> data\\reports)", dry)
    copy_tree(src / "screen_uploads", config.UPLOAD_DIR / "_emp_and_mac" / "screen_uploads", "uploaded DPR / stop files", dry)
    copy_tree(src / "inbox", config.UPLOAD_DIR / "_emp_and_mac" / "inbox", "mail inbox files", dry)


def database(src: Path, db, dry: bool):
    d = src / "data"
    # lists
    lists = {"departments": set(), "contractors": set()}
    lj = d / "master_lists.json"
    if lj.exists():
        j = json.loads(lj.read_text(encoding="utf-8"))
        for k in lists:
            lists[k] |= {s(x) for x in j.get(k, []) if s(x)}
    w = pd.read_excel(d / "workers_master.xlsx", dtype=str).fillna("") if (d / "workers_master.xlsx").exists() else pd.DataFrame()
    w.columns = [{"Adhar Number": "Aadhaar No", "Aadhar No": "Aadhaar No"}.get(c, c) for c in w.columns]
    for c in ("Worker ID", "Name", "Type", "Contractor", "Section", "Mobile", "Aadhaar No", "Remark", "Added by", "Added on", "Updated on"):
        if c not in w.columns:
            w[c] = ""
    lists["contractors"] |= {s(x) for x in w["Contractor"] if s(x)}
    lists["departments"] |= {s(x) for x in w["Section"] if s(x)}
    nav = pd.read_csv(d / "nav_employees.csv", dtype=str).fillna("") if (d / "nav_employees.csv").exists() else pd.DataFrame(columns=["emp_id", "emp_name"])
    if "section" in nav.columns:
        lists["departments"] |= {s(x) for x in nav["section"] if s(x)}
    for k, vals in lists.items():
        have = {v.value.upper() for v in db.query(ListValue).filter_by(kind=k)}
        for v in sorted(vals):
            if v.upper() in have:
                note(f"{k} list", 0, 1); continue
            db.add(ListValue(kind=k, value=v)); have.add(v.upper()); note(f"{k} list")
    # workers
    for r in w.to_dict("records"):
        get = lambda col: s(r.get(col, ""))
        wid = get("Worker ID").upper()
        if not wid:
            continue
        if db.get(Worker, wid):
            note("workers", 0, 1); continue
        db.add(Worker(worker_id=wid, name=get("Name"), type=get("Type") or "Contract", contractor=get("Contractor"), section=get("Section"),
                      mobile=get("Mobile"), aadhaar=aadhaar_clean(get("Aadhaar No")), remark=get("Remark"), added_by=get("Added by"),
                      added_on=ts(get("Added on")), updated_on=ts(get("Updated on"))))
        note("workers")
    db.flush()
    # NAV employees
    wids = {x.worker_id for x in db.query(Worker.worker_id)}
    for r in nav.to_dict("records"):
        eid = s(r.get("emp_id")).upper()
        if not eid or eid in wids:
            continue
        if db.get(NavEmployee, eid):
            note("NAV employees", 0, 1); continue
        db.add(NavEmployee(emp_id=eid, name=s(r.get("emp_name")), section=s(r.get("section")), updated_on=ts(r.get("updated_on")))); note("NAV employees")
    if (d / "nav_deleted.csv").exists():
        for eid in pd.read_csv(d / "nav_deleted.csv", dtype=str).fillna("")["emp_id"]:
            eid = s(eid).upper()
            row = db.get(NavEmployee, eid)
            if row is None:
                db.add(NavEmployee(emp_id=eid, name="", deleted=True)); note("deleted NAV IDs")
            elif not row.deleted:
                row.deleted = True; note("deleted NAV IDs")
    # change log
    lf = d / "master_changes_log.csv"
    if lf.exists():
        have = {(c.at.astimezone(IST).replace(microsecond=0), c.action, c.rec_id) for c in db.query(ChangeLog)}
        for r in pd.read_csv(lf, dtype=str).fillna("").to_dict("records"):
            at = ts(r.get("When"))
            key = (at, s(r.get("Action")), s(r.get("ID")))
            if not at or key in have:
                note("change log lines", 0, 1); continue
            db.add(ChangeLog(at=at, who=s(r.get("Who")), area=s(r.get("Master")), action=s(r.get("Action")), rec_id=s(r.get("ID")),
                             detail=s(r.get("Detail")))); have.add(key); note("change log lines")
    # operator history
    hf = d / "operator_history.csv"
    if hf.exists():
        for r in pd.read_csv(hf, dtype={"emp_id": str}).to_dict("records"):
            day = date.fromisoformat(str(r["date"])[:10])
            if db.get(OperatorHistory, (day, s(r["emp_id"]))):
                note("operator history rows", 0, 1); continue
            db.add(OperatorHistory(day=day, emp_id=s(r["emp_id"]), earned_h=float(r["earned_h"] or 0), count_h=float(r["count_h"] or 0)))
            note("operator history rows")
    # approvals
    pf = d / "pending_approvals.json"
    if pf.exists():
        def moved(p):
            p = str(p).replace("\\", "/")
            i = p.lower().find("/output/")
            return config.to_rel(config.OUTPUT_DIR / p[i + len("/output/"):]) if i >= 0 else p
        for ref, v in json.loads(pf.read_text(encoding="utf-8")).items():
            if db.get(Approval, ref):
                note("approvals", 0, 1); continue
            db.add(Approval(ref=ref, kind=ref.split("-")[0], report_date=date.fromisoformat(v["report_date"]), subject=v.get("subject", ""),
                            html_path=moved(v.get("html", "")), xlsx_path=moved(v.get("xlsx", "")), to_list=v.get("to", []), cc_list=v.get("cc", []),
                            status=v.get("status", "pending"), requested_at=ts(v.get("requested")) or datetime.now(IST),
                            requested_by="EMP AND MAC", decided_via="mail" if v.get("status") == "sent" else "",
                            decided_at=ts(v.get("sent")), summary={}))
            note("approvals")
    # HR mail markers
    sent = sorted({p.name[8:18] for p in d.glob("hr_mail_*.sent")})
    if sent:
        row = db.get(SettingKV, "hr_mail_sent")
        old = set(row.value or []) if row else set()
        new = sorted(old | set(sent))
        if row is None:
            db.add(SettingKV(key="hr_mail_sent", value=new))
        else:
            row.value = new
        note("HR mail days already sent", len(set(sent) - old), len(set(sent) & old))
    # recipients
    rp = src / "recipients.py"
    if rp.exists() and db.get(SettingKV, "recipients") is None:
        tree = ast.parse(rp.read_text(encoding="utf-8"))
        val = {}
        for n in tree.body:
            if isinstance(n, ast.Assign) and isinstance(n.value, ast.List) and isinstance(n.targets[0], ast.Name):
                val[n.targets[0].id] = [e.value for e in n.value.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
        m = {"operator_to": "OPERATOR_REPORT_TO", "operator_cc": "OPERATOR_REPORT_CC", "machine_to": "MACHINE_REPORT_TO",
             "machine_cc": "MACHINE_REPORT_CC", "approver": "APPROVER", "admin": "ADMIN", "hr_daily": "HR_DAILY_TO"}
        rec = {k: [x.lower() for x in val.get(v, [])] for k, v in m.items() if v in val}
        db.add(SettingKV(key="recipients", value=rec)); note("mail recipients (recipients.py)")
    elif rp.exists():
        note("mail recipients (recipients.py)", 0, 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", default=r"D:\EMP AND MAC")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    src = Path(a.source)
    if not (src / "data").exists():
        sys.exit(f"Not found: {src}\\data - give the old folder with --source")
    print(f"{'DRY RUN - nothing is written. ' if a.dry_run else ''}Copying from {src} (read only) into DER ({config.DATA})")
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        database(src, db, a.dry_run)
        if a.dry_run:
            db.rollback()
        else:
            db.commit()
    files(src, a.dry_run)
    print(f"\n{'What':45s} {'copied':>8s} {'already in DER':>15s}")
    for k, (n, skip) in stats.items():
        print(f"{k:45s} {n:8d} {skip:15d}")
    print("\nDone." if not a.dry_run else "\nDry run finished - run again without --dry-run to copy.")
    print("The old folder was not changed. Keep it until DER has run in parallel for a few days.")


if __name__ == "__main__":
    main()
