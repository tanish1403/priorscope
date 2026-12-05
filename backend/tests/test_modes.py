import os
import tempfile
import time
from pathlib import Path

import pytest

from priorscope.modes import notebooks
from priorscope.sandbox import run as sandbox

from .test_e2e import User, alice, app, bob, net, make_idea, wait_report  # noqa: F401

SANDBOX_DIR = os.environ.get("PRIORSCOPE_SANDBOX_DIR", "")
needs_sandbox = pytest.mark.skipif(
    not sandbox.detect(Path(tempfile.mkdtemp())).available,
    reason="sandbox runtime not installed / network block not provable on this machine")


# ---------------------------------------------------------------- number guard
def test_number_guard_flags_invented_numbers():
    ev = "mean 0.4999\nacc 0.8123\n"
    assert notebooks.unverified_numbers("Mean 0.4999, accuracy about 0.81.", ev) == []
    assert notebooks.unverified_numbers("Accuracy was 99.9% and mean 0.4999", ev) == ["99.9%"]
    assert notebooks.unverified_numbers("We used 3 seeds in step 2.", ev) == []        # small counts are not results
    assert notebooks.unverified_numbers("Loss fell to 0.31", ev) == ["0.31"]


def test_unexecuted_notebook_says_so_and_has_no_outputs():
    nb = notebooks.build_ipynb("T", ["print(1)"], None, {})
    assert "NOT been executed" in nb and '"outputs": []' in nb


def test_executed_notebook_outputs_come_from_run():
    run = {"ok": True, "cells": [{"stdout": "mean 0.5", "stderr": "", "result": None, "error": None}], "figures": []}
    nb = notebooks.build_ipynb("T", ["print('mean 0.5')"], run, {"network_blocked": True, "timeout_s": 60})
    assert "mean 0.5" in nb and "real run" in nb


def test_code_warnings():
    w = notebooks.check_code_safety(["import requests\nrequests.get('http://x')"])
    assert len(w) >= 2


# ---------------------------------------------------------------- sandbox (real runs)
@needs_sandbox
def test_sandbox_runs_code_and_returns_real_output():
    d = Path(tempfile.mkdtemp())
    r = sandbox.run_cells(d, ["x = sum(range(100))\nprint('total', x)", "x + 1"])
    assert r["ok"] and r["cells"][0]["stdout"] == "total 4950" and r["cells"][1]["result"] == "4951"
    assert r["sandbox"]["network_blocked"] is True


@needs_sandbox
def test_sandbox_stops_infinite_loop():
    t = time.time()
    r = sandbox.run_cells(Path(tempfile.mkdtemp()), ["while True: pass"], timeout_s=3)
    assert not r["ok"] and "time limit" in r["error"] and time.time() - t < 15


@needs_sandbox
def test_sandbox_memory_limit():
    r = sandbox.run_cells(Path(tempfile.mkdtemp()), ["x = bytearray(1500*1024*1024)"], memory_mb=256, timeout_s=30)
    assert not r["ok"] and "memory" in r["error"].lower()


@needs_sandbox
def test_sandbox_escape_attempts_fail():
    attack = (
        "import js\nout = {}\n"
        "for name, fn in {\n"
        "  'fetch': lambda: js.fetch('http://127.0.0.1:1/'),\n"
        "  'binding': lambda: js.process.binding('tcp_wrap'),\n"
        "  'host_file': lambda: open('/etc/hostname').read(),\n"
        "  'data_write': lambda: open('/data/x.txt', 'w').write('x'),\n"
        "  'import_net': lambda: js.eval('require')('net'),\n"
        "}.items():\n"
        "    try:\n        fn(); out[name] = 'ESCAPED'\n"
        "    except BaseException as e:\n        out[name] = 'blocked'\n"
        "print(out)")
    r = sandbox.run_cells(Path(tempfile.mkdtemp()), [attack])
    assert r["ok"], r
    out = r["cells"][0]["stdout"]
    assert "ESCAPED" not in out and out.count("blocked") == 5, out


@needs_sandbox
def test_sandbox_read_only_data_is_available():
    d = Path(tempfile.mkdtemp())
    f = d / "data.csv"
    f.write_text("a,b\n1,2\n")
    r = sandbox.run_cells(d, ["print(open('/data/data.csv').read().strip().splitlines()[1])"],
                          data_files=[{"name": "data.csv", "path": str(f)}])
    assert r["ok"] and r["cells"][0]["stdout"] == "1,2"


def test_sandbox_refuses_without_verified_network_block(monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox, "_wrappers", lambda: [])
    monkeypatch.delenv("PRIORSCOPE_SANDBOX_ALLOW_UNVERIFIED", raising=False)
    if not SANDBOX_DIR:
        pytest.skip("needs a runtime dir to reach the wrapper check")
    st = sandbox.detect(tmp_path, refresh=True)
    assert not st.available and "disabled" in st.reason
    assert sandbox.run_cells(tmp_path, ["print(1)"])["ok"] is False
    sandbox._status_cache.clear()


# ---------------------------------------------------------------- solver / researcher flows
def advance(u, pid, rid, edits=None, expect=200):
    r = u.req("POST", f"/api/projects/{pid}/runs/{rid}/advance", json={"edits": edits or {}})
    assert r.status_code == expect, r.text
    return r.json()


def wait_step(u, pid, rid, timeout=30):
    t = time.time()
    while time.time() - t < timeout:
        r = u.req("GET", f"/api/projects/{pid}/runs/{rid}").json()
        if r["status"] in ("awaiting_approval", "done", "failed"):
            return r
        time.sleep(0.1)
    raise AssertionError("step timed out")


def test_solver_flow_with_gates(alice, net):
    pid = alice.req("POST", "/api/projects", json={"name": "S", "mode": "solver"}).json()["id"]
    run = alice.req("POST", f"/api/projects/{pid}/runs", json={"kind": "solver", "topic": "Estimate depth from radar and a camera."}).json()
    rid = run["id"]
    assert run["status"] == "awaiting_approval" and run["step"] == "decompose"
    # nothing happens until the user approves
    assert not net.calls
    advance(alice, pid, rid)
    r = wait_step(alice, pid, rid)
    assert r["step"] == "search" and r["state"]["decompose"]["queries"]
    # user edits the queries, then approves the search
    advance(alice, pid, rid, {"queries": ["radar depth estimation"]})
    r = wait_step(alice, pid, rid)
    assert r["state"]["search"]["papers"][0]["title"] == "Radar Guided Depth"
    advance(alice, pid, rid)
    r = wait_step(alice, pid, rid)
    ap = r["state"]["approaches"]
    assert r["step"] == "baseline" and len(ap["approaches"]) == 1
    a = ap["approaches"][0]
    assert [p["title"] for p in a["papers"]] == ["Radar Guided Depth"]          # fake paper id 99 was dropped
    assert len(a["results"]) == 1 and a["results"][0]["verified"] and ap["dropped_results"] == 1
    assert 0 < a["score"] <= 1 and "0.40*support" in ap["score_formula"]
    assert "not verified" in ap["tradeoffs_label"].lower()
    advance(alice, pid, rid)
    r = wait_step(alice, pid, rid)
    assert r["step"] == "run" and r["state"]["baseline"]["executed"] is False
    nbs = alice.req("GET", f"/api/projects/{pid}/notebooks").json()
    assert nbs and not nbs[0]["executed"]
    nb = alice.req("GET", f"/api/projects/{pid}/notebooks/{nbs[0]['id']}/ipynb")
    assert "NOT been executed" in nb.text
    # going back undoes the last step
    b = alice.req("POST", f"/api/projects/{pid}/runs/{rid}/back").json()
    assert b["step"] == "baseline" and "baseline" not in b["state"]


@needs_sandbox
def test_solver_run_and_review_use_real_output_and_flag_invented_numbers(alice, net):
    pid = alice.req("POST", "/api/projects", json={"name": "S"}).json()["id"]
    rid = alice.req("POST", f"/api/projects/{pid}/runs", json={"kind": "solver", "topic": "Estimate depth from radar and a camera."}).json()["id"]
    for _ in range(4):                # decompose, search, approaches, baseline
        advance(alice, pid, rid)
        wait_step(alice, pid, rid)
    advance(alice, pid, rid)          # run
    r = wait_step(alice, pid, rid, timeout=90)
    run = r["state"]["run"]
    assert run["ok"], run
    assert run["cells"][1]["stdout"].startswith("mean ")
    real_mean = run["cells"][1]["stdout"].split()[1]
    advance(alice, pid, rid)          # review
    r = wait_step(alice, pid, rid)
    rv = r["state"]["review"]
    assert "99.9%" in rv["unverified_numbers"]             # the fake model invented it; code caught it
    assert "0.4999" in rv["unverified_numbers"] or real_mean == "0.4999"
    nbs = alice.req("GET", f"/api/projects/{pid}/notebooks").json()
    assert nbs[0]["executed"]
    ipynb = alice.req("GET", f"/api/projects/{pid}/notebooks/{nbs[0]['id']}/ipynb").text
    assert "real run" in ipynb and f"mean {real_mean}" in ipynb


def test_researcher_flow_runs_real_novelty_checks(alice, net):
    pid = alice.req("POST", "/api/projects", json={"name": "R", "mode": "researcher"}).json()["id"]
    rid = alice.req("POST", f"/api/projects/{pid}/runs", json={"kind": "researcher", "topic": "Find something new in radar-camera depth."}).json()["id"]
    for _ in range(4):                # decompose, search, map_field, directions
        advance(alice, pid, rid)
        r = wait_step(alice, pid, rid)
        assert r["status"] != "failed", r["state"].get("error")
    assert r["step"] == "novelty" and len(r["state"]["directions"]["directions"]) == 2
    # too many selections are refused
    advance(alice, pid, rid, {"selected": [0, 1, 2, 3]}, expect=422)
    advance(alice, pid, rid, {"selected": [0, 1]})
    r = wait_step(alice, pid, rid)
    items = r["state"]["novelty"]["items"]
    assert len(items) == 2
    for it in items:
        rep = wait_report(alice, pid, it["report_id"])
        assert rep["status"] == "done", rep["error"]
    advance(alice, pid, rid, {"choice": 1})
    r = wait_step(alice, pid, rid)
    assert r["step"] == "run" and r["state"]["design"]["direction"] == "Second"
    # editing the code before approving the run is allowed, bad edits are not
    advance(alice, pid, rid, {"cells": []}, expect=422)


def test_run_routes_are_per_user(alice, bob):
    pid = alice.req("POST", "/api/projects", json={"name": "S"}).json()["id"]
    rid = alice.req("POST", f"/api/projects/{pid}/runs", json={"kind": "solver", "topic": "A long enough problem statement."}).json()["id"]
    assert bob.req("GET", f"/api/projects/{pid}/runs/{rid}").status_code == 404
    assert bob.req("POST", f"/api/projects/{pid}/runs/{rid}/advance", json={}).status_code == 404
