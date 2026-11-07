"""Find published papers on a topic (optionally only in recognised top venues), and export references.

Everything numeric is computed here in code. The model, if one is configured, only helps write extra search
queries; it never ranks, scores or labels a paper."""
from __future__ import annotations

import math
import re
from datetime import datetime

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import bibliography, venues
from ..db import Paper, Report
from ..llm.base import ProviderError, complete_json
from ..modes import prompts as MP
from ..pipeline import ranking
from ..pipeline.novelty import upsert_paper
from ..sources.base import PaperRec, SourceError, cached_search, norm_title
from . import services
from .deps import DB, Auth, Proj, audit

router = APIRouter(tags=["library"])

FORMULA = "0.45*relevance + 0.20*citations + 0.10*recency + 0.25*(published in a listed venue)"
VENUE_NOTE = ("“Listed venue” means the venue is on a built-in list of widely recognised journals and conferences "
              "(mostly computer science and general science). It is not an official ranking, many excellent venues are "
              "not on it, and a paper's venue as reported by its source can be missing or out of date.")


class DiscoverIn(BaseModel):
    topic: str = Field(min_length=3, max_length=500)
    top_only: bool = False
    year_from: int | None = Field(default=None, ge=1900, le=2100)
    limit: int = Field(default=30, ge=5, le=60)
    expand: bool = True            # let the configured model suggest extra queries (optional)
    published_only: bool = False   # hide preprints


def _richer(a: PaperRec, b: PaperRec) -> PaperRec:
    """Merge two records of the same paper: keep the fuller abstract, the best citation count and a real venue."""
    best = a if len(a.abstract) >= len(b.abstract) else b
    other = b if best is a else a
    best.doi = best.doi or other.doi
    best.arxiv_id = best.arxiv_id or other.arxiv_id
    best.url = best.url or other.url
    best.pdf_url = best.pdf_url or other.pdf_url
    if (other.citations or 0) > (best.citations or 0):
        best.citations = other.citations
    if venues.classify(other.venue)["kind"] not in ("preprint", "unknown") and \
            venues.classify(best.venue)["kind"] in ("preprint", "unknown"):
        best.venue = other.venue
    best.venue = best.venue or other.venue
    best.authors = best.authors or other.authors
    best.year = best.year or other.year
    return best


def _score(rel: float, cites: int | None, year: int | None, top: bool, now_year: int) -> float:
    c = min(math.log10(1 + (cites or 0)) / 4, 1.0)
    r = max(0.0, min(1.0, ((year or now_year - 10) - (now_year - 10)) / 10))
    return round(0.45 * rel + 0.20 * c + 0.10 * r + 0.25 * (1.0 if top else 0.0), 4)


@router.post("/api/discover")
def discover(b: DiscoverIn, request: Request, ctx: Auth, db: DB):
    st = request.app.state
    sources = services.build_sources(db, st.settings, st.runtime, ctx.user, st.transport)
    if not sources:
        raise HTTPException(409, "No usable paper source is enabled (or offline mode is on). Check Sources.")
    topic = re.sub(r"\s+", " ", b.topic).strip()
    queries, expanded = [topic], False
    if b.expand:
        try:
            judge, _, _ = services.get_judge_and_embedder(db, st.settings, st.runtime, ctx.user, st.transport)
            data, _ = complete_json(judge, MP.DECOMPOSE_SYSTEM, "PROBLEM:\n" + topic, MP.DECOMPOSE_SCHEMA)
            extra = [re.sub(r"[\"'()]", "", q).strip() for q in data["queries"]]
            queries += [q for q in dict.fromkeys(extra) if q and q.lower() != topic.lower()][:3]
            expanded = len(queries) > 1
        except (HTTPException, ProviderError, KeyError):
            pass                                               # no model, or it failed: the plain topic still works
    found: dict[str, PaperRec] = {}
    errors: dict[str, str] = {}
    for src in sources:
        for q in queries:
            try:
                recs, _ = cached_search(db, src, q, 25)
            except SourceError as e:
                errors[src.name] = str(e)[:200]
                break
            for r in recs:
                k = norm_title(r.title)
                found[k] = _richer(found[k], r) if k in found else r
    now_year = datetime.now().year
    rows = [upsert_paper(db, r) for r in found.values()]
    db.commit()
    docs = [f"{p.title}. {p.abstract}" for p in rows]
    rel = ranking.lexical_scores(topic + " " + " ".join(queries[1:]), docs)
    out = []
    for p, rv in zip(rows, rel):
        v = venues.classify(p.venue)
        if b.year_from and (p.year or 0) < b.year_from:
            continue
        if b.top_only and not v["top"]:
            continue
        if b.published_only and v["kind"] in ("preprint", "unknown"):
            continue
        out.append({"key": p.key, "title": p.title, "authors": p.authors[:8], "year": p.year, "venue": p.venue or "",
                    "venue_name": v["name"], "venue_kind": v["kind"], "top_venue": v["top"], "area": v["area"],
                    "citations": p.citations, "doi": p.doi, "arxiv_id": p.arxiv_id, "url": p.url, "pdf_url": p.pdf_url,
                    "abstract": p.abstract[:900], "relevance": rv,
                    "score": _score(rv, p.citations, p.year, v["top"], now_year)})
    out.sort(key=lambda x: -x["score"])
    audit(db, ctx.user.id, "discover", f"{len(out)} papers")
    return {"topic": topic, "queries": queries, "expanded_by_model": expanded, "total_found": len(found),
            "shown": min(len(out), b.limit), "papers": out[:b.limit], "source_errors": errors,
            "sources": [s.name for s in sources], "formula": FORMULA, "venue_note": VENUE_NOTE,
            "top_venue_count": sum(1 for x in out if x["top_venue"])}


def paper_dicts(db, keys: list[str]) -> list[dict]:
    rows = {p.key: p for p in db.scalars(select(Paper).where(Paper.key.in_(keys)))} if keys else {}
    return [{"key": k, "title": p.title, "authors": p.authors or [], "year": p.year, "venue": p.venue or "",
             "doi": p.doi or "", "arxiv_id": p.arxiv_id or "", "url": p.url or "", "abstract": p.abstract or ""}
            for k in keys if (p := rows.get(k))]


def format_response(db, keys: list[str], fmt: str, name: str) -> Response:
    if fmt not in bibliography.FORMATS:
        raise HTTPException(422, "format must be one of: " + ", ".join(bibliography.FORMATS))
    keys = list(dict.fromkeys(keys))[:200]
    papers = paper_dicts(db, keys)
    if not papers:
        raise HTTPException(404, "None of those papers are stored here yet.")
    fn, mime, ext = bibliography.FORMATS[fmt]
    return Response(fn(papers), media_type=mime + "; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}.{ext}"'})


@router.get("/api/bibliography")
def bibliography_export(ctx: Auth, db: DB, key: list[str] = Query(default=[], max_length=200), format: str = "bibtex"):
    return format_response(db, key, format, "references")


# ---------------------------------------------------------------- citation suggestions for a finished report
@router.get("/api/projects/{pid}/reports/{rid}/citations")
def report_citations(rid: int, p: Proj, db: DB):
    r = db.scalar(select(Report).where(Report.id == rid, Report.project_id == p.id))
    if r is None:
        raise HTTPException(404, "Report not found.")
    if r.status != "done":
        raise HTTPException(409, "The report is not finished.")
    papers = r.result.get("papers", [])
    stored = {x["key"]: x for x in paper_dicts(db, [x["key"] for x in papers])}
    must, should, background = [], [], []
    for x in papers:
        ev = [j for j in x["judgements"] if j["label"] in ("anticipates", "partial", "related") and j["quote_verified"]]
        meta = stored.get(x["key"], {})
        v = venues.classify(meta.get("venue", ""))
        item = {"key": x["key"], "title": x["title"], "authors": x["authors"], "year": x["year"], "url": x["url"],
                "citations": x.get("citations"), "venue": meta.get("venue", ""), "top_venue": v["top"],
                "claims": sorted({j["claim_id"] for j in ev})}
        strong = [j for j in ev if j["label"] in ("anticipates", "partial")]
        if strong:
            item["reason"] = ("A verified quote shows it already covers " + ", ".join(sorted({j["claim_id"] for j in strong})) +
                              ". Reviewers will expect you to cite and contrast it.")
            must.append(item)
        elif ev:
            item["reason"] = "A verified quote shows it is closely related to " + ", ".join(item["claims"]) + ". Cite it as related work."
            should.append(item)
        elif x["weight"] == 0 and (x.get("relevance") or 0) >= 0.2:
            item["reason"] = "Retrieved as relevant background, but no verified overlap with your claims."
            background.append(item)
    background.sort(key=lambda i: -(i["citations"] or 0))
    groups = {"must_cite": must, "should_cite": should, "background": background[:8]}
    keys = [i["key"] for g in groups.values() for i in g]
    return {"groups": groups, "keys": keys,
            "note": "Suggested from the papers judged in this report. A paper that is not here may still deserve a citation: "
                    "use Find papers to search wider. Check each reference before you cite it."}
