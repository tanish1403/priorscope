"""Research advice: alternatives (and checking them), benchmarks, related-work draft, results review.
The fake model returns some good and some bad output on purpose; these tests check that code keeps the
good part and drops or flags the rest."""
from priorscope.pipeline import advice

from .test_e2e import User, alice, app, bob, make_idea, net, wait_report  # noqa: F401


def checked_report(u):
    pid, iid = make_idea(u)
    rep = u.req("POST", f"/api/projects/{pid}/ideas/{iid}/versions/1/check", json={"top_k": 5, "fulltext_top": 0}).json()
    assert wait_report(u, pid, rep["id"])["status"] == "done"
    return pid, iid, rep["id"]


# ---------------------------------------------------------------- pure helpers
def test_parse_metrics_reads_pairs_tables_and_sentences():
    text = ("Final accuracy: 0.912\nF1 = 87.5%\nAfter 10 epochs the AbsRel was 0.140\n\n"
            "| Model | AbsRel | RMSE |\n|---|---|---|\n| ours | 0.140 | 4.1 |\n| baseline | 0.160 | 4.5 |\n")
    m = {x["name"]: x for x in advice.parse_metrics(text)}
    assert m["accuracy"]["value"] == 0.912
    assert m["F1"]["unit"] == "%" and m["F1"]["value"] == 87.5
    assert m["AbsRel"]["value"] == 0.140
    assert m["ours AbsRel"]["value"] == 0.140 and m["baseline RMSE"]["value"] == 4.5
    assert not any(k.lower().startswith("epoch") for k in m)
    two = {x["name"]: x["value"] for x in advice.parse_metrics("AbsRel: 0.140 on nuScenes test, one run. RMSE = 4.1")}
    assert two == {"AbsRel": 0.140, "RMSE": 4.1}


def test_value_in_needs_the_same_number():
    assert advice.value_in("0.112", "reaches an AbsRel of 0.112 at 20 fps")
    assert not advice.value_in("0.11", "reaches an AbsRel of 0.112")
    assert not advice.value_in("n/a", "0.112")


def test_checklist_is_computed_by_rules():
    c = {x["id"]: x["ok"] for x in advice.checklist("AbsRel 0.14 vs baseline 0.16, mean of 3 seeds ± 0.01",
                                                     {"metrics": [{"name": "AbsRel", "papers": 1}]})}
    assert c["baseline"] and c["variance"] and c["standard_metric"]
    assert not c["ablation"] and not c["cost"]


# ---------------------------------------------------------------- 1. alternatives
def test_alternatives_are_cleaned_then_checked_and_ranked(alice):
    pid, iid, rid = checked_report(alice)
    base = f"/api/projects/{pid}/reports/{rid}"
    a = alice.req("POST", f"{base}/alternatives").json()
    titles = [x["title"] for x in a["items"]]
    assert titles == ["Radar depth in fog for drones", "Self-supervised radar depth"]   # duplicate dropped
    assert [p["n"] for p in a["items"][0]["avoids"]] == [1]                             # P99 and "nonsense" dropped
    assert a["items"][1]["avoids"] == []                                                # "2": no such paper here
    assert a["dropped_references"] == 3
    assert "not findings" in a["label"]
    # stored with the report
    assert alice.req("GET", base).json()["result"]["alternatives"]["items"][0]["report_id"] is None

    st = alice.req("GET", f"{base}/alternatives/status").json()
    assert [x["status"] for x in st["items"]] == ["not_checked", "not_checked"] and st["ranking"] == []

    started = alice.req("POST", f"{base}/alternatives/0/check", json={}).json()
    again = alice.req("POST", f"{base}/alternatives/0/check", json={}).json()
    assert again == started                                                             # no second copy
    done = wait_report(alice, pid, started["report_id"])
    assert done["status"] == "done" and done["idea"]["title"] == "Radar depth in fog for drones"
    assert done["idea"]["text"].startswith("Estimate depth for small drones")
    st = alice.req("GET", f"{base}/alternatives/status").json()
    assert st["items"][0]["status"] == "done" and st["ranking"] == [0]
    assert st["original_overlap"] is not None
    assert alice.req("POST", f"{base}/alternatives/9/check", json={}).status_code == 404


def test_alternatives_need_a_finished_report(alice, net):
    pid, iid = make_idea(alice)
    rep = alice.req("POST", f"/api/projects/{pid}/ideas/{iid}/versions/1/check", json={"top_k": 5}).json()
    r = alice.req("POST", f"/api/projects/{pid}/reports/{rep['id']}/alternatives")
    assert r.status_code in (409, 200)     # 409 while it runs; it may already be done on a fast machine
    wait_report(alice, pid, rep["id"])


# ---------------------------------------------------------------- 2. benchmarks
def test_benchmarks_keep_only_verified_rows(alice):
    pid, iid, rid = checked_report(alice)
    b = alice.req("POST", f"/api/projects/{pid}/reports/{rid}/benchmarks").json()
    assert [(r["metric"], r["value"]) for r in b["results"]] == [("AbsRel", "0.112")]
    assert b["dropped"] == 3
    assert b["datasets"] == [{"name": "nuScenes", "papers": 1}] and b["metrics"] == [{"name": "AbsRel", "papers": 1}]
    assert alice.req("GET", f"/api/projects/{pid}/reports/{rid}").json()["result"]["benchmarks"]["dropped"] == 3


# ---------------------------------------------------------------- 3. related work
def test_related_work_drops_unknown_citations_and_flags_numbers(alice):
    pid, iid, rid = checked_report(alice)
    w = alice.req("POST", f"/api/projects/{pid}/reports/{rid}/related-work").json()
    text = " ".join(w["paragraphs"])
    assert "[P1]" in text and "[P5]" not in text
    assert w["removed_citations"] == 1
    assert [c["n"] for c in w["cited"]] == [1] and w["cited"][0]["bibkey"].startswith("Smith2024")
    assert w["unverified_numbers"] == ["97"]          # 0.112 is in the paper; 97 is not
    alice.req("POST", f"/api/projects/{pid}/reports/{rid}/benchmarks")
    alice.req("POST", f"/api/projects/{pid}/reports/{rid}/alternatives")
    md = alice.req("GET", f"/api/projects/{pid}/reports/{rid}/export?format=md").text
    assert "## Related-work draft" in md and "## Better directions" in md and "AbsRel = 0.112" in md


# ---------------------------------------------------------------- 4. results review
def test_results_review_checks_numbers_and_comparisons(alice):
    pid, iid, rid = checked_report(alice)
    alice.req("POST", f"/api/projects/{pid}/reports/{rid}/benchmarks")
    base = f"/api/projects/{pid}/ideas/{iid}/results"
    e = alice.req("POST", base, json={"title": "First run", "text": "AbsRel: 0.140 on nuScenes, one run."}).json()
    assert e["metrics"][0]["name"] == "AbsRel" and e["review"] is None
    rv = alice.req("POST", f"{base}/{e['id']}/review").json()
    r = rv["review"]
    assert [c["yours"] for c in r["comparisons"]] == ["0.140"] and r["dropped_comparisons"] == 1
    assert r["comparisons"][0]["paper"]["n"] == 1 and "0.112" in r["comparisons"][0]["quote"]
    assert [m["priority"] for m in r["missing"]] == ["high", "medium"]
    assert r["questions"] == ["How many seeds did you run?"]
    assert [p["n"] for p in r["improvements"][0]["based_on"]] == [1]                  # P42 dropped
    assert r["unverified_numbers"] == ["0.05"]
    assert rv["report_id"] == rid
    checks = {c["id"]: c["ok"] for c in rv["checklist"]}
    assert checks["standard_metric"] and not checks["baseline"]

    # add details as a follow-up entry; it keeps the link to the first
    e2 = alice.req("POST", base, json={"text": "AbsRel 0.140 vs baseline 0.160, 3 seeds ± 0.004", "parent_id": e["id"]}).json()
    assert e2["parent_id"] == e["id"]
    lst = alice.req("GET", base).json()
    assert [x["id"] for x in lst["entries"]] == [e["id"], e2["id"]] and lst["report_id"] == rid
    assert alice.req("POST", base, json={"text": "orphan entry", "parent_id": 999}).status_code == 404
    assert alice.req("DELETE", f"{base}/{e2['id']}").json() == {"ok": True}
    assert len(alice.req("GET", base).json()["entries"]) == 1


def test_results_review_works_before_any_report(alice):
    pid, iid = make_idea(alice)
    base = f"/api/projects/{pid}/ideas/{iid}/results"
    e = alice.req("POST", base, json={"text": "accuracy: 0.91"}).json()
    r = alice.req("POST", f"{base}/{e['id']}/review").json()
    assert r["report_id"] is None and r["review"]["comparisons"] == []


# ---------------------------------------------------------------- access and export
def test_other_user_cannot_use_or_see_advice(alice, bob):
    pid, iid, rid = checked_report(alice)
    e = alice.req("POST", f"/api/projects/{pid}/ideas/{iid}/results", json={"text": "AbsRel: 0.140"}).json()
    alice.req("POST", f"/api/projects/{pid}/reports/{rid}/alternatives")
    for m, url, kw in [
        ("POST", f"/api/projects/{pid}/reports/{rid}/alternatives", {}),
        ("POST", f"/api/projects/{pid}/reports/{rid}/alternatives/0/check", {"json": {}}),
        ("GET", f"/api/projects/{pid}/reports/{rid}/alternatives/status", {}),
        ("POST", f"/api/projects/{pid}/reports/{rid}/benchmarks", {}),
        ("POST", f"/api/projects/{pid}/reports/{rid}/related-work", {}),
        ("GET", f"/api/projects/{pid}/ideas/{iid}/results", {}),
        ("POST", f"/api/projects/{pid}/ideas/{iid}/results", {"json": {"text": "sneaky text"}}),
        ("POST", f"/api/projects/{pid}/ideas/{iid}/results/{e['id']}/review", {}),
        ("DELETE", f"/api/projects/{pid}/ideas/{iid}/results/{e['id']}", {}),
    ]:
        assert bob.req(m, url, **kw).status_code == 404, (m, url)
    # bob's own project cannot reach alice's entry either
    bpid, biid = make_idea(bob)
    assert bob.req("DELETE", f"/api/projects/{bpid}/ideas/{biid}/results/{e['id']}").status_code == 404
    lst = alice.req("GET", f"/api/projects/{pid}/ideas/{iid}/results").json()
    assert len(lst["entries"]) == 1
    assert alice.req("GET", f"/api/projects/{pid}/reports/{rid}/alternatives/status").json()["items"][0]["status"] == "not_checked"


def test_export_import_keeps_results_and_alternative_links(alice, bob):
    pid, iid, rid = checked_report(alice)
    base = f"/api/projects/{pid}/reports/{rid}"
    alice.req("POST", f"{base}/alternatives")
    started = alice.req("POST", f"{base}/alternatives/0/check", json={}).json()
    wait_report(alice, pid, started["report_id"])
    e = alice.req("POST", f"/api/projects/{pid}/ideas/{iid}/results", json={"text": "AbsRel: 0.140"}).json()
    alice.req("POST", f"/api/projects/{pid}/ideas/{iid}/results", json={"text": "AbsRel: 0.130", "parent_id": e["id"]})
    z = alice.req("GET", f"/api/projects/{pid}/export")
    new = bob.req("POST", "/api/projects/import", files={"file": ("p.zip", z.content, "application/zip")}).json()
    reps = bob.req("GET", f"/api/projects/{new['id']}/reports").json()
    ids = {r["id"] for r in reps}
    first = min(ids)
    alts = bob.req("GET", f"/api/projects/{new['id']}/reports/{first}").json()["result"]["alternatives"]["items"]
    assert alts[0]["report_id"] in ids                 # points at bob's copy of the check, not alice's
    assert alts[1]["report_id"] is None
    ideas = bob.req("GET", f"/api/projects/{new['id']}/ideas").json()
    orig = next(i for i in ideas if i["title"] == "Radar depth")
    ents = bob.req("GET", f"/api/projects/{new['id']}/ideas/{orig['id']}/results").json()["entries"]
    assert [x["metrics"][0]["value"] for x in ents] == [0.140, 0.130]
    assert ents[1]["parent_id"] == ents[0]["id"]
