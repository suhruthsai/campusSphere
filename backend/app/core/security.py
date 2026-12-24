from datetime import datetime, timedelta, timezone
from typing import Any, Union, Optional
from jose import jwt, JWTError
from fastapi import Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from backend.app.core.config import settings
from backend.app.db.session import get_db
from backend.app.models.campus import UserModel

import bcrypt

bearer_scheme = HTTPBearer(auto_error=False)

# ── Password helpers ───────────────────────────────────────────────────────────
def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))
    except ValueError:
        return False

def get_password_hash(password: str) -> str:
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

# ── JWT helpers ────────────────────────────────────────────────────────────────
def create_access_token(subject: Union[str, Any], extra: dict = None, expires_delta: timedelta = None) -> str:
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    payload = {"exp": expire, "sub": str(subject), **(extra or {})}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)

def decode_access_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        return None

# ── Browser sign-in: an HttpOnly cookie ────────────────────────────────────────
# The website's token lives in a cookie page scripts can't read, so a script injected into a page can't steal it
# (localStorage would hand it over). Test suites and other programs may still send "Authorization: Bearer".
#
# A browser attaches cookies by itself, so another website could try to make it act as the signed-in person (CSRF).
# Two things stop that: SameSite=Strict (the cookie isn't sent on requests other sites start), and every change
# must carry the X-CampusSphere header, which another site can't add without this server's CORS permission.
SESSION_COOKIE = "campussphere_session"
WEB_HEADER = "x-campussphere"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def from_website(request: Request) -> bool:
    return request.headers.get(WEB_HEADER) == "web"


def _cookie_options(request: Request) -> dict:
    # Secure (HTTPS only) everywhere except plain-http development
    secure = settings.ENVIRONMENT == "production" or request.url.scheme == "https"
    return {"path": settings.API_V1_STR, "httponly": True, "samesite": "strict", "secure": secure}


def set_session_cookie(request: Request, response: Response, token: str) -> None:
    response.set_cookie(SESSION_COOKIE, token, max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60, **_cookie_options(request))


def clear_session_cookie(request: Request, response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, **_cookie_options(request))


def request_token(request: Request, credentials: Optional[HTTPAuthorizationCredentials]) -> Optional[str]:
    """The caller's token: from the Authorization header, else from the cookie."""
    if credentials:
        return credentials.credentials
    token = request.cookies.get(SESSION_COOKIE)
    if token and request.method not in SAFE_METHODS and not from_website(request):
        return None      # a change that didn't come from our own pages: treat the caller as signed out
    return token


# ── Short-lived tokens for one purpose ─────────────────────────────────────────
# "login2": the password was right, the app code is still missing. "ws": opens one live-updates connection, which
# goes straight to the backend's own address, where the website's cookie isn't sent. They carry "uid", not "sub",
# so neither can ever be used as a sign-in token.
def create_purpose_token(purpose: str, user_id: str, token_version: int, seconds: int) -> str:
    return jwt.encode({"exp": datetime.now(timezone.utc) + timedelta(seconds=seconds), "typ": purpose, "uid": user_id,
                       "tv": token_version or 0}, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def purpose_user(token: str, purpose: str, db: Session) -> Optional[UserModel]:
    claims = decode_access_token(token or "")
    if not claims or claims.get("typ") != purpose or "uid" not in claims:
        return None
    user = db.query(UserModel).filter(UserModel.id == claims["uid"]).first()
    if not user or user.status != "active" or claims.get("tv", 0) != (user.token_version or 0):
        return None
    return user

# ── Current user dependency ────────────────────────────────────────────────────
def _resolve_user(token: str, db: Session) -> Optional[dict]:
    """Validate a JWT and re-check the user in the DB, so deactivated users and
    role changes take effect immediately instead of when the token expires."""
    payload = decode_access_token(token)
    if not payload or "sub" not in payload:
        return None
    user = db.query(UserModel).filter(UserModel.id == payload["sub"]).first()
    if not user or user.status != "active":
        return None
    if payload.get("tv", 0) != (user.token_version or 0):   # signed in before the last password change or reset
        return None
    return {
        "sub":        user.id,
        "role":       user.role,
        "name":       user.name,
        "department": user.department,
        "email":      user.email,
        "must_change_password": bool(user.must_change_password),
    }

# Someone still on a temporary password (handed out by the Admin Office) may only see who they are and
# change it; the frontend sends them to My account, and the API holds the same line for direct calls.
TEMP_PASSWORD_PATHS = {f"{settings.API_V1_STR}/auth/{p}" for p in ("me", "me/roles", "change-password")}
TEMP_PASSWORD_MSG = "Change your temporary password under My account first."

def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
):
    """FastAPI dependency — finds the caller's token (cookie or bearer header) and validates it."""
    token = request_token(request, credentials)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    current = _resolve_user(token, db)
    if not current:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    if current["must_change_password"] and request.url.path.rstrip("/") not in TEMP_PASSWORD_PATHS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=TEMP_PASSWORD_MSG)
    return current  # {sub: user_id, role, name, department, email, must_change_password}

def get_optional_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Optional[dict]:
    """Like get_current_user, but returns None for anonymous requests. A temporary-password holder
    counts as a visitor here, so public routes (Mitra) can't act on their account either."""
    token = request_token(request, credentials)
    if not token:
        return None
    current = _resolve_user(token, db)
    return None if current and current["must_change_password"] else current

def require_roles(*roles: str):
    """Dependency factory — the logged-in user must have one of `roles`."""
    def checker(current_user: dict = Depends(get_current_user)):
        if current_user.get("role") not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
        return current_user
    return checker

def require_admin(current_user: dict = Depends(get_current_user)):
    """Dependency that requires the logged-in user to be an admin."""
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return current_user

require_staff = require_roles("admin", "faculty")
