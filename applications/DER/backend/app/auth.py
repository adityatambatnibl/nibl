"""
Who is calling? The browser sends the portal access token (Bearer, checked with PORTAL_JWT_SECRET).
DER roles (admin / uploader / hr / viewer) are kept centrally in the portal Admin hub; we ask the
portal (internal API, X-Portal-Key) and keep the answer 30 seconds.
"""
import time
from dataclasses import dataclass, field

import httpx
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

from app.settings import settings

bearer = HTTPBearer(auto_error=False)
_cache: dict[str, tuple[float, dict]] = {}
ROLE_LABEL = {"admin": "Admin", "uploader": "DPR uploader", "hr": "HR (worker master)", "viewer": "Report viewer"}


@dataclass
class User:
    id: str
    email: str
    name: str
    employee_code: str = ""
    roles: list[str] = field(default_factory=list)
    is_super: bool = False

    def has(self, *roles: str) -> bool:
        return self.is_super or "admin" in self.roles or any(r in self.roles for r in roles)

    @property
    def effective(self) -> list[str]:
        return list(ROLE_LABEL) if (self.is_super or "admin" in self.roles) else self.roles


def _roles(user_id: str) -> dict:
    hit = _cache.get(user_id)
    if hit and hit[0] > time.time():
        return hit[1]
    try:
        r = httpx.get(f"{settings.PORTAL_INTERNAL_URL.rstrip('/')}/internal/roles/{user_id}", params={"project": "der"},
                      headers={"X-Portal-Key": settings.PORTAL_SERVICE_KEY}, timeout=5)
        r.raise_for_status()
        data = r.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The portal is not reachable - please try again in a minute.")
    _cache[user_id] = (time.time() + 30, data)
    return data


def current_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer)) -> User:
    if cred is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in.")
    try:
        p = jwt.decode(cred.credentials, settings.PORTAL_JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your session has expired. Please sign in again.")
    if p.get("type") != "access" or not p.get("sub"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid session.")
    d = _roles(str(p["sub"]))
    if not d.get("exists") or not d.get("is_active", True):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your portal account is not active.")
    u = User(id=str(p["sub"]), email=d.get("email", ""), name=d.get("full_name", ""), employee_code=d.get("employee_code") or "",
             roles=d.get("roles", []), is_super=bool(d.get("is_super")))
    if not (u.roles or u.is_super):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have access to DER. Ask a DER administrator (Admin button in the portal).")
    return u


def need(*roles: str):
    """Dependency: the person must hold one of these roles (admin and super admin always pass)."""
    def dep(u: User = Depends(current_user)) -> User:
        if not u.has(*roles):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission for this in DER (" +
                                " / ".join(ROLE_LABEL[r] for r in roles) + " needed).")
        return u
    return dep
