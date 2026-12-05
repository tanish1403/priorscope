"""SQLAlchemy models and engine helpers."""
from __future__ import annotations

import datetime as dt
import json
import logging
from typing import Any

from sqlalchemy import (JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text,
                        UniqueConstraint, create_engine, event)
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

log = logging.getLogger("priorscope.db")


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


def clean_text(s: str) -> str:
    """Make text safe to store: join valid surrogate pairs, replace a lone half with U+FFFD.

    Paper sources, PDF extraction and models sometimes hand us half of a character pair (for example the first half of
    a maths letter such as U+1D465), which SQLite and UTF-8 cannot represent and which used to crash a whole check."""
    try:
        s.encode("utf-8")
        return s
    except UnicodeEncodeError:
        return s.encode("utf-16", "surrogatepass").decode("utf-16", "replace")


def clean_obj(o: Any) -> Any:
    if isinstance(o, str):
        return clean_text(o)
    if isinstance(o, list):
        return [clean_obj(x) for x in o]
    if isinstance(o, dict):
        return {clean_text(k) if isinstance(k, str) else k: clean_obj(v) for k, v in o.items()}
    return o


@event.listens_for(Session, "before_flush")
def _sanitise_before_flush(session, _ctx, _instances):  # noqa: ANN001
    """Every string and JSON value is cleaned on its way into the database, whatever produced it."""
    for obj in list(session.new) + list(session.dirty):
        try:
            attrs = sa_inspect(obj).mapper.column_attrs
        except Exception:  # noqa: BLE001
            continue
        for a in attrs:
            v = getattr(obj, a.key, None)
            if isinstance(v, str):
                c = clean_text(v)
            elif isinstance(v, (list, dict)):
                c = clean_obj(v)
            else:
                continue
            if c != v:
                setattr(obj, a.key, c)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)


class SessionRow(Base):
    __tablename__ = "sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime)


class LoginAttempt(Base):
    __tablename__ = "login_attempts"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(200), index=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    mode: Mapped[str] = mapped_column(String(16), default="novelty")  # novelty|solver|researcher
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now, onupdate=now)


class Idea(Base):
    __tablename__ = "ideas"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)


class IdeaVersion(Base):
    __tablename__ = "idea_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    idea_id: Mapped[int] = mapped_column(ForeignKey("ideas.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    claims: Mapped[list] = mapped_column(JSON, default=list)  # [{id,kind,text}]
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("idea_id", "version"),)


class Paper(Base):
    """Shared cache of retrieved records. Contains no user data."""
    __tablename__ = "papers"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(300), unique=True)  # doi:..., arxiv:..., title:...
    source: Mapped[str] = mapped_column(String(32))
    external_id: Mapped[str] = mapped_column(String(200), default="")
    doi: Mapped[str] = mapped_column(String(200), default="")
    arxiv_id: Mapped[str] = mapped_column(String(64), default="")
    title: Mapped[str] = mapped_column(Text)
    authors: Mapped[list] = mapped_column(JSON, default=list)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    abstract: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(Text, default="")
    pdf_url: Mapped[str] = mapped_column(Text, default="")
    citations: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Journal or conference name from the source (0.1.5). Databases made by 0.1.5 have it as NOT NULL.
    venue: Mapped[str] = mapped_column(String(300), default="")
    full_text: Mapped[str] = mapped_column(Text, default="")
    fetched_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)


class Search(Base):
    __tablename__ = "searches"
    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("reports.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(32))
    query: Mapped[str] = mapped_column(Text)
    at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    n_results: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    cached: Mapped[bool] = mapped_column(Boolean, default=False)


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    idea_version_id: Mapped[int] = mapped_column(ForeignKey("idea_versions.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued|running|done|failed|cancelled
    progress: Mapped[str] = mapped_column(Text, default="")
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    repro: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    cancel: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class Judgement(Base):
    __tablename__ = "judgements"
    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("reports.id", ondelete="CASCADE"), index=True)
    paper_id: Mapped[int] = mapped_column(ForeignKey("papers.id"))
    claim_id: Mapped[str] = mapped_column(String(16))
    label: Mapped[str] = mapped_column(String(16))  # anticipates|partial|related|unrelated|unsupported
    raw_label: Mapped[str] = mapped_column(String(16), default="")
    quote: Mapped[str] = mapped_column(Text, default="")
    quote_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    quote_match: Mapped[float] = mapped_column(Float, default=0.0)
    quote_basis: Mapped[str] = mapped_column(String(16), default="")  # abstract|full_text


class Note(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)


class ResultLog(Base):
    """Results the researcher reports for an idea, the numbers code read from them, and the review."""
    __tablename__ = "result_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    idea_id: Mapped[int] = mapped_column(ForeignKey("ideas.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    text: Mapped[str] = mapped_column(Text)
    metrics: Mapped[list] = mapped_column(JSON, default=list)
    review: Mapped[dict] = mapped_column(JSON, default=dict)
    report_id: Mapped[int | None] = mapped_column(Integer, nullable=True)   # the report whose papers the review used
    parent_id: Mapped[int | None] = mapped_column(Integer, nullable=True)   # earlier entry this one adds details to
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)


class Run(Base):
    """Solver / researcher loop state."""
    __tablename__ = "runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # solver|researcher|pipeline
    topic: Mapped[str] = mapped_column(Text)
    step: Mapped[str] = mapped_column(String(32), default="start")
    status: Mapped[str] = mapped_column(String(16), default="awaiting_approval")
    state: Mapped[dict] = mapped_column(JSON, default=dict)
    history: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now, onupdate=now)


class Notebook(Base):
    __tablename__ = "notebooks"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(300))
    code: Mapped[str] = mapped_column(Text)
    executed: Mapped[bool] = mapped_column(Boolean, default=False)
    outputs: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)


class ProviderProfile(Base):
    __tablename__ = "provider_profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    adapter: Mapped[str] = mapped_column(String(32))  # ollama|openai|anthropic
    base_url: Mapped[str] = mapped_column(String(500), default="")
    api_key_enc: Mapped[str] = mapped_column(Text, default="")
    key_hint: Mapped[str] = mapped_column(String(8), default="")
    model: Mapped[str] = mapped_column(String(200), default="")
    embed_model: Mapped[str] = mapped_column(String(200), default="")
    is_local: Mapped[bool] = mapped_column(Boolean, default=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    preset: Mapped[str] = mapped_column(String(32), default="")            # which preset the user picked
    extra_headers: Mapped[dict] = mapped_column(JSON, default=dict)        # non-secret extra request headers


class ModelCheck(Base):
    __tablename__ = "model_checks"
    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("provider_profiles.id", ondelete="CASCADE"), index=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    model_returned: Mapped[str] = mapped_column(String(200), default="")
    results: Mapped[dict] = mapped_column(JSON, default=dict)


class UserSetting(Base):
    __tablename__ = "user_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(64))
    value: Mapped[Any] = mapped_column(JSON)
    __table_args__ = (UniqueConstraint("user_id", "key"),)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    action: Mapped[str] = mapped_column(String(64))
    detail: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)


class SourceCache(Base):
    """HTTP-level cache of source responses, keyed by source+query."""
    __tablename__ = "source_cache"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True)
    payload: Mapped[list] = mapped_column(JSON)
    at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)


def make_engine(path):
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _pragmas(conn, _):  # noqa: ANN001
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()

    Base.metadata.create_all(engine)
    ensure_columns(engine)
    return engine


def ensure_columns(engine) -> list[str]:
    """Additive upgrade: add columns that newer versions defined but an older database file lacks.

    Only adds nullable columns (existing rows get the column's Python default). Never drops or changes anything.
    """
    from sqlalchemy import inspect, text
    added: list[str] = []
    insp = inspect(engine)
    with engine.begin() as c:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            db_cols = insp.get_columns(table.name)
            have = {col["name"] for col in db_cols}
            known = {col.name for col in table.columns}
            for col in db_cols:   # left by another version: inserts fail if it is required and has no default
                if col["name"] not in known and not col.get("nullable", True) and col.get("default") is None:
                    log.warning("Column %s.%s in the database is required but unknown to this version; "
                                "saving new rows in %s will fail.", table.name, col["name"], table.name)
            for col in table.columns:
                if col.name in have or col.primary_key:
                    continue
                c.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {col.type.compile(engine.dialect)}'))
                if col.default is not None:
                    val = col.default.arg(None) if col.default.is_callable else col.default.arg
                    if isinstance(val, (dict, list)):
                        val = json.dumps(val)
                    c.execute(text(f'UPDATE "{table.name}" SET "{col.name}" = :v'), {"v": val})
                added.append(f"{table.name}.{col.name}")
    return added


def make_sessionmaker(engine):
    return sessionmaker(engine, expire_on_commit=False)


def dumps(o: Any) -> str:
    return clean_text(json.dumps(o, ensure_ascii=False, sort_keys=True))
