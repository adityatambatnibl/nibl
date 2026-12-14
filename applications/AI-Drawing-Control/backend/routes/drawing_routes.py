"""
Drawing Control API  -  /api/drawings/...  (also reachable as /npd/api/drawings/...)

Access (decided by the Drawing admin, stored in nibl_drawing.drawing.users):
  approved user   open the app, search, view, confirm / deny
  approved admin  everything above + upload, revise, folders, users, email list, records
"""

from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, Field

from database.connection import db
from models.user import User
from services import drawing_service as svc
from services import folder_sync_service, notification_service, storage_service
from utils.deps import get_current_user, get_identity

router = APIRouter(prefix="/drawings", tags=["Drawing Control"])


# ── access dependencies ─────────────────────────────────────────────────────

async def dc_user(user: User = Depends(get_current_user)) -> User:
    if not svc.can_view(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have access to Drawing Control.")
    return user


async def dc_admin(user: User = Depends(get_current_user)) -> User:
    if not svc.is_dc_admin(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the drawing administrator can do this.")
    return user


def _ids(raw: str | None) -> list[str]:
    return [x.strip() for x in (raw or "").split(",") if x.strip()]


async def _with_upload_cleanup(coro):
    """If the request fails after the PDF was written, remove the file again."""
    try:
        return await coro
    except Exception:
        await storage_service.delete(db().info.pop("dc_uploaded", []))
        raise


# ── notifications (the bell) ────────────────────────────────────────────────

@router.get("/notifications")
async def notifications(user: User = Depends(dc_user)):
    return await notification_service.list_for(user)


@router.get("/notifications/unread-count")
async def notifications_unread(user: User = Depends(dc_user)):
    return {"count": await notification_service.unread_count(user)}


@router.post("/notifications/read-all", status_code=204)
async def notifications_read_all(user: User = Depends(dc_user)):
    await notification_service.mark_all_read(user)


@router.post("/notifications/{notification_id}/read", status_code=204)
async def notification_read(notification_id: str, user: User = Depends(dc_user)):
    await notification_service.mark_read(notification_id, user)


@router.delete("/notifications", status_code=204)
async def notifications_delete(user: User = Depends(dc_user)):
    await notification_service.delete_all(user)


# ── session / dashboard ─────────────────────────────────────────────────────

@router.get("/me")
async def me(user: User | None = Depends(get_identity)):
    """Works for pending users too, so the app can say why it will not open."""
    if user is None:
        return {"can_view": False, "is_admin": False, "status": "missing"}
    return {
        "id": str(user.id), "name": user.name, "email": user.email, "status": user.status,
        "can_view": svc.can_view(user), "is_admin": svc.is_dc_admin(user),
        "employee_code": user.employee_code, "department": user.department,
        "member_since": user.created_at.isoformat() if user.created_at else None,
        **(await svc.profile_stats(user) if svc.can_view(user) else {}),
    }


@router.get("/counts")
async def counts(user: User = Depends(dc_user)):
    return await svc.counts(user)


@router.get("/reviews/mine")
async def my_reviews(user: User = Depends(dc_user)):
    return await svc.my_reviews(user)


# ── folders ─────────────────────────────────────────────────────────────────

class FolderIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    parent_id: str | None = None


class FolderRename(BaseModel):
    name: str = Field(min_length=1, max_length=60)


@router.get("/folders")
async def folders(user: User = Depends(dc_user)):
    return await svc.list_folders(user)


@router.post("/folders", status_code=201)
async def create_folder(data: FolderIn, user: User = Depends(dc_admin)):
    f = await svc.create_folder(data.name, data.parent_id, user)
    return {"id": str(f.id), "name": f.name, "parent_id": str(f.parent_id) if f.parent_id else None}


@router.put("/folders/{folder_id}")
async def rename_folder(folder_id: str, data: FolderRename, user: User = Depends(dc_admin)):
    f = await svc.rename_folder(folder_id, data.name, user)
    return {"id": str(f.id), "name": f.name}


class FolderMoveIn(BaseModel):
    parent_id: str | None = None      # None = top level


@router.post("/folders/{folder_id}/move")
async def move_folder(folder_id: str, data: FolderMoveIn, user: User = Depends(dc_admin)):
    f = await svc.move_folder(folder_id, data.parent_id, user)
    return {"id": str(f.id), "parent_id": str(f.parent_id) if f.parent_id else None}


@router.delete("/folders/{folder_id}", status_code=204)
async def delete_folder(folder_id: str, user: User = Depends(dc_admin)):
    await svc.delete_folder(folder_id, user)


# ── users, access and email list (admin) ────────────────────────────────────

class StatusIn(BaseModel):
    status: str          # approved | rejected | pending


class RoleIn(BaseModel):
    role: str            # admin | user


class ListIn(BaseModel):
    on: bool


@router.get("/users")
async def users(_: User = Depends(dc_admin)):
    return await svc.list_users()


@router.put("/users/{user_id}/status")
async def set_status(user_id: str, data: StatusIn, admin: User = Depends(dc_admin)):
    return await svc.set_status(user_id, data.status, admin)


@router.put("/users/{user_id}/role")
async def set_role(user_id: str, data: RoleIn, admin: User = Depends(dc_admin)):
    return await svc.set_role(user_id, data.role, admin)


@router.put("/users/{user_id}/email-list")
async def set_on_list(user_id: str, data: ListIn, admin: User = Depends(dc_admin)):
    return await svc.set_on_list(user_id, data.on, admin)


@router.get("/email-list")
async def email_list(_: User = Depends(dc_admin)):
    return await svc.reviewer_list()


# ── records (admin) ─────────────────────────────────────────────────────────

@router.get("/records")
async def records(
    q: str = "", status_filter: str = Query("all", alias="status"),
    page: int = 1, size: int = 25, _: User = Depends(dc_admin),
):
    return await svc.records(q, status_filter, page, size, locked=False)


@router.get("/locked")
async def locked(q: str = "", page: int = 1, size: int = 25, _: User = Depends(dc_admin)):
    return await svc.records(q, "all", page, size, locked=True)


@router.get("/downloads")
async def downloads(
    q: str = "", action: str | None = None,
    date_from: str | None = Query(None, alias="from"), date_to: str | None = Query(None, alias="to"),
    page: int = 1, size: int = 25, _: User = Depends(dc_admin),
):
    return await svc.access_log(q, action, date_from, date_to, page, size)


@router.get("/audit")
async def audit(q: str = "", page: int = 1, size: int = 25, drawing_id: str | None = None,
                _: User = Depends(dc_admin)):
    return await svc.audit(q, page, size, drawing_id)


@router.get("/audit/export")
async def audit_export(q: str = "", oldest: int | None = Query(None, ge=1, le=1000), _: User = Depends(dc_admin)):
    """Admin: the Audit History as an Excel file (everything matching the search, or the oldest n entries)."""
    from datetime import datetime as _dt
    data, n = await svc.audit_export(q, oldest)
    name = f"Drawing_Control_Audit_{'oldest_' + str(n) + '_' if oldest else ''}{_dt.now():%Y-%m-%d_%H%M}.xlsx"
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store",
                             "Access-Control-Expose-Headers": "Content-Disposition"})


class PurgeIn(BaseModel):
    count: int


@router.post("/audit/purge")
async def audit_purge(data: PurgeIn, user: User = Depends(dc_admin)):
    """Admin: delete the oldest 100 / 500 / 1000 Audit History entries (one permanent entry records it)."""
    return await svc.audit_purge(data.count, user)


# ── revisions: decide, remind, file ─────────────────────────────────────────

class DecisionIn(BaseModel):
    decision: str            # confirm | deny
    reason: str | None = Field(default=None, max_length=1000)


@router.post("/revisions/{revision_id}/decision")
async def decide(revision_id: str, data: DecisionIn, user: User = Depends(dc_user)):
    mapping = {"confirm": "confirmed", "deny": "denied"}
    if data.decision not in mapping:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Decision must be confirm or deny.")
    return await svc.decide(revision_id, user, mapping[data.decision], data.reason)


@router.post("/revisions/{revision_id}/remind")
async def remind(revision_id: str, user: User = Depends(dc_admin)):
    return {"reminded": await svc.resend_requests(revision_id, user)}


@router.get("/revisions/{revision_id}/file")
async def revision_file(revision_id: str, request: Request, download: bool = False,
                        user: User = Depends(dc_user)):
    content, rv, d = await svc.open_file(
        revision_id, user, "download" if download else "view",
        request.client.host if request.client else None,
    )
    # The file keeps the name it was uploaded with (fallback: drawing no + revision).
    name = (rv.original_filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip() or (f"{d.drawing_no}.pdf" if rv.rev_label in ("", svc.FIRST_REV) else f"{d.drawing_no}_Rev_{rv.rev_label}.pdf")
    if not name.lower().endswith(".pdf"):
        name += ".pdf"
    if rv.locked:
        name = f"OBSOLETE - {name}"
    disposition = "attachment" if download else "inline"
    return Response(
        content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(name)}",
            "Cache-Control": "no-store",
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


class ZipIn(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=100)


@router.post("/download-zip")
async def download_zip(data: ZipIn, request: Request, user: User = Depends(dc_user)):
    """Several drawings in one .zip - every file is logged in the Download Log like a single download."""
    content, count = await svc.download_many(data.ids, user, request.client.host if request.client else None)
    name = f"Drawings_{count}_{datetime.now(timezone(timedelta(hours=5, minutes=30))):%Y-%m-%d_%H%M}.zip"
    return Response(content, media_type="application/zip", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}",
        "Cache-Control": "no-store",
        "Access-Control-Expose-Headers": "Content-Disposition",
    })


class SyncIn(BaseModel):
    confirm: bool = False


@router.post("/sync")
async def sync_library(data: SyncIn, user: User = Depends(dc_admin)):
    """Admin "Sync" button: make the app match the drawings folder (new, moved and deleted PDFs, folders)."""
    return await folder_sync_service.full_sync(user, data.confirm)


# ── drawings ────────────────────────────────────────────────────────────────

@router.get("")
async def search(
    q: str = "", field: str = "all", status_filter: str = Query("all", alias="status"),
    folder_id: str | None = None, include_sub: bool = True,
    sort: str = "updated", dir: str = "desc", page: int = 1, size: int = 10,
    user: User = Depends(dc_user),
):
    # PDFs copied into data/drawings/<folder>/ appear (approved) on the next refresh of the list.
    await folder_sync_service.sync()
    return await svc.search(user, q, field, status_filter, folder_id, include_sub, sort, dir, page, size)


@router.post("", status_code=201)
async def upload(
    file: UploadFile = File(...),
    folder_id: str = Form(...),
    reviewer_ids: str = Form(""),
    drawing_number: str = Form(""),
    rev_label: str = Form(""),
    rev_date: str = Form(""),
    user: User = Depends(dc_admin),
):
    """New drawing: PDF + folder + drawing number + revision (Nil, A-Z) + revision date (+ who gets the mail).
    The drawing's name is the file name."""
    d = await _with_upload_cleanup(svc.upload_new(file, folder_id, user, _ids(reviewer_ids),
                                                  drawing_number, rev_label, rev_date))
    return {"id": str(d.id), "drawing_no": d.drawing_no}


@router.get("/{drawing_id}")
async def detail(drawing_id: str, revision_id: str | None = None, user: User = Depends(dc_user)):
    return await svc.detail(drawing_id, user, revision_id)


class DetailsIn(BaseModel):
    item_code: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=300)
    folder_id: str


@router.put("/{drawing_id}")
async def update_details(drawing_id: str, data: DetailsIn, user: User = Depends(dc_admin)):
    d = await svc.update_details(drawing_id, data.item_code, data.description, data.folder_id, user)
    return {"id": str(d.id)}


class InfoIn(BaseModel):
    drawing_number: str | None = Field(default=None, max_length=200)
    revision_id: str | None = None
    rev_date: str | None = Field(default=None, max_length=20)


@router.put("/{drawing_id}/info")
async def edit_info(drawing_id: str, data: InfoIn, user: User = Depends(dc_admin)):
    """Admin: correct the drawing number and/or a revision's date (the pencil on the drawing page)."""
    return await svc.edit_info(drawing_id, user, data.drawing_number, data.revision_id, data.rev_date)


class MailPreviewIn(BaseModel):
    file_name: str = ""
    drawing_id: str | None = None          # set = revise, empty = new drawing
    reviewer_ids: list[str] = []
    rev_label: str = ""
    drawing_number: str = ""
    rev_date: str = ""


@router.post("/mail-preview")
async def mail_preview(data: MailPreviewIn, user: User = Depends(dc_admin)):
    """Admin: see the confirmation mail and its recipients before uploading. Nothing is sent."""
    return await svc.mail_preview(user, data.file_name, data.drawing_id, data.reviewer_ids or None,
                                  data.rev_label, data.drawing_number, data.rev_date)


@router.post("/{drawing_id}/revise")
async def revise(
    drawing_id: str,
    file: UploadFile = File(...),
    reviewer_ids: str = Form(""),
    confirm_name: bool = Form(False),
    rev_label: str = Form(""),
    rev_date: str = Form(""),
    user: User = Depends(dc_admin),
):
    """New revision: PDF + revision (empty = next letter) + revision date (+ who gets the mail)."""
    d = await _with_upload_cleanup(svc.revise(drawing_id, file, user, _ids(reviewer_ids), confirm_name,
                                              rev_label, rev_date))
    return {"id": str(d.id), "rev_label": d.current_rev_label}


class DeleteIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class MoveIn(BaseModel):
    folder_id: str


@router.post("/{drawing_id}/move")
async def move_drawing(drawing_id: str, data: MoveIn, user: User = Depends(dc_admin)):
    d = await svc.move_drawing(drawing_id, data.folder_id, user)
    return {"id": str(d.id), "folder_id": str(d.folder_id)}


@router.post("/{drawing_id}/delete", status_code=204)
async def delete_drawing(drawing_id: str, data: DeleteIn, user: User = Depends(dc_admin)):
    """Soft delete: hidden from everyone, kept for the record, can be restored."""
    await svc.delete_drawing(drawing_id, data.reason, user)


@router.post("/{drawing_id}/restore")
async def restore_drawing(drawing_id: str, user: User = Depends(dc_admin)):
    d = await svc.restore_drawing(drawing_id, user)
    return {"id": str(d.id), "status": d.status}
