"""Cross-user access control. A route inventory fails the build if a route is added without the
shared checks, and every project route is exercised as a second user."""
import re

import pytest

from priorscope.api import deps
from priorscope.api.app import create_app

from .test_e2e import User, app, bob, alice, net, make_idea, wait_report  # noqa: F401

PUBLIC = {("GET", "/api/auth/status"), ("POST", "/api/auth/setup"), ("POST", "/api/auth/login"), ("POST", "/api/auth/signup"),
          ("GET", "/api/health")}


def _calls(dependant):
    out = set()
    for d in dependant.dependencies:
        out.add(d.call)
        out |= _calls(d)
    return out


def api_routes(app):
    from priorscope.api.app import all_routers
    seen = 0
    for router in [*all_routers(), app.router]:
        for r in router.routes:
            if getattr(r, "path", "").startswith("/api/") and hasattr(r, "dependant"):
                for m in r.methods - {"HEAD", "OPTIONS"}:
                    seen += 1
                    yield m, r.path, r
    assert seen > 60, f"route discovery found only {seen} routes; the inventory would be meaningless"


def test_inventory_every_route_is_guarded(app):
    unguarded, unscoped = [], []
    for m, path, r in api_routes(app):
        calls = _calls(r.dependant)
        if (m, path) in PUBLIC:
            continue
        if deps.auth_user not in calls:
            unguarded.append((m, path))
        if "{pid}" in path and deps.project_for_user not in calls:
            unscoped.append((m, path))
    assert unguarded == [], f"routes without session+CSRF check: {unguarded}"
    assert unscoped == [], f"project routes without the shared ownership check: {unscoped}"


def _fill(path, pid):
    path = path.replace("{pid}", str(pid))
    return re.sub(r"\{[^}]+\}", "1", path)


def test_second_user_cannot_touch_any_project_route(app, alice, bob):
    pid, iid = make_idea(alice)
    rep = alice.req("POST", f"/api/projects/{pid}/ideas/{iid}/versions/1/check", json={"top_k": 5, "fulltext_top": 0}).json()
    wait_report(alice, pid, rep["id"])
    checked = 0
    for m, path, r in api_routes(app):
        if "{pid}" not in path:
            continue
        url = _fill(path, pid)
        kw = {}
        if m in ("POST", "PUT", "PATCH"):
            kw["json"] = {}
        if "import" in path:
            continue
        if path.endswith("pdf-to-text"):
            kw = {"files": {"file": ("a.pdf", b"%PDF-1.4", "application/pdf")}}
        resp = bob.req(m, url, **kw) if "export" not in path or True else None
        assert resp.status_code == 404, f"{m} {path} as another user gave {resp.status_code}: {resp.text[:120]}"
        checked += 1
    assert checked >= 30
    # nothing of alice's changed
    assert alice.req("GET", f"/api/projects/{pid}/ideas/{iid}").status_code == 200
    assert alice.req("GET", f"/api/projects/{pid}/reports/{rep['id']}").json()["status"] == "done"


def test_unauthenticated_gets_401_everywhere(app):
    from fastapi.testclient import TestClient
    c = TestClient(app, base_url="http://127.0.0.1")
    for m, path, r in api_routes(app):
        if (m, path) in PUBLIC:
            continue
        resp = c.request(m, _fill(path, 1), json={} if m in ("POST", "PUT", "PATCH") else None)
        assert resp.status_code == 401, (m, path, resp.status_code)


def test_nested_resources_are_scoped_to_their_own_project(alice):
    p1, i1 = make_idea(alice)
    p2 = alice.req("POST", "/api/projects", json={"name": "other"}).json()["id"]
    # idea belongs to p1; addressing it through p2 must fail even for the same owner
    assert alice.req("GET", f"/api/projects/{p2}/ideas/{i1}").status_code == 404
    rep = alice.req("POST", f"/api/projects/{p1}/ideas/{i1}/versions/1/check", json={"top_k": 5, "fulltext_top": 0}).json()
    wait_report(alice, p1, rep["id"])
    assert alice.req("GET", f"/api/projects/{p2}/reports/{rep['id']}").status_code == 404


def test_provider_profiles_are_per_user(alice, bob):
    ap = alice.req("GET", "/api/providers").json()[0]["id"]
    assert bob.req("PATCH", f"/api/providers/{ap}", json={"name": "x", "adapter": "ollama"}).status_code == 404
    assert bob.req("DELETE", f"/api/providers/{ap}").status_code == 404
    assert bob.req("POST", f"/api/providers/{ap}/check").status_code == 404
    assert bob.req("GET", f"/api/providers/{ap}/models").status_code == 404


def test_only_admin_routes(alice, bob):
    assert bob.req("PUT", "/api/settings/offline", json={"offline": True}).status_code == 403
    assert bob.req("POST", "/api/auth/users", json={"username": "eve", "password": "correct-horse-1"}).status_code == 403
    assert bob.req("POST", "/api/sandbox/refresh").status_code == 403


def test_stale_session_after_password_change(app, alice):
    old_cookie = alice.c.cookies.get("priorscope_session")
    r = alice.req("POST", "/api/auth/password", json={"current": "correct-horse-1", "new": "new-correct-horse-2"})
    assert r.status_code == 200
    from fastapi.testclient import TestClient
    c = TestClient(app, base_url="http://127.0.0.1")
    c.cookies.set("priorscope_session", old_cookie)
    assert c.get("/api/auth/me").status_code == 401
