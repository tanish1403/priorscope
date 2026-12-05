"""Novelty-check orchestration: claims -> queries -> search -> rank -> judge -> verify -> score."""
from __future__ import annotations

import io
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import zip_longest

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from ..db import IdeaVersion, Judgement, Paper, Report, Search, now
from ..llm.base import ProviderError, complete_json
from ..sources.base import PaperRec, Source, SourceError, cached_neighbours, cached_search
from . import prompts, ranking, scoring, verifier

MAX_PDF_BYTES = 15 * 1024 * 1024
log = logging.getLogger("priorscope.novelty")


@dataclass
class RunConfig:
    top_k: int = 20
    per_query: int = 15
    fulltext_top: int = 5
    offline: bool = False
    reuse_from: int | None = None   # earlier report whose judgements may be reused (same idea version)
    # Citation expansion: references + citations of the closest few papers (Semantic Scholar Graph API).
    expand_seeds: int = 3           # 0 turns it off
    expand_per_seed: int = 20       # new papers kept per seed (references and citations combined)

    def config_record(self) -> dict:
        return {"top_k": self.top_k, "per_query": self.per_query, "fulltext_top": self.fulltext_top,
                "expand_seeds": self.expand_seeds, "expand_per_seed": self.expand_per_seed}


class Cancelled(Exception):
    pass


def _claim_map(claims: list[dict]) -> dict[str, str]:
    return {c["id"]: " ".join(c["text"].split()) for c in claims}


def reusable_judgements(db, report_id: int | None, project_id: int, version_id: int,
                        claims: list[dict], model_info: dict) -> dict[int, dict[str, dict]]:
    """paper_id -> claim_id -> {label, quote} that may be reused without asking the model again.

    Reuse is allowed only when nothing that influences a judgement has changed: same project and idea
    version, same claims, same prompts, same model. Papers whose earlier quote was dropped are re-judged.
    Reused quotes are verified again against the stored text, exactly like fresh ones."""
    if not report_id:
        return {}
    prior = db.get(Report, report_id)
    if prior is None or prior.project_id != project_id or prior.idea_version_id != version_id:
        return {}
    pr = prior.repro or {}
    if pr.get("prompts_hash") != prompts.prompts_hash():
        return {}
    pm = pr.get("model") or {}
    if (pm.get("adapter"), pm.get("model_configured")) != (model_info.get("adapter"), model_info.get("model_configured")):
        return {}
    snap = pr.get("claims") or _claim_map((prior.result or {}).get("claims", []))
    if snap != _claim_map(claims):
        return {}
    by: dict[int, dict[str, Judgement]] = {}
    for j in db.scalars(select(Judgement).where(Judgement.report_id == report_id)):
        by.setdefault(j.paper_id, {})[j.claim_id] = j
    return {pid: {cid: {"label": j.raw_label or j.label, "quote": j.quote} for cid, j in m.items()}
            for pid, m in by.items() if set(m) == set(snap) and all(j.label != "unsupported" for j in m.values())}


# ------------------------------------------------------------------ model steps
def extract_claims(provider, text: str) -> list[dict]:
    """Claims from the model; if it cannot produce valid ones, claims picked from the text by code,
    so a weak model never blocks a check (the user reviews claims before searching either way)."""
    try:
        data, _ = complete_json(provider, prompts.CLAIMS_SYSTEM, "IDEA:\n" + text[:8000], prompts.CLAIMS_SCHEMA)
        claims = [c for c in data["claims"] if len(c["text"].split()) >= 2]
    except ProviderError:
        claims = []
    if not claims:
        claims = fallback_claims(text)
        if not claims:
            raise ProviderError("Could not find claims in the idea text. Write them yourself.")
    return [{"id": f"C{i}", "kind": c["kind"], "text": c["text"].strip()}
            for i, c in enumerate(claims, 1)]


_KIND_CUES = [("problem", r"\b(problem|challenge|struggle|fail|limitation|difficult|lack|cannot|hard to|issue)\b"),
              ("setting", r"\b(dataset|benchmark|setting|domain|in the context|under|scenario|environment|on [A-Z]\w+)\b"),
              ("contribution", r"\b(we show|we demonstrate|contribution|novel|first|outperform|state of the art|improv)\w*"),
              ("method", r"\b(we propose|we use|using|method|approach|model|architecture|algorithm|framework|fus|train)\w*")]


def fallback_claims(text: str, n: int = 4) -> list[dict]:
    """Deterministic claims: the most content-rich sentences, each given a kind by simple cues."""
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if 30 <= len(s.strip()) <= 400]
    scored = sorted(range(len(sents)), key=lambda i: -len(set(ranking.tokens(sents[i]))))[:n]
    out = []
    for i in sorted(scored):
        kind = next((k for k, rx in _KIND_CUES if re.search(rx, sents[i], re.I)), "method")
        out.append({"kind": kind, "text": sents[i][:400]})
    return out


def make_queries(provider, claims: list[dict], idea_text: str) -> list[str]:
    body = "\n".join(f"- ({c['kind']}) {c['text']}" for c in claims)
    try:
        data, _ = complete_json(provider, prompts.QUERIES_SYSTEM, "CLAIMS:\n" + body, prompts.QUERIES_SCHEMA)
    except ProviderError:
        data = {"queries": []}          # fall back to queries built by code below
    seen, out = set(), []
    for q in data["queries"]:
        q = " ".join(q.split()[:10])    # weak models sometimes write sentences, not queries
        q = re.sub(r"[\"'()]", "", q).strip()
        if q and q.lower() not in seen:
            seen.add(q.lower())
            out.append(q)
    if len(out) < 3:  # deterministic fallback so a weak model cannot starve the search
        out += [" ".join(ranking.tokens(c["text"])[:7]) for c in claims]
    return [q for q in dict.fromkeys(out) if q][:10]


JUDGE_BATCH = 3     # claims per model call when an idea has many: small models lose track of long lists


def _judge_once(provider, claims: list[dict], paper: Paper, excerpts: str) -> list[dict]:
    claims_txt = "\n".join(f"{c['id']} ({c['kind']}): {c['text']}" for c in claims)
    user = (f"CLAIMS OF THE IDEA:\n{claims_txt}\n\n"
            f"Return one judgement per claim id.\n\n<paper>\nTitle: {prompts.neutralise(paper.title)}\n"
            f"Year: {paper.year or 'unknown'}\n{prompts.neutralise(excerpts)}\n</paper>")
    data, _ = complete_json(provider, prompts.JUDGE_SYSTEM, user, prompts.JUDGE_SCHEMA, max_tokens=1500)
    ids = {c["id"] for c in claims}
    out = {}
    for j in data["judgements"]:
        cid = str(j.get("claim_id", "")).strip().upper()
        cid = cid if cid in ids else ("C" + cid if "C" + cid in ids else cid)   # "1" -> "C1"
        if cid in ids and cid not in out:
            out[cid] = {**j, "claim_id": cid}
    return list(out.values())


def judge_paper(provider, claims: list[dict], paper: Paper, excerpts: str) -> list[dict]:
    """One judgement per claim. Ideas with more than four claims are judged a few claims at a time,
    and claims the model left out are asked about once more on their own, so a forgetful model
    does not silently turn "not answered" into "unrelated". The prompts themselves are unchanged."""
    batches = [claims] if len(claims) <= 4 else [claims[i:i + JUDGE_BATCH] for i in range(0, len(claims), JUDGE_BATCH)]
    got: dict[str, dict] = {}
    failures = 0
    for b in batches:
        try:
            got.update({j["claim_id"]: j for j in _judge_once(provider, b, paper, excerpts)})
        except ProviderError:
            failures += 1
    missing = [c for c in claims if c["id"] not in got]
    if missing and failures < len(batches):        # the model works, it just skipped some claims
        for c in missing:
            try:
                got.update({j["claim_id"]: j for j in _judge_once(provider, [c], paper, excerpts)})
            except ProviderError:
                pass
    if not got:
        raise ProviderError("The model gave no usable judgement for this paper.")
    return [got[c["id"]] for c in claims if c["id"] in got]


# ------------------------------------------------------------------ full text
def fetch_pdf_text(arxiv_source: Source, url: str, max_pages: int = 30) -> str:
    from pypdf import PdfReader
    r = arxiv_source.get(url)
    if len(r.content) > MAX_PDF_BYTES:
        return ""
    try:
        reader = PdfReader(io.BytesIO(r.content))
        pages = [(p.extract_text() or "") for p in reader.pages[:max_pages]]
    except Exception:  # noqa: BLE001  (corrupt/odd PDFs are expected; fall back to abstract)
        return ""
    return "\n".join(pages)


def excerpts_for(paper: Paper, idea_text: str) -> str:
    parts = ["Abstract: " + (paper.abstract or "(none available)")]
    if paper.full_text:
        text = paper.full_text
        chunks = [text[i:i + 1200] for i in range(0, min(len(text), 60000), 1200)]
        sc = ranking.lexical_scores(idea_text, chunks)
        best = sorted(range(len(chunks)), key=lambda i: -sc[i])[:3]
        parts += [f"Excerpt: {chunks[i]}" for i in sorted(best)]
    return "\n".join(parts)


# ------------------------------------------------------------------ citation expansion
def s2_ref(p: Paper) -> str:
    """The id Semantic Scholar's Graph API accepts for a paper, or "" if we have none."""
    if p.source == "semanticscholar" and p.external_id:
        return p.external_id
    if p.doi:
        return "DOI:" + p.doi
    if p.arxiv_id:
        return "ARXIV:" + re.sub(r"v\d+$", "", p.arxiv_id)
    return ""


@dataclass
class Expansion:
    status: str = "off"             # off | ok | skipped: <reason> | partial: <error>
    seeds: list[str] | None = None  # paper keys used as seeds
    added: list[PaperRec] | None = None
    logs: list[tuple[str, str, int, str, bool]] | None = None


def expand_citations(sm: sessionmaker, src: Source, seeds: list[Paper], known: set[str],
                     per_seed: int) -> Expansion:
    """Fetch references and citations of each seed and return the papers not already in `known`.
    Each seed contributes at most `per_seed` new papers, alternating references and citations so
    neither direction crowds out the other. Requests go through the source's rate limiter and the cache."""
    ex = Expansion(status="ok", seeds=[], added=[], logs=[])
    seen = set(known)
    for p in seeds:
        ref = s2_ref(p)
        if not ref:
            continue
        ex.seeds.append(p.key)
        lists: list[list[PaperRec]] = []
        for direction in ("references", "citations"):
            label = f"{direction} of {p.key}"
            try:
                with sm() as sdb:
                    recs, cached = cached_neighbours(sdb, src, ref, direction, per_seed)
                ex.logs.append((src.name, label, len(recs), "", cached))
                lists.append(recs)
            except SourceError as e:
                ex.logs.append((src.name, label, 0, str(e), False))
                ex.status = f"partial: {e}"
                if "rate limited" in str(e) or "API key" in str(e):
                    return ex
        kept = 0
        for rec in (r for pair in zip_longest(*lists) for r in pair if r is not None):
            if kept >= per_seed:
                break
            k = rec.key()
            if k in seen:
                continue
            seen.add(k)
            ex.added.append(rec)
            kept += 1
    return ex


def expansion_line(result: dict) -> str:
    """One plain sentence for exports describing what citation expansion did ("" for older reports)."""
    ex = (result or {}).get("expansion")
    if not ex:
        return ""
    st = ex.get("status", "off")
    if st == "off":
        return "Citation expansion: off for this check."
    if st.startswith("skipped"):
        return f"Citation expansion: {st}."
    n, seeds = ex.get("papers_added", 0), len(ex.get("seeds") or [])
    line = (f"Citation expansion: followed the references and citations of the {seeds} closest "
            f"paper{'' if seeds == 1 else 's'} on Semantic Scholar; {n} more paper{'' if n == 1 else 's'} "
            f"found, {ex.get('papers_judged', 0)} of them judged.")
    return line + (f" Some requests failed ({st[len('partial: '):]})." if st.startswith("partial") else "")


# ------------------------------------------------------------------ persistence helpers
def upsert_paper(db, rec: PaperRec) -> Paper:
    """Insert or merge a paper. Safe when two jobs insert the same paper at the same moment:
    the loser's INSERT violates the unique key, rolls back only its savepoint, and merges instead."""
    key = rec.key()
    p = db.scalar(select(Paper).where(Paper.key == key))
    if p is None:
        p = Paper(key=key, source=rec.source, external_id=rec.external_id, doi=rec.doi,
                  arxiv_id=rec.arxiv_id, title=rec.title, authors=rec.authors, year=rec.year,
                  abstract=rec.abstract, url=rec.url, pdf_url=rec.pdf_url, citations=rec.citations, venue=rec.venue)
        try:
            with db.begin_nested():
                db.add(p)
                db.flush()
            return p
        except IntegrityError:
            p = db.scalar(select(Paper).where(Paper.key == key))
            if p is None:  # vanished again: extremely unlikely, let the caller see it
                raise
    # merge: fill gaps, prefer the longer abstract
    if len(rec.abstract) > len(p.abstract):
        p.abstract = rec.abstract
    p.doi = p.doi or rec.doi
    p.arxiv_id = p.arxiv_id or rec.arxiv_id
    p.pdf_url = p.pdf_url or rec.pdf_url
    p.url = p.url or rec.url
    p.venue = p.venue or rec.venue
    if rec.citations is not None:
        p.citations = max(p.citations or 0, rec.citations)
    db.flush()
    return p


# ------------------------------------------------------------------ main run
def run_novelty(sm: sessionmaker, report_id: int, *, judge, embedder, sources: list[Source],
                cfg: RunConfig, model_info: dict) -> None:
    def load(db):
        rep = db.get(Report, report_id)
        return rep, db.get(IdeaVersion, rep.idea_version_id)

    def progress(db, rep, msg):
        db.refresh(rep, ["cancel"])
        if rep.cancel:
            raise Cancelled()
        rep.progress = msg
        db.commit()

    with sm() as db:
        rep, ver = load(db)
        rep.status = "running"
        db.commit()
        try:
            claims = ver.claims
            if not claims:
                progress(db, rep, "Extracting claims")
                claims = extract_claims(judge, ver.text)
                ver.claims = claims
                db.commit()
            rep.repro = {"prompts_hash": prompts.prompts_hash(), "model": model_info, "claims": _claim_map(claims),
                         "config": cfg.config_record()}
            db.commit()   # saved early so an interrupted run can be resumed from its judgements
            reusable = reusable_judgements(db, cfg.reuse_from, rep.project_id, rep.idea_version_id, claims, model_info)
            progress(db, rep, "Writing search queries")
            queries = make_queries(judge, claims, ver.text)

            # ---- search (sequential per source thread; each source has its own limiter)
            enabled = list(sources)
            status: dict[str, str] = {s.name: "" for s in enabled}
            found: dict[str, PaperRec] = {}
            logs: list[tuple[str, str, int, str, bool]] = []

            def search_source(src: Source):
                res = []
                for q in queries:
                    try:
                        with sm() as sdb:
                            recs, cached = cached_search(sdb, src, q, cfg.per_query)
                        res.append((src.name, q, recs, "", cached))
                    except SourceError as e:
                        res.append((src.name, q, [], str(e), False))
                        if "rate limited" in str(e) or "API key" in str(e):
                            break
                return res

            progress(db, rep, f"Searching {len(enabled)} sources with {len(queries)} queries")
            with ThreadPoolExecutor(max_workers=max(1, len(enabled))) as pool:
                for res in pool.map(search_source, enabled):
                    for name, q, recs, err, cached in res:
                        logs.append((name, q, len(recs), err, cached))
                        for r in recs:
                            k = r.key()
                            if k in found:
                                a = found[k]
                                if len(r.abstract) > len(a.abstract):
                                    a.abstract = r.abstract
                                a.pdf_url = a.pdf_url or r.pdf_url
                                a.doi = a.doi or r.doi
                            else:
                                found[k] = r
                    if res and all(x[3] for x in res):
                        status[res[0][0]] = res[0][3]
            for name, q, n, err, cached in logs:
                db.add(Search(report_id=rep.id, source=name, query=q, n_results=n, error=err, cached=cached))
            db.commit()
            sources_ok = sum(1 for s in enabled if not status[s.name])

            papers = [upsert_paper(db, r) for r in found.values()]
            db.commit()
            with_text = [p for p in papers if p.abstract or p.full_text]

            # ---- rank
            progress(db, rep, f"Ranking {len(with_text)} papers")
            idea_q = ver.text[:3000]
            rank_q = idea_q + " " + " ".join(c["text"] for c in claims)
            emb_sim: dict[int, float] = {}       # paper id -> cosine, so re-ranking embeds only new papers
            emb_state: dict = {"ok": embedder is not None, "qv": None}

            def rank(cands: list[Paper]) -> list[float]:
                docs = [f"{p.title}. {p.abstract}" for p in cands]
                lex = ranking.lexical_scores(rank_q, docs)
                emb = None
                if emb_state["ok"] and docs:
                    try:
                        if emb_state["qv"] is None:
                            emb_state["qv"] = embedder.embed([idea_q])[0]
                        todo = [i for i, p in enumerate(cands) if p.id not in emb_sim]
                        for s in range(0, len(todo), 32):
                            chunk = todo[s:s + 32]
                            for i, dv in zip(chunk, embedder.embed([docs[i] for i in chunk])):
                                emb_sim[cands[i].id] = ranking.cosine(emb_state["qv"], dv)
                        emb = [emb_sim[p.id] for p in cands]
                    except ProviderError:
                        emb_state["ok"] = False
                return ranking.combine(lex, emb)

            scores = rank(with_text)
            order = sorted(range(len(with_text)), key=lambda i: -scores[i])

            # ---- citation expansion: neighbours of the closest few, merged and ranked like the rest
            expansion = Expansion()
            s2 = next((s for s in enabled if s.name == "semanticscholar" and hasattr(s, "neighbours")), None)
            if cfg.expand_seeds > 0 and cfg.expand_per_seed > 0:
                if cfg.offline:
                    expansion.status = "skipped: offline mode"
                elif s2 is None:
                    expansion.status = "skipped: Semantic Scholar is not enabled"
                elif status.get(s2.name):
                    expansion.status = "skipped: Semantic Scholar did not answer the search"
                else:
                    seeds = [p for p in (with_text[i] for i in order) if s2_ref(p)][:cfg.expand_seeds]
                    if not seeds:
                        expansion.status = "skipped: no paper to start from"
                    else:
                        progress(db, rep, f"Searching references and citations of {len(seeds)} closest papers")
                        expansion = expand_citations(sm, s2, seeds, set(found), cfg.expand_per_seed)
                        for name, q, n, err, cached in expansion.logs:
                            db.add(Search(report_id=rep.id, source=name, query=q, n_results=n, error=err,
                                          cached=cached))
                        papers += [upsert_paper(db, r) for r in expansion.added]
                        db.commit()
                        if expansion.added:
                            with_text = [p for p in papers if p.abstract or p.full_text]
                            progress(db, rep, f"Ranking {len(with_text)} papers")
                            scores = rank(with_text)
                            order = sorted(range(len(with_text)), key=lambda i: -scores[i])
            expanded_keys = {r.key() for r in (expansion.added or [])}
            top = [with_text[i] for i in order[:cfg.top_k]]

            # ---- full text for the closest few (arXiv only, within its rate limit)
            arxiv_src = next((s for s in enabled if s.name == "arxiv"), None)
            if arxiv_src and cfg.fulltext_top and not cfg.offline and status.get("arxiv", "") == "":
                for p in top[:cfg.fulltext_top]:
                    if p.arxiv_id and not p.full_text and p.pdf_url.startswith("https://arxiv.org/pdf"):
                        progress(db, rep, f"Reading full text: {p.title[:60]}")
                        try:
                            p.full_text = fetch_pdf_text(arxiv_src, p.pdf_url)
                            db.commit()
                        except SourceError:
                            pass

            # ---- judge + verify
            db.execute(delete(Judgement).where(Judgement.report_id == rep.id))
            retrieved = {p.key for p in top}
            cov = scoring.Coverage(papers_found=len(papers), sources_enabled=len(enabled),
                                   sources_ok=sources_ok, queries_run=len({q for _, q, *_ in logs}),
                                   expansion_seeds=len(expansion.seeds or []),
                                   papers_from_expansion=len(expanded_keys))
            per_claim: dict[str, list[tuple[str, int]]] = {c["id"]: [] for c in claims}
            paper_rows: list[dict] = []
            dropped = 0
            for n, p in enumerate(top, 1):
                prev = reusable.get(p.id)
                if prev is not None:
                    progress(db, rep, f"Reusing earlier judgement {n}/{len(top)}: {p.title[:60]}")
                    js = [{"claim_id": cid, "label": v["label"], "quote": v["quote"]} for cid, v in prev.items()]
                    cov.judgements_reused += 1
                else:
                    progress(db, rep, f"Judging paper {n}/{len(top)}: {p.title[:60]}")
                    try:
                        js = judge_paper(judge, claims, p, excerpts_for(p, ver.text))
                    except ProviderError:
                        continue
                cov.papers_judged += 1
                cov.full_text_papers += 1 if p.full_text else 0
                cov.expansion_papers_judged += 1 if p.key in expanded_keys else 0
                by_claim = {j["claim_id"]: j for j in js if j.get("claim_id") in per_claim}
                out_js = []
                for c in claims:
                    j = by_claim.get(c["id"], {"label": "unrelated", "quote": ""})
                    raw, quote = j["label"], j.get("quote", "")
                    label, chk = raw, verifier.QuoteCheck(False, 0.0, "")
                    if raw != "unrelated":
                        cov.quotes_total += 1
                        chk = verifier.check_quote(quote, p.abstract, p.full_text)
                        if chk.verified and verifier.citation_exists(p.key, retrieved):
                            cov.quotes_verified += 1
                        else:
                            label, dropped = "unsupported", dropped + 1
                            quote = ""
                    db.add(Judgement(report_id=rep.id, paper_id=p.id, claim_id=c["id"], label=label,
                                     raw_label=raw, quote=quote, quote_verified=chk.verified,
                                     quote_match=chk.score, quote_basis=chk.basis))
                    out_js.append({"claim_id": c["id"], "label": label, "raw_label": raw, "quote": quote,
                                   "quote_verified": chk.verified, "basis": chk.basis})
                    if label in scoring.WEIGHTS and scoring.WEIGHTS[label] > 0:
                        per_claim[c["id"]].append((label, p.id))
                db.commit()
                weight = max((scoring.WEIGHTS[j["label"]] for j in out_js), default=0.0)
                paper_rows.append({
                    "paper_id": p.id, "key": p.key, "title": p.title, "authors": p.authors[:6],
                    "year": p.year, "url": p.url, "source": p.source, "citations": p.citations,
                    "has_full_text": bool(p.full_text), "judgements": out_js, "weight": weight,
                    "via_citations": p.key in expanded_keys,
                    "venue": p.venue or "", "doi": p.doi or "", "arxiv_id": p.arxiv_id or "",
                    "relevance": round(scores[with_text.index(p)], 3)})

            # ---- score (all arithmetic here)
            overlaps = {cid: scoring.claim_overlap([l for l, _ in v]) for cid, v in per_claim.items()}
            overlap = scoring.idea_overlap(overlaps)
            conf = scoring.confidence(cov)
            v = scoring.verdict(overlap, overlaps, cov.papers_judged)
            paper_rows.sort(key=lambda r: (-r["weight"], -r["relevance"]))
            by_id = {r["paper_id"]: r for r in paper_rows}
            claim_out = []
            for c in claims:
                closest = sorted({pid for _, pid in per_claim[c["id"]]},
                                 key=lambda pid: -max(scoring.WEIGHTS[j["label"]] for j in by_id[pid]["judgements"]
                                                      if j["claim_id"] == c["id"]))[:3]
                claim_out.append({**c, "overlap": overlaps[c["id"]],
                                  "closest_paper_keys": [by_id[pid]["key"] for pid in closest]})
            names = sorted({s.name for s in enabled})
            statement = scoring.statement(v, cov, names, now().date().isoformat())
            rep.result = {
                "verdict": v, "statement": statement, "overlap": overlap,
                "confidence": {"level": conf.level, "score": conf.score, "reasons": conf.reasons},
                "coverage": cov.__dict__, "claims": claim_out, "papers": paper_rows,
                "dropped_quotes": dropped, "queries": queries,
                "expansion": {"status": expansion.status, "seeds": expansion.seeds or [],
                              "papers_added": len(expanded_keys),
                              "papers_judged": cov.expansion_papers_judged},
                "source_status": {n: (status[n] or "ok") for n in status},
                "suggestions": None}
            rep.repro = {"prompts_hash": prompts.prompts_hash(), "model": model_info, "claims": _claim_map(claims),
                         "reused_from": cfg.reuse_from if cov.judgements_reused else None,
                         "sources": names, "run_at": now().isoformat(),
                         "config": cfg.config_record(),
                         "citation_expansion": {"status": expansion.status, "seeds": expansion.seeds or [],
                                                "papers_added": len(expanded_keys),
                                                "papers_judged": cov.expansion_papers_judged}}
            rep.status, rep.finished_at, rep.progress = "done", now(), ""
            db.commit()
        except Cancelled:
            rep.status, rep.progress, rep.finished_at = "cancelled", "", now()
            db.commit()
        except (ProviderError, SourceError) as e:
            rep.status, rep.error, rep.finished_at = "failed", str(e)[:500], now()
            db.commit()
        except Exception as e:  # noqa: BLE001  - record, never crash the worker thread
            log.exception("report %s crashed", report_id)
            db.rollback()
            detail = f"Unexpected error: {type(e).__name__}"
            orig = getattr(e, "orig", None)        # database errors: say which constraint, never the values
            if orig is not None:
                detail += f" ({str(orig).splitlines()[0][:200]})"
            rep.status, rep.error, rep.finished_at = "failed", detail, now()
            db.commit()
            raise
