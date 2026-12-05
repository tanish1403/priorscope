import pytest
from fastapi.testclient import TestClient

from priorscope.api.app import create_app
from priorscope.config import Settings


@pytest.fixture()
def app(tmp_path):
    return create_app(Settings(data_dir=tmp_path, secret_key="test-secret"))


def mk(app):
    return TestClient(app, base_url="http://127.0.0.1")


def signup(c, name="alice", pw="correct-horse-1"):
    r = c.post("/api/auth/setup", json={"username": name, "password": pw})
    assert r.status_code == 200, r.text
    return r.json()["csrf"]


def H(csrf):
    return {"X-CSRF-Token": csrf}


def test_setup_once_and_login_flow(app):
    c = mk(app)
    assert c.get("/api/auth/status").json()["needs_setup"] is True
    csrf = signup(c)
    assert c.get("/api/auth/status").json()["needs_setup"] is False
    assert c.post("/api/auth/setup", json={"username": "x" * 5, "password": "another-long-pass"}).status_code == 409
    assert c.get("/api/auth/me").json()["username"] == "alice"
    c.post("/api/auth/logout", headers=H(csrf))
    assert c.get("/api/auth/me").status_code == 401


def test_weak_password_rejected(app):
    r = mk(app).post("/api/auth/setup", json={"username": "alice", "password": "short"})
    assert r.status_code == 422


def test_csrf_required_on_unsafe_methods(app):
    c = mk(app)
    csrf = signup(c)
    assert c.post("/api/projects", json={"name": "p"}).status_code == 403
    assert c.post("/api/projects", json={"name": "p"}, headers={"X-CSRF-Token": "wrong"}).status_code == 403
    assert c.post("/api/projects", json={"name": "p"}, headers=H(csrf)).status_code == 200


def test_cross_origin_rejected(app):
    c = mk(app)
    csrf = signup(c)
    r = c.post("/api/projects", json={"name": "p"}, headers={**H(csrf), "Origin": "http://evil.example"})
    assert r.status_code == 403


def test_login_throttle_and_no_user_enumeration(app):
    c = mk(app)
    csrf = signup(c)
    c.post("/api/auth/logout", headers=H(csrf))
    codes = [c.post("/api/auth/login", json={"username": "alice", "password": "wrong-password-x"}).status_code
             for _ in range(6)]
    assert codes[:5] == [401] * 5 and codes[5] == 429
    # even the right password is refused while locked
    assert c.post("/api/auth/login", json={"username": "alice", "password": "correct-horse-1"}).status_code == 429
    # unknown user gives the same error text as a wrong password
    a = c.post("/api/auth/login", json={"username": "nobody", "password": "whatever-123"})
    assert a.status_code == 401 and a.json()["detail"] == "Wrong username or password."


def test_new_session_on_login_no_fixation(app):
    c = mk(app)
    csrf = signup(c)
    old = c.cookies.get("priorscope_session")
    c.post("/api/auth/logout", headers=H(csrf))
    c.post("/api/auth/login", json={"username": "alice", "password": "correct-horse-1"})
    assert c.cookies.get("priorscope_session") != old


def test_host_header_rebinding_blocked(app):
    c = TestClient(app, base_url="http://evil.example")
    assert c.get("/api/health").status_code == 400


def test_session_cookie_flags(app):
    c = mk(app)
    r = c.post("/api/auth/setup", json={"username": "alice", "password": "correct-horse-1"})
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "samesite=lax" in sc


def test_security_headers(app):
    r = mk(app).get("/api/health")
    assert r.headers["x-frame-options"] == "DENY" and "default-src 'self'" in r.headers["content-security-policy"]


def test_assets_get_correct_types_even_if_the_os_says_otherwise(app, tmp_path, monkeypatch):
    """Windows can map .js to text/plain, which makes browsers refuse the script and show a blank page."""
    import mimetypes

    from fastapi.testclient import TestClient
    from priorscope.api import app as appmod
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<!doctype html><div id=root></div>")
    (static / "assets" / "app.js").write_text("console.log(1)")
    (static / "assets" / "app.css").write_text("a{}")
    monkeypatch.setattr(appmod, "STATIC", static)
    mimetypes.add_type("text/plain", ".js")           # simulate the poisoned Windows registry
    mimetypes.add_type("text/plain", ".css")
    try:
        with TestClient(appmod.create_app(app.state.settings)) as c:
            assert c.get("/assets/app.js").headers["content-type"].startswith("text/javascript")
            assert c.get("/assets/app.css").headers["content-type"].startswith("text/css")
            assert c.get("/some/page").headers["content-type"].startswith("text/html")
            assert c.head("/assets/app.js").status_code == 200
            assert c.get("/api/nope").status_code == 404
            (static / "index.html").unlink()
            r = c.get("/")
            assert r.status_code == 503 and "not built" in r.text
    finally:
        mimetypes.add_type("text/javascript", ".js")
        mimetypes.add_type("text/css", ".css")


def test_signup_is_closed_by_default_and_opt_in(tmp_path):
    closed = create_app(Settings(data_dir=tmp_path / "a", secret_key="k"))
    c = mk(closed)
    signup(c)                                                              # first account via setup
    assert c.get("/api/auth/status").json() == {"needs_setup": False, "signup_open": False}
    r = mk(closed).post("/api/auth/signup", json={"username": "bob", "password": "another-long-pass"})
    assert r.status_code == 403 and "Sign-up is turned off" in r.json()["detail"]
    opened = create_app(Settings(data_dir=tmp_path / "b", secret_key="k", open_signup=True))
    c = mk(opened)
    assert c.get("/api/auth/status").json()["signup_open"] is False        # never open while there is no admin yet
    signup(c)
    assert mk(opened).get("/api/auth/status").json()["signup_open"] is True
    d = mk(opened)
    r = d.post("/api/auth/signup", json={"username": "bob", "password": "another-long-pass"})
    assert r.status_code == 200 and r.json()["is_admin"] is False
    assert d.get("/api/auth/me").json()["username"] == "bob"
    assert mk(opened).post("/api/auth/signup", json={"username": "bob", "password": "another-long-pass"}).status_code == 409
    assert mk(opened).post("/api/auth/signup", json={"username": "eve", "password": "short"}).status_code == 422
    assert d.post("/api/auth/users", json={"username": "x" * 5, "password": "another-long-pass"},
                  headers=H(d.get("/api/auth/me").json()["csrf"])).status_code == 403   # signed-up users are not admins
