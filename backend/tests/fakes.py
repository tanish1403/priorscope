"""A fake internet: model server (Ollama protocol) + paper sources, via httpx.MockTransport."""
import json
import re
from urllib.parse import unquote

import httpx

ABS = ("We propose a transformer that predicts depth from a single image by using sparse "
       "radar returns as guidance, achieving state of the art on nuScenes. "
       "On nuScenes it reaches an AbsRel of 0.112 at 20 frames per second.")

ATOM = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
<entry><id>http://arxiv.org/abs/2401.00001v1</id><published>2024-01-02T00:00:00Z</published>
<title>Radar Guided Depth</title><summary>{abs}</summary>
<author><name>A. Smith</name></author>
<link title="pdf" href="http://arxiv.org/pdf/2401.00001v1" rel="related" type="application/pdf"/></entry>
</feed>"""


class Net:
    def __init__(self):
        self.calls = []        # (host, path) of every outbound request
        self.model_name = "fake-llm:1"
        self.inject = False
        self.judge_calls = 0
        self.clean_judgement = False   # True: the model gives no invented quote
        # Semantic Scholar Graph API: papers returned by /paper/{id}/references and /citations
        # (S2 paper dicts: paperId, title, abstract, year, authors, externalIds, ...). Empty by default.
        self.s2_references: list[dict] = []
        self.s2_citations: list[dict] = []
        self.s2_graph_status = 200     # set to 429 to simulate a throttled graph endpoint
        self.s2_graph_requests: list[tuple[str, str, dict]] = []   # (paper ref, direction, query params)

    def model_reply(self, payload):
        schema = payload.get("format") or {}
        props = schema.get("properties", {}) if isinstance(schema, dict) else {}
        user = payload["messages"][-1]["content"]
        if "claims" in props:
            out = {"claims": [{"kind": "method", "text": "radar guided depth estimation"},
                              {"kind": "setting", "text": "evaluated in heavy rain"}]}
        elif "queries" in props and "restated" not in props:
            out = {"queries": ["radar depth estimation", "sparse radar guidance depth", "monocular depth radar"]}
        elif "restated" in props:
            out = {"restated": "Depth from radar.", "subtasks": ["fuse radar", "predict depth"],
                   "queries": ["radar depth estimation", "radar camera fusion depth", "sparse radar guidance"]}
        elif "judgements" in props:
            self.judge_calls += 1
            out = {"judgements": [
                {"claim_id": "C1", "label": "anticipates",
                 "quote": "predicts depth from a single image by using sparse radar returns"},
                {"claim_id": "C2", "label": "partial", "quote": "an invented quote that is not in the paper at all"}
                if not self.clean_judgement else {"claim_id": "C2", "label": "unrelated", "quote": ""}]}
        elif "approaches" in props:
            out = {"approaches": [{"name": "Radar-guided depth", "description": "Use radar as sparse guidance.",
                                   "paper_ids": [1, 99],
                                   "results": [{"paper_id": 1, "text": "SOTA on nuScenes",
                                                "quote": "achieving state of the art on nuScenes"},
                                               {"paper_id": 1, "text": "fake", "quote": "reduces error by 73 percent overall always"}]}]}
        elif "tradeoffs" in props:
            out = {"tradeoffs": [{"name": "Radar-guided depth", "strengths": "robust", "weaknesses": "needs radar",
                                  "choose_when": "rain"}]}
        elif "cells" in props:
            out = {"title": "Baseline", "cells": ["import random\nrandom.seed(0)\nxs=[random.random() for _ in range(1000)]",
                                                  "mean = sum(xs)/len(xs)\nprint('mean', round(mean, 4))"]}
        elif "summary" in props:
            out = {"summary": "The mean was printed. Mean 0.4999 and a made-up 99.9% accuracy."}
        elif "themes" in props:
            out = {"themes": [{"name": "Radar fusion", "summary": "Fusing radar.", "paper_ids": [1]}],
                   "open_problems": ["Dense output from sparse radar"]}
        elif "directions" in props:
            out = {"directions": [{"title": "Radar depth in fog", "idea": "Use radar guidance for monocular depth in fog and rain."},
                                  {"title": "Second", "idea": "A second candidate research direction for testing."}]}
        elif "alternatives" in props:
            out = {"alternatives": [
                {"title": "Radar depth in fog for drones", "idea": "Estimate depth for small drones flying in dense fog "
                 "by fusing a low-cost radar with a thermal camera, trained only on simulated fog.",
                 "strategy": "change_setting", "what_changes": "Drones and fog instead of cars and rain.",
                 "avoids": ["P1", "P99", "nonsense"], "why_distinct": "P1 works on cars with RGB images.",
                 "first_step": "Simulate fog on a small drone dataset.", "risk": "Simulated fog may not transfer."},
                {"title": "Radar depth in fog for drones", "idea": "A duplicate that code should drop as the same title.",
                 "strategy": "narrow", "what_changes": "x", "avoids": [], "why_distinct": "x", "first_step": "x", "risk": "x"},
                {"title": "Self-supervised radar depth", "idea": "Learn depth from radar and video without any "
                 "depth labels, using radar returns only as a consistency signal.",
                 "strategy": "change_method", "what_changes": "No labels.", "avoids": ["2"], "why_distinct": "P1 is supervised.",
                 "first_step": "Train on unlabelled sequences.", "risk": "Weak signal."}]}
        elif "results" in props and "paper" in str(props):
            out = {"results": [
                {"paper": "P1", "dataset": "nuScenes", "metric": "AbsRel", "value": "0.112",
                 "quote": "On nuScenes it reaches an AbsRel of 0.112 at 20 frames per second."},
                {"paper": "P1", "dataset": "nuScenes", "metric": "RMSE", "value": "3.4",
                 "quote": "it reaches an RMSE of 3.4 metres on nuScenes overall"},          # not in the paper: dropped
                {"paper": "P7", "dataset": "KITTI", "metric": "AbsRel", "value": "0.1",
                 "quote": "On nuScenes it reaches an AbsRel of 0.112 at 20 frames per second."},  # no such paper: dropped
                {"paper": "P1", "dataset": "nuScenes", "metric": "AbsRel", "value": "0.2",
                 "quote": "On nuScenes it reaches an AbsRel of 0.112 at 20 frames per second."}]}  # value not in quote
        elif "paragraphs" in props:
            out = {"paragraphs": ["Radar has been used to guide monocular depth [P1], reaching an AbsRel of 0.112 "
                                  "and 97 percent accuracy [P1] [P5]. Our work differs by targeting heavy rain."]}
        elif "assessment" in props:
            out = {"assessment": "Your AbsRel of 0.140 is worse than the 0.112 reported by P1, and 0.05 better than nothing.",
                   "missing": [{"item": "Seeds", "why": "One run only.", "priority": "medium"},
                               {"item": "Baseline", "why": "No baseline.", "priority": "high"}],
                   "questions": ["How many seeds did you run?", " "],
                   "improvements": [{"action": "Add rain augmentation", "why": "P1 does not handle rain.",
                                     "expected_effect": "Lower error in rain.", "effort": "small", "based_on": ["P1", "P42"]}],
                   "comparisons": [{"metric": "AbsRel", "dataset": "nuScenes", "yours": "0.140", "reported": "0.112",
                                    "paper": "P1", "note": "Worse."},
                                   {"metric": "AbsRel", "dataset": "nuScenes", "yours": "0.999", "reported": "0.112",
                                    "paper": "P1", "note": "Invented value."}]}
        elif "differentiators" in props:
            out = {"differentiators": [{"idea": "Try fog", "why": "Different setting"}], "first_experiment": "Compare on synthetic data."}
        else:
            out = {}
        return json.dumps(out)

    def handler(self, req: httpx.Request) -> httpx.Response:
        host, path = req.url.host, req.url.path
        self.calls.append((host, path))
        if host == "127.0.0.1" and path == "/api/chat":
            payload = json.loads(req.content)
            return httpx.Response(200, json={"model": self.model_name, "message": {"content": self.model_reply(payload)},
                                             "prompt_eval_count": 100, "eval_count": 50})
        if host == "127.0.0.1" and path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "fake-llm:1"}]})
        if host == "export.arxiv.org":
            return httpx.Response(200, content=ATOM.format(abs=ABS).encode())
        if host == "api.crossref.org":
            if "venuetopic" in str(req.url):
                return httpx.Response(200, json={"message": {"items": [
                    {"DOI": "10.1000/xyz", "title": ["Venuetopic Transformers & More"], "author": [{"given": "Ada", "family": "Lovelace"}],
                     "issued": {"date-parts": [[2021]]}, "URL": "https://doi.org/10.1000/xyz", "is-referenced-by-count": 900,
                     "abstract": "<p>venuetopic study of attention</p>",
                     "container-title": ["Advances in Neural Information Processing Systems"]},
                    {"DOI": "10.1000/abc", "title": ["Venuetopic Minor Study"], "author": [], "issued": {"date-parts": [[2020]]},
                     "URL": "https://doi.org/10.1000/abc", "is-referenced-by-count": 2, "abstract": "venuetopic minor",
                     "container-title": ["Journal of Obscure Things"]}]}})
            return httpx.Response(200, json={"message": {"items": []}})
        if host == "api.semanticscholar.org":
            m = re.fullmatch(r"/graph/v1/paper/(.+)/(references|citations)", path)
            if m:
                ref, direction = unquote(m.group(1)), m.group(2)
                self.s2_graph_requests.append((ref, direction, dict(req.url.params)))
                if self.s2_graph_status != 200:
                    return httpx.Response(self.s2_graph_status)
                limit = int(req.url.params.get("limit", 100))
                if direction == "references":
                    rows = [{"citedPaper": p} for p in self.s2_references[:limit]]
                else:
                    rows = [{"citingPaper": p} for p in self.s2_citations[:limit]]
                return httpx.Response(200, json={"offset": 0, "data": rows})
            return httpx.Response(200, json={"data": []})
        if host == "arxiv.org":
            return httpx.Response(404)
        return httpx.Response(500, text="unexpected host " + host)

    def transport(self):
        return httpx.MockTransport(self.handler)
