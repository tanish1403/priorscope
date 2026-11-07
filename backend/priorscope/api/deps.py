"""Shared dependencies. Every authenticated route goes through `auth_user` (session + CSRF),
and every project route through `project_for_user` (ownership), so neither can be forgotten
on a per-route basis."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Annotated, Iterator

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import security
from ..config import Settings
from ..db import AuditLog, Project, User, UserSetting

COOKIE = "priorscope_session"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass
class Ctx:
    user: User
    csrf: str


def get_db(request: Request) -> Iterator[Session]:
    with request.app.state.sm() as db:
        yield db


DB = Annotated[Session, Depends(get_db)]


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def audit(db: Session, user_id: int | None, action: str, detail: str = "") -> None:
    db.add(AuditLog(user_id=user_id, action=action, detail=detail[:500]))
    db.commit()


def auth_user(request: Request, db: DB) -> Ctx:
    row = security.get_session(db, request.cookies.get(COOKIE))
    if row is None:
        raise HTTPException(401, "Not signed in.")
    if request.method in UNSAFE and not security.csrf_ok(row, request.headers.get("x-csrf-token")):
        raise HTTPException(403, "Missing or invalid CSRF token.")
    user = db.get(User, row.user_id)
    if user is None:
        raise HTTPException(401, "Not signed in.")
    return Ctx(user, row.csrf_token)


Auth = Annotated[Ctx, Depends(auth_user)]


def require_admin(ctx: Auth) -> Ctx:
    if not ctx.user.is_admin:
        raise HTTPException(403, "Administrator only.")
    return ctx


Admin = Annotated[Ctx, Depends(require_admin)]


def project_for_user(pid: int, ctx: Auth, db: DB) -> Project:
    """THE shared access check. Unknown and foreign projects are both 404 (no existence leak)."""
    p = db.scalar(select(Project).where(Project.id == pid, Project.owner_id == ctx.user.id))
    if p is None:
        raise HTTPException(404, "Project not found.")
    return p


Proj = Annotated[Project, Depends(project_for_user)]


# ---- per-user settings -----------------------------------------------------
def get_setting(db: Session, user_id: int, key: str, default=None):
    row = db.scalar(select(UserSetting).where(UserSetting.user_id == user_id, UserSetting.key == key))
    return row.value if row else default


def set_setting(db: Session, user_id: int, key: str, value) -> None:
    row = db.scalar(select(UserSetting).where(UserSetting.user_id == user_id, UserSetting.key == key))
    if row:
        row.value = value
    else:
        db.add(UserSetting(user_id=user_id, key=key, value=value))
    db.commit()


# ---- global runtime flags (offline mode) -------------------------------------
class Runtime:
    def __init__(self, settings: Settings):
        self.path = settings.data_dir / "runtime.json"
        self.offline = settings.offline
        if self.path.exists():
            try:
                self.offline = bool(json.loads(self.path.read_text("utf-8")).get("offline", self.offline))
            except (ValueError, OSError):
                pass

    def set_offline(self, v: bool) -> None:
        self.offline = v
        self.path.write_text(json.dumps({"offline": v}), encoding="utf-8", newline="\n")
