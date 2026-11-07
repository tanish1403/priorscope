"""Provider presets and the behaviours that let one OpenAI-compatible adapter talk to many services."""
import json
import sqlite3
from urllib.parse import urlparse

import httpx
import pytest

from priorscope.db import ProviderProfile, make_engine, make_sessionmaker
from priorscope.llm import adapters, presets
from priorscope.llm.base import ProviderError, extract_json

from .test_e2e import alice, app, net  # noqa: F401


def make(adapter="openai", handler=None, **kw):
    return adapters.build_provider(adapter, name="t", base_url=kw.pop("base_url", "https://x.test/v1"),
                                   api_key=kw.pop("api_key", "sk-secret"), model="m", embed_model="e",
                                   is_local=False, offline=False, transport=httpx.MockTransport(handler), **kw)


def ok(content="{}"):
    return httpx.Response(200, json={"model": "m", "choices": [{"message": {"content": content}}],
                                     "usage": {"prompt_tokens": 1, "completion_tokens": 1}})


# ---------------------------------------------------------------- catalogue
def test_preset_catalogue_is_consistent():
    ids = [p["id"] for p in presets.PRESETS]
    assert len(ids) == len(set(ids))
    for p in presets.PRESETS:
        assert p["adapter"] in adapters.ADAPTERS and p["group"] in ("local", "cloud", "gateway")
        if p["base_url"]:
            u = urlparse(p["base_url"])
            assert u.scheme in ("http", "https") and u.hostname
        if p["group"] == "local":
            assert urlparse(p["base_url"]).hostname == "127.0.0.1" and not p["needs_key"]
        if p["group"] == "gateway" and p["id"] != "custom":
            assert p.get("forwards")
    wanted = {"ollama", "lmstudio", "llamacpp", "vllm", "hf-local", "openai", "anthropic", "gemini", "groq", "openrouter",
              "hf-inference", "omniroute", "freellmapi", "mistral", "together", "deepseek"}
    assert wanted <= set(ids)


def test_presets_endpoint_and_creating_from_a_preset(alice):
    r = alice.req("GET", "/api/providers/presets").json()
    assert any(p["id"] == "groq" for p in r)
    for pid, url in (("groq", "https://api.groq.com/openai/v1"), ("gemini", "https://generativelanguage.googleapis.com/v1beta/openai"),
                     ("openrouter", "https://openrouter.ai/api/v1")):
        c = alice.req("POST", "/api/providers", json={"name": pid, "adapter": "openai", "base_url": url, "api_key": "k-123456",
                                                      "model": "x", "preset": pid})
        assert c.status_code == 200, c.text
        assert c.json()["is_local"] is False and c.json()["preset"] == pid
    assert alice.req("POST", "/api/providers", json={"name": "z", "adapter": "openai", "preset": "nope"}).status_code == 422


def test_local_gateway_is_treated_as_remote_and_blocked_offline(alice, app):
    g = alice.req("POST", "/api/providers", json={"name": "OmniRoute", "adapter": "openai", "preset": "omniroute",
                                                   "base_url": "http://127.0.0.1:20128/v1", "model": "auto"}).json()
    assert g["is_local"] is False and any("gateway or router" in w for w in g["warnings"])
    plain = alice.req("POST", "/api/providers", json={"name": "LM", "adapter": "openai", "preset": "lmstudio",
                                                       "base_url": "http://127.0.0.1:1234/v1", "model": "m"}).json()
    assert plain["is_local"] is True and plain["warnings"] == []
    alice.req("PUT", "/api/settings/offline", json={"offline": True})
    assert alice.req("GET", f"/api/providers/{g['id']}/models").status_code == 409     # gateway blocked offline
    assert alice.req("PUT", "/api/settings/offline", json={"offline": False}).status_code == 200


def test_extra_header_validation(alice):
    base = {"name": "o", "adapter": "openai", "base_url": "https://openrouter.ai/api/v1", "model": "m"}
    good = alice.req("POST", "/api/providers", json={**base, "extra_headers": {"HTTP-Referer": "https://me.example", "X-Title": "Priorscope"}})
    assert good.status_code == 200 and good.json()["extra_headers"]["X-Title"] == "Priorscope"
    for bad in ({"Authorization": "Bearer x"}, {"Bad Name": "v"}, {"X-A": "line\nbreak"}, {f"X-{i}": "v" for i in range(6)}):
        assert alice.req("POST", "/api/providers", json={**base, "extra_headers": bad}).status_code == 422


# ---------------------------------------------------------------- adapter behaviour
def test_retries_rate_limit_then_succeeds():
    calls = []

    def h(req):
        calls.append(1)
        return httpx.Response(429, headers={"retry-after": "1"}, text="slow down") if len(calls) < 3 else ok('{"a":1}')

    assert make(handler=h).complete("s", "u").text == '{"a":1}' and len(calls) == 3


def test_gives_up_after_repeated_429_with_a_hint():
    n = []
    with pytest.raises(ProviderError) as e:
        make(handler=lambda r: (n.append(1), httpx.Response(429, text="quota"))[1]).complete("s", "u")
    assert len(n) == adapters.MAX_ATTEMPTS and "Rate limit" in str(e.value)


@pytest.mark.parametrize("code,word", [(401, "API key"), (404, "base URL")])
def test_error_hints(code, word):
    with pytest.raises(ProviderError) as e:
        make(handler=lambda r: httpx.Response(code, text="no")).complete("s", "u")
    assert word in str(e.value) and "sk-secret" not in str(e.value)


def test_adapts_to_max_completion_tokens_and_remembers():
    seen = []

    def h(req):
        body = json.loads(req.content)
        seen.append(body)
        if "max_tokens" in body:
            return httpx.Response(400, json={"error": {"message": "Unsupported parameter: 'max_tokens'. Use 'max_completion_tokens' instead."}})
        return ok()

    p = make(handler=h)
    p.complete("s", "u"); p.complete("s", "u")
    assert "max_completion_tokens" in seen[-1] and "max_tokens" not in seen[-1]
    assert len(seen) == 3          # 1 rejected + 1 adapted + 1 straight (remembered)


def test_drops_temperature_and_response_format_when_rejected():
    def h(req):
        b = json.loads(req.content)
        if "temperature" in b:
            return httpx.Response(400, text="Unsupported value: 'temperature' does not support 0 with this model.")
        if "response_format" in b:
            return httpx.Response(400, text="response_format json_object is not supported")
        return ok('{"x":1}')

    p = make(handler=h)
    assert p.complete("s", "u", json_schema={"type": "object"}).text == '{"x":1}'


def test_extra_headers_sent_but_never_override_credentials():
    got = {}

    def h(req):
        got.update(req.headers)
        return ok()

    make(handler=h, extra_headers={"X-Title": "Priorscope", "Authorization": "Bearer evil"}).complete("s", "u")
    assert got["x-title"] == "Priorscope" and got["authorization"] == "Bearer sk-secret"


def test_connection_error_is_actionable():
    def h(req):
        raise httpx.ConnectError("refused")
    with pytest.raises(ProviderError) as e:
        make(handler=h, base_url="http://127.0.0.1:11434").complete("s", "u")
    assert "Is the server running" in str(e.value)


def test_ollama_falls_back_to_plain_json_format():
    seen = []

    def h(req):
        b = json.loads(req.content)
        seen.append(b["format"])
        if isinstance(b["format"], dict):
            return httpx.Response(400, text="invalid format")
        return httpx.Response(200, json={"model": "m", "message": {"content": "{}"}})

    make("ollama", handler=h, base_url="http://127.0.0.1:11434").complete("s", "u", json_schema={"type": "object"})
    assert seen[-1] == "json" and isinstance(seen[0], dict)


def test_reasoning_blocks_are_stripped_before_json_parsing():
    assert extract_json('<think>maybe {"a": 0} first</think>\n{"a": 1}') == {"a": 1}
    assert extract_json('<thinking>x</thinking>```json\n{"b": 2}\n```') == {"b": 2}


# ---------------------------------------------------------------- additive schema upgrade
def test_old_database_gains_new_columns(tmp_path):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(64) NOT NULL, password_hash TEXT NOT NULL,
            is_admin BOOLEAN, created_at DATETIME, theme VARCHAR(8));
        CREATE TABLE provider_profiles (id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL, name VARCHAR(100) NOT NULL,
            adapter VARCHAR(32) NOT NULL, base_url VARCHAR(500), api_key_enc TEXT, key_hint VARCHAR(8), model VARCHAR(200),
            embed_model VARCHAR(200), is_local BOOLEAN, is_default BOOLEAN);
        INSERT INTO users (id, username, password_hash, is_admin) VALUES (1, 'a', 'x', 1);
        INSERT INTO provider_profiles (id, owner_id, name, adapter, base_url, model) VALUES (1, 1, 'old', 'ollama', '', 'm');
    """)
    con.commit(); con.close()
    eng = make_engine(path)
    with make_sessionmaker(eng)() as db:
        p = db.get(ProviderProfile, 1)
        assert p.name == "old" and p.preset == "" and p.extra_headers == {}
    eng.dispose()
    eng2 = make_engine(path)       # idempotent
    eng2.dispose()


def test_provider_docs_are_generated_from_the_catalogue():
    import subprocess, sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    r = subprocess.run([sys.executable, str(root / "scripts" / "gen_provider_docs.py"), "--check"])
    assert r.returncode == 0, "docs/PROVIDERS.md is out of date: run scripts/gen_provider_docs.py"
