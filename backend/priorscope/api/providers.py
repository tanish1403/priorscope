from __future__ import annotations

from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import hardware, security
from ..db import ModelCheck, ProviderProfile
import re

from ..llm import presets as preset_catalog
from ..llm.adapters import ADAPTERS, DEFAULT_URLS
from ..llm.base import ProviderError
from ..llm.check import run_check
from .deps import DB, Auth, audit
from .services import is_local_url, provider_from_profile

router = APIRouter(prefix="/api/providers", tags=["providers"])

KNOWN_HOSTS = {"api.openai.com", "api.anthropic.com"}


class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    adapter: str
    base_url: str = Field(default="", max_length=500)
    api_key: str = Field(default="", max_length=500)
    model: str = Field(default="", max_length=200)
    embed_model: str = Field(default="", max_length=200)
    preset: str = Field(default="", max_length=32)
    extra_headers: dict[str, str] = Field(default_factory=dict)


_HEADER_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9-]{0,39}$")
_FORBIDDEN = {"authorization", "host", "content-length", "content-type", "transfer-encoding", "cookie", "x-api-key"}


def _clean_headers(h: dict[str, str]) -> dict[str, str]:
    """Extra headers are for non-secret extras such as OpenRouter's optional HTTP-Referer and X-Title."""
    if len(h) > 5:
        raise HTTPException(422, "At most 5 extra headers.")
    for k, v in h.items():
        if not _HEADER_NAME.match(k) or k.lower() in _FORBIDDEN:
            raise HTTPException(422, f"Header name '{k}' is not allowed.")
        if len(v) > 200 or any(ord(c) < 32 or ord(c) == 127 for c in v):
            raise HTTPException(422, f"Header '{k}' has an invalid value.")
    return dict(h)


def _warnings(p: ProviderProfile) -> list[str]:
    host = urlparse(p.base_url or DEFAULT_URLS.get(p.adapter, "")).hostname or ""
    w = []
    if not is_local_url(p.adapter, p.base_url, p.preset):
        w.append("Remote provider: your idea text and paper excerpts are sent to it.")
        if preset_catalog.forwards(p.preset):
            w.append("This is a gateway or router: it relays your prompts to other companies' models and may log them, "
                     "even if it runs on this computer. Priorscope treats it as remote and blocks it in offline mode.")
        if host not in KNOWN_HOSTS and host not in {x["base_url"].split("/")[2] for x in preset_catalog.PRESETS if x["base_url"].startswith("http")}:
            w.append("Unrecognised gateway or router: it may forward prompts to third-party models and "
                     "may log them. Do not use it for unpublished ideas you want to keep private.")
    return w


def _out(p: ProviderProfile) -> dict:
    return {"id": p.id, "name": p.name, "adapter": p.adapter, "base_url": p.base_url or DEFAULT_URLS[p.adapter],
            "key_hint": p.key_hint, "has_key": bool(p.api_key_enc), "model": p.model,
            "embed_model": p.embed_model, "is_local": is_local_url(p.adapter, p.base_url, p.preset),
            "preset": p.preset, "extra_headers": p.extra_headers or {},
            "is_default": p.is_default, "warnings": _warnings(p)}


def _check_url(request: Request, ctx, url: str) -> None:
    s = request.app.state.settings
    if s.multi_user and not ctx.user.is_admin:
        raise HTTPException(403, "In multi-user mode only administrators can add providers.")
    if url:
        err = security.validate_provider_url(url, s.allow_private_provider_urls)
        if err:
            raise HTTPException(422, err)


def _own(db, ctx, prid: int) -> ProviderProfile:
    p = db.scalar(select(ProviderProfile).where(ProviderProfile.id == prid, ProviderProfile.owner_id == ctx.user.id))
    if p is None:
        raise HTTPException(404, "Provider not found.")
    return p


@router.get("/presets")
def list_presets(ctx: Auth):
    """Known services with their documented OpenAI-compatible addresses, notes and key pages."""
    return preset_catalog.PRESETS


@router.get("")
def list_profiles(ctx: Auth, db: DB):
    rows = db.scalars(select(ProviderProfile).where(ProviderProfile.owner_id == ctx.user.id)
                      .order_by(ProviderProfile.id)).all()
    return [_out(r) for r in rows]


@router.post("")
def create(b: ProfileIn, request: Request, ctx: Auth, db: DB):
    if b.adapter not in ADAPTERS:
        raise HTTPException(422, f"Adapter must be one of {sorted(ADAPTERS)}.")
    if b.preset and b.preset not in preset_catalog.BY_ID:
        raise HTTPException(422, "Unknown preset.")
    hdrs = _clean_headers(b.extra_headers)
    _check_url(request, ctx, b.base_url)
    s = request.app.state.settings
    first = db.scalar(select(ProviderProfile).where(ProviderProfile.owner_id == ctx.user.id)) is None
    p = ProviderProfile(owner_id=ctx.user.id, name=b.name, adapter=b.adapter, base_url=b.base_url.rstrip("/"),
                        api_key_enc=security.encrypt_secret(s.secret_key, b.api_key),
                        key_hint=security.key_hint(b.api_key), model=b.model, embed_model=b.embed_model,
                        preset=b.preset, extra_headers=hdrs, is_default=first)
    db.add(p)
    db.commit()
    audit(db, ctx.user.id, "provider_added", f"{b.adapter}:{b.name}")
    return _out(p)


@router.patch("/{prid}")
def update(prid: int, b: ProfileIn, request: Request, ctx: Auth, db: DB):
    p = _own(db, ctx, prid)
    if b.adapter not in ADAPTERS:
        raise HTTPException(422, f"Adapter must be one of {sorted(ADAPTERS)}.")
    if b.preset and b.preset not in preset_catalog.BY_ID:
        raise HTTPException(422, "Unknown preset.")
    p.extra_headers = _clean_headers(b.extra_headers)
    p.preset = b.preset
    _check_url(request, ctx, b.base_url)
    s = request.app.state.settings
    p.name, p.adapter, p.base_url = b.name, b.adapter, b.base_url.rstrip("/")
    p.model, p.embed_model = b.model, b.embed_model
    if b.api_key:  # blank means "keep the existing key"
        p.api_key_enc = security.encrypt_secret(s.secret_key, b.api_key)
        p.key_hint = security.key_hint(b.api_key)
    db.commit()
    return _out(p)


@router.delete("/{prid}")
def delete(prid: int, ctx: Auth, db: DB):
    p = _own(db, ctx, prid)
    db.delete(p)
    db.commit()
    return {"ok": True}


@router.post("/{prid}/default")
def make_default(prid: int, ctx: Auth, db: DB):
    p = _own(db, ctx, prid)
    for r in db.scalars(select(ProviderProfile).where(ProviderProfile.owner_id == ctx.user.id)):
        r.is_default = r.id == p.id
    db.commit()
    return {"ok": True}


@router.get("/hardware")
def hw(request: Request, ctx: Auth):
    return hardware.snapshot(request.app.state.settings.data_dir)


@router.get("/{prid}/models")
def models(prid: int, request: Request, ctx: Auth, db: DB):
    p = _own(db, ctx, prid)
    prov = provider_from_profile(request.app.state.settings, request.app.state.runtime, p,
                                 request.app.state.transport)
    try:
        return {"models": prov.list_models()}
    except ProviderError as e:
        raise HTTPException(502, str(e)) from None


@router.post("/{prid}/check")
def check(prid: int, request: Request, ctx: Auth, db: DB):
    p = _own(db, ctx, prid)
    if not p.model:
        raise HTTPException(409, "Choose a model first.")
    prov = provider_from_profile(request.app.state.settings, request.app.state.runtime, p,
                                 request.app.state.transport)
    res = run_check(prov)
    db.add(ModelCheck(profile_id=p.id, model_returned=res["model_returned"], results=res))
    db.commit()
    audit(db, ctx.user.id, "model_check", f"{p.name}:{p.model}:{res['overall']}")
    return res


@router.get("/{prid}/checks")
def checks(prid: int, ctx: Auth, db: DB):
    p = _own(db, ctx, prid)
    rows = db.scalars(select(ModelCheck).where(ModelCheck.profile_id == p.id)
                      .order_by(ModelCheck.id.desc()).limit(10)).all()
    return [{"at": r.at.isoformat(), "model_returned": r.model_returned, **r.results} for r in rows]
