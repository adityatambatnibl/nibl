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

from fastapi import APIRouter, Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import ROLE_LABEL, User, current_user, need
from app.db import Base, SessionLocal, engine, get_db
from app.models import Approval, Upload
from app.services import alerts, hr_mail, kv, reports, workers
from app.settings import settings
from engine import config

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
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
        scheduler.add_job(_job(reports.check_mail_approvals, "Approval mail check"), "interval", seconds=settings.APPROVAL_CHECK_SECONDS,
                          id="approvals", coalesce=True, max_instances=1)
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
