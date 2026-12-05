from __future__ import annotations

import shutil

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, text

from .. import __version__, hardware, security
from ..db import AuditLog, User
from ..sources.adapters import SOURCES
from ..sources.base import TERMS, TERMS_CHECKED
from .deps import DB, Admin, Auth, audit, get_setting, set_setting
from .services import default_profile, is_local_url, provider_from_profile, source_state

router = APIRouter(prefix="/api", tags=["settings"])

PRIVACY = {
    "offline": "Nothing leaves this machine except calls to a model running on this machine. "
               "Paper search is disabled; only papers already cached or imported can be used.",
    "local_model_online_search": "Search queries derived from your idea are sent to the paper sources you "
                                 "enabled. Your full idea text and your notes are not.",
    "remote_model": "Your idea text and excerpts of papers are sent to the model provider you configured.",
}


@router.get("/settings")
def get_settings(request: Request, ctx: Auth, db: DB):
    st = request.app.state
    prof = default_profile(db, ctx.user)
    remote = bool(prof and not is_local_url(prof.adapter, prof.base_url, prof.preset))
    mode = "offline" if st.runtime.offline else ("remote_model" if remote else "local_model_online_search")
    return {"offline": st.runtime.offline, "privacy_mode": mode, "privacy": PRIVACY,
            "sources": source_state(db, st.settings, ctx.user), "terms_checked": TERMS_CHECKED,
            "contact_email": get_setting(db, ctx.user.id, "contact_email", ""),
            "theme": get_setting(db, ctx.user.id, "theme", "system"),
            "onboarded": bool(get_setting(db, ctx.user.id, "onboarded", False)),
            "embed_profile_id": get_setting(db, ctx.user.id, "embed_profile_id"),
            "multi_user": st.settings.multi_user, "version": __version__}


class OfflineIn(BaseModel):
    offline: bool


@router.put("/settings/offline")
def set_offline(b: OfflineIn, request: Request, ctx: Admin, db: DB):
    request.app.state.runtime.set_offline(b.offline)
    audit(db, ctx.user.id, "offline_mode", str(b.offline))
    return {"offline": b.offline}


class OnboardedIn(BaseModel):
    done: bool = True


@router.put("/settings/onboarded")
def set_onboarded(b: OnboardedIn, ctx: Auth, db: DB):
    set_setting(db, ctx.user.id, "onboarded", b.done)
    return {"onboarded": b.done}


class SourcesIn(BaseModel):
    enabled: list[str]


@router.put("/settings/sources")
def set_sources(b: SourcesIn, ctx: Auth, db: DB):
    bad = [n for n in b.enabled if n not in SOURCES]
    if bad:
        raise HTTPException(422, f"Unknown source(s): {bad}")
    set_setting(db, ctx.user.id, "sources_enabled", b.enabled)
    return {"enabled": b.enabled}


class KeyIn(BaseModel):
    key: str = Field(default="", max_length=500)


@router.put("/settings/source-key/{name}")
def set_source_key(name: str, b: KeyIn, request: Request, ctx: Auth, db: DB):
    if name not in SOURCES:
        raise HTTPException(404, "Unknown source.")
    keys = dict(get_setting(db, ctx.user.id, "source_keys", {}))
    if b.key.strip():
        keys[name] = security.encrypt_secret(request.app.state.settings.secret_key, b.key.strip())
    else:
        keys.pop(name, None)
    set_setting(db, ctx.user.id, "source_keys", keys)
    return {"has_key": name in keys}


class EmailIn(BaseModel):
    contact_email: str = Field(default="", max_length=200, pattern=r"^$|^[^@\s]+@[^@\s]+\.[^@\s]+$")


@router.put("/settings/contact-email")
def set_email(b: EmailIn, ctx: Auth, db: DB):
    """Optional. Sent to Crossref only (as `mailto`) so it can contact you; never stored by us elsewhere."""
    set_setting(db, ctx.user.id, "contact_email", b.contact_email)
    return {"contact_email": b.contact_email}


class ThemeIn(BaseModel):
    theme: str = Field(pattern="^(light|dark|system)$")


@router.put("/settings/theme")
def set_theme(b: ThemeIn, ctx: Auth, db: DB):
    set_setting(db, ctx.user.id, "theme", b.theme)
    return {"theme": b.theme}


class EmbedIn(BaseModel):
    profile_id: int | None = None


@router.put("/settings/embed-profile")
def set_embed(b: EmbedIn, ctx: Auth, db: DB):
    set_setting(db, ctx.user.id, "embed_profile_id", b.profile_id)
    return {"embed_profile_id": b.profile_id}


@router.get("/audit")
def my_audit(ctx: Auth, db: DB):
    rows = db.scalars(select(AuditLog).where(AuditLog.user_id == ctx.user.id)
                      .order_by(AuditLog.id.desc()).limit(100)).all()
    return [{"at": r.at.isoformat(), "action": r.action, "detail": r.detail} for r in rows]


@router.get("/doctor")
def doctor(request: Request, ctx: Auth, db: DB):
    st = request.app.state
    checks = []

    def add(name, ok, detail, fix=""):
        checks.append({"name": name, "ok": ok, "detail": detail, "fix": "" if ok else fix})

    try:
        db.execute(text("select 1"))
        add("Database", True, str(st.settings.db_path))
    except Exception as e:  # noqa: BLE001
        add("Database", False, type(e).__name__, "Check that the data folder is writable and not full.")
    free = hardware.disk_free_gb(st.settings.data_dir)
    add("Disk space", free >= 1, f"{free} GB free", "Free up at least 1 GB, or move the data folder.")
    ram = hardware.total_ram_gb()
    add("Memory", ram is None or ram >= 6, f"{ram} GB RAM" if ram else "unknown",
        "Under 6 GB: use search-only mode or a remote endpoint (see Models).")
    prof = default_profile(db, ctx.user)
    if prof is None:
        add("Model", False, "no model configured", "Open Models and add a provider, e.g. local Ollama.")
    else:
        try:
            names = provider_from_profile(st.settings, st.runtime, prof, st.transport).list_models()
            ok = (not prof.model) or any(prof.model == n or n.startswith(prof.model + ":") for n in names) or not names
            add("Model", ok, f"{prof.name}: reachable, {len(names)} models",
                f"The model '{prof.model}' was not found there. Pick one from the list on Models.")
        except HTTPException as e:
            add("Model", False, str(e.detail), "Turn offline mode off, or switch to a local provider.")
        except Exception as e:  # noqa: BLE001
            add("Model", False, str(e)[:160], "Start Ollama (ollama serve), or check the base URL and key.")
    add("Offline mode", True, "on: nothing leaves this machine" if st.runtime.offline else "off")
    add("Bind address", st.settings.host in ("127.0.0.1", "localhost", "::1"), st.settings.host,
        "Set PRIORSCOPE_HOST=127.0.0.1 unless you intend to expose the app to your network.")
    return {"checks": checks, "ok": all(c["ok"] for c in checks)}


@router.delete("/me/data")
def delete_my_data(ctx: Auth, db: DB, request: Request):
    """Delete the account and everything it owns (cascades), including audit entries."""
    uid = ctx.user.id
    if ctx.user.is_admin and db.scalar(select(User.id).where(User.is_admin, User.id != uid)) is None \
            and db.scalar(select(User.id).where(User.id != uid)) is not None:
        raise HTTPException(409, "You are the only administrator; make another user an admin first.")
    db.execute(delete(AuditLog).where(AuditLog.user_id == uid))
    db.delete(db.get(User, uid))
    db.commit()
    return {"ok": True}
