"""Sandbox wrapper: OS-level network block + Node permission model + Pyodide.

Run is only allowed when the network block has been *proved* by a probe on this machine.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

RUNNER = Path(__file__).with_name("runner.mjs")
PYODIDE_VERSION = "0.27.7"
PROBE_MARK = "PRIORSCOPE_PROBE"
RESULT_MARK = "PRIORSCOPE_RESULT "
DEFAULT_PACKAGES = ["numpy", "pandas", "scipy", "scikit-learn", "matplotlib"]


@dataclass
class SandboxStatus:
    available: bool
    reason: str
    node: str = ""
    runtime_dir: str = ""
    wrapper: str = ""            # bwrap | unshare | sandbox-exec | none
    network_blocked: bool = False
    packages_installed: list[str] = field(default_factory=list)
    allow_unverified: bool = False
    advice: list[str] = field(default_factory=list)


def runtime_dir(data_dir: Path) -> Path:
    return Path(os.environ.get("PRIORSCOPE_SANDBOX_DIR") or (data_dir / "sandbox"))


def installed_packages(rt: Path) -> list[str]:
    """Default packages whose wheel files are present next to pyodide.asm.wasm."""
    lock = rt / "node_modules" / "pyodide" / "pyodide-lock.json"
    try:
        pk = json.loads(lock.read_text("utf-8"))["packages"]
    except (OSError, ValueError, KeyError):
        return []
    base = rt / "node_modules" / "pyodide"
    return sorted(n for n in DEFAULT_PACKAGES if n in pk and (base / pk[n]["file_name"]).exists())


def _node_version(node: str) -> tuple[int, ...]:
    try:
        out = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10).stdout.strip()
        return tuple(int(x) for x in out.lstrip("v").split("."))
    except (OSError, ValueError, subprocess.SubprocessError):
        return (0,)


def _wrappers() -> list[tuple[str, list[str]]]:
    system = platform.system()
    out: list[tuple[str, list[str]]] = []
    if system == "Linux":
        if shutil.which("bwrap"):
            out.append(("bwrap", ["bwrap", "--unshare-net", "--die-with-parent", "--ro-bind", "/", "/",
                                  "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp"]))
        if shutil.which("unshare"):
            out.append(("unshare", ["unshare", "-n"]))
            out.append(("unshare-user", ["unshare", "-rn"]))
    elif system == "Darwin" and shutil.which("sandbox-exec"):
        out.append(("sandbox-exec", ["sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"]))
    return out


def _node_cmd(node: str, rt: Path, spec: Path, extra_read: list[Path], heap_mb: int) -> list[str]:
    reads = [str(rt), str(spec.parent), str(RUNNER.parent)] + [str(p) for p in extra_read]
    return [node, "--permission", *(f"--allow-fs-read={p}" for p in reads),
            f"--max-old-space-size={heap_mb}", str(RUNNER), str(rt), str(spec)]


def _probe(wrapper: list[str], node: str) -> bool:
    """True only if a TCP connection to a live local listener FAILS inside the wrapper
    while the same connection succeeds without it (so a broken probe cannot pass by accident)."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(8)
    port = srv.getsockname()[1]
    stop = threading.Event()

    def accept():
        srv.settimeout(0.2)
        while not stop.is_set():
            try:
                c, _ = srv.accept()
                c.close()
            except (socket.timeout, OSError):
                pass
    t = threading.Thread(target=accept, daemon=True)
    t.start()
    try:
        with tempfile.TemporaryDirectory() as d:
            spec = Path(d) / "probe.json"
            spec.write_text(json.dumps({"mode": "probe", "port": port}))

            def run(prefix):
                cmd = prefix + [node, "--permission", f"--allow-fs-read={d}", f"--allow-fs-read={RUNNER.parent}",
                                str(RUNNER), d, str(spec)]
                try:
                    r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
                except (OSError, subprocess.SubprocessError):
                    return ""
                for line in r.stdout.splitlines():
                    if line.startswith(PROBE_MARK):
                        return line.split()[-1]
                return ""
            control = run([])
            inside = run(wrapper)
            return control == "connected" and inside == "blocked"
    finally:
        stop.set()
        srv.close()


_status_cache: dict[str, SandboxStatus] = {}


def detect(data_dir: Path, refresh: bool = False) -> SandboxStatus:
    key = str(data_dir)
    if key in _status_cache and not refresh:
        return _status_cache[key]
    st = _detect(data_dir)
    _status_cache[key] = st
    return st


def _detect(data_dir: Path) -> SandboxStatus:
    allow = os.environ.get("PRIORSCOPE_SANDBOX_ALLOW_UNVERIFIED", "0") == "1"
    node = shutil.which("node")
    rt = runtime_dir(data_dir)
    advice: list[str] = []
    if not node or _node_version(node) < (20,):
        return SandboxStatus(False, "Node.js 20 or newer is not installed (needed only for running experiments).",
                             advice=["Install Node.js 22 LTS from nodejs.org, then run: priorscope sandbox-install"])
    if not (rt / "node_modules" / "pyodide" / "pyodide.mjs").exists():
        return SandboxStatus(False, "The Pyodide runtime is not installed.", node=node, runtime_dir=str(rt),
                             advice=["Run: priorscope sandbox-install"])
    pkgs = installed_packages(rt)
    chosen = ""
    for name, w in _wrappers():
        if _probe(w, node):
            chosen = name
            break
    if chosen:
        return SandboxStatus(True, f"Network blocked by the operating system ({chosen}); verified by probe.",
                             node=node, runtime_dir=str(rt), wrapper=chosen, network_blocked=True,
                             packages_installed=pkgs)
    if platform.system() == "Windows":
        advice.append("Windows has no built-in per-process network block. Use WSL2 (install Priorscope inside "
                      "WSL), or set PRIORSCOPE_SANDBOX_ALLOW_UNVERIFIED=1 to run approved code with "
                      "software-level protections only (network NOT blocked by the OS).")
    else:
        advice.append("Install bubblewrap (apt install bubblewrap) or allow user namespaces, then restart.")
    if allow:
        return SandboxStatus(True, "UNVERIFIED: the OS could not block the network; running with software "
                                   "protections only, as you allowed.", node=node, runtime_dir=str(rt),
                             wrapper="none", network_blocked=False, packages_installed=pkgs,
                             allow_unverified=True, advice=advice)
    return SandboxStatus(False, "No way to prove the network is blocked on this machine, so running is disabled.",
                         node=node, runtime_dir=str(rt), packages_installed=pkgs, advice=advice)


def _rss_mb(pid: int) -> float | None:
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024
    except OSError:
        return None
    return None


def _kill_tree(p: subprocess.Popen) -> None:
    try:
        if platform.system() == "Windows":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
        else:
            os.killpg(p.pid, 9)
    except (OSError, ProcessLookupError):
        pass


def run_cells(data_dir: Path, cells: list[str], *, packages: list[str] | None = None,
              data_files: list[dict] | None = None, timeout_s: int = 60, memory_mb: int = 1024) -> dict:
    st = detect(data_dir)
    if not st.available:
        return {"ok": False, "error": st.reason, "advice": st.advice}
    rt = Path(st.runtime_dir)
    pkg_dir = rt / "node_modules" / "pyodide"
    wrapper = dict(_wrappers()).get(st.wrapper, [])
    with tempfile.TemporaryDirectory() as d:
        spec = Path(d) / "spec.json"
        spec.write_text(json.dumps({
            "cells": cells, "packages": [p for p in (packages or []) if p in DEFAULT_PACKAGES],
            "packageDir": "", "dataFiles": data_files or []}))
        reads = [Path(f["path"]).parent for f in (data_files or [])]
        cmd = wrapper + _node_cmd(st.node, rt, spec, reads, heap_mb=max(256, memory_mb))
        popen_kw = {"creationflags": 0x00000200} if platform.system() == "Windows" else {"start_new_session": True}
        t0 = time.time()
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, **popen_kw)
        killed = ""
        peak = 0.0

        def watch():
            nonlocal killed, peak
            while p.poll() is None:
                if time.time() - t0 > timeout_s:
                    killed = f"Stopped: exceeded the {timeout_s}s time limit."
                    _kill_tree(p)
                    return
                rss = _rss_mb(p.pid)
                if rss:
                    peak = max(peak, rss)
                    if rss > memory_mb * 2.5:  # WASM linear memory is outside the JS heap cap
                        killed = f"Stopped: exceeded the {memory_mb} MB memory limit."
                        _kill_tree(p)
                        return
                time.sleep(0.1)
        w = threading.Thread(target=watch, daemon=True)
        w.start()
        try:
            out, err = p.communicate(timeout=timeout_s + 15)
        except subprocess.TimeoutExpired:
            _kill_tree(p)
            out, err = p.communicate()
            killed = killed or f"Stopped: exceeded the {timeout_s}s time limit."
        w.join(timeout=1)
    res = None
    for line in (out or "").splitlines():
        if line.startswith(RESULT_MARK):
            res = json.loads(line[len(RESULT_MARK):])
    base = {"sandbox": {"wrapper": st.wrapper, "network_blocked": st.network_blocked,
                        "timeout_s": timeout_s, "memory_mb": memory_mb,
                        "unverified": st.allow_unverified, "peak_rss_mb": round(peak)}}
    if killed:
        return {"ok": False, "error": killed, **base}
    if res is None:
        return {"ok": False, "error": "The runner produced no result: " + (err or out or "")[-400:], **base}
    return {"ok": True, **res, **base}
