"""
DER - Employee & Machine Efficiency (independent NIBL application, database nibl_der).

    /api/me                      who am I + my DER roles (roles are given in the portal Admin hub)
    /api/uploads/*               DPR + stop code upload, Employee IDs, submit (role: DPR uploader)
    /api/workers, /api/nav-employees, /api/lists, /api/log    worker master (role: HR)
    /api/approvals, /api/files   reports, approval, downloads (role: Report viewer; approve: Admin)
    /api/settings/*              recipients, Final Norms file (role: Admin)
    /api/health

Start (from this folder):  uvicorn main:app --port 8004
Behind IIS it is reached as /der/api/... (rewritten to :8004/api/...).
"""
import logging
import shutil
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import ROLE_LABEL, User, current_user, need
from app.db import Base, SessionLocal, engine, get_db, upgrade_schema
from app.models import Approval, Upload
from app.services import alerts, hr_mail, intake, kv, reports, workers
from app.settings import settings
from engine import config

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("apscheduler").setLevel(logging.WARNING)   # the mail check runs every 5 s - keep the log readable
log = logging.getLogger("der")
scheduler = None


def _job(fn, name):
    def run():
        try:
            with SessionLocal() as db:
                fn(db)
        except Exception as exc:
            log.exception("%s failed - will retry", name)
            alerts.alert(f"{name} failed", exc, "This job runs again automatically; the alert repeats at most once an hour while it keeps failing.")
    return run


@asynccontextmanager
async def lifespan(app: FastAPI):
    global scheduler
    Base.metadata.create_all(bind=engine)           # creates DER tables only if missing
    upgrade_schema()                                 # new columns on existing tables (never drops data)
    for sub in ("uploads", "reports", "norms", "assets"):
        (settings.data_dir / sub).mkdir(parents=True, exist_ok=True)
    # Logos used in mails ship with the code (engine/assets); copied into data/assets when missing
    # (a fresh server has an empty data folder - data is never in git or in the copied code).
    for f in (Path(__file__).parent / "engine" / "assets").glob("*.png"):
        if not (settings.data_dir / "assets" / f.name).exists():
            shutil.copy2(f, settings.data_dir / "assets" / f.name)
    if not config.NORMS_FILE.exists():
        log.warning("No Final Norms file at %s - an admin must upload it in DER -> Settings before the first report.", config.NORMS_FILE)
    if settings.SCHEDULER_ENABLED:
        from apscheduler.schedulers.background import BackgroundScheduler
        from apscheduler.triggers.cron import CronTrigger
        hh, mm = (int(x) for x in settings.HR_MAIL_TIME.split(":"))
        scheduler = BackgroundScheduler(timezone=settings.SCHEDULER_TIMEZONE)
        scheduler.add_job(intake.job_runner, "interval", seconds=intake.CHECK_EVERY_SECONDS, id="dpr_mail", coalesce=True, max_instances=1)
        scheduler.add_job(_job(hr_mail.daily, "HR daily mail"), CronTrigger(hour=hh, minute=mm), id="hr_mail",
                          coalesce=True, max_instances=1, misfire_grace_time=12 * 3600)
        scheduler.start()
    yield
    if scheduler:
        scheduler.shutdown(wait=False)


_docs = settings.ENVIRONMENT.strip().lower() != "production"
app = FastAPI(title="DER - Employee & Machine Efficiency", version="1.0.0", lifespan=lifespan,
              docs_url="/api/docs" if _docs else None, redoc_url=None, openapi_url="/api/openapi.json" if _docs else None)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=True, allow_methods=["*"],
                   allow_headers=["*"], expose_headers=["Content-Disposition"])


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    """Any unexpected error (not a normal 'wrong input' message): log it, mail the DER admins, tell the user."""
    log.exception("Unexpected error on %s %s", request.method, request.url.path)
    import asyncio
    await asyncio.to_thread(alerts.alert, f"Error on {request.method} {request.url.path}", exc,
                            "A user action in DER failed. The user saw: 'Something went wrong'.")
    return JSONResponse({"detail": "Something went wrong - the DER admin has been informed by mail. Please try again later."}, status_code=500)


api = APIRouter(prefix="/api")


@api.get("/health", tags=["System"])
def health():
    return {"status": "ok", "app": "der"}


@api.get("/me")
def me(u: User = Depends(current_user)):
    return {"id": u.id, "name": u.name, "email": u.email, "roles": u.effective, "is_admin": u.has(),
            "role_labels": [ROLE_LABEL[r] for r in u.effective]}


# ── uploads (DPR uploader) ─────────────────────────────────────────────────
def _upload(db: Session, uid: int) -> Upload:
    u = db.get(Upload, uid)
    if not u:
        raise HTTPException(404, "Upload not found.")
    return u


@api.post("/uploads")
async def upload(dpr: UploadFile = File(...), stop: UploadFile = File(...), u: User = Depends(need("uploader")),
                 db: Session = Depends(get_db)):
    for f in (dpr, stop):
        if not f.filename.lower().endswith((".xlsx", ".xls", ".xlsm")):
            raise HTTPException(400, f"{f.filename}: please upload the Excel file from NAV.")
    up = reports.new_upload(db, u, dpr.filename, await dpr.read(), stop.filename, await stop.read())
    return reports.upload_view(db, up)


@api.get("/uploads")
def uploads(u: User = Depends(need("uploader", "viewer")), db: Session = Depends(get_db)):
    return [dict(id=x.id, at=x.at.isoformat(), by=x.by_name, report_date=x.report_date.isoformat() if x.report_date else None,
                 status=x.status, dpr_file=x.dpr_file, stop_file=x.stop_file, changed=len(x.edits or {}))
            for x in db.query(Upload).order_by(Upload.id.desc()).limit(100)]


@api.get("/uploads/{uid}")
def upload_get(uid: int, u: User = Depends(need("uploader")), db: Session = Depends(get_db)):
    return reports.upload_view(db, _upload(db, uid))


class AssignIn(BaseModel):
    rows: list[int]
    emp_id: str | None = None          # None = restore the NAV value


@api.post("/uploads/{uid}/assign")
def upload_assign(uid: int, data: AssignIn, u: User = Depends(need("uploader")), db: Session = Depends(get_db)):
    up = _upload(db, uid)
    r = reports.assign(db, up, data.rows, data.emp_id, u.name)
    return {**r, "upload": reports.upload_view(db, up)}


@api.post("/uploads/{uid}/undo")
def upload_undo(uid: int, u: User = Depends(need("uploader")), db: Session = Depends(get_db)):
    up = _upload(db, uid)
    r = reports.undo(db, up)
    return {**r, "upload": reports.upload_view(db, up)}


@api.post("/uploads/{uid}/submit")
def upload_submit(uid: int, u: User = Depends(need("uploader")), db: Session = Depends(get_db)):
    return reports.submit(db, _upload(db, uid), u)


@api.get("/employees/options")
def employee_options(u: User = Depends(need("uploader", "hr")), db: Session = Depends(get_db)):
    return workers.employee_options(db)


# ── worker master (HR) ─────────────────────────────────────────────────────
class WorkerIn(BaseModel):
    worker_id: str = ""
    name: str = ""
    type: str = "Contract"
    contractor: str = ""
    section: str = ""
    mobile: str = ""
    aadhaar: str = ""
    aadhaar_reason: str = ""           # needed when the Aadhaar No matches a worker of another contractor


class DeleteIn(BaseModel):
    ids: list[str]
    reason: str = ""


@api.get("/workers")
def workers_list(u: User = Depends(need("hr", "uploader")), db: Session = Depends(get_db)):
    return workers.list_workers(db)


@api.get("/workers/next-id")
def workers_next(contractor: str, u: User = Depends(need("hr", "uploader")), db: Session = Depends(get_db)):
    return {"id": workers.next_id(db, contractor)}


@api.post("/workers")
def workers_add(data: WorkerIn, u: User = Depends(need("hr", "uploader")), db: Session = Depends(get_db)):
    return workers.save_worker(db, u.name, data.model_dump(), None, data.aadhaar_reason)


@api.put("/workers/{wid}")
def workers_edit(wid: str, data: WorkerIn, u: User = Depends(need("hr")), db: Session = Depends(get_db)):
    return workers.save_worker(db, u.name, data.model_dump(), wid, data.aadhaar_reason)


@api.post("/workers/delete")
def workers_delete(data: DeleteIn, u: User = Depends(need("hr")), db: Session = Depends(get_db)):
    return workers.delete_workers(db, u.name, data.ids, data.reason)


@api.get("/workers/export")
def workers_export(u: User = Depends(need("hr")), db: Session = Depends(get_db)):
    return Response(workers.export_excel(db), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="Contract_Casual_Workers_{datetime.now():%d-%m-%Y}.xlsx"'})


class NavIn(BaseModel):
    emp_id: str = ""
    name: str = ""
    section: str = ""


@api.get("/nav-employees")
def nav_list(u: User = Depends(need("hr")), db: Session = Depends(get_db)):
    return workers.list_nav(db)


@api.post("/nav-employees")
def nav_add(data: NavIn, u: User = Depends(need("hr")), db: Session = Depends(get_db)):
    return workers.save_nav(db, u.name, data.model_dump(), None)


@api.put("/nav-employees/{eid}")
def nav_edit(eid: str, data: NavIn, u: User = Depends(need("hr")), db: Session = Depends(get_db)):
    return workers.save_nav(db, u.name, data.model_dump(), eid)


@api.post("/nav-employees/delete")
def nav_delete(data: DeleteIn, u: User = Depends(need("hr")), db: Session = Depends(get_db)):
    return workers.delete_nav(db, u.name, data.ids, data.reason)


class ListIn(BaseModel):
    value: str = ""
    new_value: str = ""
    values: list[str] = []


@api.get("/lists")
def lists(u: User = Depends(need("hr", "uploader")), db: Session = Depends(get_db)):
    return workers.lists(db)


@api.post("/lists/{kind}")
def list_add(kind: str, data: ListIn, u: User = Depends(need("hr")), db: Session = Depends(get_db)):
    return workers.list_add(db, u.name, kind, data.value)


@api.put("/lists/{kind}")
def list_rename(kind: str, data: ListIn, u: User = Depends(need("hr")), db: Session = Depends(get_db)):
    return workers.list_rename(db, u.name, kind, data.value, data.new_value)


@api.post("/lists/{kind}/delete")
def list_delete(kind: str, data: ListIn, u: User = Depends(need("hr")), db: Session = Depends(get_db)):
    return workers.list_delete(db, u.name, kind, data.values)


@api.get("/log")
def change_log(u: User = Depends(need("hr")), db: Session = Depends(get_db)):
    return workers.change_log(db)


# ── reports ────────────────────────────────────────────────────────────────
@api.get("/approvals")
def approvals(u: User = Depends(need("viewer", "uploader")), db: Session = Depends(get_db)):
    return reports.approvals(db)


@api.post("/approvals/{ref}/approve")
def approve(ref: str, u: User = Depends(need("admin")), db: Session = Depends(get_db)):
    return reports.approve(db, ref, u)


class Decision(BaseModel):
    choice: str            # ok | data | format
    reason: str = ""


@api.post("/approvals/{ref}/decide")
def decide(ref: str, body: Decision, u: User = Depends(need("admin")), db: Session = Depends(get_db)):
    return reports.decide(db, ref, body.choice, body.reason, u.email, "button")


# ── approval checklist page (opened from the [APPROVAL] mail; the secret in the link replaces the sign-in) ──
def _review_check(ref: str, t: str, db: Session) -> Approval:
    import hmac as _hm
    a = db.get(Approval, ref)
    if not a or not _hm.compare_digest(t or "", reports.review_token(ref)):
        raise HTTPException(404, "This link is not valid.")
    return a


def _page(title: str, inner: str) -> HTMLResponse:
    return HTMLResponse(
        "<!DOCTYPE html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{title}</title><style>body{{margin:0;background:#EEF0F3;font-family:Segoe UI,Arial,sans-serif;color:#222}}"
        ".card{max-width:640px;margin:32px auto;background:#fff;border:1px solid #D9DDE3;border-top:5px solid #B51F18;border-radius:12px;padding:22px 26px}"
        "h1{font-size:20px;color:#B51F18;margin:0 0 4px}.m{color:#666;font-size:13px}.opt{display:block;border:1px solid #D9DDE3;border-left:6px solid var(--c);"
        "border-radius:8px;padding:11px 14px;margin:10px 0;cursor:pointer}.opt input{margin-right:10px;transform:scale(1.25)}.opt b{color:var(--c)}"
        "textarea{width:100%;box-sizing:border-box;min-height:80px;border:1px solid #C9CED6;border-radius:8px;padding:9px;font:inherit}"
        "button{background:#B51F18;color:#fff;border:0;border-radius:8px;padding:11px 20px;font-weight:700;font-size:14px;cursor:pointer}"
        ".ok{background:#EAF7ED;border:1px solid #BCE2C6;color:#205E31;padding:12px;border-radius:8px}"
        ".err{background:#FFF0EF;border:1px solid #F2C8C5;color:#A51B15;padding:12px;border-radius:8px}a{color:#B51F18}</style></head>"
        f"<body><div class='card'>{inner}</div></body></html>")


def _who(db: Session) -> str:
    ap = kv.recipients(db)["approver"]
    return ap[0] if len(ap) == 1 else "approver (mail link)"


@api.get("/review/{ref}", response_class=HTMLResponse)
def review_page(ref: str, t: str = "", c: str = "", db: Session = Depends(get_db)):
    import html as h
    a = _review_check(ref, t, db)
    head = (f"<h1>Report approval</h1><div class='m'>{h.escape(a.subject)}<br>Reference {a.ref} &middot; "
            f"<a href='{a.ref}/report?t={h.escape(t)}' target='_blank'>open the report</a></div>")
    if a.status != "pending":
        st = {"sent": "already APPROVED and sent", "data_issue": "already marked: issue in the DATA",
              "format_issue": "already marked: issue in the FORMATTING", "replaced": "replaced by a newer upload"}.get(a.status, a.status)
        why = f"<br><b>Reason:</b> {h.escape(a.reason)}" if a.reason else ""
        return _page("Report approval", head + f"<p class='ok'>This report is {st}.{why}</p>")
    opts = "".join(
        f"<label class='opt' style='--c:{col}'><input type='radio' name='choice' value='{k}' {'checked' if k == c else ''} required>"
        f"<b>{n}. {h.escape(tt)}</b><div class='m' style='margin-left:28px'>{h.escape(hh)}</div></label>"
        for n, (k, (tt, hh, col)) in enumerate(reports.CHOICES.items(), 1))
    go = f"To: {', '.join(a.to_list) or '-'} | Cc: {', '.join(a.cc_list) or '-'}"
    form = (f"<form method='post' action='{a.ref}'><input type='hidden' name='t' value='{h.escape(t)}'>{opts}"
            f"<div class='m' style='margin:4px 0 12px'>If OK it goes to {h.escape(go)}</div>"
            "<label><b>Reason</b> <span class='m'>(needed for 2 and 3)</span></label>"
            "<textarea name='reason' placeholder='e.g. Machine MAC-12 shows 0 production - stop codes missing in NAV'></textarea>"
            "<p><button type='submit'>Submit</button></p></form>")
    return _page("Report approval", head + form)


@api.post("/review/{ref}", response_class=HTMLResponse)
def review_submit(ref: str, t: str = Form(""), choice: str = Form(""), reason: str = Form(""), db: Session = Depends(get_db)):
    import html as h
    a = _review_check(ref, t, db)
    back = f"<p><a href='{a.ref}?t={h.escape(t)}&c={h.escape(choice)}'>&larr; back</a></p>"
    try:
        r = reports.decide(db, ref, choice, reason, _who(db), "mail")
    except HTTPException as e:
        return _page("Report approval", f"<h1>Report approval</h1><p class='err'>{h.escape(str(e.detail))}</p>{back}")
    return _page("Report approval", f"<h1>Done</h1><p class='ok'>{h.escape(r['message'])}</p><p class='m'>You can close this page.</p>")


@api.get("/review/{ref}/report", response_class=HTMLResponse)
def review_report(ref: str, t: str = "", db: Session = Depends(get_db)):
    a = _review_check(ref, t, db)
    return HTMLResponse(config.from_db(a.html_path).read_text(encoding="utf-8"))


@api.get("/approvals/{ref}/preview")
def preview(ref: str, u: User = Depends(need("viewer", "uploader")), db: Session = Depends(get_db)):
    a = db.get(Approval, ref)
    if not a:
        raise HTTPException(404, "Not found.")
    return Response(config.from_db(a.html_path).read_text(encoding="utf-8"), media_type="text/html")


@api.get("/files")
def files(u: User = Depends(need("viewer", "uploader"))):
    root = config.OUTPUT_DIR
    out = []
    for p in sorted(root.rglob("*.xlsx"), key=lambda x: x.stat().st_mtime, reverse=True)[:300]:
        out.append(dict(path=str(p.relative_to(root)).replace("\\", "/"), name=p.name, size=p.stat().st_size,
                        modified=datetime.fromtimestamp(p.stat().st_mtime).isoformat(), all_days=p.parent == root))
    return out


@api.get("/files/download")
def download(path: str, u: User = Depends(need("viewer", "uploader"))):
    root = config.OUTPUT_DIR.resolve()
    p = (root / path).resolve()
    if root not in p.parents or not p.is_file():
        raise HTTPException(404, "File not found.")
    return FileResponse(p, filename=p.name)


# ── settings (admin) ───────────────────────────────────────────────────────
@api.get("/settings/recipients")
def get_recipients(u: User = Depends(need("admin")), db: Session = Depends(get_db)):
    return kv.recipients(db)


@api.put("/settings/recipients")
def put_recipients(data: dict, u: User = Depends(need("admin")), db: Session = Depends(get_db)):
    import re
    clean = {}
    for k in kv.DEFAULT_RECIPIENTS:
        vals = [str(x).strip().lower() for x in (data.get(k) or []) if str(x).strip()]
        bad = [x for x in vals if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", x)]
        if bad:
            raise HTTPException(400, f"Not an e-mail address: {', '.join(bad)}")
        clean[k] = vals
    if not clean["approver"]:
        raise HTTPException(400, "At least one approver is needed.")
    old = kv.recipients(db)
    kv.put(db, "recipients", clean)
    workers.log(db, u.name, "Settings", "Updated", "Recipients",
                "; ".join(f"{k}: {', '.join(old.get(k, [])) or '-'} → {', '.join(v) or '-'}" for k, v in clean.items() if old.get(k) != v))
    db.commit()
    return {"message": "Recipients saved."}


@api.get("/settings/norms")
def norms_info(u: User = Depends(need("admin"))):
    p = config.NORMS_FILE
    return {"exists": p.exists(), "name": p.name, "modified": datetime.fromtimestamp(p.stat().st_mtime).isoformat() if p.exists() else None}


class IntakeIn(BaseModel):
    enabled: bool = True
    senders: list[str]
    start: str = "09:00"
    end: str = "17:30"


@api.get("/settings/intake")
def get_intake(u: User = Depends(need("admin")), db: Session = Depends(get_db)):
    return intake.status(db)


@api.put("/settings/intake")
def put_intake(data: IntakeIn, u: User = Depends(need("admin")), db: Session = Depends(get_db)):
    import re
    senders = list(dict.fromkeys(x.strip().lower() for x in data.senders if x.strip()))
    if not senders:
        raise HTTPException(400, "Enter at least one DPR sender e-mail.")
    bad = [x for x in senders if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", x)]
    if bad:
        raise HTTPException(400, f"Not a valid e-mail: {', '.join(bad)}")
    for t in (data.start, data.end):
        if not re.match(r"^([01]?\d|2[0-3]):[0-5]\d$", t.strip()):
            raise HTTPException(400, "Times as HH:MM, e.g. 09:00 and 17:30.")
    if tuple(map(int, data.start.split(":"))) >= tuple(map(int, data.end.split(":"))):
        raise HTTPException(400, "The start time must be before the end time.")
    new = {"enabled": data.enabled, "senders": senders, "start": data.start.strip().zfill(5), "end": data.end.strip().zfill(5)}
    kv.put(db, "intake", new)
    workers.log(db, u.name, "Settings", "Updated", "DPR mail check",
                f"senders {', '.join(senders)}, {new['start']}-{new['end']}, {'on' if new['enabled'] else 'off'}"); db.commit()
    return {"message": f"Saved: DER reads mails from {', '.join(senders)} every day {new['start']}-{new['end']}" + ("" if new["enabled"] else " (switched OFF)") + "."}


@api.post("/settings/intake/check")
def intake_now(u: User = Depends(need("admin")), db: Session = Depends(get_db)):
    try:
        return intake.check(db, force=True)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(400, f"Mail check failed: {exc}")


@api.post("/settings/norms")
async def norms_upload(file: UploadFile = File(...), u: User = Depends(need("admin")), db: Session = Depends(get_db)):
    data = await file.read()
    tmp = config.NORMS_FILE.with_suffix(".upload.xlsx")
    tmp.write_bytes(data)
    try:
        from engine import norms
        N, _ = norms.load(tmp)
    except Exception as exc:
        tmp.unlink(missing_ok=True)
        raise HTTPException(400, f"This is not a valid Final Norms file (sheet 'Final Norms', header row 4): {exc}")
    if config.NORMS_FILE.exists():
        bak = config.NORMS_FILE.parent / "backup"; bak.mkdir(exist_ok=True)
        shutil.copy2(config.NORMS_FILE, bak / f"NIBL_Final_Norms_{datetime.now():%Y%m%d_%H%M%S}.xlsx")
    if config.NORMS_FILE.exists():
        import os, stat
        os.chmod(config.NORMS_FILE, stat.S_IREAD | stat.S_IWRITE)   # a copied read-only file would block the replace on Windows
    tmp.replace(config.NORMS_FILE)
    workers.log(db, u.name, "Settings", "Updated", "Final Norms", f"{file.filename} ({len(N)} norm combinations)"); db.commit()
    return {"message": f"Final Norms updated: {len(N)} machine + operation + part combinations."}


app.include_router(api)
