from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from .. import security
from ..db import User
from .deps import COOKIE, DB, Auth, audit, client_ip, get_setting

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Creds(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.\-]+$")
    password: str = Field(min_length=1, max_length=256)


def _issue(resp: Response, db, user_id: int, request: Request) -> str:
    token, csrf = security.create_session(db, user_id)
    resp.set_cookie(COOKIE, token, httponly=True, samesite="lax", max_age=7 * 86400, path="/",
                    secure=request.url.scheme == "https")
    return csrf


@router.get("/status")
def status(request: Request, db: DB):
    n = db.scalar(select(func.count()).select_from(User)) or 0
    return {"needs_setup": n == 0, "signup_open": bool(n and request.app.state.settings.open_signup)}


@router.post("/setup")
def setup(c: Creds, request: Request, resp: Response, db: DB):
    """Create the first admin. Only works while there are no users."""
    if (db.scalar(select(func.count()).select_from(User)) or 0) > 0:
        raise HTTPException(409, "Setup already completed.")
    err = security.check_password_policy(c.password)
    if err:
        raise HTTPException(422, err)
    u = User(username=c.username, password_hash=security.hash_password(c.password), is_admin=True)
    db.add(u)
    db.commit()
    audit(db, u.id, "setup", "first admin created")
    csrf = _issue(resp, db, u.id, request)
    return {"id": u.id, "username": u.username, "is_admin": True, "csrf": csrf}


@router.post("/signup")
def signup(c: Creds, request: Request, resp: Response, db: DB):
    """Self-service account, only when the person running Priorscope turned it on (PRIORSCOPE_OPEN_SIGNUP=1).
    Always a normal user, never an administrator, and it sees only its own projects."""
    if not request.app.state.settings.open_signup:
        raise HTTPException(403, "Sign-up is turned off. Ask the administrator to add you in Settings.")
    origin = request.headers.get("origin")
    if origin and origin.split("://", 1)[-1] != request.headers.get("host", ""):
        raise HTTPException(403, "Cross-origin sign-up refused.")
    err = security.check_password_policy(c.password)
    if err:
        raise HTTPException(422, err)
    if db.scalar(select(User).where(User.username == c.username)):
        raise HTTPException(409, "That username is taken.")
    u = User(username=c.username, password_hash=security.hash_password(c.password), is_admin=False)
    db.add(u)
    db.commit()
    audit(db, u.id, "signup", "self-service account")
    csrf = _issue(resp, db, u.id, request)
    return {"id": u.id, "username": u.username, "is_admin": False, "csrf": csrf}


@router.post("/login")
def login(c: Creds, request: Request, resp: Response, db: DB):
    key = security.throttle_key(c.username, client_ip(request))
    if security.is_locked(db, key):
        raise HTTPException(429, "Too many failed attempts. Try again in 15 minutes.")
    # Reject cross-site login attempts (login CSRF) when the browser sends an Origin.
    origin = request.headers.get("origin")
    if origin and origin.split("://", 1)[-1] != request.headers.get("host", ""):
        raise HTTPException(403, "Cross-origin login refused.")
    user = security.authenticate(db, c.username, c.password)
    if user is None:
        security.record_failure(db, key)
        audit(db, None, "login_failed", c.username[:64])
        raise HTTPException(401, "Wrong username or password.")
    security.clear_failures(db, key)
    audit(db, user.id, "login")
    csrf = _issue(resp, db, user.id, request)
    return {"id": user.id, "username": user.username, "is_admin": user.is_admin, "csrf": csrf}


@router.post("/logout")
def logout(request: Request, resp: Response, ctx: Auth, db: DB):
    security.destroy_session(db, request.cookies.get(COOKIE))
    resp.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(ctx: Auth, db: DB):
    return {"id": ctx.user.id, "username": ctx.user.username, "is_admin": ctx.user.is_admin,
            "csrf": ctx.csrf, "theme": get_setting(db, ctx.user.id, "theme", "system")}


class NewUser(Creds):
    is_admin: bool = False


@router.post("/users")
def create_user(c: NewUser, ctx: Auth, db: DB):
    if not ctx.user.is_admin:
        raise HTTPException(403, "Administrator only.")
    err = security.check_password_policy(c.password)
    if err:
        raise HTTPException(422, err)
    if db.scalar(select(User).where(User.username == c.username)):
        raise HTTPException(409, "That username is taken.")
    u = User(username=c.username, password_hash=security.hash_password(c.password), is_admin=c.is_admin)
    db.add(u)
    db.commit()
    audit(db, ctx.user.id, "user_created", c.username)
    return {"id": u.id, "username": u.username}


class PwChange(BaseModel):
    current: str
    new: str


@router.post("/password")
def change_password(b: PwChange, request: Request, resp: Response, ctx: Auth, db: DB):
    if not security.verify_password(ctx.user.password_hash, b.current):
        raise HTTPException(403, "Current password is wrong.")
    err = security.check_password_policy(b.new)
    if err:
        raise HTTPException(422, err)
    ctx.user.password_hash = security.hash_password(b.new)
    db.commit()
    security.destroy_user_sessions(db, ctx.user.id)  # invalidate every session, incl. this one
    audit(db, ctx.user.id, "password_changed")
    csrf = _issue(resp, db, ctx.user.id, request)
    return {"ok": True, "csrf": csrf}
