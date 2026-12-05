"""Research advice routes: alternatives to an idea that is already taken (each one can be novelty-checked),
benchmarks the closest papers report, a related-work draft, and a review of the researcher's own results.

Every route here is a project route and goes through the shared access check (`Proj`)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..db import Idea, IdeaVersion, Paper, Project, Report, ResultLog, now
from ..llm.base import ProviderError
from ..pipeline import advice, novelty
from .deps import DB, Auth, Proj, audit
from .projects import _idea_in
from .reports import _bib_key, _rep_in, _rep_summary, _start
from .services import get_judge_and_embedder

router = APIRouter(prefix="/api/projects", tags=["advice"])


def _judge(request: Request, db, ctx):
    st = request.app.state
    judge, _, _ = get_judge_and_embedder(db, st.settings, st.runtime, ctx.user, st.transport)
    return judge


def _done_report(db, p: Project, rid: int) -> Report:
    r = _rep_in(db, p, rid)
    if r.status != "done":
        raise HTTPException(409, "The report is not finished.")
    return r


def _papers(db, res: dict, limit: int = 6) -> list[advice.PaperCtx]:
    ids = [x.get("paper_id") for x in res.get("papers") or [] if x.get("paper_id")]
    texts = {x.id: (x.abstract, x.full_text) for x in db.scalars(select(Paper).where(Paper.id.in_(ids)))} if ids else {}
    return advice.report_papers(res, texts, limit=limit)


def _save(db, r: Report, key: str, value) -> None:
    r.result = {**r.result, key: value}       # reassign: JSON columns only save on assignment
    db.commit()


def _call(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except ProviderError as e:
        raise HTTPException(502, str(e)) from None


# ---------------------------------------------------------------- 1. alternatives
@router.post("/{pid}/reports/{rid}/alternatives")
def make_alternatives(rid: int, request: Request, p: Proj, ctx: Auth, db: DB):
    r = _done_report(db, p, rid)
    ver = db.get(IdeaVersion, r.idea_version_id)
    data = _call(advice.alternatives, _judge(request, db, ctx), ver.text, r.result, _papers(db, r.result))
    _save(db, r, "alternatives", data)
    audit(db, ctx.user.id, "alternatives_written", f"project {p.id} report {r.id}")
    return data


class AltCheckIn(BaseModel):
    top_k: int = Field(default=15, ge=3, le=60)


@router.post("/{pid}/reports/{rid}/alternatives/{n}/check")
def check_alternative(rid: int, n: int, b: AltCheckIn, request: Request, p: Proj, ctx: Auth, db: DB):
    """Save alternative `n` as a new idea in this project and start a novelty check of it."""
    r = _done_report(db, p, rid)
    alts = dict(r.result.get("alternatives") or {})
    items = list(alts.get("items") or [])
    if not 0 <= n < len(items):
        raise HTTPException(404, "Alternative not found.")
    item = dict(items[n])
    if item.get("report_id"):
        return {"idea_id": item["idea_id"], "report_id": item["report_id"]}
    src = db.get(IdeaVersion, r.idea_version_id)
    src_idea = db.get(Idea, src.idea_id)
    idea = Idea(project_id=p.id, title=item["title"][:300])
    db.add(idea)
    db.flush()
    ver = IdeaVersion(idea_id=idea.id, version=1, text=item["idea"][:20000], claims=[])
    db.add(ver)
    db.commit()
    try:
        rep = _start(request, db, p, ctx, ver, novelty.RunConfig(top_k=b.top_k, fulltext_top=3))
    except HTTPException:
        db.delete(idea)       # do not leave an unchecked copy behind when the check cannot start
        db.commit()
        raise
    item.update(idea_id=idea.id, report_id=rep.id, from_idea=src_idea.title if src_idea else "")
    items[n] = item
    _save(db, r, "alternatives", {**alts, "items": items})
    return {"idea_id": idea.id, "report_id": rep.id}


@router.get("/{pid}/reports/{rid}/alternatives/status")
def alternatives_status(rid: int, p: Proj, db: DB):
    """Live state of the checks started from this report's alternatives, ranked by code: least overlap first."""
    r = _rep_in(db, p, rid)
    out = []
    for n, a in enumerate(((r.result or {}).get("alternatives") or {}).get("items") or []):
        rr = db.scalar(select(Report).where(Report.id == a.get("report_id"), Report.project_id == p.id)) \
            if a.get("report_id") else None
        out.append({"n": n, **(_rep_summary(rr) if rr else {"status": "not_checked"})})
    rank = sorted((x for x in out if x.get("status") == "done" and x.get("overlap") is not None),
                  key=lambda x: (x["overlap"], -(x.get("papers_judged") or 0)))
    return {"items": out, "ranking": [x["n"] for x in rank],
            "original_overlap": (r.result or {}).get("overlap")}


# ---------------------------------------------------------------- 2. benchmarks
@router.post("/{pid}/reports/{rid}/benchmarks")
def make_benchmarks(rid: int, request: Request, p: Proj, ctx: Auth, db: DB):
    r = _done_report(db, p, rid)
    papers = _papers(db, r.result, limit=8)
    if not papers:
        raise HTTPException(409, "This report has no papers to read results from.")
    data = _call(advice.benchmarks, _judge(request, db, ctx), papers)
    _save(db, r, "benchmarks", data)
    return data


# ---------------------------------------------------------------- 3. related work
@router.post("/{pid}/reports/{rid}/related-work")
def make_related_work(rid: int, request: Request, p: Proj, ctx: Auth, db: DB):
    r = _done_report(db, p, rid)
    papers = [x for x in _papers(db, r.result, limit=8) if x.quotes]
    if not papers:
        raise HTTPException(409, "No paper in this report has a verified quote, so there is nothing to cite.")
    ver = db.get(IdeaVersion, r.idea_version_id)
    data = _call(advice.related_work, _judge(request, db, ctx), ver.text, papers)
    by_key = {x["key"]: x for x in r.result.get("papers") or []}
    for c in data["cited"]:
        c["bibkey"] = _bib_key(by_key.get(c["key"]) or {"authors": c.get("authors"), "year": c["year"], "title": c["title"]})
    _save(db, r, "related_work", data)
    return data


# ---------------------------------------------------------------- 4. the researcher's results
class ResultIn(BaseModel):
    text: str = Field(min_length=5, max_length=20000)
    title: str = Field(default="", max_length=200)
    parent_id: int | None = None


def _latest_report(db, p: Project, idea: Idea) -> Report | None:
    return db.scalar(select(Report).join(IdeaVersion, Report.idea_version_id == IdeaVersion.id)
                     .where(IdeaVersion.idea_id == idea.id, Report.project_id == p.id, Report.status == "done")
                     .order_by(Report.id.desc()))


def _entry_in(db, idea: Idea, eid: int) -> ResultLog:
    e = db.scalar(select(ResultLog).where(ResultLog.id == eid, ResultLog.idea_id == idea.id))
    if e is None:
        raise HTTPException(404, "Results entry not found.")
    return e


def _entry_out(e: ResultLog, bench: dict | None = None) -> dict:
    return {"id": e.id, "title": e.title, "text": e.text, "metrics": e.metrics, "review": e.review or None,
            "report_id": e.report_id, "parent_id": e.parent_id, "created_at": e.created_at.isoformat(),
            "checklist": advice.checklist(e.text, bench)}


@router.get("/{pid}/ideas/{iid}/results")
def list_results(iid: int, p: Proj, db: DB):
    idea = _idea_in(db, p, iid)
    rep = _latest_report(db, p, idea)
    bench = (rep.result or {}).get("benchmarks") if rep else None
    rows = db.scalars(select(ResultLog).where(ResultLog.idea_id == idea.id).order_by(ResultLog.id)).all()
    return {"entries": [_entry_out(e, bench) for e in rows], "report_id": rep.id if rep else None,
            "benchmarks": bench}


@router.post("/{pid}/ideas/{iid}/results")
def add_results(iid: int, b: ResultIn, p: Proj, db: DB):
    idea = _idea_in(db, p, iid)
    if b.parent_id is not None:
        _entry_in(db, idea, b.parent_id)
    e = ResultLog(project_id=p.id, idea_id=idea.id, title=b.title.strip(), text=b.text,
                  metrics=advice.parse_metrics(b.text), parent_id=b.parent_id)
    db.add(e)
    p.updated_at = now()
    db.commit()
    return _entry_out(e)


@router.post("/{pid}/ideas/{iid}/results/{eid}/review")
def review_results(iid: int, eid: int, request: Request, p: Proj, ctx: Auth, db: DB):
    idea = _idea_in(db, p, iid)
    e = _entry_in(db, idea, eid)
    rep = _latest_report(db, p, idea)
    res = rep.result if rep else {}
    ver = db.scalar(select(IdeaVersion).where(IdeaVersion.idea_id == idea.id).order_by(IdeaVersion.version.desc()))
    bench = res.get("benchmarks")
    e.review = _call(advice.review_results, _judge(request, db, ctx), ver.text if ver else "", e.text, e.metrics,
                     _papers(db, res) if rep else [], bench)
    e.report_id = rep.id if rep else None
    db.commit()
    return _entry_out(e, bench)


@router.delete("/{pid}/ideas/{iid}/results/{eid}")
def delete_results(iid: int, eid: int, p: Proj, db: DB):
    e = _entry_in(db, _idea_in(db, p, iid), eid)
    db.delete(e)
    db.commit()
    return {"ok": True}
