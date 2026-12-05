"""Read uploaded files into idea text and results data (no project is touched here).

Files are read in memory, never saved, never executed. Only the signed-in user's own model
is used, and only when they ask for a drafted idea."""
from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from .. import ingest
from ..llm.base import ProviderError
from ..pipeline import advice, material
from .deps import DB, Auth
from .services import get_judge_and_embedder

router = APIRouter(prefix="/api/ingest", tags=["ingest"])


@router.get("/formats")
def formats(ctx: Auth):
    return {"extensions": sorted(ingest.SUPPORTED), "max_files": ingest.MAX_FILES,
            "max_mb": ingest.MAX_FILE_BYTES // (1024 * 1024)}


@router.post("")
async def read_files(ctx: Auth, files: list[UploadFile] = File(...)):
    if not files:
        raise HTTPException(422, "Choose at least one file.")
    if len(files) > ingest.MAX_FILES:
        raise HTTPException(422, f"At most {ingest.MAX_FILES} files at a time.")
    docs, errors = [], []
    for f in files:
        data = await f.read(ingest.MAX_FILE_BYTES + 1)
        name = (f.filename or "file").replace("\\", "/").rsplit("/", 1)[-1][:120]
        try:
            docs.append(await run_in_threadpool(ingest.read_file, name, data))
        except ingest.IngestError as e:
            errors.append({"name": name, "message": str(e)})
    if not docs:
        raise HTTPException(422, "; ".join(e["message"] for e in errors) or "Nothing could be read.")
    m = ingest.combine(docs)
    return {
        "files": [{"name": d.name, "kind": d.kind, "chars": d.chars, "tables": len(d.tables),
                   "has_idea": bool(d.idea.strip()), "has_data": bool(d.data.strip() or d.tables),
                   "concepts": d.concepts, "warnings": d.warnings} for d in docs],
        "errors": errors, "idea_text": m.idea_text, "data_text": m.data_text, "title": m.title,
        "concepts": m.concepts, "metrics": advice.parse_metrics(m.data_text)[:40]}


class DraftIn(BaseModel):
    text: str = Field(min_length=20, max_length=40000)
    concepts: list[str] = Field(default_factory=list, max_length=40)


@router.post("/draft")
def draft(b: DraftIn, request: Request, ctx: Auth, db: DB):
    """A short idea statement plus starting claims. Falls back to code when no model is set up or it fails."""
    st = request.app.state
    try:
        judge, _, _ = get_judge_and_embedder(db, st.settings, st.runtime, ctx.user, st.transport)
    except (HTTPException, ProviderError):
        judge = None
    return material.draft_idea(judge, b.text, b.concepts)
