"""Worker master (contract / casual), NAV employees, dropdown lists, change log - with the same rules as the old HR screen."""
from __future__ import annotations

import io
import re
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db import now
from app.models import ChangeLog, ListValue, NavEmployee, Worker

TYPES = ["Contract", "Casual", "Trainee", "Apprentice"]
KINDS = {"departments": "Department", "contractors": "Contractor"}
_D = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6], [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
      [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1], [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
      [8, 7, 6, 5, 9, 3, 2, 1, 0, 4], [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
_P = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2], [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
      [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1], [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]]


def aadhaar_clean(x) -> str:
    return "".join(c for c in str(x or "") if c.isdigit())


def aadhaar_valid(x) -> bool:
    n = aadhaar_clean(x)
    if len(n) != 12 or n[0] in "01":
        return False
    c = 0
    for i, ch in enumerate(reversed(n)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def log(db: Session, who: str, area: str, action: str, rec_id: str, detail: str = "") -> None:
    db.add(ChangeLog(who=who or "-", area=area, action=action, rec_id=rec_id, detail=detail))


def wdict(w: Worker, shared: dict | None = None) -> dict:
    d = dict(worker_id=w.worker_id, name=w.name, type=w.type, contractor=w.contractor, section=w.section, mobile=w.mobile,
             aadhaar=w.aadhaar, remark=w.remark, added_by=w.added_by,
             added_on=w.added_on.isoformat() if w.added_on else "", updated_on=w.updated_on.isoformat() if w.updated_on else "")
    miss = [k for k, f in (("Worker ID", w.worker_id), ("Name", w.name), ("Contractor", w.contractor), ("Aadhaar No", w.aadhaar)) if not f]
    d["details"] = "Missing: " + ", ".join(miss) if miss else "Complete"
    others = (shared or {}).get(w.aadhaar, [])
    others = [o for o in others if o[0] != w.worker_id]
    notes = (["Same Aadhaar No as " + ", ".join(f"{i} ({c or '-'})" for i, c in others)] if others else []) + ([w.remark] if w.remark else [])
    d["remark_full"] = " | ".join(notes)
    d["shared_aadhaar"] = bool(others)
    return d


def shared_map(db: Session) -> dict:
    m: dict[str, list] = {}
    for w in db.query(Worker).filter(Worker.aadhaar != ""):
        m.setdefault(w.aadhaar, []).append((w.worker_id, w.contractor))
    return m


def list_workers(db: Session) -> list[dict]:
    sm = shared_map(db)
    return [wdict(w, sm) for w in db.query(Worker).order_by(Worker.worker_id)]


def next_id(db: Session, contractor: str) -> str:
    ids = [w.worker_id for w in db.query(Worker).filter(func.upper(Worker.contractor) == contractor.upper())]
    pats = [re.match(r"^([A-Z]+)(\d+)$", i) for i in ids]
    pats = [p for p in pats if p]
    if not pats:
        return ""
    from collections import Counter
    pre = Counter(p.group(1) for p in pats).most_common(1)[0][0]
    nums = [p.group(2) for p in pats if p.group(1) == pre]
    width = max(len(n) for n in nums)
    used = {w.worker_id for w in db.query(Worker.worker_id)}
    n = max(int(x) for x in nums) + 1
    while f"{pre}{n:0{width}d}" in used:
        n += 1
    return f"{pre}{n:0{width}d}"


def check(db: Session, v: dict, old_id: str | None) -> tuple[list[str], list[dict]]:
    """Mandatory: Worker ID, Name, Contractor, Aadhaar No. Returns (errors, same-Aadhaar workers of OTHER contractors)."""
    e = []
    wid, name = v.get("worker_id", ""), v.get("name", "")
    others = db.query(Worker).filter(Worker.worker_id != (old_id or "")).all()
    if not wid:
        e.append("Worker ID is mandatory.")
    elif not re.fullmatch(r"[A-Z0-9][A-Z0-9\-/]{1,19}", wid):
        e.append("Worker ID: use only letters, numbers and - (e.g. CV0016).")
    elif any(o.worker_id.upper() == wid for o in others):
        e.append(f"Worker ID {wid} is already used by {next(o.name for o in others if o.worker_id.upper() == wid)}.")
    elif wid != (old_id or "") and db.query(NavEmployee).filter(func.upper(NavEmployee.emp_id) == wid, NavEmployee.deleted.is_(False)).first():
        e.append(f"{wid} is already a company (NAV) Employee ID.")
    if not name:
        e.append("Name is mandatory.")
    elif not re.fullmatch(r"[A-Za-z][A-Za-z .']{1,59}", name):
        e.append("Name: use letters and spaces only.")
    if not v.get("contractor"):
        e.append("Contractor is mandatory.")
    elif not db.get(ListValue, ("contractors", v["contractor"])):
        e.append(f"Contractor '{v['contractor']}' is not in the list - add it under Departments & Contractors first.")
    if v.get("section") and not db.get(ListValue, ("departments", v["section"])):
        e.append(f"Department '{v['section']}' is not in the list.")
    if v.get("type") and v["type"] not in TYPES:
        e.append("Unknown type.")
    a = aadhaar_clean(v.get("aadhaar"))
    match = []
    if not a:
        e.append("Aadhaar No is mandatory.")
    elif not aadhaar_valid(a):
        e.append("Aadhaar No is not valid - check the 12 digits.")
    else:
        same = [o for o in others if o.aadhaar == a]
        sc = [o for o in same if o.contractor.upper() == str(v.get("contractor", "")).upper()]
        if sc:
            e.append(f"This Aadhaar No is already saved for {sc[0].worker_id} - {sc[0].name} under the same contractor ({sc[0].contractor}).")
        match = [dict(worker_id=o.worker_id, name=o.name, contractor=o.contractor,
                      added_on=o.added_on.strftime("%d-%b-%Y") if o.added_on else "") for o in same if o not in sc]
    m = v.get("mobile", "")
    if m and not re.fullmatch(r"[6-9]\d{9}", m):
        e.append("Mobile must be 10 digits starting with 6, 7, 8 or 9.")
    return e, match


def _clean(v: dict) -> dict:
    out = {k: ("" if v.get(k) is None else str(v.get(k)).strip()) for k in ("worker_id", "name", "type", "contractor", "section", "mobile", "aadhaar")}
    out["worker_id"] = out["worker_id"].upper()
    out["name"] = " ".join(out["name"].split()).title()
    out["aadhaar"] = aadhaar_clean(out["aadhaar"])
    out["type"] = out["type"] or "Contract"
    return out


FIELD = {"worker_id": "Worker ID", "name": "Name", "type": "Type", "contractor": "Contractor", "section": "Department",
         "mobile": "Mobile", "aadhaar": "Aadhaar No", "remark": "Remark"}


def _diff(old: dict, new: dict) -> str:
    return "; ".join(f"{FIELD.get(k, k)}: {old.get(k) or '-'} → {v or '-'}" for k, v in new.items() if str(old.get(k, "") or "") != str(v or ""))


def save_worker(db: Session, who: str, v: dict, old_id: str | None, aadhaar_reason: str = "") -> dict:
    v = _clean(v)
    errs, match = check(db, v, old_id)
    if errs:
        raise HTTPException(400, {"errors": errs})
    old = db.get(Worker, old_id) if old_id else None
    if old_id and not old:
        raise HTTPException(404, "Worker not found - it may have been deleted by someone else.")
    changed_key = (not old) or v["aadhaar"] != old.aadhaar or v["contractor"] != old.contractor
    if match and changed_key:
        if not aadhaar_reason.strip():
            raise HTTPException(409, {"aadhaar_match": match, "message": f"Aadhaar No {v['aadhaar']} matches an existing worker."})
        v["remark"] = (f"Same Aadhaar No as {', '.join(m['worker_id'] for m in match)} accepted by {who} on "
                       f"{datetime.now():%d-%b-%Y} - reason: {aadhaar_reason.strip()}")
    if old is None:
        w = Worker(**{k: v.get(k, "") for k in ("worker_id", "name", "type", "contractor", "section", "mobile", "aadhaar")},
                   remark=v.get("remark", ""), added_by=who, added_on=now())
        db.add(w)
        log(db, who, "Contract / casual", "Added", w.worker_id, _diff({}, v))
        msg = f"Added {w.worker_id} - {w.name}"
    else:
        before = wdict(old)
        if old.worker_id != v["worker_id"]:          # primary key change: copy row
            db.delete(old); db.flush()
            w = Worker(**{k: v.get(k, "") for k in ("worker_id", "name", "type", "contractor", "section", "mobile", "aadhaar")},
                       remark=v.get("remark", before["remark"]), added_by=before["added_by"],
                       added_on=datetime.fromisoformat(before["added_on"]) if before["added_on"] else None, updated_on=now())
            db.add(w)
        else:
            w = old
            for k in ("name", "type", "contractor", "section", "mobile", "aadhaar"):
                setattr(w, k, v[k])
            if "remark" in v:
                w.remark = v["remark"]
            w.updated_on = now()
        detail = _diff(before, v) + (f" (old ID {old_id})" if old_id != v["worker_id"] else "")
        if not detail:
            db.rollback()
            return {"message": "Nothing was changed."}
        log(db, who, "Contract / casual", "Updated", v["worker_id"], detail)
        msg = f"Saved {v['worker_id']} - {v['name']}: {detail}"
    db.commit()
    return {"message": msg}


def delete_workers(db: Session, who: str, ids: list[str], reason: str) -> dict:
    if not reason.strip():
        raise HTTPException(400, "A reason is needed (it goes into the change log).")
    gone = []
    for i in ids:
        w = db.get(Worker, i)
        if w:
            log(db, who, "Contract / casual", "Deleted", w.worker_id, f"{w.name} - reason: {reason.strip()}")
            db.delete(w); gone.append(i)
    db.commit()
    return {"message": f"Deleted {len(gone)} record(s): {', '.join(gone)}"}


# ── NAV employees ───────────────────────────────────────────────────────────
def list_nav(db: Session) -> list[dict]:
    wids = {w.worker_id for w in db.query(Worker.worker_id)}
    return [dict(emp_id=n.emp_id, name=n.name, section=n.section, updated_on=n.updated_on.isoformat() if n.updated_on else "")
            for n in db.query(NavEmployee).filter(NavEmployee.deleted.is_(False)).order_by(NavEmployee.emp_id) if n.emp_id not in wids]


def save_nav(db: Session, who: str, v: dict, old_id: str | None) -> dict:
    eid = str(v.get("emp_id", "")).strip().upper()
    name = " ".join(str(v.get("name", "")).split())
    sec = str(v.get("section", "") or "").strip()
    errs = []
    if not eid: errs.append("Employee ID is mandatory.")
    if not name: errs.append("Name is mandatory.")
    if eid and eid != (old_id or "") and db.query(NavEmployee).filter(NavEmployee.emp_id == eid, NavEmployee.deleted.is_(False)).first():
        errs.append(f"Employee ID {eid} already exists.")
    if eid and db.get(Worker, eid): errs.append(f"{eid} is a contract worker ID.")
    if sec and not db.get(ListValue, ("departments", sec)): errs.append(f"Department '{sec}' is not in the list.")
    if errs:
        raise HTTPException(400, {"errors": errs})
    old = db.get(NavEmployee, old_id) if old_id else None
    before = dict(emp_id=old.emp_id, name=old.name, section=old.section) if old else {}
    if old and old_id != eid:
        old.deleted = True
    row = db.get(NavEmployee, eid) or NavEmployee(emp_id=eid)
    row.name, row.section, row.deleted, row.updated_on = name, sec, False, now()
    db.add(row)
    log(db, who, "Company employees (NAV)", "Updated" if old else "Added", eid,
        "; ".join(f"{k}: {before.get(k) or '-'} → {x or '-'}" for k, x in dict(emp_id=eid, name=name, section=sec).items() if before.get(k, "") != x))
    db.commit()
    return {"message": f"Saved {eid} - {name}"}


def delete_nav(db: Session, who: str, ids: list[str], reason: str) -> dict:
    if not reason.strip():
        raise HTTPException(400, "A reason is needed (it goes into the change log).")
    for i in ids:
        n = db.get(NavEmployee, i)
        if n and not n.deleted:
            n.deleted = True
            log(db, who, "Company employees (NAV)", "Deleted", i, f"{n.name} - reason: {reason.strip()}")
    db.commit()
    return {"message": f"Deleted {len(ids)} record(s). They are not added back from DPRs."}


def remember_nav(db: Session, dpr) -> int:
    """New Employee IDs found in a DPR (never re-adds deleted ones or worker IDs; names edited on screen are kept)."""
    e = dpr[(dpr.emp_id != "") & (dpr.emp_id != "NO-ID")][["emp_id", "emp_name"]].drop_duplicates("emp_id")
    known = {n.emp_id for n in db.query(NavEmployee.emp_id)} | {w.worker_id for w in db.query(Worker.worker_id)}
    n = 0
    for r in e.itertuples():
        if r.emp_id not in known:
            db.add(NavEmployee(emp_id=r.emp_id, name=str(r.emp_name), updated_on=now())); n += 1
    db.commit()
    return n


def employee_options(db: Session) -> list[dict]:
    out = [dict(id=w.worker_id, name=w.name, kind=(w.type or "Contract") + (f" - {w.contractor}" if w.contractor else ""))
           for w in db.query(Worker).order_by(Worker.worker_id)]
    wids = {o["id"] for o in out}
    out += [dict(id=n.emp_id, name=n.name, kind="NAV employee") for n in db.query(NavEmployee).filter(NavEmployee.deleted.is_(False))
            .order_by(NavEmployee.emp_id) if n.emp_id not in wids]
    for o in out:
        o["label"] = f"{o['id']} - {o['name']} ({o['kind']})"
    return out


# ── dropdown lists ─────────────────────────────────────────────────────────
def usage(db: Session, kind: str) -> dict:
    if kind == "contractors":
        rows = db.query(Worker.contractor, func.count()).group_by(Worker.contractor).all()
    else:
        rows = (db.query(Worker.section, func.count()).group_by(Worker.section).all() +
                db.query(NavEmployee.section, func.count()).filter(NavEmployee.deleted.is_(False)).group_by(NavEmployee.section).all())
    out: dict[str, int] = {}
    for k, n in rows:
        if k:
            out[k] = out.get(k, 0) + n
    return out


def lists(db: Session) -> dict:
    res = {}
    for k in KINDS:
        use = usage(db, k)
        res[k] = [dict(value=v.value, used=use.get(v.value, 0)) for v in db.query(ListValue).filter_by(kind=k).order_by(func.upper(ListValue.value))]
    return res


def list_add(db: Session, who: str, kind: str, value: str) -> dict:
    value = " ".join(value.split())
    if kind not in KINDS or not value or len(value) > 40:
        raise HTTPException(400, "Name is mandatory (max 40 characters).")
    if db.query(ListValue).filter(ListValue.kind == kind, func.upper(ListValue.value) == value.upper()).first():
        raise HTTPException(400, f"'{value}' is already in the list.")
    db.add(ListValue(kind=kind, value=value)); log(db, who, f"{KINDS[kind]} list", "Added", value); db.commit()
    return {"message": f"Added {KINDS[kind].lower()} '{value}'."}


def list_rename(db: Session, who: str, kind: str, old: str, new: str) -> dict:
    new = " ".join(new.split())
    if not db.get(ListValue, (kind, old)) or not new or new == old:
        raise HTTPException(400, "Nothing to rename.")
    target = db.query(ListValue).filter(ListValue.kind == kind, func.upper(ListValue.value) == new.upper(), ListValue.value != old).first()
    if target:
        new = target.value
    n = 0
    if kind == "contractors":
        n = db.query(Worker).filter(Worker.contractor == old).update({Worker.contractor: new})
    else:
        n = db.query(Worker).filter(Worker.section == old).update({Worker.section: new}) + \
            db.query(NavEmployee).filter(NavEmployee.section == old).update({NavEmployee.section: new})
    db.delete(db.get(ListValue, (kind, old)))
    if not target:
        db.add(ListValue(kind=kind, value=new))
    log(db, who, f"{KINDS[kind]} list", "Merged" if target else "Renamed", old, f"{old} → {new} ({n} record(s) updated)")
    db.commit()
    return {"message": f"'{old}' {'merged into' if target else 'renamed to'} '{new}' - {n} record(s) updated."}


def list_delete(db: Session, who: str, kind: str, values: list[str]) -> dict:
    use = usage(db, kind)
    busy = [f"{v} ({use[v]} record(s))" for v in values if use.get(v)]
    if busy:
        raise HTTPException(400, "Cannot delete - still used: " + ", ".join(busy) + ". Rename / merge it first.")
    for v in values:
        row = db.get(ListValue, (kind, v))
        if row:
            db.delete(row); log(db, who, f"{KINDS[kind]} list", "Deleted", v)
    db.commit()
    return {"message": f"Deleted: {', '.join(values)}"}


def change_log(db: Session, day: date | None = None, limit: int = 2000) -> list[dict]:
    q = db.query(ChangeLog).order_by(ChangeLog.at.desc())
    if day:
        start = datetime.combine(day, datetime.min.time()).astimezone()
        q = q.filter(ChangeLog.at >= start, ChangeLog.at < start + timedelta(days=1))
    return [dict(id=c.id, at=c.at.isoformat(), who=c.who, area=c.area, action=c.action, rec_id=c.rec_id, detail=c.detail) for c in q.limit(limit)]


def export_excel(db: Session, new_on: date | None = None) -> bytes:
    """Worker list (same as the old Download button): orange = same Aadhaar No, green = added on new_on."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    rows = list_workers(db)
    cols = [("worker_id", "Worker ID", 12), ("name", "Name", 30), ("type", "Type", 11), ("contractor", "Contractor", 14),
            ("section", "Department", 16), ("aadhaar", "Aadhaar No", 16), ("mobile", "Mobile", 13), ("details", "Details", 22),
            ("remark_full", "Remark", 50), ("added_by", "Added by", 20), ("added_on", "Added on", 18), ("updated_on", "Updated on", 18)]
    wb = Workbook(); ws = wb.active; ws.title = "Contract & Casual Workers"
    ws["A1"] = f"NRB Industrial Bearings - Contract & Casual Workers ({len(rows)}) - {datetime.now():%d-%b-%Y %H:%M}"
    ws["A1"].font = Font(name="Arial", size=13, bold=True, color="C8102E")
    orange, green = PatternFill("solid", fgColor="FCE4D6"), PatternFill("solid", fgColor="E2EFDA")
    ws["A2"] = "Orange = Aadhaar No shared with another worker (see Remark)."; ws["A2"].fill = orange
    if new_on:
        ws["F2"] = f"Green = added on {new_on:%d-%b-%Y}."; ws["F2"].fill = green
    thin = Side(style="thin", color="BFBFBF"); box = Border(left=thin, right=thin, top=thin, bottom=thin)
    for j, (_, h, wd) in enumerate(cols, 1):
        x = ws.cell(4, j, h); x.font = Font(name="Arial", bold=True, color="FFFFFF"); x.fill = PatternFill("solid", fgColor="C8102E")
        x.border = box; x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[x.column_letter].width = wd
    for i, r in enumerate(rows, 5):
        added = r["added_on"][:10]
        new = bool(new_on) and added == new_on.isoformat()
        fill = orange if r["shared_aadhaar"] else green if new else None
        for j, (k, _, _) in enumerate(cols, 1):
            v = r[k]
            if k in ("added_on", "updated_on") and v:
                v = datetime.fromisoformat(v).astimezone().strftime("%d-%b-%Y %H:%M")
            x = ws.cell(i, j, str(v)); x.border = box; x.font = Font(name="Arial", size=10, bold=(k == "remark_full" and bool(v)))
            if k == "aadhaar": x.number_format = "@"
            if fill: x.fill = fill
    ws.freeze_panes = "C5"; ws.auto_filter.ref = f"A4:{ws.cell(4, len(cols)).column_letter}{4 + len(rows)}"
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()
