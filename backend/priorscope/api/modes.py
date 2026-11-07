"""Solver / researcher runs, notebooks and sandbox status. Every step waits for user approval."""
from __future__ import annotations

from types import SimpleNamespace

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..db import Idea, IdeaVersion, Notebook, Project, Report, Run, User, now
from ..modes import engine, notebooks
from ..pipeline.novelty import RunConfig
from ..sandbox import run as sandbox
from . import reports as reports_api
from .deps import DB, Admin, Auth, Proj, audit
from .services import build_sources, get_judge_and_embedder

router = APIRouter(tags=["modes"])


class RunIn(BaseModel):
    kind: str = Field(pattern="^(solver|researcher|pipeline)$")
    topic: str = Field(min_length=10, max_length=6000)
    parts: list[str] | None = Field(default=None, max_length=10)      # stages, for kind=pipeline
    preset: str | None = None


class AdvanceIn(BaseModel):
    edits: dict = Field(default_factory=dict)


def _run_in(db, p: Project, rid: int) -> Run:
    r = db.scalar(select(Run).where(Run.id == rid, Run.project_id == p.id))
    if r is None:
        raise HTTPException(404, "Run not found.")
    return r


def _out(r: Run) -> dict:
    steps = engine.steps_for(r.kind, r.state or {})
    return {"id": r.id, "kind": r.kind, "topic": r.topic, "step": r.step, "status": r.status,
            "steps": [{"name": s, "label": engine.LABELS[s], "done": s in (r.state or {}) and s != "error"}
                      for s in steps],
            "state": r.state, "created_at": r.created_at.isoformat(), "updated_at": r.updated_at.isoformat(),
            "can_go_back": bool(r.history) and r.status != "running"}


@router.get("/api/pipeline-options")
def pipeline_options(ctx: Auth):
    return {"stages": [{"name": x, "label": engine.LABELS[x], "needs": sorted(engine.NEEDS.get(x, []))} for x in engine.ORDER],
            "presets": engine.PRESETS}


@router.get("/api/projects/{pid}/runs")
def list_runs(p: Proj, db: DB):
    return [{"id": r.id, "kind": r.kind, "topic": r.topic[:120], "step": r.step, "status": r.status,
             "updated_at": r.updated_at.isoformat()}
            for r in db.scalars(select(Run).where(Run.project_id == p.id).order_by(Run.id.desc()))]


@router.post("/api/projects/{pid}/runs")
def create_run(b: RunIn, p: Proj, db: DB):
    state: dict = {}
    if b.kind == "pipeline":
        parts = engine.PRESETS.get(b.preset or "") or b.parts or []
        try:
            state["plan"] = engine.validate_plan(parts)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
    steps = engine.steps_for(b.kind, state)
    r = Run(project_id=p.id, kind=b.kind, topic=b.topic, step=steps[0], status="awaiting_approval",
            state=state, history=[])
    db.add(r)
    p.updated_at = now()
    db.commit()
    return _out(r)


@router.get("/api/projects/{pid}/runs/{rid}")
def get_run(rid: int, p: Proj, db: DB):
    return _out(_run_in(db, p, rid))


@router.delete("/api/projects/{pid}/runs/{rid}")
def delete_run(rid: int, p: Proj, db: DB):
    r = _run_in(db, p, rid)
    if r.status == "running":
        raise HTTPException(409, "Wait for the running step to finish.")
    db.delete(r)
    db.commit()
    return {"ok": True}


def _apply_edits(r: Run, edits: dict) -> dict:
    """Validate the user's edits for the step about to run; return the new state."""
    s = dict(r.state or {})
    step = r.step
    try:
        if "queries" in edits and step == "search":
            q = [str(x).strip()[:120] for x in edits["queries"] if str(x).strip()][:12]
            if not q:
                raise ValueError("Provide at least one query.")
            s["decompose"] = {**s["decompose"], "queries": q}
        if "choice" in edits and step in ("baseline", "design"):
            n = len(s["approaches"]["approaches"]) if step == "baseline" else len(s["novelty"]["items"])
            c = int(edits["choice"])
            if not 0 <= c < n:
                raise ValueError("Choice out of range.")
            s["choice"] = c
        if "selected" in edits and step == "novelty":
            n = len(s["directions"]["directions"])
            sel = sorted({int(i) for i in edits["selected"]})
            if not sel or len(sel) > 3 or any(not 0 <= i < n for i in sel):
                raise ValueError("Select 1 to 3 directions from the list.")
            s["selected"] = sel
        if "cells" in edits and step == "run":
            cells = [str(c) for c in edits["cells"]][:10]
            if not cells or any(len(c) > 6000 for c in cells):
                raise ValueError("Provide 1 to 10 code cells of at most 6000 characters.")
            key = "baseline" if "baseline" in s else "design"
            s[key] = {**s[key], "cells": cells, "warnings": notebooks.check_code_safety(cells)}
    except (KeyError, TypeError) as e:
        raise HTTPException(422, "Those edits do not apply to this step.") from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    return s


def _env(request: Request, ctx, db, p: Project) -> engine.Env:
    st = request.app.state
    judge, _, _ = get_judge_and_embedder(db, st.settings, st.runtime, ctx.user, st.transport)
    sources = build_sources(db, st.settings, st.runtime, ctx.user, st.transport)
    uid, pid = ctx.user.id, p.id

    def start_report(title: str, text: str):
        with st.sm() as sdb:
            user, proj = sdb.get(User, uid), sdb.get(Project, pid)
            idea = Idea(project_id=pid, title=title[:300])
            sdb.add(idea)
            sdb.flush()
            ver = IdeaVersion(idea_id=idea.id, version=1, text=text, claims=[])
            sdb.add(ver)
            sdb.commit()
            shim_req = SimpleNamespace(app=SimpleNamespace(state=st))
            try:
                rep = reports_api._start(shim_req, sdb, proj, SimpleNamespace(user=user), ver,
                                         RunConfig(top_k=15, fulltext_top=3))
            except HTTPException as e:
                raise ValueError(str(e.detail)) from None
            return idea.id, rep.id

    def report_status(rid: int) -> dict:
        with st.sm() as sdb:
            r = sdb.get(Report, rid)
            return {"status": r.status, "result": r.result} if r else {"status": "missing", "result": {}}

    return engine.Env(sm=st.sm, judge=judge, sources=sources, data_dir=st.settings.data_dir, project_id=pid,
                      start_report=start_report, report_status=report_status)


@router.post("/api/projects/{pid}/runs/{rid}/advance")
def advance(rid: int, b: AdvanceIn, request: Request, p: Proj, ctx: Auth, db: DB):
    r = _run_in(db, p, rid)
    if r.status not in ("awaiting_approval", "failed"):
        raise HTTPException(409, f"This run is {r.status}; nothing to approve.")
    st = request.app.state
    new_state = _apply_edits(r, b.edits)          # reject bad edits (422) before any availability check
    if r.step == "search" and not build_sources(db, st.settings, st.runtime, ctx.user, st.transport):
        raise HTTPException(409, "No usable paper source is enabled (or offline mode is on).")
    if r.step == "design":
        for it in (r.state.get("novelty") or {}).get("items", []):
            rs = db.get(Report, it["report_id"])
            if rs is None or rs.status in ("queued", "running"):
                raise HTTPException(409, "Wait for the novelty checks to finish first.")
    if r.step == "run":
        status = sandbox.detect(st.settings.data_dir)
        if not status.available:
            raise HTTPException(409, {"message": status.reason, "advice": status.advice})
    r.state = new_state
    env = _env(request, ctx, db, p)
    r.status = "running"
    db.commit()
    audit(db, ctx.user.id, "run_step", f"run {r.id} step {r.step}")
    st.pool.submit(engine.execute, env, r.id)
    return _out(r)


def _md(r: Run) -> str:
    st = r.state or {}
    L = [f"# Priorscope run {r.id}", "", f"**Topic:** {r.topic}", "",
         "_Model-written parts are marked. Quotes and numbers shown were checked by code._", ""]
    if "decompose" in st:
        L += ["## Sub-tasks and queries", ""] + [f"- {q}" for q in st["decompose"].get("queries", [])] + [""]
    if "search" in st:
        L += [f"## Literature ({len(st['search']['papers'])} papers kept)", ""]
        L += [f"- {x['title']} ({x.get('year') or '?'}) {x.get('url') or ''}" for x in st["search"]["papers"][:15]] + [""]
    if "approaches" in st:
        L += ["## Known approaches, ranked by computed score", ""]
        for a in st["approaches"]["approaches"]:
            L += [f"### {a['name']} (score {a['score']})", a["description"], ""]
            L += [f"- {x['text']} > \"{x['quote']}\" (verified, {x['paper_title']})" for x in a["results"]] + [""]
    if "map_field" in st:
        m = st["map_field"]
        L += ["## Field map (model-written)", ""] + [f"- **{t['name']}**: {t['summary']}" for t in m["themes"]]
        L += ["", "Open problems:"] + [f"- {o}" for o in m["open_problems"]] + [""]
    if "directions" in st:
        L += ["## Candidate directions (not verified)", ""] + [f"- **{d['title']}**: {d['idea']}" for d in st["directions"]["directions"]] + [""]
    if "novelty" in st:
        L += ["## Novelty checks", ""] + [f"- {i['title']}: report {i['report_id']}" for i in st["novelty"]["items"]] + [""]
    nb = st.get("baseline") or st.get("design")
    if nb:
        L += [f"## Notebook: {nb['title']}", "", f"Executed: {'yes' if (st.get('run') or {}).get('ok') else 'no'}", ""]
    if "review" in st and st["review"].get("summary"):
        L += ["## Interpretation of the real output (model-written)", "", st["review"]["summary"], "", st["review"]["note"], ""]
    L += ["This is evidence gathered for you to judge. It is not proof of novelty."]
    return "\n".join(L) + "\n"


@router.get("/api/projects/{pid}/runs/{rid}/export")
def export_run(rid: int, p: Proj, db: DB, format: str = "md"):
    r = _run_in(db, p, rid)
    if format != "md":
        from .library import format_response
        keys = [x["key"] for x in (r.state or {}).get("search", {}).get("papers", [])]
        return format_response(db, keys, format, f"run-{r.id}-references")
    return PlainTextResponse(_md(r), media_type="text/markdown", headers={
        "Content-Disposition": f'attachment; filename="run-{r.id}.md"'})


@router.post("/api/projects/{pid}/runs/{rid}/back")
def back(rid: int, p: Proj, db: DB):
    r = _run_in(db, p, rid)
    if r.status == "running":
        raise HTTPException(409, "Wait for the running step to finish.")
    if not r.history:
        raise HTTPException(409, "Nothing to undo.")
    last = r.history[-1]["step"]
    state = {k: v for k, v in (r.state or {}).items() if k not in (last, "error")}
    r.history, r.state, r.step, r.status = r.history[:-1], state, last, "awaiting_approval"
    db.commit()
    return _out(r)


# ---------------------------------------------------------------- notebooks
def _nb_in(db, p: Project, nid: int) -> Notebook:
    n = db.scalar(select(Notebook).where(Notebook.id == nid, Notebook.project_id == p.id))
    if n is None:
        raise HTTPException(404, "Notebook not found.")
    return n


@router.get("/api/projects/{pid}/notebooks")
def list_notebooks(p: Proj, db: DB):
    return [{"id": n.id, "title": n.title, "executed": n.executed, "run_id": n.run_id,
             "created_at": n.created_at.isoformat()}
            for n in db.scalars(select(Notebook).where(Notebook.project_id == p.id).order_by(Notebook.id.desc()))]


@router.get("/api/projects/{pid}/notebooks/{nid}/ipynb")
def notebook_file(nid: int, p: Proj, db: DB):
    n = _nb_in(db, p, nid)
    cells = n.code.split("\n\n# %%\n")
    meta = (n.outputs or {}).get("sandbox", {})
    body = notebooks.build_ipynb(n.title, cells, n.outputs if n.executed else None, meta)
    return Response(body, media_type="application/x-ipynb+json",
                    headers={"Content-Disposition": f'attachment; filename="notebook-{n.id}.ipynb"'})


# ---------------------------------------------------------------- sandbox status
@router.get("/api/sandbox")
def sandbox_status(request: Request, ctx: Auth):
    s = sandbox.detect(request.app.state.settings.data_dir)
    return {"available": s.available, "reason": s.reason, "wrapper": s.wrapper,
            "network_blocked": s.network_blocked, "packages_installed": s.packages_installed,
            "unverified_override": s.allow_unverified, "advice": s.advice}


@router.post("/api/sandbox/refresh")
def sandbox_refresh(request: Request, ctx: Admin):
    s = sandbox.detect(request.app.state.settings.data_dir, refresh=True)
    return {"available": s.available, "reason": s.reason, "advice": s.advice}
