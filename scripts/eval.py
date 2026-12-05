"""Evaluation harness. Runs the benchmark through a RUNNING Priorscope with your real model and sources
and writes docs/EVALUATION.md (plus a JSON file). All metrics are computed here, by code.

  python scripts/eval.py --url http://127.0.0.1:8765 --user USER --password PASS [--cases eval/benchmark.json] [--top-k 20]

It uses the app's normal API (so it exercises the real pipeline) and makes one project named 'Evaluation'.
It takes a while: one full novelty check per case, at your sources' rate limits.
"""
import argparse
import json
import re
import sys
import time
import unicodedata
import urllib.request
from datetime import date
from http.cookiejar import CookieJar
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def norm_title(t: str) -> str:
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def find_target(case: dict, papers: list[dict]) -> dict | None:
    """The target paper among the judged papers, matched by arXiv id (from its key) or by title."""
    want_id, want_title = (case.get("arxiv") or "").lower(), norm_title(case.get("title") or "")
    for p in papers:
        if want_id and p["key"] == f"arxiv:{want_id}":
            return p
        pt = norm_title(p["title"])
        if want_title and (pt == want_title or (len(want_title) > 20 and (want_title in pt or pt in want_title))):
            return p
    return None


def score_case(case: dict, report: dict) -> dict:
    res = report.get("result") or {}
    row = {"id": case["id"], "type": case["type"], "status": report.get("status"),
           "verdict": res.get("verdict"), "confidence": (res.get("confidence") or {}).get("level"),
           "papers_judged": (res.get("coverage") or {}).get("papers_judged"),
           "dropped_quotes": res.get("dropped_quotes")}
    if report.get("status") != "done":
        row["error"] = report.get("error", "")
        return row
    if case["type"] == "known":
        t = find_target(case, res.get("papers", []))
        row["retrieved"] = t is not None
        labels = [j["label"] for j in (t or {}).get("judgements", []) if j["quote_verified"]]
        row["flagged"] = any(l in ("anticipates", "partial") for l in labels)
        row["target_labels"] = labels
    else:
        row["flagged"] = res.get("verdict") in ("likely_anticipated", "partly_anticipated")
        row["partial_overlap"] = res.get("verdict") == "partial_overlap_found"
    return row


def summarise(rows: list[dict]) -> dict:
    done = [r for r in rows if r["status"] == "done"]
    known = [r for r in done if r["type"] == "known"]
    ctrl = [r for r in done if r["type"] == "control"]
    rate = lambda xs, k: (round(sum(1 for r in xs if r.get(k)) / len(xs), 3) if xs else None)
    return {"cases": len(rows), "completed": len(done), "failed": len(rows) - len(done),
            "known_cases": len(known), "recall_in_judged": rate(known, "retrieved"),
            "known_flagged": rate(known, "flagged"),
            "control_cases": len(ctrl), "control_flagged": rate(ctrl, "flagged"),
            "control_partial_overlap": rate(ctrl, "partial_overlap")}


class Client:
    def __init__(self, base):
        self.base, self.csrf = base.rstrip("/"), ""
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))

    def call(self, method, path, body=None):
        req = urllib.request.Request(self.base + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", **({"X-CSRF-Token": self.csrf} if self.csrf else {})})
        return json.load(self.op.open(req, timeout=120))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    ap.add_argument("--user", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--cases", default=str(ROOT / "eval" / "benchmark.json"))
    ap.add_argument("--top-k", type=int, default=20)
    ap.add_argument("--out", default=str(ROOT / "docs" / "EVALUATION.md"))
    ap.add_argument("--label", default="", help="free text shown in the report (e.g. 'DEMO RUN, fake data')")
    ap.add_argument("--timeout", type=int, default=1800, help="seconds to wait per case")
    a = ap.parse_args()
    bench = json.loads(Path(a.cases).read_text("utf-8"))
    c = Client(a.url)
    c.csrf = c.call("POST", "/api/auth/login", {"username": a.user, "password": a.password})["csrf"]
    pid = c.call("POST", "/api/projects", {"name": f"Evaluation {date.today()}"})["id"]
    rows, models = [], set()
    for case in bench["cases"]:
        print(f"[{case['id']}] ...", flush=True)
        idea = c.call("POST", f"/api/projects/{pid}/ideas", {"title": case["id"], "text": case["idea"]})
        base = f"/api/projects/{pid}/ideas/{idea['id']}/versions/1"
        c.call("POST", f"{base}/extract-claims")
        rep = c.call("POST", f"{base}/check", {"top_k": a.top_k, "fulltext_top": 3})
        t0 = time.time()
        while True:
            r = c.call("GET", f"/api/projects/{pid}/reports/{rep['id']}")
            if r["status"] in ("done", "failed", "cancelled") or time.time() - t0 > a.timeout:
                break
            time.sleep(3)
        row = score_case(case, r)
        row["seconds"] = round(time.time() - t0)
        rows.append(row)
        m = (r.get("repro") or {}).get("model") or {}
        models.add(f"{m.get('model_configured')} (provider reported: {m.get('model_returned_at_last_check') or 'unknown, run the model check'})")
        print(f"   -> {row.get('verdict')} retrieved={row.get('retrieved')} flagged={row.get('flagged')}")
    s = summarise(rows)
    pct = lambda v: "n/a" if v is None else f"{round(v * 100)}%"
    L = [f"# Evaluation report", "", f"Run on {date.today()} against {a.url}. Model: {', '.join(sorted(models))}. Papers judged per case: up to {a.top_k}.", ""]
    if a.label:
        L += [f"> **{a.label}**", ""]
    L += ["## Results", "", "| Measure | Value |", "|---|---|",
          f"| Cases completed | {s['completed']} of {s['cases']} |",
          f"| Known papers that appeared among the judged papers | {pct(s['recall_in_judged'])} of {s['known_cases']} |",
          f"| Known papers flagged as anticipating or partly (with a verified quote) | {pct(s['known_flagged'])} |",
          f"| Control ideas flagged as anticipated | {pct(s['control_flagged'])} of {s['control_cases']} |",
          f"| Control ideas with partial overlap reported | {pct(s['control_partial_overlap'])} |", "",
          "## Per case", "", "| Case | Type | Result | Confidence | Target retrieved | Flagged | Judged | Seconds |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r['id']} | {r['type']} | {r.get('verdict') or r.get('error', '')[:40]} | {r.get('confidence') or ''} | "
                 f"{r.get('retrieved', '')} | {r.get('flagged', '')} | {r.get('papers_judged', '')} | {r.get('seconds', '')} |")
    L += ["", "## Honest limits", ""] + [f"- {x}" for x in bench["caveats"]]
    L += ["- A flagged control is not necessarily an error: a close prior paper may really exist.",
          "- Results depend on the model, the sources that answered, and rate limits on the day. Re-run before relying on them.", ""]
    Path(a.out).write_text("\n".join(L), encoding="utf-8")
    Path(a.out).with_suffix(".json").write_text(json.dumps({"summary": s, "rows": rows}, indent=1), encoding="utf-8")
    print("\n" + json.dumps(s, indent=1) + f"\nWrote {a.out}")


if __name__ == "__main__":
    sys.exit(main())
