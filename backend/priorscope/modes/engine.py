"""Solver and researcher step handlers. Each step saves one artifact into run.state[step]."""
from __future__ import annotations

import logging
import math
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from sqlalchemy.orm import sessionmaker

from .. import venues
from ..db import Notebook, Paper, Run, now
from ..llm.base import ProviderError, complete_json
from ..pipeline import ranking, verifier
from ..pipeline.novelty import upsert_paper
from ..sandbox import run as sandbox
from ..sources.base import PaperRec, Source, SourceError, cached_search
from . import notebooks, prompts as P

STEPS = {
    "solver": ["decompose", "search", "approaches", "baseline", "run", "review"],
    "researcher": ["decompose", "search", "map_field", "directions", "novelty", "design", "run", "review"],
}
ORDER = ["decompose", "search", "approaches", "baseline", "map_field", "directions", "novelty", "design", "run", "review"]
NEEDS = {"search": {"decompose"}, "approaches": {"search"}, "baseline": {"approaches"}, "map_field": {"search"},
         "directions": {"map_field"}, "novelty": {"directions"}, "design": {"novelty"}, "review": {"run"}}
PRESETS = {
    "full": ["decompose", "search", "approaches", "map_field", "directions", "novelty", "design", "run", "review"],
    "known_then_build": ["decompose", "search", "approaches", "baseline", "run", "review"],
    "gaps_only": ["decompose", "search", "map_field", "directions", "novelty"],
}


def validate_plan(parts: list[str]) -> list[str]:
    """Return the plan in canonical order, or raise ValueError saying what is missing.

    Any combination is allowed as long as every stage has what it needs from an earlier stage."""
    want = set(parts)
    if not want <= set(ORDER):
        raise ValueError("Unknown stage in the plan.")
    plan = [x for x in ORDER if x in want]
    if len(plan) < 2:
        raise ValueError("Pick at least two stages.")
    if "baseline" in want and "design" in want:
        raise ValueError("Pick one experiment source: a baseline of a known approach, or a design from a new direction.")
    if "run" in want and not want & {"baseline", "design"}:
        raise ValueError("Running code needs a notebook: add the baseline or the experiment design stage.")
    for x in plan:
        miss = NEEDS.get(x, set()) - set(plan[:plan.index(x)])
        if miss:
            raise ValueError(f"“{LABELS[x]}” needs the stage “{LABELS[sorted(miss)[0]]}” before it.")
    if plan[0] != "decompose":
        raise ValueError("A pipeline starts by breaking the topic into queries.")
    return plan


def steps_for(kind: str, state: dict) -> list[str]:
    return list(state["plan"]) if kind == "pipeline" else STEPS[kind]


LABELS = {
    "decompose": "Break the problem into sub-tasks and search queries",
    "search": "Search the literature",
    "approaches": "Group papers into approaches, rank them, list trade-offs",
    "baseline": "Write a baseline notebook for the chosen approach",
    "map_field": "Map the field: themes and open problems",
    "directions": "Propose candidate research directions",
    "novelty": "Novelty-check the directions you select",
    "design": "Design a first experiment for the chosen direction",
    "run": "Run the notebook in the sandbox",
    "review": "Interpret the real outputs",
}
MAX_CONTEXT_PAPERS = 24
log = logging.getLogger("priorscope.engine")


@dataclass
class Env:
    sm: sessionmaker
    judge: object
    sources: list[Source]
    data_dir: Path
    project_id: int
    start_report: Callable[[str, str], tuple[int, int]]   # (title, idea) -> (idea_id, report_id)
    report_status: Callable[[int], dict]
    sandbox_timeout: int = 60


def _clean(s: str, n: int = 700) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("<", "(").replace(">", ")")).strip()[:n]


def _numbered(papers: list[dict], n: int = MAX_CONTEXT_PAPERS) -> str:
    return "<papers>\n" + "\n".join(
        f"[{p['id']}] {_clean(p['title'], 200)} ({p.get('year') or '?'}): {_clean(p['abstract'], 700)}"
        for p in papers[:n]) + "\n</papers>"


# ---------------------------------------------------------------- shared steps
def step_decompose(env: Env, run: Run, state: dict) -> dict:
    data, _ = complete_json(env.judge, P.DECOMPOSE_SYSTEM, "PROBLEM:\n" + run.topic[:6000], P.DECOMPOSE_SCHEMA)
    qs = [re.sub(r"[\"'()]", "", q).strip() for q in data["queries"]]
    data["queries"] = list(dict.fromkeys(q for q in qs if q))[:10]
    return data


def step_search(env: Env, run: Run, state: dict) -> dict:
    queries = state["decompose"]["queries"]
    found: dict[str, PaperRec] = {}
    log, status = [], {}

    def go(src: Source):
        out = []
        for q in queries:
            try:
                with env.sm() as db:
                    recs, cached = cached_search(db, src, q, 15)
                out.append((src.name, q, recs, "", cached))
            except SourceError as e:
                out.append((src.name, q, [], str(e), False))
                if "rate limited" in str(e) or "API key" in str(e):
                    break
        return out
    with ThreadPoolExecutor(max_workers=max(1, len(env.sources))) as pool:
        for res in pool.map(go, env.sources):
            for name, q, recs, err, cached in res:
                log.append({"source": name, "query": q, "n": len(recs), "error": err, "cached": cached})
                for r in recs:
                    found.setdefault(r.key(), r)
            if res and all(x[3] for x in res):
                status[res[0][0]] = res[0][3]
    with env.sm() as db:
        rows = [upsert_paper(db, r) for r in found.values()]
        db.commit()
        usable = [p for p in rows if p.abstract]
        docs = [f"{p.title}. {p.abstract}" for p in usable]
        sc = ranking.lexical_scores(run.topic + " " + " ".join(queries), docs)
        order = sorted(range(len(usable)), key=lambda i: -sc[i])[:40]
        papers = [{"id": n, "key": usable[i].key, "title": usable[i].title, "year": usable[i].year,
                   "url": usable[i].url, "citations": usable[i].citations, "abstract": usable[i].abstract[:1500],
                   "source": usable[i].source, "relevance": round(sc[i], 3),
                   "authors": usable[i].authors[:8], "venue": usable[i].venue or "", "top_venue": venues.classify(usable[i].venue)["top"], "doi": usable[i].doi or "",
                   "arxiv_id": usable[i].arxiv_id or ""} for n, i in enumerate(order, 1)]
    return {"papers": papers, "found": len(found), "log": log, "source_errors": status}


def _paper_by_id(state: dict) -> dict[int, dict]:
    return {p["id"]: p for p in state["search"]["papers"]}


# ---------------------------------------------------------------- solver
def _approach_score(papers: list[dict], n_verified: int) -> dict:
    """All arithmetic in code. score = 0.40*support + 0.25*recency + 0.20*citations + 0.15*verified."""
    this_year = now().year
    support = min(len(papers) / 5, 1.0)
    rec = [max(0.0, min(1.0, ((p.get("year") or 2015) - 2015) / max(this_year - 2015, 1))) for p in papers]
    recency = sum(rec) / len(rec) if rec else 0.0
    cites = min(math.log10(1 + sum(p.get("citations") or 0 for p in papers)) / 4, 1.0)
    verified = 1.0 if n_verified else 0.0
    return {"score": round(0.40 * support + 0.25 * recency + 0.20 * cites + 0.15 * verified, 3),
            "parts": {"support": round(support, 3), "recency": round(recency, 3),
                      "citations": round(cites, 3), "verified_results": verified}}


def step_approaches(env: Env, run: Run, state: dict) -> dict:
    byid = _paper_by_id(state)
    if not byid:
        raise ProviderError("The search found no papers with abstracts, so nothing can be grouped.")
    user = f"PROBLEM:\n{run.topic[:3000]}\n\n{_numbered(list(byid.values()))}"
    data, _ = complete_json(env.judge, P.APPROACHES_SYSTEM, user, P.APPROACHES_SCHEMA, max_tokens=2500)
    out, dropped = [], 0
    for a in data["approaches"]:
        ids = [i for i in dict.fromkeys(a["paper_ids"]) if i in byid]       # citation must exist
        if not ids:
            continue
        results = []
        for r in a["results"]:
            p = byid.get(r["paper_id"])
            if p and verifier.check_quote(r["quote"], p["abstract"]).verified:
                results.append({"text": r["text"], "quote": r["quote"], "paper_key": p["key"],
                                "paper_title": p["title"], "verified": True})
            else:
                dropped += 1
        sc = _approach_score([byid[i] for i in ids], len(results))
        out.append({"name": a["name"], "description": a["description"], "paper_keys": [byid[i]["key"] for i in ids],
                    "papers": [{"key": byid[i]["key"], "title": byid[i]["title"], "year": byid[i]["year"],
                                "url": byid[i]["url"]} for i in ids], "results": results, **sc})
    if not out:
        raise ProviderError("The model's grouping referenced no real papers; try again or use a stronger model.")
    out.sort(key=lambda x: -x["score"])
    trade = []
    try:
        body = "\n".join(f"- {a['name']}: {a['description']} (papers: " + "; ".join(p['title'] for p in a['papers'][:4]) + ")"
                         for a in out)
        td, _ = complete_json(env.judge, P.TRADEOFF_SYSTEM, f"PROBLEM:\n{run.topic[:2000]}\n\nAPPROACHES:\n{body}",
                              P.TRADEOFF_SCHEMA, max_tokens=2000)
        trade = td["tradeoffs"]
    except ProviderError:
        pass
    return {"approaches": out, "dropped_results": dropped, "tradeoffs": trade,
            "tradeoffs_label": "Model-written synthesis. Not verified.",
            "score_formula": "0.40*support + 0.25*recency + 0.20*citations + 0.15*(has verified result)"}


# ---------------------------------------------------------------- notebooks (solver baseline / researcher design)
def _make_notebook(env: Env, run: Run, title_hint: str, brief: str) -> dict:
    data, _ = complete_json(env.judge, P.NOTEBOOK_SYSTEM, brief, P.NOTEBOOK_SCHEMA, max_tokens=3500)
    cells = [c.strip("\n") for c in data["cells"]]
    with env.sm() as db:
        nb = Notebook(project_id=env.project_id, run_id=run.id, title=data["title"][:300] or title_hint,
                      code="\n\n# %%\n".join(cells), executed=False, outputs={})
        db.add(nb)
        db.commit()
        nid = nb.id
    return {"notebook_id": nid, "title": data["title"] or title_hint, "cells": cells,
            "warnings": notebooks.check_code_safety(cells), "executed": False}


def step_baseline(env: Env, run: Run, state: dict) -> dict:
    appr = state["approaches"]["approaches"]
    ch = int(state.get("choice", 0))
    a = appr[ch if 0 <= ch < len(appr) else 0]
    brief = (f"PROBLEM:\n{run.topic[:2500]}\n\nAPPROACH TO BASELINE: {a['name']}: {a['description']}\n"
             "Write a minimal, honest baseline of this approach on synthetic data (or /data if provided).")
    out = _make_notebook(env, run, a["name"], brief)
    out["approach"] = a["name"]
    return out


def step_design(env: Env, run: Run, state: dict) -> dict:
    items = state["novelty"]["items"]
    ch = int(state.get("choice", 0))
    it = items[ch if 0 <= ch < len(items) else 0]
    rep = env.report_status(it["report_id"])
    closest = [p["title"] for p in (rep.get("result") or {}).get("papers", []) if p["weight"] > 0][:4]
    brief = (f"RESEARCH IDEA:\n{it['idea'][:2000]}\n\nClosest prior work (titles only): "
             + ("; ".join(closest) or "none found") +
             "\nDesign the smallest experiment that would test whether the idea's core mechanism helps, versus a "
             "simple baseline, on synthetic data. Compute and print the metrics for both.")
    out = _make_notebook(env, run, it["title"], brief)
    out["direction"] = it["title"]
    return out


def step_run(env: Env, run: Run, state: dict) -> dict:
    nbinfo = state["baseline"] if "baseline" in state else state["design"]
    cells = nbinfo["cells"]
    res = sandbox.run_cells(env.data_dir, cells, packages=notebooks_packages(cells), timeout_s=env.sandbox_timeout)
    with env.sm() as db:
        nb = db.get(Notebook, nbinfo["notebook_id"])
        if nb:
            nb.code = "\n\n# %%\n".join(cells)
            nb.executed = bool(res.get("ok"))
            nb.outputs = res
            db.commit()
    return res


def notebooks_packages(cells: list[str]) -> list[str]:
    text = "\n".join(cells)
    names = {"numpy": "numpy", "pandas": "pandas", "scipy": "scipy", "sklearn": "scikit-learn",
             "matplotlib": "matplotlib"}
    return [v for k, v in names.items() if re.search(rf"\b(import|from)\s+{k}\b", text)]


def step_review(env: Env, run: Run, state: dict) -> dict:
    res = state["run"]
    if not res.get("ok"):
        return {"summary": "", "unverified_numbers": [], "note": "The run did not complete, so there is nothing to interpret."}
    ev = notebooks.evidence_text(res)
    data, _ = complete_json(env.judge, P.INTERPRET_SYSTEM, "REAL OUTPUTS:\n" + ev[:6000], P.INTERPRET_SCHEMA)
    bad = notebooks.unverified_numbers(data["summary"], ev)
    return {"summary": data["summary"], "unverified_numbers": bad,
            "note": ("Numbers in this text that are NOT in the real output are flagged: " + ", ".join(bad)) if bad
            else "Every number in this text appears in the real output."}


# ---------------------------------------------------------------- researcher
def step_map_field(env: Env, run: Run, state: dict) -> dict:
    byid = _paper_by_id(state)
    if not byid:
        raise ProviderError("The search found no papers with abstracts.")
    data, _ = complete_json(env.judge, P.MAP_SYSTEM, f"FIELD / GOAL:\n{run.topic[:3000]}\n\n{_numbered(list(byid.values()))}",
                            P.MAP_SCHEMA, max_tokens=2500)
    themes = []
    for t in data["themes"]:
        ids = [i for i in dict.fromkeys(t["paper_ids"]) if i in byid]
        themes.append({"name": t["name"], "summary": t["summary"],
                       "papers": [{"key": byid[i]["key"], "title": byid[i]["title"], "url": byid[i]["url"]} for i in ids]})
    return {"themes": themes, "open_problems": data["open_problems"],
            "label": "Themes and gaps are model-written summaries of the retrieved papers."}


def step_directions(env: Env, run: Run, state: dict) -> dict:
    m = state["map_field"]
    body = ("THEMES:\n" + "\n".join(f"- {t['name']}: {t['summary']}" for t in m["themes"]) +
            "\nOPEN PROBLEMS:\n" + "\n".join(f"- {o}" for o in m["open_problems"]))
    data, _ = complete_json(env.judge, P.DIRECTIONS_SYSTEM, f"GOAL:\n{run.topic[:2000]}\n\n{body}",
                            P.DIRECTIONS_SCHEMA, max_tokens=2500)
    return {"directions": data["directions"], "label": "Candidate directions. None has been novelty-checked yet."}


def step_novelty(env: Env, run: Run, state: dict) -> dict:
    dirs = state["directions"]["directions"]
    sel = [i for i in state.get("selected", [0]) if 0 <= i < len(dirs)][:3] or [0]
    items = []
    for i in sel:
        idea_id, rid = env.start_report(dirs[i]["title"], dirs[i]["idea"])
        items.append({"title": dirs[i]["title"], "idea": dirs[i]["idea"], "idea_id": idea_id, "report_id": rid})
    return {"items": items}


HANDLERS = {"decompose": step_decompose, "search": step_search, "approaches": step_approaches,
            "baseline": step_baseline, "run": step_run, "review": step_review, "map_field": step_map_field,
            "directions": step_directions, "novelty": step_novelty, "design": step_design}


def execute(env: Env, run_id: int) -> None:
    with env.sm() as db:
        run = db.get(Run, run_id)
        step = run.step
        state = dict(run.state or {})
        run.status = "running"
        db.commit()
        try:
            artifact = HANDLERS[step](env, run, state)
        except (ProviderError, SourceError, KeyError, IndexError, ValueError) as e:
            run.status, run.state = "failed", {**state, "error": f"{LABELS[step]}: {str(e)[:300]}"}
            db.commit()
            return
        except Exception as e:  # noqa: BLE001
            log.exception("run %s step %s crashed", run_id, step)
            db.rollback()
            run.status, run.state = "failed", {**state, "error": f"Unexpected error: {type(e).__name__}"}
            db.commit()
            return
        steps = steps_for(run.kind, state)
        state.pop("error", None)
        state[step] = artifact
        i = steps.index(step)
        run.history = [*run.history, {"step": step, "at": now().isoformat()}]
        if i + 1 < len(steps):
            run.step, run.status = steps[i + 1], "awaiting_approval"
        else:
            run.status = "done"
        run.state = state
        db.commit()
