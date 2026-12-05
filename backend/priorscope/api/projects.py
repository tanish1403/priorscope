from __future__ import annotations

import io
import json
import zipfile

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..db import (Idea, IdeaVersion, Note, Notebook, Paper, Project, Report, ResultLog, Run, Search, now)
from ..pipeline.novelty import extract_claims
from ..llm.base import ProviderError
from .deps import DB, Auth, Proj, audit
from .services import get_judge_and_embedder

router = APIRouter(prefix="/api/projects", tags=["projects"])
EXPORT_VERSION = 1
MAX_UPLOAD = 15 * 1024 * 1024
MAX_UNZIPPED = 80 * 1024 * 1024


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    mode: str = Field(default="novelty", pattern="^(novelty|solver|researcher)$")


def _proj(p: Project) -> dict:
    return {"id": p.id, "name": p.name, "mode": p.mode, "created_at": p.created_at.isoformat(),
            "updated_at": p.updated_at.isoformat()}


@router.get("")
def list_projects(ctx: Auth, db: DB):
    rows = db.scalars(select(Project).where(Project.owner_id == ctx.user.id)
                      .order_by(Project.updated_at.desc())).all()
    return [_proj(p) for p in rows]


@router.post("")
def create_project(b: ProjectIn, ctx: Auth, db: DB):
    p = Project(owner_id=ctx.user.id, name=b.name, mode=b.mode)
    db.add(p)
    db.commit()
    return _proj(p)


@router.get("/overview")
def overview(ctx: Auth, db: DB):
    """Numbers and recent checks across the user's own projects, for the home page."""
    pids = [r for r in db.scalars(select(Project.id).where(Project.owner_id == ctx.user.id))]
    if not pids:
        return {"projects": 0, "ideas": 0, "checks": 0, "running": 0, "verdicts": {}, "recent": []}
    ideas = db.scalar(select(func.count()).select_from(Idea).where(Idea.project_id.in_(pids))) or 0
    reports = db.execute(
        select(Report, IdeaVersion, Idea, Project).join(IdeaVersion, Report.idea_version_id == IdeaVersion.id)
        .join(Idea, IdeaVersion.idea_id == Idea.id).join(Project, Report.project_id == Project.id)
        .where(Report.project_id.in_(pids)).order_by(Report.id.desc())).all()
    verdicts: dict[str, int] = {}
    for r, _, _, _ in reports:
        if r.status == "done" and (r.result or {}).get("verdict"):
            verdicts[r.result["verdict"]] = verdicts.get(r.result["verdict"], 0) + 1
    recent = [{"report_id": r.id, "project_id": pr.id, "project": pr.name, "idea_id": i.id, "idea": i.title,
               "version": v.version, "status": r.status, "progress": r.progress,
               "verdict": (r.result or {}).get("verdict"), "overlap": (r.result or {}).get("overlap"),
               "confidence": ((r.result or {}).get("confidence") or {}).get("level"),
               "at": (r.finished_at or r.created_at).isoformat()} for r, v, i, pr in reports[:8]]
    return {"projects": len(pids), "ideas": ideas, "checks": sum(1 for r, *_ in reports if r.status == "done"),
            "running": sum(1 for r, *_ in reports if r.status in ("queued", "running")), "verdicts": verdicts, "recent": recent}


class QuickIn(BaseModel):
    text: str = Field(min_length=10, max_length=20000)
    title: str = Field(default="", max_length=300)
    claims: list["ClaimIn"] = Field(default_factory=list, max_length=8)   # e.g. drafted from uploaded files
    results: str = Field(default="", max_length=20000)                   # data read from uploaded files


@router.post("/quick")
def quick_idea(b: QuickIn, ctx: Auth, db: DB):
    """Paste an idea on the home page: it lands in a project called 'Quick checks' (created on first use)."""
    proj = db.scalar(select(Project).where(Project.owner_id == ctx.user.id, Project.name == "Quick checks"))
    if proj is None:
        proj = Project(owner_id=ctx.user.id, name="Quick checks", mode="novelty")
        db.add(proj)
        db.flush()
    title = b.title.strip() or " ".join(b.text.split())[:70].rstrip(" ,.;:") or "Untitled idea"
    idea = Idea(project_id=proj.id, title=title)
    db.add(idea)
    db.flush()
    db.add(IdeaVersion(idea_id=idea.id, version=1, text=b.text.strip(), claims=_claims(b.claims)))
    _seed_results(db, proj, idea, b.results)
    proj.updated_at = now()
    db.commit()
    return {"project_id": proj.id, "idea_id": idea.id}


@router.get("/{pid}")
def get_project(p: Proj):
    return _proj(p)


@router.patch("/{pid}")
def rename_project(b: ProjectIn, p: Proj, db: DB):
    p.name, p.mode = b.name, b.mode
    db.commit()
    return _proj(p)


@router.delete("/{pid}")
def delete_project(p: Proj, ctx: Auth, db: DB):
    audit(db, ctx.user.id, "project_deleted", p.name)
    db.delete(p)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- ideas
class IdeaIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    text: str = Field(min_length=10, max_length=20000)
    claims: list["ClaimIn"] = Field(default_factory=list, max_length=8)
    results: str = Field(default="", max_length=20000)


class VersionIn(BaseModel):
    text: str = Field(min_length=10, max_length=20000)


class ClaimIn(BaseModel):
    kind: str = Field(pattern="^(problem|method|setting|contribution)$")
    text: str = Field(min_length=3, max_length=400)


class ClaimsIn(BaseModel):
    claims: list[ClaimIn] = Field(min_length=1, max_length=8)


QuickIn.model_rebuild()
IdeaIn.model_rebuild()


def _claims(cs: list[ClaimIn]) -> list[dict]:
    return [{"id": f"C{n}", "kind": c.kind, "text": c.text.strip()} for n, c in enumerate(cs, 1)]


def _seed_results(db, p: Project, idea: Idea, text: str) -> None:
    """Data that came with the idea's files becomes its first results entry (editable later)."""
    if len(text.strip()) >= 5:
        from ..pipeline.advice import parse_metrics
        db.add(ResultLog(project_id=p.id, idea_id=idea.id, title="From uploaded files", text=text.strip(),
                         metrics=parse_metrics(text)))


def _idea_in(db, p: Project, iid: int) -> Idea:
    i = db.scalar(select(Idea).where(Idea.id == iid, Idea.project_id == p.id))
    if i is None:
        raise HTTPException(404, "Idea not found.")
    return i


def _ver_in(db, i: Idea, v: int) -> IdeaVersion:
    row = db.scalar(select(IdeaVersion).where(IdeaVersion.idea_id == i.id, IdeaVersion.version == v))
    if row is None:
        raise HTTPException(404, "Version not found.")
    return row


def _vout(v: IdeaVersion) -> dict:
    return {"id": v.id, "version": v.version, "text": v.text, "claims": v.claims,
            "created_at": v.created_at.isoformat()}


@router.get("/{pid}/ideas")
def list_ideas(p: Proj, db: DB):
    out = []
    for i in db.scalars(select(Idea).where(Idea.project_id == p.id).order_by(Idea.id.desc())):
        n = db.scalar(select(func.max(IdeaVersion.version)).where(IdeaVersion.idea_id == i.id))
        out.append({"id": i.id, "title": i.title, "latest_version": n,
                    "created_at": i.created_at.isoformat()})
    return out


@router.post("/{pid}/ideas")
def create_idea(b: IdeaIn, p: Proj, db: DB):
    i = Idea(project_id=p.id, title=b.title)
    db.add(i)
    db.flush()
    v = IdeaVersion(idea_id=i.id, version=1, text=b.text, claims=_claims(b.claims))
    db.add(v)
    _seed_results(db, p, i, b.results)
    p.updated_at = now()
    db.commit()
    return {"id": i.id, "title": i.title, "version": _vout(v)}


class MergeIn(BaseModel):
    idea_ids: list[int] = Field(min_length=2, max_length=6)
    title: str | None = Field(default=None, max_length=300)
    style: str = Field(default="join", pattern="^(join|model)$")


_MERGE_SYSTEM = ("You merge several research ideas into ONE coherent description of a single study. Use ONLY what the ideas "
                 "say: do not add methods, datasets, results or claims that are not in them, and do not invent citations. "
                 "Resolve overlaps, keep every distinct element, write 3 to 8 plain sentences.")
_MERGE_SCHEMA = {"type": "object", "required": ["text"], "additionalProperties": False,
                 "properties": {"text": {"type": "string", "minLength": 20, "maxLength": 4000}}}


def _latest(db, i: Idea) -> IdeaVersion:
    return db.scalars(select(IdeaVersion).where(IdeaVersion.idea_id == i.id).order_by(IdeaVersion.version.desc())).first()


@router.post("/{pid}/ideas/merge")
def merge_ideas(b: MergeIn, request: Request, p: Proj, ctx: Auth, db: DB):
    """Combine two to six ideas of this project into a new idea. Overlap is computed by code; a model may only reword."""
    from itertools import combinations
    from ..pipeline.ranking import tokens
    ids = list(dict.fromkeys(b.idea_ids))
    if len(ids) < 2:
        raise HTTPException(422, "Pick at least two different ideas.")
    ideas = [_idea_in(db, p, i) for i in ids]
    vers = [_latest(db, i) for i in ideas]
    sets = [set(tokens(v.text)) for v in vers]
    overlaps = [{"a": ideas[x].title, "b": ideas[y].title,
                 "shared_terms": round(len(sets[x] & sets[y]) / max(1, len(sets[x] | sets[y])), 3)}
                for x, y in combinations(range(len(ideas)), 2)]
    # claims: union without duplicates, taken round-robin so every idea is represented, capped at the 8 a version allows
    seen: set[str] = set()
    queues = [[c for c in (v.claims or [])] for v in vers]
    claims: list[dict] = []
    while any(queues) and len(claims) < 8:
        for q in queues:
            while q:
                c = q.pop(0)
                k = " ".join(sorted(tokens(c["text"])))
                if k not in seen:
                    seen.add(k)
                    claims.append({"id": f"C{len(claims) + 1}", "kind": c["kind"], "text": c["text"]})
                    break
            if len(claims) >= 8:
                break
    joined = "\n\n".join(f"{i.title}: {v.text.strip()}" for i, v in zip(ideas, vers))
    text, model_written = joined, False
    if b.style == "model":
        try:
            judge, _, _ = get_judge_and_embedder(db, request.app.state.settings, request.app.state.runtime,
                                                 ctx.user, request.app.state.transport)
            from ..llm.base import complete_json
            data, _ = complete_json(judge, _MERGE_SYSTEM, "IDEAS:\n\n" + joined, _MERGE_SCHEMA)
            text, model_written = data["text"].strip(), True
        except (HTTPException, ProviderError, KeyError):
            pass                                          # no model or it failed: the plain join is still a valid merge
    title = (b.title or " + ".join(i.title for i in ideas))[:300]
    new = Idea(project_id=p.id, title=title)
    db.add(new)
    db.flush()
    v = IdeaVersion(idea_id=new.id, version=1, text=text[:20000], claims=claims)
    db.add(v)
    p.updated_at = now()
    audit(db, ctx.user.id, "ideas_merged", f"{ids} -> {new.id}")
    db.commit()
    return {"id": new.id, "title": new.title, "version": _vout(v), "merged_from": [i.title for i in ideas], "overlaps": overlaps,
            "model_written": model_written, "claims_kept": len(claims),
            "note": ("A model reworded the merged text: read it and edit it before you check." if model_written else
                     "The ideas were joined as written. Edit the text, then check it.")}


@router.get("/{pid}/ideas/{iid}")
def get_idea(iid: int, p: Proj, db: DB):
    i = _idea_in(db, p, iid)
    vs = db.scalars(select(IdeaVersion).where(IdeaVersion.idea_id == i.id).order_by(IdeaVersion.version)).all()
    return {"id": i.id, "title": i.title, "versions": [_vout(v) for v in vs]}


@router.delete("/{pid}/ideas/{iid}")
def delete_idea(iid: int, p: Proj, db: DB):
    db.delete(_idea_in(db, p, iid))
    db.commit()
    return {"ok": True}


@router.post("/{pid}/ideas/{iid}/versions")
def new_version(iid: int, b: VersionIn, p: Proj, db: DB):
    i = _idea_in(db, p, iid)
    n = (db.scalar(select(func.max(IdeaVersion.version)).where(IdeaVersion.idea_id == i.id)) or 0) + 1
    v = IdeaVersion(idea_id=i.id, version=n, text=b.text, claims=[])
    db.add(v)
    p.updated_at = now()
    db.commit()
    return _vout(v)


@router.put("/{pid}/ideas/{iid}/versions/{ver}/claims")
def set_claims(iid: int, ver: int, b: ClaimsIn, p: Proj, db: DB):
    v = _ver_in(db, _idea_in(db, p, iid), ver)
    v.claims = [{"id": f"C{n}", "kind": c.kind, "text": c.text.strip()} for n, c in enumerate(b.claims, 1)]
    db.commit()
    return _vout(v)


@router.post("/{pid}/ideas/{iid}/versions/{ver}/extract-claims")
def do_extract(iid: int, ver: int, request: Request, p: Proj, ctx: Auth, db: DB):
    v = _ver_in(db, _idea_in(db, p, iid), ver)
    judge, _, _ = get_judge_and_embedder(db, request.app.state.settings, request.app.state.runtime,
                                         ctx.user, request.app.state.transport)
    try:
        v.claims = extract_claims(judge, v.text)
    except ProviderError as e:
        raise HTTPException(502, str(e)) from None
    db.commit()
    return _vout(v)


@router.post("/{pid}/pdf-to-text")
async def pdf_to_text(p: Proj, file: UploadFile = File(...)):
    from pypdf import PdfReader
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "PDF is larger than 15 MB.")
    if not data.startswith(b"%PDF"):
        raise HTTPException(422, "That file is not a PDF.")
    try:
        reader = PdfReader(io.BytesIO(data))
        text = "\n".join((pg.extract_text() or "") for pg in reader.pages[:40])
    except Exception:  # noqa: BLE001
        raise HTTPException(422, "Could not read text from this PDF.") from None
    text = text.strip()
    if len(text) < 20:
        raise HTTPException(422, "No text found (scanned PDFs are not supported).")
    return {"text": text[:20000], "truncated": len(text) > 20000}


# ---------------------------------------------------------------- notes
class NoteIn(BaseModel):
    body: str = Field(min_length=1, max_length=20000)


@router.get("/{pid}/notes")
def list_notes(p: Proj, db: DB):
    return [{"id": n.id, "body": n.body, "created_at": n.created_at.isoformat()}
            for n in db.scalars(select(Note).where(Note.project_id == p.id).order_by(Note.id.desc()))]


@router.post("/{pid}/notes")
def add_note(b: NoteIn, p: Proj, db: DB):
    n = Note(project_id=p.id, body=b.body)
    db.add(n)
    db.commit()
    return {"id": n.id, "body": n.body, "created_at": n.created_at.isoformat()}


@router.delete("/{pid}/notes/{nid}")
def del_note(nid: int, p: Proj, db: DB):
    n = db.scalar(select(Note).where(Note.id == nid, Note.project_id == p.id))
    if n is None:
        raise HTTPException(404, "Note not found.")
    db.delete(n)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- export / import
@router.get("/{pid}/export")
def export_project(p: Proj, ctx: Auth, db: DB):
    ideas = db.scalars(select(Idea).where(Idea.project_id == p.id)).all()
    idea_ids = [i.id for i in ideas]
    versions = db.scalars(select(IdeaVersion).where(IdeaVersion.idea_id.in_(idea_ids))).all() if idea_ids else []
    reports = db.scalars(select(Report).where(Report.project_id == p.id)).all()
    searches = db.scalars(select(Search).where(Search.report_id.in_([r.id for r in reports]))).all() if reports else []
    keys = {pr["key"] for r in reports for pr in (r.result or {}).get("papers", [])}
    papers = db.scalars(select(Paper).where(Paper.key.in_(keys))).all() if keys else []
    doc = {
        "format": "priorscope-project", "version": EXPORT_VERSION, "exported_at": now().isoformat(),
        "project": {"name": p.name, "mode": p.mode},
        "ideas": [{"id": i.id, "title": i.title} for i in ideas],
        "idea_versions": [{"id": v.id, "idea_id": v.idea_id, "version": v.version, "text": v.text, "claims": v.claims}
                          for v in versions],
        "reports": [{"id": r.id, "idea_version_id": r.idea_version_id, "status": r.status,
                     "result": r.result, "repro": r.repro, "error": r.error} for r in reports],
        "searches": [{"report_id": s.report_id, "source": s.source, "query": s.query,
                      "n_results": s.n_results, "error": s.error, "cached": s.cached} for s in searches],
        "papers": [{"key": x.key, "source": x.source, "external_id": x.external_id, "doi": x.doi,
                    "arxiv_id": x.arxiv_id, "title": x.title, "authors": x.authors, "year": x.year,
                    "abstract": x.abstract, "url": x.url, "pdf_url": x.pdf_url, "citations": x.citations}
                   for x in papers],
        "notes": [{"body": n.body} for n in db.scalars(select(Note).where(Note.project_id == p.id))],
        "runs": [{"kind": r.kind, "topic": r.topic, "step": r.step, "status": r.status, "state": r.state,
                  "history": r.history} for r in db.scalars(select(Run).where(Run.project_id == p.id))],
        "notebooks": [{"title": n.title, "code": n.code, "executed": n.executed, "outputs": n.outputs}
                      for n in db.scalars(select(Notebook).where(Notebook.project_id == p.id))],
        "results": [{"id": e.id, "idea_id": e.idea_id, "title": e.title, "text": e.text, "metrics": e.metrics,
                     "review": e.review, "report_id": e.report_id, "parent_id": e.parent_id}
                    for e in db.scalars(select(ResultLog).where(ResultLog.project_id == p.id).order_by(ResultLog.id))],
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("project.json", json.dumps(doc, ensure_ascii=False, indent=1))
        z.writestr("README.txt", "Priorscope project export. Import it from the Projects page. "
                                 "Full paper text is not included; abstracts and verified quotes are.\n")
    audit(db, ctx.user.id, "project_exported", p.name)
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in p.name)[:40] or "project"
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="priorscope-{safe}.zip"'})


@router.post("/import")
async def import_project(ctx: Auth, db: DB, file: UploadFile = File(...)):
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "Export file is larger than 15 MB.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            info = {i.filename: i for i in z.infolist()}
            if "project.json" not in info:
                raise HTTPException(422, "Not a Priorscope export (project.json missing).")
            if info["project.json"].file_size > MAX_UNZIPPED:
                raise HTTPException(413, "Export is too large when unpacked.")
            doc = json.loads(z.read("project.json"))
    except zipfile.BadZipFile:
        raise HTTPException(422, "Not a valid zip file.") from None
    except ValueError:
        raise HTTPException(422, "project.json is not valid JSON.") from None
    if not isinstance(doc, dict) or doc.get("format") != "priorscope-project":
        raise HTTPException(422, "Not a Priorscope export.")
    if doc.get("version") != EXPORT_VERSION:
        raise HTTPException(422, f"Unsupported export version {doc.get('version')!r}; expected {EXPORT_VERSION}.")
    try:
        pj = doc["project"]
        p = Project(owner_id=ctx.user.id, name=str(pj["name"])[:200] + " (imported)",  # always the importer
                    mode=pj.get("mode") if pj.get("mode") in ("novelty", "solver", "researcher") else "novelty")
        db.add(p)
        db.flush()
        idea_map, ver_map, rep_map = {}, {}, {}
        for i in doc.get("ideas", []):
            row = Idea(project_id=p.id, title=str(i["title"])[:300])
            db.add(row); db.flush()
            idea_map[i["id"]] = row.id
        old_ver_by_key = {}
        for v in doc.get("idea_versions", []):
            row = IdeaVersion(idea_id=idea_map[v["idea_id"]], version=int(v["version"]),
                              text=str(v["text"])[:20000], claims=v.get("claims") or [])
            db.add(row); db.flush()
            old_ver_by_key[(v["idea_id"], int(v["version"]))] = row.id
            ver_map[v.get("id")] = row.id
        # idea_version_id in reports refers to the old row id; resolve through (idea, version) when present
        for pp in doc.get("papers", []):
            if not db.scalar(select(Paper).where(Paper.key == pp["key"])):
                db.add(Paper(key=pp["key"], source=pp.get("source", ""), external_id=pp.get("external_id", ""),
                             doi=pp.get("doi", ""), arxiv_id=pp.get("arxiv_id", ""), title=pp["title"],
                             authors=pp.get("authors", []), year=pp.get("year"),
                             abstract=pp.get("abstract", ""), url=pp.get("url", ""),
                             pdf_url=pp.get("pdf_url", ""), citations=pp.get("citations")))
        first_ver = next(iter(old_ver_by_key.values()), None)
        for r in doc.get("reports", []):
            if first_ver is None:
                break
            row = Report(project_id=p.id, idea_version_id=ver_map.get(r.get("idea_version_id"), first_ver), status=r.get("status", "done")
                         if r.get("status") in ("done", "failed", "cancelled") else "failed",
                         result=r.get("result") or {}, repro=r.get("repro") or {}, error=r.get("error", ""))
            db.add(row); db.flush()
            rep_map[r["id"]] = row.id
        for s in doc.get("searches", []):
            if s["report_id"] in rep_map:
                db.add(Search(report_id=rep_map[s["report_id"]], source=s["source"], query=s["query"],
                              n_results=s.get("n_results", 0), error=s.get("error", ""),
                              cached=bool(s.get("cached"))))
        for n in doc.get("notes", []):
            db.add(Note(project_id=p.id, body=str(n["body"])[:20000]))
        for r in doc.get("runs", []):
            db.add(Run(project_id=p.id, kind=r["kind"], topic=r["topic"], step=r.get("step", "start"),
                       status=r.get("status", "done"), state=r.get("state") or {}, history=r.get("history") or []))
        for n in doc.get("notebooks", []):
            db.add(Notebook(project_id=p.id, title=n["title"], code=n["code"],
                            executed=bool(n.get("executed")), outputs=n.get("outputs") or {}))
        # Alternatives point at the idea and report their check created: give them the new ids (or none).
        for r in db.scalars(select(Report).where(Report.project_id == p.id)):
            alts = (r.result or {}).get("alternatives")
            if alts and isinstance(alts.get("items"), list):
                items = [{**a, "idea_id": idea_map.get(a.get("idea_id")), "report_id": rep_map.get(a.get("report_id"))}
                         for a in alts["items"]]
                r.result = {**r.result, "alternatives": {**alts, "items": items}}
        res_map: dict = {}
        for e in doc.get("results", []):
            if e["idea_id"] not in idea_map:
                continue
            row = ResultLog(project_id=p.id, idea_id=idea_map[e["idea_id"]], title=str(e.get("title", ""))[:200],
                            text=str(e["text"])[:20000], metrics=e.get("metrics") or [], review=e.get("review") or {},
                            report_id=rep_map.get(e.get("report_id")), parent_id=res_map.get(e.get("parent_id")))
            db.add(row); db.flush()
            res_map[e.get("id")] = row.id
        db.commit()
    except (KeyError, TypeError, ValueError):
        db.rollback()
        raise HTTPException(422, "The export file is malformed.") from None
    audit(db, ctx.user.id, "project_imported", p.name)
    return _proj(p)
