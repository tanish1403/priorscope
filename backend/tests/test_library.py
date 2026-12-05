import pytest

from priorscope import bibliography, venues

from .test_e2e import User, alice, app, bob, net, make_idea, wait_report  # noqa: F401
from .test_features import check, claims


def enable(u, names):
    r = u.req("PUT", "/api/settings/sources", json={"enabled": names})
    assert r.status_code == 200, r.text


# ---------------------------------------------------------------- units
def test_venue_classifier_flags_only_listed_venues():
    assert venues.classify("Advances in Neural Information Processing Systems (NeurIPS 2020)")["top"]
    assert venues.classify("Nature")["top"] and not venues.classify("Nature Reviews Physics")["top"]
    assert not venues.classify("Computer Science Review")["top"]        # generic word must not match "Science"
    assert venues.classify("arXiv preprint arXiv:2001.00001")["kind"] == "preprint"
    assert venues.classify("")["kind"] == "unknown" and not venues.classify("")["top"]


def test_bibtex_escapes_and_types():
    ps = [{"title": "Cats & {Dogs}: 100% fun", "authors": ["Ada Lovelace", "Turing, Alan"], "year": 2021,
           "venue": "Advances in Neural Information Processing Systems", "doi": "10.1/x", "url": "https://x.org/a"},
          {"title": "Preprint thing", "authors": ["Ada Lovelace"], "year": 2021, "venue": "", "arxiv_id": "2101.00001"},
          {"title": "Journal thing", "authors": [], "year": None, "venue": "Journal of Obscure Things"}]
    bib = bibliography.to_bibtex(ps)
    assert "@inproceedings{lovelace2021cats," in bib and "booktitle = {Advances in Neural" in bib
    assert r"Cats \& \{Dogs\}: 100\% fun" in bib and "author = {Ada Lovelace and Turing, Alan}" in bib
    assert "@misc{lovelace2021preprint," in bib and "eprint = {2101.00001}" in bib
    assert "@article{" in bib and "journal = {Journal of Obscure Things}" in bib and "year" not in bib.split("@article")[1]
    keys = bibliography.cite_keys([ps[0], dict(ps[0])])
    assert keys[0] != keys[1]                                           # duplicates get distinct keys
    assert bibliography.to_ris(ps).count("ER  - ") == 3 and '"container-title"' in bibliography.to_csl_json(ps)
    assert "Lovelace, A." in bibliography.to_text(ps)


# ---------------------------------------------------------------- API
def test_discover_ranks_flags_and_exports(alice, net):
    enable(alice, ["arxiv", "crossref"])
    r = alice.req("POST", "/api/discover", json={"topic": "venuetopic attention"})
    assert r.status_code == 200, r.text
    d = r.json()
    top = d["papers"][0]
    assert top["title"].startswith("Venuetopic Transformers") and top["top_venue"] and top["venue_name"] == "NeurIPS"
    obscure = next(p for p in d["papers"] if p["title"] == "Venuetopic Minor Study")
    assert not obscure["top_venue"] and obscure["score"] < top["score"]
    assert "not an official ranking" in d["venue_note"] and "0.45*relevance" in d["formula"]
    assert d["top_venue_count"] == 1
    only = alice.req("POST", "/api/discover", json={"topic": "venuetopic attention", "top_only": True}).json()
    assert [p["venue_name"] for p in only["papers"]] == ["NeurIPS"]
    assert alice.req("POST", "/api/discover", json={"topic": "venuetopic attention", "year_from": 2022}).json()["papers"] != []  # arxiv 2024 paper
    keys = [p["key"] for p in d["papers"]]
    bib = alice.req("GET", "/api/bibliography", params={"key": keys, "format": "bibtex"})
    assert bib.status_code == 200 and "@inproceedings{lovelace2021venuetopic" in bib.text
    for fmt in ("ris", "csl", "text"):
        assert alice.req("GET", "/api/bibliography", params={"key": keys, "format": fmt}).status_code == 200
    assert alice.req("GET", "/api/bibliography", params={"key": keys, "format": "docx"}).status_code == 422
    assert alice.req("GET", "/api/bibliography", params={"key": ["doi:nope"], "format": "bibtex"}).status_code == 404


def test_discover_needs_a_source_and_login(alice, net):
    enable(alice, [])
    assert alice.req("POST", "/api/discover", json={"topic": "anything here"}).status_code == 409
    assert alice.req("POST", "/api/discover", json={"topic": "x"}).status_code == 422


def test_report_citation_suggestions_and_ris_export(alice, net):
    pid, iid = make_idea(alice)
    claims(alice, pid, iid)
    rep = check(alice, pid, iid)
    c = alice.req("GET", f"/api/projects/{pid}/reports/{rep['id']}/citations")
    assert c.status_code == 200, c.text
    g = c.json()
    listed = g["groups"]["must_cite"] + g["groups"]["should_cite"] + g["groups"]["background"]
    assert any(x["title"] == "Radar Guided Depth" for x in listed)
    assert all("reason" in x for x in listed) and "check each reference" in g["note"].lower()
    ris = alice.req("GET", f"/api/projects/{pid}/reports/{rep['id']}/export", params={"format": "ris"})
    assert ris.status_code == 200 and "TY  - " in ris.text
    bib = alice.req("GET", f"/api/projects/{pid}/reports/{rep['id']}/export", params={"format": "bibtex"})
    assert bib.status_code == 200 and "@misc{smith2024radar" in bib.text
