"""
Admin hub (button next to Profile): who may manage which project, and the roles of projects whose
permissions are kept centrally (registry "admin": {"mode": "roles"}, e.g. DER).

Projects with their own admin screen (registry "admin": {"mode": "link"}, e.g. OIPM) are only
linked; the hub asks the project whether the person is an admin there (admin.check_path).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import httpx
from fastapi import HTTPException, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.project_role import SUPER, ProjectAccessRequest, ProjectRole, ProjectRoleLog
from app.models.user import PortalUser
from app.services import project_service

log = logging.getLogger("portal.adminhub")
TIMEOUT = httpx.Timeout(4.0, connect=2.0)


# ── registry helpers ───────────────────────────────────────────────────────
def admin_projects() -> list[dict]:
    return [p for p in project_service.registry() if p.get("admin") and p.get("status", "active") != "hidden"]


def role_defs(p: dict) -> list[dict]:
    return list((p.get("admin") or {}).get("roles") or [])


def _project(pid: str) -> dict:
    p = project_service.get_project(pid)
    if not p or not p.get("admin"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown project.")
    return p


# ── who is who ─────────────────────────────────────────────────────────────
def roles_of(db: Session, user_id, project_id: str) -> list[str]:
    return [r.role for r in db.query(ProjectRole).filter(ProjectRole.user_id == user_id, ProjectRole.project_id == project_id)]


def is_super(db: Session, user: PortalUser) -> bool:
    if user.is_admin:                           # portal admin = super admin of the hub
        return True
    return db.get(ProjectRole, (user.id, SUPER[0], SUPER[1])) is not None


def _label(u: PortalUser) -> str:
    return f"{u.full_name} ({u.email})"


def _log(db: Session, by: PortalUser | str, pid: str, user: PortalUser | None, action: str, detail: str = ""):
    db.add(ProjectRoleLog(by_email=by if isinstance(by, str) else by.email, project_id=pid, user_id=user.id if user else None,
                          user_label=_label(user) if user else "-", action=action, detail=detail))


def seed(db: Session) -> None:
    """HUB_SUPERADMINS (default yash.davkhar@nibl.in): super admin + admin of every project managed here."""
    changed = False
    for email in settings.HUB_SUPERADMINS:
        u = db.query(PortalUser).filter(func.lower(PortalUser.email) == email).first()
        if not u:
            continue
        if db.get(ProjectRole, (u.id, SUPER[0], SUPER[1])) is None:
            db.add(ProjectRole(user_id=u.id, project_id=SUPER[0], role=SUPER[1], granted_by="setup"))
            _log(db, "setup", SUPER[0], u, "granted", "super admin (HUB_SUPERADMINS)")
            changed = True
        for p in admin_projects():
            if (p["admin"].get("mode") == "roles" and any(r["id"] == "admin" for r in role_defs(p))
                    and db.get(ProjectRole, (u.id, p["id"], "admin")) is None):
                db.add(ProjectRole(user_id=u.id, project_id=p["id"], role="admin", granted_by="setup"))
                _log(db, "setup", p["id"], u, "granted", "admin (first administrator)")
                changed = True
    if changed:
        db.commit()


async def _link_admin(p: dict, user_id) -> bool:
    """Ask a project with its own admin screen whether this person is an admin there."""
    a = p.get("admin") or {}
    be = p.get("backend") or {}
    if not a.get("check_path") or not be.get("base_url"):
        return False
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.get(be["base_url"].rstrip("/") + a["check_path"].format(user_id=user_id),
                            headers={"X-Portal-Key": settings.PORTAL_SERVICE_KEY})
        return r.status_code == 200 and bool(r.json().get("is_admin"))
    except (httpx.HTTPError, ValueError):
        return False


async def overview(db: Session, user: PortalUser) -> dict:
    """What the Admin button shows for this person (empty list = no Admin button)."""
    seed(db)
    sup = is_super(db, user)
    tiles = []
    for p in admin_projects():
        a = p["admin"]
        if a.get("mode") == "roles":
            mine = roles_of(db, user.id, p["id"])
            if not (sup or "admin" in mine):
                continue
            pending = db.query(ProjectAccessRequest).filter(ProjectAccessRequest.project_id == p["id"],
                                                            ProjectAccessRequest.status == "pending").count()
            members = db.query(func.count(func.distinct(ProjectRole.user_id))).filter(ProjectRole.project_id == p["id"]).scalar()
            tiles.append(dict(id=p["id"], name=p["name"], subtitle=p.get("subtitle", ""), mode="roles", url=None,
                              members=members, pending=pending, my_roles=mine))
        elif a.get("mode") == "link":
            if not (sup or await _link_admin(p, user.id)):
                continue
            tiles.append(dict(id=p["id"], name=p["name"], subtitle=p.get("subtitle", ""), mode="link", url=a.get("url"),
                              label=a.get("label") or f"Open {p['name']} admin", note=a.get("note", ""), members=None, pending=0, my_roles=[]))
    return {"is_super": sup, "projects": tiles, "portal_users": bool(user.is_admin)}


def require_manager(db: Session, user: PortalUser, pid: str) -> dict:
    p = _project(pid)
    if p["admin"].get("mode") != "roles":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{p['name']} manages its users in its own admin screen.")
    if not (is_super(db, user) or "admin" in roles_of(db, user.id, pid)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Only a {p['name']} administrator can do this.")
    return p


def _u(u: PortalUser) -> dict:
    return dict(id=str(u.id), full_name=u.full_name, email=u.email, employee_code=u.employee_code,
                department=u.department, is_active=u.is_active)


def project_detail(db: Session, user: PortalUser, pid: str) -> dict:
    p = require_manager(db, user, pid)
    rows = (db.query(ProjectRole, PortalUser).join(PortalUser, PortalUser.id == ProjectRole.user_id)
            .filter(ProjectRole.project_id == pid).all())
    members: dict[str, dict] = {}
    for r, u in rows:
        m = members.setdefault(str(u.id), {**_u(u), "roles": [], "granted": []})
        m["roles"].append(r.role)
        m["granted"].append(f"{r.role}: {r.granted_by or '-'} {r.granted_at:%d-%b-%Y}")
    req = (db.query(ProjectAccessRequest, PortalUser).join(PortalUser, PortalUser.id == ProjectAccessRequest.user_id)
           .filter(ProjectAccessRequest.project_id == pid).order_by(ProjectAccessRequest.requested_at.desc()).all())
    return dict(project=dict(id=p["id"], name=p["name"], subtitle=p.get("subtitle", "")), roles=role_defs(p),
                members=sorted(members.values(), key=lambda m: m["full_name"].lower()),
                requests=[{**_u(u), "status": r.status, "note": r.note, "requested_at": r.requested_at.isoformat(),
                           "decided_by": r.decided_by} for r, u in req if str(u.id) not in members])


def search_users(db: Session, q: str) -> list[dict]:
    q = (q or "").strip().lower()
    query = db.query(PortalUser).filter(PortalUser.is_active.is_(True))
    if q:
        like = f"%{q}%"
        query = query.filter(or_(func.lower(PortalUser.full_name).like(like), func.lower(PortalUser.email).like(like),
                                 func.lower(PortalUser.employee_code).like(like)))
    return [_u(u) for u in query.order_by(PortalUser.full_name).limit(25)]


def set_roles(db: Session, by: PortalUser, pid: str, user_id: str, roles: list[str]) -> dict:
    p = require_manager(db, by, pid)
    allowed = {r["id"] for r in role_defs(p)}
    bad = [r for r in roles if r not in allowed]
    if bad:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown role(s): {', '.join(bad)}")
    target = db.get(PortalUser, project_service_uuid(user_id))
    if not target:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
    old = set(roles_of(db, target.id, pid))
    new = set(roles)
    if "admin" in old and "admin" not in new:
        others = db.query(ProjectRole).filter(ProjectRole.project_id == pid, ProjectRole.role == "admin",
                                              ProjectRole.user_id != target.id).count()
        if not others:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{p['name']} needs at least one administrator.")
    for r in old - new:
        db.query(ProjectRole).filter_by(user_id=target.id, project_id=pid, role=r).delete()
    for r in new - old:
        db.add(ProjectRole(user_id=target.id, project_id=pid, role=r, granted_by=by.email))
    names = {r["id"]: r["label"] for r in role_defs(p)}
    if old != new:
        detail = (f"{', '.join(names[r] for r in sorted(old)) or 'no access'} → {', '.join(names[r] for r in sorted(new)) or 'no access'}")
        _log(db, by, pid, target, "removed" if not new else ("granted" if not old else "changed"), detail)
    reqrow = db.get(ProjectAccessRequest, (target.id, pid))
    if reqrow and new:
        db.delete(reqrow)                       # request answered by giving access
    db.commit()
    return {"message": f"{target.full_name}: " + (", ".join(names[r] for r in sorted(new)) or "access removed") + "."}


def reject_request(db: Session, by: PortalUser, pid: str, user_id: str, note: str = "") -> dict:
    require_manager(db, by, pid)
    r = db.get(ProjectAccessRequest, (project_service_uuid(user_id), pid))
    if not r:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found.")
    r.status, r.decided_by, r.decided_at, r.note = "rejected", by.email, datetime.now(timezone.utc), note or r.note
    _log(db, by, pid, db.get(PortalUser, r.user_id), "rejected", note or "access request rejected")
    db.commit()
    return {"message": "Request rejected."}


def request_access(db: Session, user: PortalUser, pid: str, note: str = "") -> dict:
    p = project_service.get_project(pid)
    if not p or p.get("access_mode") != "portal_roles":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Access to this application is requested inside the application.")
    if roles_of(db, user.id, pid):
        return {"message": f"You already have access to {p['name']}."}
    r = db.get(ProjectAccessRequest, (user.id, pid))
    if r is None:
        db.add(ProjectAccessRequest(user_id=user.id, project_id=pid, status="pending", note=note or None))
    else:
        r.status, r.note, r.requested_at, r.decided_by, r.decided_at = "pending", note or r.note, datetime.now(timezone.utc), None, None
    _log(db, user, pid, user, "requested", note)
    db.commit()
    return {"message": f"Request sent to the {p['name']} administrator."}


def access(db: Session, user_id, pid: str) -> str:
    """Card status for projects with "access_mode": "portal_roles"."""
    if db.query(ProjectRole).filter(ProjectRole.user_id == user_id, ProjectRole.project_id == pid).first():
        return "approved"
    r = db.get(ProjectAccessRequest, (user_id, pid))
    if r is not None and r.status == "rejected":
        return "rejected"
    return "pending" if r is not None else "request"


def history(db: Session, user: PortalUser, pid: str) -> list[dict]:
    require_manager(db, user, pid)
    rows = db.query(ProjectRoleLog).filter(ProjectRoleLog.project_id == pid).order_by(ProjectRoleLog.at.desc()).limit(500)
    return [dict(at=r.at.isoformat(), by=r.by_email, user=r.user_label, action=r.action, detail=r.detail or "") for r in rows]


def superadmins(db: Session, user: PortalUser) -> list[dict]:
    if not is_super(db, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a super admin can do this.")
    rows = (db.query(PortalUser).join(ProjectRole, ProjectRole.user_id == PortalUser.id)
            .filter(ProjectRole.project_id == SUPER[0], ProjectRole.role == SUPER[1]).all())
    return [_u(u) for u in rows]


def set_super(db: Session, by: PortalUser, user_id: str, on: bool) -> dict:
    if not is_super(db, by):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a super admin can do this.")
    t = db.get(PortalUser, project_service_uuid(user_id))
    if not t:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
    row = db.get(ProjectRole, (t.id, SUPER[0], SUPER[1]))
    if on and row is None:
        db.add(ProjectRole(user_id=t.id, project_id=SUPER[0], role=SUPER[1], granted_by=by.email))
        _log(db, by, SUPER[0], t, "granted", "super admin")
    elif not on and row is not None:
        if db.query(ProjectRole).filter_by(project_id=SUPER[0], role=SUPER[1]).count() <= 1:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "At least one super admin is needed.")
        db.delete(row)
        _log(db, by, SUPER[0], t, "removed", "super admin")
    db.commit()
    return {"message": f"{t.full_name} is {'now' if on else 'no longer'} a super admin."}


def internal_roles(db: Session, user_id: str, pid: str) -> dict:
    u = db.get(PortalUser, project_service_uuid(user_id))
    if not u:
        return {"exists": False, "roles": [], "is_super": False}
    return {"exists": True, "is_active": u.is_active, "roles": roles_of(db, u.id, pid), "is_super": is_super(db, u),
            "full_name": u.full_name, "email": u.email, "employee_code": u.employee_code}


def internal_members(db: Session, pid: str, role: str | None = None) -> list[dict]:
    q = (db.query(ProjectRole, PortalUser).join(PortalUser, PortalUser.id == ProjectRole.user_id)
         .filter(ProjectRole.project_id == pid, PortalUser.is_active.is_(True)))
    if role:
        q = q.filter(ProjectRole.role == role)
    out: dict[str, dict] = {}
    for r, u in q.all():
        out.setdefault(str(u.id), {**_u(u), "roles": []})["roles"].append(r.role)
    return list(out.values())


def project_service_uuid(v):
    import uuid
    try:
        return uuid.UUID(str(v))
    except (ValueError, TypeError):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
