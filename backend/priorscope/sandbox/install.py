"""One-time, networked install of the sandbox runtime (the run itself never uses the network).

Needs Node.js + npm and internet access. Packages come from the official Pyodide CDN and every
file is checked against the sha256 in Pyodide's own lock file.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import httpx

from .run import DEFAULT_PACKAGES, PYODIDE_VERSION, installed_packages, runtime_dir

CDN = f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE_VERSION}/full/"


def _resolve(lock: dict, names: list[str]) -> list[str]:
    pk, seen, order = lock["packages"], set(), []

    def visit(n: str):
        n = n.lower()
        if n in seen or n not in pk:
            return
        seen.add(n)
        for d in pk[n].get("depends", []):
            visit(d)
        order.append(n)
    for n in names:
        visit(n)
    return order


def install(data_dir: Path, packages: list[str] | None = None, log=print, transport=None) -> None:
    rt = runtime_dir(data_dir)
    rt.mkdir(parents=True, exist_ok=True)
    npm = shutil.which("npm")
    if not npm:
        raise RuntimeError("npm was not found. Install Node.js 22 LTS from nodejs.org first.")
    log(f"Installing pyodide@{PYODIDE_VERSION} with npm into {rt} ...")
    (rt / "package.json").write_text('{"name":"priorscope-sandbox","private":true}\n')
    subprocess.run([npm, "install", "--no-audit", "--no-fund", "--prefix", str(rt), f"pyodide@{PYODIDE_VERSION}"],
                   check=True, timeout=600)
    pdir = rt / "node_modules" / "pyodide"
    lock = json.loads((pdir / "pyodide-lock.json").read_text("utf-8"))
    names = _resolve(lock, packages or DEFAULT_PACKAGES)
    log(f"Downloading {len(names)} packages from {CDN} ...")
    with httpx.Client(timeout=120, follow_redirects=True, transport=transport) as c:
        for n in names:
            meta = lock["packages"][n]
            dest = pdir / meta["file_name"]
            if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest() == meta["sha256"]:
                continue
            r = c.get(CDN + meta["file_name"])
            r.raise_for_status()
            if hashlib.sha256(r.content).hexdigest() != meta["sha256"]:
                raise RuntimeError(f"Checksum mismatch for {n}; refusing to install it.")
            dest.write_bytes(r.content)
            log(f"  {n}")
    log("Installed: " + ", ".join(installed_packages(rt)))
