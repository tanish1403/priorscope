import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("evalmod", Path(__file__).resolve().parents[2] / "scripts" / "eval.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)

import json

BENCH = json.loads((Path(__file__).resolve().parents[2] / "eval" / "benchmark.json").read_text("utf-8"))


def report(papers, verdict="no_anticipating_evidence_found", status="done"):
    return {"status": status, "result": {"verdict": verdict, "confidence": {"level": "medium"}, "papers": papers,
                                         "coverage": {"papers_judged": len(papers)}, "dropped_quotes": 0}}


def paper(key, title, labels):
    return {"key": key, "title": title, "judgements": [{"label": l, "quote_verified": v} for l, v in labels]}


def test_benchmark_file_is_well_formed():
    ids = [c["id"] for c in BENCH["cases"]]
    assert len(ids) == len(set(ids)) and {"known", "control"} == {c["type"] for c in BENCH["cases"]}
    assert all(len(c["idea"]) > 60 for c in BENCH["cases"])
    # ideas must not leak the paper's title
    for c in BENCH["cases"]:
        if c["title"]:
            assert ev.norm_title(c["title"]) not in ev.norm_title(c["idea"])


def test_known_case_scoring():
    case = {"id": "x", "type": "known", "title": "Attention Is All You Need", "arxiv": "1706.03762"}
    r = ev.score_case(case, report([paper("arxiv:1706.03762", "Attention is all you need", [("anticipates", True)])]))
    assert r["retrieved"] and r["flagged"]
    # matched by title when the id is wrong
    case2 = {**case, "arxiv": "0000.00000"}
    assert ev.score_case(case2, report([paper("doi:10.x/y", "Attention Is All You Need", [("partial", True)])]))["retrieved"]
    # an unverified quote must not count as a flag
    assert not ev.score_case(case, report([paper("arxiv:1706.03762", "Attention is all you need", [("anticipates", False)])]))["flagged"]
    # not retrieved
    assert not ev.score_case(case, report([paper("arxiv:9", "Something else", [])]))["retrieved"]


def test_control_scoring_and_summary():
    ctrl = {"id": "c", "type": "control"}
    flagged = ev.score_case(ctrl, report([], "likely_anticipated"))
    clean = ev.score_case(ctrl, report([], "no_anticipating_evidence_found"))
    assert flagged["flagged"] and not clean["flagged"]
    failed = ev.score_case(ctrl, {"status": "failed", "error": "boom"})
    s = ev.summarise([flagged, clean, failed])
    assert s["cases"] == 3 and s["completed"] == 2 and s["failed"] == 1 and s["control_flagged"] == 0.5
