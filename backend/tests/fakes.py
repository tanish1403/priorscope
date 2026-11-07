"""A fake internet: model server (Ollama protocol) + paper sources, via httpx.MockTransport."""
import json

import httpx

ABS = ("We propose a transformer that predicts depth from a single image by using sparse "
       "radar returns as guidance, achieving state of the art on nuScenes.")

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
            return httpx.Response(200, json={"data": []})
        if host == "arxiv.org":
            return httpx.Response(404)
        return httpx.Response(500, text="unexpected host " + host)

    def transport(self):
        return httpx.MockTransport(self.handler)
