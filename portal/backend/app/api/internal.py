"""/portal-api/internal/* - called by applications (server to server, X-Portal-Key)."""
from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.database import get_db
from app.schemas.user import InternalPasswordIn
from app.services import auth_service, user_service

router = APIRouter(prefix="/internal", tags=["Internal (applications)"])


def _key(x_portal_key: str | None = Header(default=None)):
    if not settings.PORTAL_SERVICE_KEY or x_portal_key != settings.PORTAL_SERVICE_KEY:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid portal service key.")


@router.post("/users/{user_id}/password", dependencies=[Depends(_key)])
def set_password(user_id: str, data: InternalPasswordIn, db: Session = Depends(get_db)):
    """OIPM admin 'change password' keeps working: the new password becomes the sign-in password."""
    auth_service.set_password(db, user_service.get(db, user_id), data.new_password)
    return {"message": "Password updated."}


@router.get("/roles/{user_id}", dependencies=[Depends(_key)])
def roles(user_id: str, project: str, db: Session = Depends(get_db)):
    """An application with central permissions (e.g. DER) asks: which roles does this person have here?"""
    from app.services import admin_hub_service
    return admin_hub_service.internal_roles(db, user_id, project)


@router.get("/projects/{project_id}/members", dependencies=[Depends(_key)])
def members(project_id: str, role: str | None = None, db: Session = Depends(get_db)):
    from app.services import admin_hub_service
    return admin_hub_service.internal_members(db, project_id, role)
