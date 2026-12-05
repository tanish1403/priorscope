"""Build providers and sources for a user from their saved profiles/settings."""
from __future__ import annotations

from urllib.parse import urlparse

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import security
from ..config import Settings
from ..db import ProviderProfile, User
from ..llm.adapters import DEFAULT_URLS, build_provider
from ..llm import presets
from ..llm.base import ProviderError
from ..sources.adapters import DEFAULT_ENABLED, SOURCES
from ..sources.base import Source, TERMS
from .deps import Runtime, get_setting


def is_local_url(adapter: str, url: str, preset: str = "") -> bool:
    """True only if the model server is on this computer AND does not relay prompts onward (gateways do)."""
    if presets.forwards(preset):
        return False
    host = urlparse(url or DEFAULT_URLS.get(adapter, "")).hostname or ""
    return security.is_loopback_host(host)


def provider_from_profile(settings: Settings, runtime: Runtime, p: ProviderProfile, transport=None):
    key = security.decrypt_secret(settings.secret_key, p.api_key_enc)
    try:
        return build_provider(p.adapter, name=p.name, base_url=p.base_url, api_key=key, model=p.model,
                              embed_model=p.embed_model, is_local=is_local_url(p.adapter, p.base_url, p.preset),
                              extra_headers=p.extra_headers or {},
                              offline=runtime.offline, transport=transport)
    except ProviderError as e:
        raise HTTPException(409, str(e)) from None


def default_profile(db: Session, user: User) -> ProviderProfile | None:
    rows = db.scalars(select(ProviderProfile).where(ProviderProfile.owner_id == user.id)).all()
    return next((r for r in rows if r.is_default), rows[0] if rows else None)


def get_judge_and_embedder(db: Session, settings: Settings, runtime: Runtime, user: User, transport=None):
    prof = default_profile(db, user)
    if prof is None or not prof.model:
        raise HTTPException(409, "No model configured. Add one under Models.")
    judge = provider_from_profile(settings, runtime, prof, transport)
    embedder = None
    eid = get_setting(db, user.id, "embed_profile_id")
    eprof = db.get(ProviderProfile, eid) if eid else (prof if prof.embed_model else None)
    if eprof and eprof.owner_id == user.id and eprof.embed_model:
        embedder = provider_from_profile(settings, runtime, eprof, transport)
    return judge, embedder, prof


def source_state(db: Session, settings: Settings, user: User) -> list[dict]:
    enabled = get_setting(db, user.id, "sources_enabled", DEFAULT_ENABLED)
    keys = get_setting(db, user.id, "source_keys", {})
    out = []
    for name in SOURCES:
        t = TERMS[name]
        has_key = bool(keys.get(name))
        usable = (not t["needs_key"]) or has_key
        out.append({"name": name, "enabled": name in enabled,
                    "has_key": has_key, "needs_key": t["needs_key"], "usable": usable,
                    "summary": t["summary"], "terms_url": t["url"]})
    return out


def build_sources(db: Session, settings: Settings, runtime: Runtime, user: User, transport=None) -> list[Source]:
    if runtime.offline:
        return []
    enabled = get_setting(db, user.id, "sources_enabled", DEFAULT_ENABLED)
    keys = get_setting(db, user.id, "source_keys", {})
    email = get_setting(db, user.id, "contact_email", "") or settings.contact_email
    out: list[Source] = []
    for name in enabled:
        cls = SOURCES.get(name)
        if cls is None:
            continue
        key = security.decrypt_secret(settings.secret_key, keys.get(name, ""))
        if TERMS[name]["needs_key"] and not key:
            continue  # never fire keyless calls at a provider that requires a key
        out.append(cls(api_key=key, contact_email=email, transport=transport))
    return out
