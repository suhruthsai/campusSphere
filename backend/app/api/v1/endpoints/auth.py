import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime, timedelta
from html import escape as html_escape
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status, Query, Request, Response
from sqlalchemy import func
from sqlalchemy.orm import Session
from typing import Literal, Optional

from pydantic import BaseModel, EmailStr, Field

from backend.app.db.session import get_db
from backend.app.core import email as mail, totp, user_search
from backend.app.core.config import settings
from backend.app.models.campus import PasswordResetModel, SignInEventModel, UserModel
from backend.app.schemas.campus import UserLogin, UserCreate, UserOut, Token, PasswordChange
from backend.app.core.security import (
    verify_password, get_password_hash, create_access_token,
    get_current_user, get_optional_user, require_admin,
    clear_session_cookie, create_purpose_token, from_website, purpose_user, set_session_cookie,
)
from backend.app.core.rate_limit import SlidingWindowLimiter, client_ip, too_many
from backend.app.core.roles import user_roles

router = APIRouter()

# ── Brute-force protection ─────────────────────────────────────────────────────
# Only FAILED logins count, and a successful login clears that account's counter
# for the IP. Limits are checked before the password is verified, so a locked-out
# attacker can't keep testing passwords.
LOCKOUT_WINDOW = 15 * 60
login_fail_ip_email = SlidingWindowLimiter(limit=5,  window=LOCKOUT_WINDOW)  # one account from one IP
login_fail_ip       = SlidingWindowLimiter(limit=20, window=LOCKOUT_WINDOW)  # password spraying from one IP
login_fail_email    = SlidingWindowLimiter(limit=50, window=LOCKOUT_WINDOW)  # distributed attack on one account
second_step_fail    = SlidingWindowLimiter(limit=5,  window=LOCKOUT_WINDOW)  # guessing app codes, per account
password_change_fail = SlidingWindowLimiter(limit=5, window=LOCKOUT_WINDOW)  # stolen-session guessing

LOCKED_MSG = "Too many failed login attempts."
NO_SIGNUP = "Accounts are created by the college. Contact the Admin Office for your login."
ROLL_LOGIN = re.compile(r"^[0-9a-z]{4}-\d{2}-\d{3}-\d{3}$")

# Verifying against a dummy hash when the email doesn't exist keeps response times
# the same, so attackers can't discover which emails have accounts.
_DUMMY_HASH = get_password_hash("timing-equaliser-not-a-real-password")

# ── Register ───────────────────────────────────────────────────────────────────
@router.post("/register", response_model=UserOut, status_code=201, summary="Create an account (admin only)")
def register(
    payload: UserCreate,
    db: Session = Depends(get_db),
    current: Optional[dict] = Depends(get_optional_user),
):
    # There is no public sign-up: the college creates every account (roll lists, the faculty list, or an admin
    # here), so nobody can make themselves a student or claim someone else's roll number.
    if not (current and current.get("role") == "admin"):
        raise HTTPException(status_code=403, detail=NO_SIGNUP)

    # Check duplicate email
    if db.query(UserModel).filter(UserModel.email == payload.email.lower()).first():
        raise HTTPException(status_code=400, detail="An account with this email already exists.")

    user = UserModel(
        id=f"u_{uuid.uuid4().hex[:10]}",
        name=payload.name,
        email=payload.email.lower(),
        hashed_password=get_password_hash(payload.password),
        role=payload.role,
        department=payload.department,
        roll_no=getattr(payload, 'roll_no', None),
        staff_id=getattr(payload, 'staff_id', None),
        status="active",
        must_change_password=True,          # the admin hands over a temporary password
        joined_at=datetime.utcnow().strftime("%Y-%m-%d"),
        last_active=datetime.utcnow().strftime("%Y-%m-%d"),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user

# ── Login ──────────────────────────────────────────────────────────────────────
@router.post("/login", response_model=Token, summary="Login and get JWT")
def login(payload: UserLogin, request: Request, response: Response, db: Session = Depends(get_db)):
    email = payload.email.lower()
    ip = client_ip(request)
    keys = [
        (login_fail_ip_email, f"{ip}|{email}"),
        (login_fail_ip,       ip),
        (login_fail_email,    email),
    ]
    waits = [w for limiter, key in keys if (w := limiter.retry_after(key)) is not None]
    if waits:
        raise too_many(LOCKED_MSG, max(waits))

    user = _find_account(db, email)
    password_ok = verify_password(payload.password, user.hashed_password if user else _DUMMY_HASH)
    if not user or not password_ok:
        for limiter, key in keys:
            limiter.hit(key)
        raise HTTPException(status_code=401, detail="Invalid email / roll number or password.")

    login_fail_ip_email.reset(f"{ip}|{email}")
    if user.status == "pending":
        raise HTTPException(status_code=403, detail="Account is awaiting admin approval.")
    if user.status != "active":
        raise HTTPException(status_code=403, detail="Account is inactive. Contact admin.")

    if user.totp_enabled:      # right password, but not signed in yet: the app code comes next
        return {"second_step": True, "login_ticket": create_purpose_token("login2", user.id, user.token_version, LOGIN_TICKET_SECONDS)}
    return _signed_in(user, request, response, db)


def _signed_in(user: UserModel, request: Request, response: Response, db: Session) -> dict:
    """Finish a sign-in: log it (adoption reports) and hand over the token."""
    user.last_active = datetime.utcnow().strftime("%Y-%m-%d")
    db.add(SignInEventModel(user_id=user.id))
    db.commit()
    return _hand_over(user, request, response)


def _hand_over(user: UserModel, request: Request, response: Response) -> dict:
    """The website gets its token only as an HttpOnly cookie; anything else (test suites, scripts) gets it back."""
    token = _token_for(user)
    if from_website(request):
        set_session_cookie(request, response, token)
        return {"access_token": None, "token_type": "cookie"}
    return {"access_token": token, "token_type": "bearer"}


# ── Second step: the code from the authenticator app ───────────────────────────
LOGIN_TICKET_SECONDS = 5 * 60
TICKET_EXPIRED = "That took too long. Enter your password again."
WRONG_CODE = "That code is wrong or was already used. Wait for the next one and try again."


class SecondStepIn(BaseModel):
    login_ticket: str = Field(..., max_length=2000)
    code: str = Field(..., min_length=6, max_length=20)      # six digits, or a recovery code


def _use_code(db: Session, user: UserModel, code: str) -> bool:
    """Check an app code or a recovery code and use it up. The conditional UPDATE lets only one request win
    when the same code arrives twice at once. Commits."""
    code = code.strip().replace(" ", "")
    if code.isascii() and code.isdigit() and len(code) == 6:
        secret = totp.unseal(user.totp_secret)
        step = totp.matching_step(secret, code) if secret else None
        if step is None:
            return False
        won = db.query(UserModel).filter(UserModel.id == user.id, func.coalesce(UserModel.totp_last_step, 0) < step) \
            .update({"totp_last_step": step}, synchronize_session=False)
    else:
        before, used = user.totp_recovery or "", totp.recovery_hash(code)
        left = [h for h in before.split(",") if h]
        if not any(hmac.compare_digest(h, used) for h in left):
            return False
        won = db.query(UserModel).filter(UserModel.id == user.id, UserModel.totp_recovery == before) \
            .update({"totp_recovery": ",".join(h for h in left if h != used)}, synchronize_session=False)
    db.commit()
    db.refresh(user)
    return won == 1


def _check_code(db: Session, user: UserModel, code: str) -> None:
    wait = second_step_fail.retry_after(user.id)
    if wait is not None:
        raise too_many("Too many wrong codes.", wait)
    if not _use_code(db, user, code):
        second_step_fail.hit(user.id)
        raise HTTPException(status_code=400, detail=WRONG_CODE)
    second_step_fail.reset(user.id)


@router.post("/login/code", response_model=Token, summary="Finish signing in with an authenticator-app code")
def login_second_step(body: SecondStepIn, request: Request, response: Response, db: Session = Depends(get_db)):
    user = purpose_user(body.login_ticket, "login2", db)
    if not user or not user.totp_enabled:
        raise HTTPException(status_code=401, detail=TICKET_EXPIRED)
    _check_code(db, user, body.code)
    return _signed_in(user, request, response, db)


@router.post("/logout", summary="Sign this browser out")
def logout(request: Request, response: Response):
    clear_session_cookie(request, response)
    return {"message": "Signed out."}


@router.post("/live-ticket", summary="A one-minute ticket that opens the live timetable connection")
def live_ticket(current: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    user = db.query(UserModel).filter(UserModel.id == current["sub"]).first()
    return {"ticket": create_purpose_token("ws", user.id, user.token_version, 60)}


# ── Turning the second step on and off (My account) ────────────────────────────
class PasswordIn(BaseModel):
    password: str = Field(..., max_length=200)


class CodeIn(BaseModel):
    code: str = Field(..., min_length=6, max_length=20)


class PasswordCodeIn(PasswordIn, CodeIn):
    pass


def _me_with_password(current: dict, password: str, db: Session) -> UserModel:
    """The caller's account, after asking for their password again: a borrowed screen can't change this setting."""
    wait = password_change_fail.retry_after(current["sub"])
    if wait is not None:
        raise too_many("Too many incorrect password attempts.", wait)
    user = db.query(UserModel).filter(UserModel.id == current["sub"]).first()
    if not user or not verify_password(password, user.hashed_password):
        password_change_fail.hit(current["sub"])
        raise HTTPException(status_code=400, detail="Password is incorrect.")
    password_change_fail.reset(current["sub"])
    return user


@router.post("/second-step/setup", summary="Start setting up authenticator-app codes")
def second_step_setup(body: PasswordIn, current: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    user = _me_with_password(current, body.password, db)
    if user.totp_enabled:
        raise HTTPException(status_code=400, detail="The second step is already on.")
    secret = totp.new_secret()
    user.totp_secret, user.totp_last_step = totp.seal(secret), 0     # not in force until a code proves the app has it
    db.commit()
    return {"secret": secret, "qr_svg": totp.qr_svg(totp.uri(secret, user.email))}


@router.post("/second-step/enable", summary="Turn on authenticator-app codes with a first code")
def second_step_enable(body: CodeIn, current: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    user = db.query(UserModel).filter(UserModel.id == current["sub"]).first()
    if user.totp_enabled or not user.totp_secret:
        raise HTTPException(status_code=400, detail="Start the setup again.")
    _check_code(db, user, body.code)
    codes = totp.new_recovery_codes()
    user.totp_enabled, user.totp_recovery = True, ",".join(totp.recovery_hash(c) for c in codes)
    db.commit()
    return {"recovery_codes": codes}          # shown once; only the hashes are kept


@router.post("/second-step/disable", summary="Turn off authenticator-app codes")
def second_step_disable(body: PasswordCodeIn, current: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    user = _me_with_password(current, body.password, db)
    if not user.totp_enabled:
        raise HTTPException(status_code=400, detail="The second step is already off.")
    _check_code(db, user, body.code)
    _second_step_off(user)
    db.commit()
    return {"message": "The second step is off."}


def _second_step_off(user: UserModel) -> None:
    user.totp_enabled, user.totp_secret, user.totp_recovery, user.totp_last_step = False, None, None, 0


def _find_account(db: Session, login: str) -> Optional[UserModel]:
    """The account for an email, or for a student's roll number."""
    user = db.query(UserModel).filter(UserModel.email == login).first()
    if not user and ROLL_LOGIN.match(login):   # students may sign in with their roll number
        user = db.query(UserModel).filter(UserModel.roll_no == login.upper(), UserModel.role == "student").first()
    return user


def _token_for(user: UserModel) -> str:
    return create_access_token(
        subject=user.id,
        extra={
            "role":       user.role,
            "name":       user.name,
            "department": user.department,
            "email":      user.email,
            "tv":         user.token_version or 0,   # a later password change or reset retires this token
        }
    )

# ── Me (current user profile) ──────────────────────────────────────────────────
@router.get("/me", response_model=UserOut, summary="Get current user profile")
def get_me(current: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    user = db.query(UserModel).filter(UserModel.id == current["sub"]).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    return user


@router.get("/me/roles", summary="What I hold beyond my role (HOD, Principal, CoE, desks), for building my menus")
def get_my_roles(current: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    return user_roles(db, current)

# ── Change own password ────────────────────────────────────────────────────────
@router.post("/change-password", summary="Change the current user's password")
def change_password(payload: PasswordChange, request: Request, response: Response, current: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    wait = password_change_fail.retry_after(current["sub"])
    if wait is not None:
        raise too_many("Too many incorrect password attempts.", wait)
    user = db.query(UserModel).filter(UserModel.id == current["sub"]).first()
    if not user or not verify_password(payload.current_password, user.hashed_password):
        password_change_fail.hit(current["sub"])
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    password_change_fail.reset(current["sub"])
    if verify_password(payload.new_password, user.hashed_password):
        raise HTTPException(status_code=400, detail="Choose a password different from the current one.")
    user.hashed_password = get_password_hash(payload.new_password)
    user.must_change_password = False
    user.token_version = (user.token_version or 0) + 1   # sign out every other device
    db.commit()
    # This browser stays signed in with a fresh token; every older one stops working
    return {"message": "Password updated.", **_hand_over(user, request, response)}

# ── Forgot password: a 6-digit code by email ───────────────────────────────────
# The answer never says whether an account exists, and the email goes out after the response, so the
# timing doesn't tell either. Without an email service people are sent to the Admin Office, as before.
RESET_CODE_MINUTES = 10
RESET_MAX_GUESSES = 5
reset_request_ip  = SlidingWindowLimiter(limit=10, window=LOCKOUT_WINDOW)   # one network asking for codes
reset_request_acc = SlidingWindowLimiter(limit=3,  window=60 * 60)          # one account's inbox, per hour
reset_wrong_ip    = SlidingWindowLimiter(limit=20, window=LOCKOUT_WINDOW)   # guessing codes from one network

RESET_SENT = "If an account matches, a 6-digit code is on its way to that account's email. It works for 10 minutes."
RESET_OFFICE = "Email reset isn't set up yet. Ask the Admin Office to reset your password; they'll give you a temporary one."
RESET_BAD_CODE = "That code is wrong or has expired. Ask for a new one."


class ForgotIn(BaseModel):
    login: str = Field(..., min_length=3, max_length=120)   # email or roll number


class ResetIn(BaseModel):
    login: str = Field(..., min_length=3, max_length=120)
    code: str = Field(..., pattern=r"^\d{6}$")
    new_password: str = Field(..., min_length=8, max_length=72)


def _code_hash(user_id: str, code: str) -> str:
    return hmac.new(settings.SECRET_KEY.encode(), f"{user_id}:{code}".encode(), hashlib.sha256).hexdigest()


def _send_code(to: str, name: str, code: str):
    first = (name or "").split(" ")[0].title() or "there"
    text = (f"Hello {first},\n\nYour CampusSphere password reset code is {code}. It works for {RESET_CODE_MINUTES} minutes.\n\n"
            "If you didn't ask for it, ignore this email: your password stays the same.\n\nMVSR Engineering College")
    html = (f"<p>Hello {html_escape(first)},</p><p>Your CampusSphere password reset code is</p>"
            f"<p style=\"font-size:28px;font-weight:700;letter-spacing:6px\">{code}</p>"
            f"<p>It works for {RESET_CODE_MINUTES} minutes. If you didn't ask for it, ignore this email: your password stays the same.</p>"
            "<p>MVSR Engineering College</p>")
    mail.send(to, f"{code} is your CampusSphere reset code", text, html)


@router.post("/forgot-password", summary="Email a 6-digit reset code (no login)")
def forgot_password(body: ForgotIn, request: Request, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    if not mail.enabled():
        return {"delivery": "office", "message": RESET_OFFICE}
    login = body.login.strip().lower()
    reset_request_ip.check_and_hit(client_ip(request), "Too many reset requests from this network.")
    reset_request_acc.check_and_hit(login, "Too many codes asked for this account.")
    user = _find_account(db, login)
    if user and user.status == "active" and (settings.EMAIL_PROVIDER == "console" or mail.deliverable(user.email)):
        now = datetime.utcnow()
        db.query(PasswordResetModel).filter(PasswordResetModel.user_id == user.id, PasswordResetModel.used_at.is_(None)) \
            .update({"used_at": now}, synchronize_session=False)   # only the newest code works
        code = f"{secrets.randbelow(10 ** 6):06d}"
        db.add(PasswordResetModel(user_id=user.id, code_hash=_code_hash(user.id, code), created_at=now,
                                  expires_at=now + timedelta(minutes=RESET_CODE_MINUTES)))
        db.commit()
        tasks.add_task(_send_code, user.email, user.name, code)
    return {"delivery": "email", "message": RESET_SENT}


@router.post("/reset-password", summary="Set a new password with the emailed code (no login)")
def reset_with_code(body: ResetIn, request: Request, db: Session = Depends(get_db)):
    ip = client_ip(request)
    wait = reset_wrong_ip.retry_after(ip)
    if wait is not None:
        raise too_many("Too many wrong codes.", wait)
    login = body.login.strip().lower()
    user = _find_account(db, login)
    now = datetime.utcnow()
    pending = db.query(PasswordResetModel).filter(
        PasswordResetModel.user_id == user.id, PasswordResetModel.used_at.is_(None), PasswordResetModel.expires_at > now,
    ).order_by(PasswordResetModel.id.desc()).first() if user else None
    if not pending or not hmac.compare_digest(pending.code_hash, _code_hash(user.id, body.code)):
        reset_wrong_ip.hit(ip)
        if pending:
            pending.attempts = (pending.attempts or 0) + 1
            if pending.attempts >= RESET_MAX_GUESSES:
                pending.used_at = now      # out of guesses: they ask for a new code
            db.commit()
        raise HTTPException(status_code=400, detail=RESET_BAD_CODE)
    pending.used_at = now
    user.hashed_password = get_password_hash(body.new_password)
    user.must_change_password = False             # they chose this one themselves
    user.token_version = (user.token_version or 0) + 1   # sign out every device
    db.commit()
    for limiter, key in ((login_fail_ip_email, f"{ip}|{login}"), (login_fail_email, login)):
        limiter.reset(key)                        # a locked-out owner can sign in straight away
    return {"message": "Password changed. Sign in with your new password."}

# ── List users (admin only) ────────────────────────────────────────────────────
@router.get("/users", summary="List all users (admin only)")
def list_users(
    role: Optional[str] = Query(None),
    department: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    limit: int = Query(100, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    _admin: dict = Depends(require_admin),
):
    q = db.query(UserModel)
    if role:       q = q.filter(UserModel.role == role)
    if department: q = q.filter(UserModel.department == department)
    if status:     q = q.filter(UserModel.status == status)
    if search:     q = q.filter(
        user_search.matches(search)
    )
    total = q.count()
    users = q.order_by(UserModel.name, UserModel.id).offset(offset).limit(limit).all()
    by_role = dict(db.query(UserModel.role, func.count(UserModel.id)).group_by(UserModel.role).all())
    # Students' roll numbers live on their academic profile (Student Services)
    from backend.app.models.services import StudentProfileModel
    rolls = {p.user_id: p.roll_no for p in db.query(StudentProfileModel).filter(
        StudentProfileModel.user_id.in_([u.id for u in users])).all()}
    return {"total": total, "by_role": by_role, "users": [
        UserOut.model_validate(u).model_dump() | {"roll_no": rolls.get(u.id) or u.roll_no, "staff_id": u.staff_id}
        for u in users]}

# ── Get single user (admin only) ───────────────────────────────────────────────
@router.get("/users/{user_id}", response_model=UserOut, summary="Get user by ID (admin only)")
def get_user(user_id: str, db: Session = Depends(get_db), _admin: dict = Depends(require_admin)):
    user = db.query(UserModel).filter(UserModel.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    return user

# ── Update a user's details (admin only) ───────────────────────────────────────
class UserUpdate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    email: EmailStr
    role: Literal["student", "faculty", "staff", "admin"]
    department: str = Field(..., min_length=1, max_length=50)
    status: Literal["active", "pending", "inactive", "suspended"]


@router.put("/users/{user_id}", response_model=UserOut, summary="Update a user's details (admin only)")
def update_user(user_id: str, body: UserUpdate, db: Session = Depends(get_db), _admin: dict = Depends(require_admin)):
    user = db.query(UserModel).filter(UserModel.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    if user_id == _admin["sub"] and (body.role != "admin" or body.status != "active"):
        raise HTTPException(status_code=400, detail="You cannot remove your own admin access.")
    email = body.email.lower()
    if email != user.email and db.query(UserModel).filter(UserModel.email == email).first():
        raise HTTPException(status_code=400, detail="An account with this email already exists.")
    user.name, user.email, user.role = body.name.strip(), email, body.role
    user.department, user.status = body.department.strip(), body.status
    db.commit()
    db.refresh(user)
    return user

# ── Reset a user's password (admin only) ───────────────────────────────────────
@router.post("/users/{user_id}/reset-password", summary="Give a user a new temporary password (admin only)")
def reset_password(user_id: str, db: Session = Depends(get_db), _admin: dict = Depends(require_admin)):
    import secrets
    user = db.query(UserModel).filter(UserModel.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    temp = secrets.token_urlsafe(9)   # 12 characters; the user changes it under My account
    user.hashed_password = get_password_hash(temp)
    user.must_change_password = True
    user.token_version = (user.token_version or 0) + 1   # whoever was signed in as them is signed out
    db.commit()
    return {"email": user.email, "temporary_password": temp}

@router.post("/users/{user_id}/second-step/off", summary="Turn off a user's authenticator codes, e.g. after a lost phone (admin only)")
def admin_second_step_off(user_id: str, db: Session = Depends(get_db), _admin: dict = Depends(require_admin)):
    if user_id == _admin["sub"]:
        raise HTTPException(status_code=400, detail="Turn off your own second step under My account, with your password and a code.")
    user = db.query(UserModel).filter(UserModel.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    _second_step_off(user)
    user.token_version = (user.token_version or 0) + 1       # whoever holds the lost phone is signed out
    db.commit()
    return {"message": f"The second step is off for {user.name}. They can set it up again under My account."}

# ── Update user status (admin only) ────────────────────────────────────────────
@router.patch("/users/{user_id}/status", summary="Activate or deactivate a user (admin only)")
def update_user_status(
    user_id: str,
    new_status: str = Query(..., pattern="^(active|pending|inactive|suspended)$"),
    db: Session = Depends(get_db),
    _admin: dict = Depends(require_admin),
):
    if user_id == _admin["sub"] and new_status != "active":
        raise HTTPException(status_code=400, detail="You cannot deactivate your own account.")
    user = db.query(UserModel).filter(UserModel.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    user.status = new_status
    db.commit()
    return {"message": f"User {user.name} status set to '{new_status}'"}

# ── Delete user (admin only) ────────────────────────────────────────────────────
@router.delete("/users/{user_id}", summary="Delete a user (admin only)")
def delete_user(user_id: str, db: Session = Depends(get_db), _admin: dict = Depends(require_admin)):
    if user_id == _admin["sub"]:
        raise HTTPException(status_code=400, detail="You cannot delete your own account.")
    user = db.query(UserModel).filter(UserModel.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    from backend.app.models.admissions import AdmissionModel, PaymentModel
    from backend.app.models.leaving import ClearanceOfficerModel, ExitModel
    from backend.app.models.services import ApproverAssignmentModel, DocumentRequestModel, StudentProfileModel
    # Official records (fees, admissions, certificates, clearance) must not lose their owner
    has_records = any(db.query(m).filter(col == user_id).first() for m, col in (
        (PaymentModel, PaymentModel.user_id), (AdmissionModel, AdmissionModel.user_id),
        (DocumentRequestModel, DocumentRequestModel.student_id), (ExitModel, ExitModel.user_id)))
    if has_records:
        raise HTTPException(status_code=400, detail="This account has fee, admission or certificate records, so it can't be deleted. Set its status to inactive instead.")
    # Roles and links that only make sense while the account exists
    db.query(ApproverAssignmentModel).filter(ApproverAssignmentModel.user_id == user_id).delete(synchronize_session=False)
    db.query(ClearanceOfficerModel).filter(ClearanceOfficerModel.user_id == user_id).delete(synchronize_session=False)
    db.query(StudentProfileModel).filter(StudentProfileModel.mentor_id == user_id).update({"mentor_id": None}, synchronize_session=False)
    db.query(StudentProfileModel).filter(StudentProfileModel.user_id == user_id).delete(synchronize_session=False)
    db.delete(user)
    db.commit()
    return {"message": f"User '{user.name}' deleted."}

# ── Stats (admin only) ─────────────────────────────────────────────────────────
@router.get("/stats", summary="User statistics for admin dashboard")
def user_stats(db: Session = Depends(get_db), _admin: dict = Depends(require_admin)):
    all_users = db.query(UserModel).all()
    return {
        "total":    len(all_users),
        "students": sum(1 for u in all_users if u.role == "student"),
        "faculty":  sum(1 for u in all_users if u.role == "faculty"),
        "staff":    sum(1 for u in all_users if u.role == "staff"),
        "admins":   sum(1 for u in all_users if u.role == "admin"),
        "active":   sum(1 for u in all_users if u.status == "active"),
        "inactive": sum(1 for u in all_users if u.status != "active"),
    }
