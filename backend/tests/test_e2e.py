import time

import pytest
from fastapi.testclient import TestClient

from priorscope.api.app import create_app
from priorscope.config import Settings

from .fakes import Net


def H(csrf):
    return {"X-CSRF-Token": csrf}


@pytest.fixture()
def net():
    return Net()


@pytest.fixture()
def app(tmp_path, net):
    return create_app(Settings(data_dir=tmp_path, secret_key="test-secret"), transport=net.transport())


class User:
    def __init__(self, app, name, first=False, admin_client=None, admin_csrf=None):
        self.c = TestClient(app, base_url="http://127.0.0.1")
        if first:
            r = self.c.post("/api/auth/setup", json={"username": name, "password": "correct-horse-1"})
        else:
            admin_client.post("/api/auth/users", json={"username": name, "password": "correct-horse-1"},
                              headers=H(admin_csrf))
            r = self.c.post("/api/auth/login", json={"username": name, "password": "correct-horse-1"})
        assert r.status_code == 200, r.text
        self.csrf = r.json()["csrf"]

    def req(self, method, url, **kw):
        return self.c.request(method, url, headers=H(self.csrf), **kw)

    def setup_model(self):
        r = self.req("POST", "/api/providers", json={"name": "local", "adapter": "ollama", "model": "fake-llm:1"})
        assert r.status_code == 200, r.text
        return r.json()["id"]


@pytest.fixture()
def alice(app):
    u = User(app, "alice", first=True)
    u.setup_model()
    return u


@pytest.fixture()
def bob(app, alice):
    u = User(app, "bob", admin_client=alice.c, admin_csrf=alice.csrf)
    u.setup_model()
    return u


def wait_report(u, pid, rid, timeout=20):
    t = time.time()
    while time.time() - t < timeout:
        r = u.req("GET", f"/api/projects/{pid}/reports/{rid}").json()
        if r["status"] in ("done", "failed", "cancelled"):
            return r
        time.sleep(0.1)
    raise AssertionError("report timed out")


def make_idea(u, pid=None):
    if pid is None:
        pid = u.req("POST", "/api/projects", json={"name": "P"}).json()["id"]
    idea = u.req("POST", f"/api/projects/{pid}/ideas",
                 json={"title": "Radar depth", "text": "Radar guided depth estimation in heavy rain for driving."}).json()
    return pid, idea["id"]


def test_full_novelty_flow(alice, net):
    pid, iid = make_idea(alice)
    v = alice.req("POST", f"/api/projects/{pid}/ideas/{iid}/versions/1/extract-claims").json()
    assert [c["id"] for c in v["claims"]] == ["C1", "C2"]
    # the user edits claims before searching
    alice.req("PUT", f"/api/projects/{pid}/ideas/{iid}/versions/1/claims", json={"claims": [
        {"kind": "method", "text": "radar guided depth estimation"}, {"kind": "setting", "text": "heavy rain"}]})
    est = alice.req("GET", f"/api/projects/{pid}/ideas/{iid}/versions/1/estimate").json()
    assert est["papers_to_judge"] == 20 and "arxiv" in est["sources"]
    rep = alice.req("POST", f"/api/projects/{pid}/ideas/{iid}/versions/1/check", json={"top_k": 10, "fulltext_top": 0}).json()
    done = wait_report(alice, pid, rep["id"])
    assert done["status"] == "done", done
    res = done["result"]
    assert res["coverage"]["papers_judged"] == 1
    assert res["dropped_quotes"] == 1                      # invented quote for C2 dropped
    assert res["claims"][0]["overlap"] == 1.0 and res["claims"][1]["overlap"] == 0.0
    assert "not proof of novelty" in res["statement"]
    p0 = res["papers"][0]
    assert p0["judgements"][0]["quote_verified"] and p0["judgements"][1]["label"] == "unsupported"
    assert done["repro"]["prompts_hash"] and done["repro"]["sources"]
    # search log shows what was queried
    logs = alice.req("GET", f"/api/projects/{pid}/reports/{rep['id']}/searches").json()
    assert any(l["source"] == "arxiv" for l in logs)
    # exports
    md = alice.req("GET", f"/api/projects/{pid}/reports/{rep['id']}/export", params={"format": "md"})
    assert md.status_code == 200 and "Radar Guided Depth" in md.text and "not proof" in md.text
    bib = alice.req("GET", f"/api/projects/{pid}/reports/{rep['id']}/export", params={"format": "bibtex"})
    assert "@misc{" in bib.text
    # model-written suggestions are labelled
    sg = alice.req("POST", f"/api/projects/{pid}/reports/{rep['id']}/suggest").json()
    assert "not findings" in sg["label"]
    # timeline
    tl = alice.req("GET", f"/api/projects/{pid}/ideas/{iid}/timeline").json()
    assert tl[0]["verdict"] and tl[0]["closest"]["title"] == "Radar Guided Depth"


def test_versions_and_timeline(alice):
    pid, iid = make_idea(alice)
    v2 = alice.req("POST", f"/api/projects/{pid}/ideas/{iid}/versions", json={"text": "Version two of the idea text."}).json()
    assert v2["version"] == 2
    assert [v["version"] for v in alice.req("GET", f"/api/projects/{pid}/ideas/{iid}").json()["versions"]] == [1, 2]


def test_model_name_returned_is_recorded_and_check_runs(alice, net):
    pid_prof = alice.req("GET", "/api/providers").json()[0]["id"]
    r = alice.req("POST", f"/api/providers/{pid_prof}/check").json()
    assert r["model_returned"] == "fake-llm:1" and r["tasks"]["judging"] in ("pass", "usable_with_warnings", "not_recommended")
    assert 0 <= r["metrics"]["json_valid_rate"] <= 1


def test_api_keys_never_returned(app):
    u = User(app, "alice", first=True)
    r = u.req("POST", "/api/providers", json={"name": "gw", "adapter": "openai", "base_url": "https://gw.example/v1",
                                              "api_key": "sk-supersecret-1234567890", "model": "m"})
    body = r.text
    assert "supersecret" not in body and r.json()["key_hint"] == "7890" and r.json()["has_key"]
    assert "supersecret" not in u.req("GET", "/api/providers").text
    assert any("Unrecognised gateway" in w for w in r.json()["warnings"])
    import sqlite3
    raw = sqlite3.connect(app.state.settings.db_path).execute("select api_key_enc from provider_profiles").fetchone()[0]
    assert "supersecret" not in raw  # encrypted at rest


def test_offline_mode_blocks_all_outbound_except_local_model(app, net, alice):
    pid, iid = make_idea(alice)
    alice.req("PUT", "/api/settings/offline", json={"offline": True})
    # sources are off in offline mode: starting a check works but contacts nobody except the local model
    net.calls.clear()
    r = alice.req("POST", f"/api/projects/{pid}/ideas/{iid}/versions/1/check", json={"top_k": 5, "fulltext_top": 0})
    assert r.status_code == 200, r.text
    wait_report(alice, pid, r.json()["id"])
    outside = [(h, p) for h, p in net.calls if h != "127.0.0.1"]
    assert outside == [], outside
    assert any(h == "127.0.0.1" for h, _ in net.calls)  # the local model was used
    # a remote provider is refused outright while offline
    alice.req("POST", "/api/providers", json={"name": "remote", "adapter": "openai", "base_url": "https://api.openai.com/v1", "model": "gpt"})
    rid = [p for p in alice.req("GET", "/api/providers").json() if p["name"] == "remote"][0]["id"]
    alice.req("POST", f"/api/providers/{rid}/default")
    r = alice.req("POST", f"/api/projects/{pid}/ideas/{iid}/versions/1/extract-claims")
    assert r.status_code == 409 and "Offline" in r.text
    assert not [c for c in net.calls if c[0] == "api.openai.com"]


def test_openalex_never_called_without_key(alice, net):
    alice.req("PUT", "/api/settings/sources", json={"enabled": ["openalex"]})
    pid, iid = make_idea(alice)
    r = alice.req("POST", f"/api/projects/{pid}/ideas/{iid}/versions/1/check", json={"top_k": 5})
    assert r.status_code == 409  # no usable source
    assert not [c for c in net.calls if "openalex" in c[0]]


def test_project_export_import_roundtrip(alice, bob, net):
    pid, iid = make_idea(alice)
    rep = alice.req("POST", f"/api/projects/{pid}/ideas/{iid}/versions/1/check", json={"top_k": 5, "fulltext_top": 0}).json()
    wait_report(alice, pid, rep["id"])
    alice.req("POST", f"/api/projects/{pid}/notes", json={"body": "remember this"})
    z = alice.req("GET", f"/api/projects/{pid}/export")
    assert z.status_code == 200 and z.content[:2] == b"PK"
    # import on "another machine" as a different user: owned by the importer, not by the author
    imp = bob.req("POST", "/api/projects/import", files={"file": ("p.zip", z.content, "application/zip")})
    assert imp.status_code == 200, imp.text
    npid = imp.json()["id"]
    reps = bob.req("GET", f"/api/projects/{npid}/reports").json()
    assert reps and reps[0]["status"] == "done"
    assert bob.req("GET", f"/api/projects/{npid}/notes").json()[0]["body"] == "remember this"
    assert alice.req("GET", f"/api/projects/{npid}").status_code == 404   # alice cannot see bob's copy
    # bad files are rejected cleanly
    assert bob.req("POST", "/api/projects/import", files={"file": ("x.zip", b"not a zip", "application/zip")}).status_code == 422


def test_delete_my_data_cascades(app, alice, bob):
    pid, iid = make_idea(bob)
    r = bob.req("DELETE", "/api/me/data")
    assert r.status_code == 200
    import sqlite3
    con = sqlite3.connect(app.state.settings.db_path)
    assert con.execute("select count(*) from projects where owner_id=(select id from users where username='alice')").fetchone()[0] == 0
    assert con.execute("select count(*) from users where username='bob'").fetchone()[0] == 0
    assert con.execute("select count(*) from ideas").fetchone()[0] == 0
    assert con.execute("select count(*) from provider_profiles").fetchone()[0] == 1   # only alice's


def test_cancel_report(alice):
    pid, iid = make_idea(alice)
    rep = alice.req("POST", f"/api/projects/{pid}/ideas/{iid}/versions/1/check", json={"top_k": 5, "fulltext_top": 0}).json()
    alice.req("POST", f"/api/projects/{pid}/reports/{rep['id']}/cancel")
    done = wait_report(alice, pid, rep["id"])
    assert done["status"] in ("cancelled", "done")  # may finish before the flag is seen; never stuck


def test_settings_privacy_modes(alice):
    s = alice.req("GET", "/api/settings").json()
    assert s["privacy_mode"] == "local_model_online_search" and s["terms_checked"] == "2026-11-04"
    names = {x["name"]: x for x in s["sources"]}
    assert names["openalex"]["needs_key"] and not names["openalex"]["enabled"]
    alice.req("PUT", "/api/settings/offline", json={"offline": True})
    assert alice.req("GET", "/api/settings").json()["privacy_mode"] == "offline"


def test_doctor(alice):
    d = alice.req("GET", "/api/doctor").json()
    names = {c["name"]: c for c in d["checks"]}
    assert names["Database"]["ok"] and names["Model"]["ok"] and names["Bind address"]["ok"]
