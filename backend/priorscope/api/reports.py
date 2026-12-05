from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..db import Idea, IdeaVersion, ModelCheck, Project, Report, Search, now
from ..llm.base import ProviderError, complete_json
from ..pipeline import diffing, novelty, prompts
from ..pipeline.novelty import expansion_line
from ..sources.base import TERMS
from .deps import DB, Auth, Proj, audit
from .pdfexport import report_pdf
from .projects import _idea_in, _ver_in
from .services import build_sources, default_profile, get_judge_and_embedder, is_local_url

router = APIRouter(prefix="/api/projects", tags=["reports"])


class CheckIn(BaseModel):
    top_k: int = Field(default=20, ge=3, le=60)
    fulltext_top: int = Field(default=5, ge=0, le=15)
    reuse_from: int | None = None    # re-check: reuse judgements of this earlier report of the same version
    # citation expansion: follow references and citations of the closest papers (0 seeds = off)
    expand_seeds: int = Field(default=3, ge=0, le=10)
    expand_per_seed: int = Field(default=20, ge=1, le=50)


def _rep_in(db, p: Project, rid: int) -> Report:
    r = db.scalar(select(Report).where(Report.id == rid, Report.project_id == p.id))
    if r is None:
        raise HTTPException(404, "Report not found.")
    return r


def _rep_summary(r: Report, ver: IdeaVersion | None = None) -> dict:
    res = r.result or {}
    return {"id": r.id, "idea_version_id": r.idea_version_id, "status": r.status, "progress": r.progress,
            "created_at": r.created_at.isoformat(), "error": r.error,
            "verdict": res.get("verdict"), "overlap": res.get("overlap"),
            "confidence": (res.get("confidence") or {}).get("level"),
            "papers_judged": (res.get("coverage") or {}).get("papers_judged")}


def _start(request: Request, db, p: Project, ctx, ver: IdeaVersion, cfg: novelty.RunConfig) -> Report:
    st = request.app.state
    judge, embedder, prof = get_judge_and_embedder(db, st.settings, st.runtime, ctx.user, st.transport)
    sources = build_sources(db, st.settings, st.runtime, ctx.user, st.transport)
    cfg.offline = st.runtime.offline
    if not sources and not st.runtime.offline:
        raise HTTPException(409, "No usable paper source is enabled. Enable one under Sources.")
    rep = Report(project_id=p.id, idea_version_id=ver.id, status="queued")
    db.add(rep)
    p.updated_at = now()
    db.commit()
    info = {"profile": prof.name, "adapter": prof.adapter, "model_configured": prof.model,
            "is_local": judge.is_local, "embedding_model": prof.embed_model or None}
    # Record the model name the provider reports back (routers may swap models behind one name).
    last = db.scalar(select(ModelCheck).where(ModelCheck.profile_id == prof.id).order_by(ModelCheck.id.desc()))
    info["model_returned_at_last_check"] = last.model_returned if last else None
    st.pool.submit(_job, st, rep.id, judge, embedder, sources, cfg, info)
    audit(db, ctx.user.id, "report_started", f"project {p.id} report {rep.id}")
    return rep


def _job(st, rid, judge, embedder, sources, cfg, info):
    try:
        novelty.run_novelty(st.sm, rid, judge=judge, embedder=embedder, sources=sources, cfg=cfg,
                            model_info=info)
    except Exception:  # noqa: BLE001  (already recorded on the report row)
        pass


@router.get("/{pid}/ideas/{iid}/versions/{ver}/estimate")
def estimate(iid: int, ver: int, request: Request, p: Proj, ctx: Auth, db: DB, top_k: int = 20,
             expand_seeds: int = 3):
    _ver_in(db, _idea_in(db, p, iid), ver)
    st = request.app.state
    srcs = build_sources(db, st.settings, st.runtime, ctx.user, st.transport)
    prof = default_profile(db, ctx.user)
    queries, per_query = 8, 15
    slowest = max([TERMS[s.name]["min_interval"] for s in srcs] or [0])
    search_s = round(queries * max(slowest, 0.5))
    if any(s.name == "semanticscholar" for s in srcs):   # references + citations per seed, at S2's pace
        search_s += round(2 * max(0, min(expand_seeds, 10)) * TERMS["semanticscholar"]["min_interval"])
    local = prof is not None and is_local_url(prof.adapter, prof.base_url, prof.preset)
    last = db.scalar(select(ModelCheck).where(ModelCheck.profile_id == prof.id).order_by(ModelCheck.id.desc())) if prof else None
    tps = (last.results or {}).get("tokens_per_second") if last else None
    per_paper_s = round(150 / tps + (6 if local else 2)) if tps else (20 if local else 4)
    return {"sources": [s.name for s in srcs], "queries": queries, "max_papers_found": queries * per_query * len(srcs),
            "papers_to_judge": top_k, "prompt_tokens_est": top_k * 900, "completion_tokens_est": top_k * 150,
            "seconds_est": search_s + top_k * per_paper_s + 15,
            "basis": "Rough estimate: 8 queries, ~900 prompt and ~150 output tokens per judged paper, source rate "
                     "limits, and your last model check's speed when available."}


@router.post("/{pid}/ideas/{iid}/versions/{ver}/check")
def start_check(iid: int, ver: int, b: CheckIn, request: Request, p: Proj, ctx: Auth, db: DB):
    v = _ver_in(db, _idea_in(db, p, iid), ver)
    if b.reuse_from is not None:
        prior = _rep_in(db, p, b.reuse_from)
        if prior.idea_version_id != v.id or prior.status in ("queued", "running"):
            raise HTTPException(422, "Only a finished report of this same idea version can be reused.")
    rep = _start(request, db, p, ctx, v, novelty.RunConfig(top_k=b.top_k, fulltext_top=b.fulltext_top,
                                                            reuse_from=b.reuse_from, expand_seeds=b.expand_seeds,
                                                            expand_per_seed=b.expand_per_seed))
    return _rep_summary(rep)


@router.get("/{pid}/ideas/{iid}/reports")
def idea_reports(iid: int, p: Proj, db: DB):
    i = _idea_in(db, p, iid)
    rows = db.execute(select(Report, IdeaVersion).join(IdeaVersion, Report.idea_version_id == IdeaVersion.id)
                      .where(IdeaVersion.idea_id == i.id, Report.project_id == p.id)
                      .order_by(Report.id.desc())).all()
    return [{**_rep_summary(r), "version": v.version} for r, v in rows]


@router.get("/{pid}/reports")
def project_reports(p: Proj, db: DB):
    return [_rep_summary(r) for r in db.scalars(select(Report).where(Report.project_id == p.id)
                                                .order_by(Report.id.desc()))]


@router.get("/{pid}/reports/{rid}")
def get_report(rid: int, p: Proj, db: DB):
    r = _rep_in(db, p, rid)
    ver = db.get(IdeaVersion, r.idea_version_id)
    idea = db.get(Idea, ver.idea_id) if ver else None
    return {**_rep_summary(r), "result": r.result, "repro": r.repro,
            "idea": {"id": idea.id, "title": idea.title, "version": ver.version, "text": ver.text} if idea else None}


@router.get("/{pid}/reports/{rid}/searches")
def get_searches(rid: int, p: Proj, db: DB):
    r = _rep_in(db, p, rid)
    return [{"source": s.source, "query": s.query, "at": s.at.isoformat(), "n_results": s.n_results,
             "error": s.error, "cached": s.cached}
            for s in db.scalars(select(Search).where(Search.report_id == r.id).order_by(Search.id))]


@router.post("/{pid}/reports/{rid}/cancel")
def cancel(rid: int, p: Proj, db: DB):
    r = _rep_in(db, p, rid)
    if r.status in ("queued", "running"):
        r.cancel = True
        db.commit()
    return _rep_summary(r)


@router.post("/{pid}/reports/{rid}/retry")
def retry(rid: int, request: Request, p: Proj, ctx: Auth, db: DB):
    r = _rep_in(db, p, rid)
    if r.status in ("queued", "running"):
        raise HTTPException(409, "This report is still running.")
    ver = db.get(IdeaVersion, r.idea_version_id)
    cfg = r.repro.get("config", {}) if r.repro else {}
    rep = _start(request, db, p, ctx, ver, novelty.RunConfig(top_k=cfg.get("top_k", 20),
                                                              fulltext_top=cfg.get("fulltext_top", 5),
                                                              expand_seeds=cfg.get("expand_seeds", 3),
                                                              expand_per_seed=cfg.get("expand_per_seed", 20),
                                                              reuse_from=r.id))   # resume: keep papers already judged
    return _rep_summary(rep)


@router.delete("/{pid}/reports/{rid}")
def delete_report(rid: int, p: Proj, db: DB):
    r = _rep_in(db, p, rid)
    if r.status in ("queued", "running"):
        raise HTTPException(409, "Cancel the report first.")
    db.delete(r)
    db.commit()
    return {"ok": True}


@router.get("/{pid}/ideas/{iid}/timeline")
def timeline(iid: int, p: Proj, db: DB):
    """Per version: latest finished report's verdict, overlap, confidence and closest paper."""
    i = _idea_in(db, p, iid)
    out = []
    for v in db.scalars(select(IdeaVersion).where(IdeaVersion.idea_id == i.id).order_by(IdeaVersion.version)):
        r = db.scalar(select(Report).where(Report.idea_version_id == v.id, Report.status == "done")
                      .order_by(Report.id.desc()))
        res = r.result if r else {}
        top = (res.get("papers") or [None])[0]
        out.append({"version": v.version, "created_at": v.created_at.isoformat(), "report_id": r.id if r else None,
                    "verdict": res.get("verdict"), "overlap": res.get("overlap"),
                    "confidence": (res.get("confidence") or {}).get("level"),
                    "closest": {"title": top["title"], "weight": top["weight"]} if top and top["weight"] > 0 else None})
    return out


@router.get("/{pid}/ideas/{iid}/diff")
def version_diff(iid: int, a: int, b: int, p: Proj, db: DB):
    """Word-level text diff and claim changes between two versions, plus each version's latest verdict."""
    i = _idea_in(db, p, iid)
    va, vb = _ver_in(db, i, a), _ver_in(db, i, b)
    try:
        d = diffing.word_diff(va.text, vb.text)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None

    def verdict(v):
        r = db.scalar(select(Report).where(Report.idea_version_id == v.id, Report.status == "done").order_by(Report.id.desc()))
        res = (r.result if r else None) or {}
        return {"report_id": r.id if r else None, "verdict": res.get("verdict"), "overlap": res.get("overlap")}

    return {"a": {"version": va.version, **verdict(va)}, "b": {"version": vb.version, **verdict(vb)},
            **d, "claims": diffing.claim_diff(va.claims or [], vb.claims or [])}


# ---------------------------------------------------------------- suggestions (model-written, labelled)
@router.post("/{pid}/reports/{rid}/suggest")
def suggest(rid: int, request: Request, p: Proj, ctx: Auth, db: DB):
    r = _rep_in(db, p, rid)
    if r.status != "done":
        raise HTTPException(409, "The report is not finished.")
    st = request.app.state
    judge, _, _ = get_judge_and_embedder(db, st.settings, st.runtime, ctx.user, st.transport)
    ver = db.get(IdeaVersion, r.idea_version_id)
    papers = [x for x in r.result["papers"] if x["weight"] > 0][:5]
    blocks = []
    for x in papers:
        quotes = [f'{j["claim_id"]}={j["label"]}: "{j["quote"]}"' for j in x["judgements"] if j["quote_verified"]]
        blocks.append(f'<paper>\n{prompts.neutralise(x["title"])} ({x["year"]})\n'
                      + "\n".join(prompts.neutralise(q) for q in quotes) + "\n</paper>")
    user = f"IDEA:\n{ver.text[:4000]}\n\nCLOSEST PRIOR PAPERS (verified quotes):\n" + ("\n".join(blocks) or "(none found)")
    try:
        data, _res = complete_json(judge, prompts.SUGGEST_SYSTEM, user, prompts.SUGGEST_SCHEMA, max_tokens=1500)
    except ProviderError as e:
        raise HTTPException(502, str(e)) from None
    data["label"] = "Model-written suggestions. They are not findings and are not verified."
    r.result = {**r.result, "suggestions": data}
    db.commit()
    return data


# ---------------------------------------------------------------- export
def _bib_key(x: dict) -> str:
    a = re.sub(r"[^A-Za-z]", "", (x["authors"][0].split()[-1] if x.get("authors") else "anon"))
    return f'{a}{x.get("year") or ""}{re.sub(r"[^A-Za-z]", "", x["title"])[:8]}'


@router.get("/{pid}/reports/{rid}/export")
def export_report(rid: int, format: str, p: Proj, ctx: Auth, db: DB):
    r = _rep_in(db, p, rid)
    if r.status != "done":
        raise HTTPException(409, "The report is not finished.")
    res = r.result
    if format == "bibtex":
        out = []
        for x in res["papers"]:
            if x["weight"] <= 0:
                continue
            f = {"title": "{" + x["title"] + "}", "author": " and ".join(x["authors"]) or "Unknown",
                 "year": str(x["year"] or ""), "url": x["url"]}
            out.append("@misc{" + _bib_key(x) + ",\n" + ",\n".join(f"  {k} = {{{v}}}" if k != "title" else f"  {k} = {v}"
                                                                 for k, v in f.items() if v) + "\n}")
        audit(db, ctx.user.id, "report_exported", f"{rid} bibtex")
        return PlainTextResponse("\n\n".join(out) + "\n", headers={
            "Content-Disposition": f'attachment; filename="report-{rid}.bib"'})
    if format == "md":
        c = res["confidence"]
        lines = [f"# Novelty report {rid}", "", f"**{res['statement']}**", "",
                 f"Confidence: **{c['level']}**" + (f" ({'; '.join(c['reasons'])})" if c["reasons"] else ""), "",
                 "## Claims", ""]
        lines += [f"- **{k['id']}** ({k['kind']}): {k['text']}  (overlap {k['overlap']})" for k in res["claims"]]
        lines += ["", "## Closest papers", ""]
        for x in res["papers"][:10]:
            if x["weight"] <= 0:
                continue
            lines.append(f"### {x['title']} ({x['year']})")
            lines.append(f"{', '.join(x['authors'])}  \n{x['url']}")
            for j in x["judgements"]:
                if j["label"] in ("anticipates", "partial", "related") and j["quote_verified"]:
                    lines.append(f"- {j['claim_id']}: **{j['label']}**. > \"{j['quote']}\" (verified in {j['basis']})")
            lines.append("")
        lines += ["## What was searched", "", f"Sources: {', '.join(r.repro.get('sources', []))}. "
                  f"Queries: {'; '.join(res['queries'])}.", "", expansion_line(res), "",
                  f"Dropped model quotes that failed verification: {res['dropped_quotes']}.", "",
                  "## Reproducibility", "", "```", str(r.repro), "```"]
        if res.get("suggestions"):
            s = res["suggestions"]
            lines += ["", "## Suggestions (model-written, not verified)", ""]
            lines += [f"- {d['idea']}: {d['why']}" for d in s["differentiators"]]
            lines += ["", f"First experiment: {s['first_experiment']}"]
        if res.get("alternatives"):
            lines += ["", "## Better directions (model-written, not verified)", ""]
            for a in res["alternatives"]["items"]:
                lines += [f"### {a['title']}", "", a["idea"], "", f"- What changes: {a['what_changes']}",
                          f"- Why it should differ: {a['why_distinct']}", f"- First experiment: {a['first_step']}",
                          f"- Main risk: {a['risk']}"]
                if a.get("report_id"):
                    lines.append(f"- Checked in report {a['report_id']}.")
                lines.append("")
        if res.get("benchmarks") and res["benchmarks"]["results"]:
            lines += ["", "## Benchmarks the closest papers report (verified quotes)", ""]
            lines += [f"- {b['paper']['title']}: {b['dataset']}, {b['metric']} = {b['value']}. > \"{b['quote']}\""
                      for b in res["benchmarks"]["results"]]
        if res.get("related_work"):
            w = res["related_work"]
            lines += ["", "## Related-work draft (model-written; citations checked)", ""]
            for t in w["paragraphs"]:
                lines += [t, ""]
            lines += [f"- [P{c['n']}] {c['title']} ({c['year']}) {c.get('url') or ''}".rstrip() for c in w["cited"]]
        audit(db, ctx.user.id, "report_exported", f"{rid} md")
        return PlainTextResponse("\n".join(lines) + "\n", media_type="text/markdown", headers={
            "Content-Disposition": f'attachment; filename="report-{rid}.md"'})
    if format == "pdf":
        audit(db, ctx.user.id, "report_exported", f"{rid} pdf")
        return Response(report_pdf(rid, res, r.repro or {}), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="report-{rid}.pdf"'})
    raise HTTPException(422, "format must be md, bibtex or pdf.")
