"""Version diff, re-check with reuse, resume after interruption, PDF export, onboarding flag."""
import io

from pypdf import PdfReader

from priorscope.db import Judgement, Report
from priorscope.pipeline import diffing

from .test_e2e import alice, app, bob, make_idea, net, wait_report  # noqa: F401


def check(u, pid, iid, **body):
    r = u.req("POST", f"/api/projects/{pid}/ideas/{iid}/versions/1/check", json={"top_k": 10, "fulltext_top": 0, **body})
    assert r.status_code == 200, r.text
    return wait_report(u, pid, r.json()["id"])


def claims(u, pid, iid):
    u.req("PUT", f"/api/projects/{pid}/ideas/{iid}/versions/1/claims", json={"claims": [
        {"kind": "method", "text": "radar guided depth estimation"}, {"kind": "setting", "text": "heavy rain"}]})


# ---------------------------------------------------------------- diff
def test_word_diff_unit():
    d = diffing.word_diff("radar depth in rain", "radar depth in heavy fog")
    assert d["words_added"] == 2 and d["words_removed"] == 1 and not d["identical"]
    assert "".join(o["text"] for o in d["ops"] if o["op"] != "insert") == "radar depth in rain"
    assert "".join(o["text"] for o in d["ops"] if o["op"] != "delete") == "radar depth in heavy fog"
    assert diffing.word_diff("same text here", "same text here")["identical"]
    c = diffing.claim_diff([{"text": "A b"}, {"text": "c"}], [{"text": "a  B"}, {"text": "d"}])
    assert [x["text"] for x in c["added"]] == ["d"] and [x["text"] for x in c["removed"]] == ["c"] and len(c["kept"]) == 1


def test_version_diff_endpoint(alice):
    pid, iid = make_idea(alice)
    alice.req("POST", f"/api/projects/{pid}/ideas/{iid}/versions", json={"text": "Radar guided depth estimation in fog."})
    d = alice.req("GET", f"/api/projects/{pid}/ideas/{iid}/diff", params={"a": 1, "b": 2}).json()
    assert d["a"]["version"] == 1 and d["b"]["version"] == 2 and d["words_added"] > 0 and not d["identical"]
    assert alice.req("GET", f"/api/projects/{pid}/ideas/{iid}/diff", params={"a": 1, "b": 9}).status_code == 404


# ---------------------------------------------------------------- re-check reuses judgements
def test_recheck_reuses_judgements_and_reverifies(alice, net):
    net.clean_judgement = True
    pid, iid = make_idea(alice)
    claims(alice, pid, iid)
    first = check(alice, pid, iid)
    assert first["status"] == "done" and net.judge_calls == 1
    second = check(alice, pid, iid, reuse_from=first["id"])
    assert second["status"] == "done" and net.judge_calls == 1          # no new model call
    assert second["result"]["coverage"]["judgements_reused"] == 1
    assert second["repro"]["reused_from"] == first["id"]
    assert second["result"]["claims"][0]["overlap"] == 1.0              # quote was verified again
    third = check(alice, pid, iid)                                      # without reuse: asks the model again
    assert net.judge_calls == 2 and third["result"]["coverage"]["judgements_reused"] == 0


def test_no_reuse_when_claims_or_model_changed(alice, net):
    net.clean_judgement = True
    pid, iid = make_idea(alice)
    claims(alice, pid, iid)
    first = check(alice, pid, iid)
    alice.req("PUT", f"/api/projects/{pid}/ideas/{iid}/versions/1/claims", json={"claims": [
        {"kind": "method", "text": "radar guided depth estimation"}, {"kind": "setting", "text": "dense fog"}]})
    changed = check(alice, pid, iid, reuse_from=first["id"])
    assert changed["result"]["coverage"]["judgements_reused"] == 0 and net.judge_calls == 2


def test_dropped_quote_papers_are_rejudged(alice, net):
    pid, iid = make_idea(alice)               # default fake invents a quote, so C2 is "unsupported"
    claims(alice, pid, iid)
    first = check(alice, pid, iid)
    second = check(alice, pid, iid, reuse_from=first["id"])
    assert second["result"]["coverage"]["judgements_reused"] == 0 and net.judge_calls == 2


def test_reuse_validation(alice, bob):
    pid, iid = make_idea(alice)
    url = f"/api/projects/{pid}/ideas/{iid}/versions/1/check"
    assert alice.req("POST", url, json={"reuse_from": 999}).status_code == 404
    bpid, biid = make_idea(bob)
    brep = bob.req("POST", f"/api/projects/{bpid}/ideas/{biid}/versions/1/check", json={"top_k": 5, "fulltext_top": 0}).json()
    wait_report(bob, bpid, brep["id"])
    assert alice.req("POST", url, json={"reuse_from": brep["id"]}).status_code == 404   # another user's report


# ---------------------------------------------------------------- resume
def test_resume_after_interruption_keeps_judged_papers(alice, app, net):
    net.clean_judgement = True
    pid, iid = make_idea(alice)
    claims(alice, pid, iid)
    first = check(alice, pid, iid)
    # simulate a crash: report left running with its judgements saved, final result lost
    with app.state.sm() as db:
        r = db.get(Report, first["id"])
        r.status, r.result, r.error = "failed", {}, "Interrupted by a restart."
        db.commit()
    assert db is not None
    resumed = alice.req("POST", f"/api/projects/{pid}/reports/{first['id']}/retry").json()
    done = wait_report(alice, pid, resumed["id"])
    assert done["status"] == "done" and net.judge_calls == 1 and done["result"]["coverage"]["judgements_reused"] == 1


# ---------------------------------------------------------------- pdf
def test_pdf_export(alice):
    pid, iid = make_idea(alice)
    claims(alice, pid, iid)
    rep = check(alice, pid, iid)
    r = alice.req("GET", f"/api/projects/{pid}/reports/{rep['id']}/export", params={"format": "pdf"})
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content[:5] == b"%PDF-"
    text = "".join(pg.extract_text() for pg in PdfReader(io.BytesIO(r.content)).pages)
    assert "not proof of novelty" in text.replace("\n", " ") and "Radar Guided Depth" in text
    assert alice.req("GET", f"/api/projects/{pid}/reports/{rep['id']}/export", params={"format": "docx"}).status_code == 422


def test_pdf_handles_unusual_characters(app):
    from priorscope.api.pdfexport import report_pdf
    res = {"statement": "Statement 中文 <b> & done. This is not proof of novelty.", "confidence": {"level": "low", "reasons": ["a<b"]},
           "claims": [{"id": "C1", "text": "x & y", "kind": "method", "overlap": 0}], "papers": [], "queries": ["q"], "dropped_quotes": 0}
    assert report_pdf(1, res, {"sources": ["arxiv"]})[:5] == b"%PDF-"


# ---------------------------------------------------------------- onboarding flag
def test_onboarded_flag(alice):
    assert alice.req("GET", "/api/settings").json()["onboarded"] is False
    assert alice.req("PUT", "/api/settings/onboarded", json={"done": True}).json() == {"onboarded": True}
    assert alice.req("GET", "/api/settings").json()["onboarded"] is True


# ---------------------------------------------------------------- home page data
def test_overview_and_quick_idea_are_private_per_user(alice, bob, net):
    assert alice.req("GET", "/api/projects/overview").json()["projects"] == 0
    q = alice.req("POST", "/api/projects/quick", json={"text": "Radar guided depth estimation in heavy rain for cameras."})
    assert q.status_code == 200
    again = alice.req("POST", "/api/projects/quick", json={"text": "A second idea about thermal cameras and cracks."}).json()
    assert again["project_id"] == q.json()["project_id"]              # same 'Quick checks' project is reused
    pid, iid = q.json()["project_id"], q.json()["idea_id"]
    claims(alice, pid, iid)
    rep = check(alice, pid, iid)
    ov = alice.req("GET", "/api/projects/overview").json()
    assert ov["projects"] == 1 and ov["ideas"] == 2 and ov["checks"] == 1 and ov["recent"][0]["report_id"] == rep["id"]
    assert ov["recent"][0]["verdict"] and sum(ov["verdicts"].values()) == 1
    other = bob.req("GET", "/api/projects/overview").json()
    assert other["projects"] == 0 and other["recent"] == []         # nothing of alice's leaks to bob
    assert alice.req("POST", "/api/projects/quick", json={"text": "short"}).status_code == 422
