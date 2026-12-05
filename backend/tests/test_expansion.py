"""Citation expansion: references and citations of the closest papers join the candidate pool."""
from priorscope.db import Paper, SourceCache
from priorscope.pipeline import novelty
from priorscope.sources.adapters import SemanticScholar
from priorscope.sources.base import cached_neighbours

from .fakes import ABS, Net
from .test_e2e import alice, app, bob, make_idea, net, wait_report  # noqa: F401

# A paper that keyword search never returns (the fake search sources only know 2401.00001), written
# in different words, whose abstract still contains the sentence the fake judge quotes.
NEIGHBOUR = {"paperId": "s2-neighbour-1", "title": "Millimetre-wave returns as hints for monocular range maps",
             "abstract": "Our network predicts depth from a single image by using sparse radar returns gathered "
                         "by a millimetre-wave sensor.",
             "year": 2021, "authors": [{"name": "B. Jones"}], "externalIds": {"DOI": "10.1000/NEIGH.1"},
             "citationCount": 12, "url": "https://www.semanticscholar.org/paper/s2-neighbour-1"}
CITING = {"paperId": "s2-citing-1", "title": "Weather robust fusion of radar and camera",
          "abstract": "We fuse radar and camera for depth in rain.", "year": 2025,
          "authors": [{"name": "C. Lee"}], "externalIds": {"ArXiv": "2502.00002"}}
# the seed itself, as Semantic Scholar would list it among another paper's references: must be deduped
SEED_AGAIN = {"paperId": "s2-seed", "title": "Radar Guided Depth", "abstract": ABS, "year": 2024,
              "externalIds": {"ArXiv": "2401.00001"}}


def check(u, pid, iid, **body):
    r = u.req("POST", f"/api/projects/{pid}/ideas/{iid}/versions/1/check",
              json={"top_k": 10, "fulltext_top": 0, **body})
    assert r.status_code == 200, r.text
    done = wait_report(u, pid, r.json()["id"])
    assert done["status"] == "done", done
    return u.req("GET", f"/api/projects/{pid}/reports/{done['id']}").json()


# ---------- adapter + cache
def test_neighbours_parse_both_directions_and_cache(sm):
    net = Net()
    net.s2_references = [NEIGHBOUR, {"paperId": "x", "title": None}]   # untitled rows are skipped
    net.s2_citations = [CITING]
    src = SemanticScholar(transport=net.transport())
    refs = src.neighbours("ARXIV:2401.00001", "references", 20)
    assert [r.title for r in refs] == [NEIGHBOUR["title"]]
    assert refs[0].doi == "10.1000/neigh.1" and refs[0].key() == "doi:10.1000/neigh.1" and refs[0].citations == 12
    cits = src.neighbours("DOI:10.1/abc", "citations", 5)
    assert cits[0].arxiv_id == "2502.00002"
    assert net.s2_graph_requests[0][:2] == ("ARXIV:2401.00001", "references")
    assert net.s2_graph_requests[1][2]["limit"] == "5"
    assert "abstract" in net.s2_graph_requests[1][2]["fields"]

    # through the shared 7-day cache: the second call does not reach the network
    with sm() as db:
        a, cached_a = cached_neighbours(db, src, "ARXIV:2401.00001", "references", 20)
        b, cached_b = cached_neighbours(db, src, "ARXIV:2401.00001", "references", 20)
        assert (cached_a, cached_b) == (False, True) and a == b
        assert db.query(SourceCache).count() == 1
    assert len(net.s2_graph_requests) == 3


def test_s2_ref_prefers_s2_id_then_doi_then_arxiv():
    assert novelty.s2_ref(Paper(key="k", source="semanticscholar", external_id="abc", doi="10.1/x")) == "abc"
    assert novelty.s2_ref(Paper(key="k", source="crossref", external_id="10.1/x", doi="10.1/x")) == "DOI:10.1/x"
    assert novelty.s2_ref(Paper(key="k", source="arxiv", arxiv_id="2401.00001v2", doi="")) == "ARXIV:2401.00001"
    assert novelty.s2_ref(Paper(key="title:x", source="crossref", doi="", arxiv_id="")) == ""


def test_expand_caps_per_seed_and_dedupes(sm):
    net = Net()
    net.s2_references = [SEED_AGAIN] + [
        {"paperId": f"r{i}", "title": f"Reference paper {i}", "abstract": "a", "externalIds": {"DOI": f"10.9/r{i}"}}
        for i in range(10)]
    net.s2_citations = [{"paperId": f"c{i}", "title": f"Citing paper {i}", "abstract": "a"} for i in range(10)]
    src = SemanticScholar(transport=net.transport())
    seed = Paper(key="arxiv:2401.00001", source="arxiv", arxiv_id="2401.00001", doi="")
    ex = novelty.expand_citations(sm, src, [seed], {"arxiv:2401.00001"}, 4)
    assert ex.status == "ok" and ex.seeds == ["arxiv:2401.00001"]
    # at most 4 new papers, alternating references and citations, the seed itself never re-added
    assert [r.title for r in ex.added] == ["Citing paper 0", "Reference paper 0", "Citing paper 1", "Reference paper 1"]
    assert len(ex.logs) == 2 and all(n > 0 for _, _, n, _, _ in ex.logs)


# ---------- full check through the API
def test_check_judges_papers_found_by_expansion(alice, net):
    net.s2_references = [NEIGHBOUR, SEED_AGAIN]
    net.s2_citations = [CITING]
    pid, iid = make_idea(alice)
    rep = check(alice, pid, iid)
    res, repro = rep["result"], rep["repro"]

    # the seed (from arXiv keyword search) was expanded through the graph API by its arXiv id
    assert ("ARXIV:2401.00001", "references") in [r[:2] for r in net.s2_graph_requests]
    assert ("ARXIV:2401.00001", "citations") in [r[:2] for r in net.s2_graph_requests]

    cov = res["coverage"]
    assert cov["expansion_seeds"] == 1 and cov["papers_from_expansion"] == 2   # SEED_AGAIN deduped
    assert cov["papers_found"] == 3 and cov["expansion_papers_judged"] == 2
    assert cov["queries_run"] == 3          # expansion requests do not inflate query breadth
    assert res["expansion"] == {"status": "ok", "seeds": ["arxiv:2401.00001"], "papers_added": 2, "papers_judged": 2}
    assert repro["citation_expansion"]["papers_added"] == 2
    assert repro["config"]["expand_seeds"] == 3 and repro["config"]["expand_per_seed"] == 20

    by_title = {p["title"]: p for p in res["papers"]}
    n = by_title[NEIGHBOUR["title"]]
    assert n["via_citations"] and not by_title["Radar Guided Depth"]["via_citations"]
    # judged like any other paper: its genuine quote verified
    assert any(j["label"] == "anticipates" and j["quote_verified"] for j in n["judgements"])

    log = alice.req("GET", f"/api/projects/{pid}/reports/{rep['id']}/searches").json()
    assert {"references of arxiv:2401.00001", "citations of arxiv:2401.00001"} <= {x["query"] for x in log}
    md = alice.req("GET", f"/api/projects/{pid}/reports/{rep['id']}/export", params={"format": "md"}).text
    assert "Citation expansion: followed the references and citations of the 1 closest paper" in md
    assert "2 more papers found, 2 of them judged" in md

    # re-check from the report keeps the expansion settings; the graph answers now come from the cache
    before = len(net.s2_graph_requests)
    r2 = alice.req("POST", f"/api/projects/{pid}/reports/{rep['id']}/retry").json()
    done = wait_report(alice, pid, r2["id"])
    again = alice.req("GET", f"/api/projects/{pid}/reports/{done['id']}").json()
    assert again["result"]["expansion"]["papers_added"] == 2
    assert len(net.s2_graph_requests) == before


def test_expansion_can_be_turned_off(alice, net):
    net.s2_references = [NEIGHBOUR]
    pid, iid = make_idea(alice)
    rep = check(alice, pid, iid, expand_seeds=0)
    assert not net.s2_graph_requests
    assert rep["result"]["expansion"]["status"] == "off"
    assert rep["result"]["coverage"]["papers_from_expansion"] == 0
    assert rep["repro"]["config"]["expand_seeds"] == 0
    md = alice.req("GET", f"/api/projects/{pid}/reports/{rep['id']}/export", params={"format": "md"}).text
    assert "Citation expansion: off for this check." in md
    # retry keeps it off
    r2 = alice.req("POST", f"/api/projects/{pid}/reports/{rep['id']}/retry").json()
    wait_report(alice, pid, r2["id"])
    assert not net.s2_graph_requests


def test_expansion_skipped_without_semantic_scholar(alice, net):
    alice.req("PUT", "/api/settings/sources", json={"enabled": ["arxiv"]})
    pid, iid = make_idea(alice)
    rep = check(alice, pid, iid)
    assert rep["result"]["expansion"]["status"] == "skipped: Semantic Scholar is not enabled"
    assert not [c for c in net.calls if c[0] == "api.semanticscholar.org"]


def test_expansion_stays_off_in_offline_mode(alice, net):
    alice.req("PUT", "/api/settings/offline", json={"offline": True})
    pid, iid = make_idea(alice)
    net.calls.clear()
    rep = check(alice, pid, iid)
    assert rep["result"]["expansion"]["status"] == "skipped: offline mode"
    assert not [c for c in net.calls if c[0] != "127.0.0.1"]


def test_graph_failure_does_not_fail_the_check(alice, net):
    net.s2_graph_status = 500
    pid, iid = make_idea(alice)
    rep = check(alice, pid, iid)
    ex = rep["result"]["expansion"]
    assert ex["status"].startswith("partial: semanticscholar: HTTP 500") and ex["papers_added"] == 0
    assert rep["result"]["coverage"]["papers_judged"] == 1
    log = alice.req("GET", f"/api/projects/{pid}/reports/{rep['id']}/searches").json()
    assert any(x["query"].startswith("references of") and x["error"] for x in log)


def test_cross_user_cannot_check_with_expansion(alice, bob, net):
    pid, iid = make_idea(alice)
    r = bob.req("POST", f"/api/projects/{pid}/ideas/{iid}/versions/1/check", json={"expand_seeds": 3})
    assert r.status_code == 404
    assert not net.s2_graph_requests


def test_expansion_settings_are_bounded(alice):
    pid, iid = make_idea(alice)
    url = f"/api/projects/{pid}/ideas/{iid}/versions/1/check"
    assert alice.req("POST", url, json={"expand_seeds": 11}).status_code == 422
    assert alice.req("POST", url, json={"expand_per_seed": 51}).status_code == 422
    assert alice.req("POST", url, json={"expand_per_seed": 0}).status_code == 422

