"""/portal-api/admin-hub/* - the Admin button next to Profile (central project permissions)."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.database import get_db
from app.services import admin_hub_service as hub

router = APIRouter(prefix="/admin-hub", tags=["Admin hub"])


class RolesIn(BaseModel):
    roles: list[str]


class NoteIn(BaseModel):
    note: str = ""


class SuperIn(BaseModel):
    on: bool


@router.get("/me")
async def me(user=Depends(get_current_user), db: Session = Depends(get_db)):
    return await hub.overview(db, user)


@router.get("/users")
def users(q: str = "", user=Depends(get_current_user), db: Session = Depends(get_db)):
    if not (hub.is_super(db, user) or any(t["mode"] == "roles" and "admin" in t["my_roles"]
                                          for t in [dict(mode="roles", my_roles=hub.roles_of(db, user.id, p["id"]))
                                                    for p in hub.admin_projects()])):
        from fastapi import HTTPException
        raise HTTPException(403, "Only an administrator can search users.")
    return hub.search_users(db, q)


@router.get("/projects/{pid}")
def project(pid: str, user=Depends(get_current_user), db: Session = Depends(get_db)):
    return hub.project_detail(db, user, pid)


@router.put("/projects/{pid}/members/{user_id}")
def set_roles(pid: str, user_id: str, data: RolesIn, user=Depends(get_current_user), db: Session = Depends(get_db)):
    return hub.set_roles(db, user, pid, user_id, data.roles)


@router.post("/projects/{pid}/requests/{user_id}/reject")
def reject(pid: str, user_id: str, data: NoteIn, user=Depends(get_current_user), db: Session = Depends(get_db)):
    return hub.reject_request(db, user, pid, user_id, data.note)


@router.get("/projects/{pid}/log")
def log(pid: str, user=Depends(get_current_user), db: Session = Depends(get_db)):
    return hub.history(db, user, pid)


@router.get("/superadmins")
def supers(user=Depends(get_current_user), db: Session = Depends(get_db)):
    return hub.superadmins(db, user)


@router.put("/superadmins/{user_id}")
def set_super(user_id: str, data: SuperIn, user=Depends(get_current_user), db: Session = Depends(get_db)):
    return hub.set_super(db, user, user_id, data.on)
