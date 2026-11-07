"""Command line: serve, create-admin, reset-password, list-users, doctor, backup, restore, sandbox-install, uninstall."""
from __future__ import annotations

import argparse
import re
import getpass
import json
import shutil
import socket
import sqlite3
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from . import __version__, hardware, security
from .config import load_settings
from .db import User, make_engine, make_sessionmaker

BACKUP_FORMAT = "priorscope-backup"


def _settings(args):
    return load_settings(args.data)


def cmd_serve(args) -> int:
    import uvicorn
    from .api.app import create_app
    s = _settings(args)
    if args.host:
        s.host = args.host
    if args.port:
        s.port = args.port
    if args.open_signup:
        s.open_signup = True
    if s.host not in ("127.0.0.1", "localhost", "::1"):
        print(f"WARNING: binding to {s.host} exposes Priorscope to your network. "
              "It is designed for 127.0.0.1 only.", file=sys.stderr)
    if not _port_free(s.host, s.port):
        print(f"Port {s.port} is already in use (maybe Priorscope is already running).\n"
              f"Open http://{s.host}:{s.port} to check, or start on another port:  priorscope serve --port {s.port + 1}",
              file=sys.stderr)
        return 1
    url = f"http://{s.host}:{s.port}"
    print(f"Priorscope {__version__}\nOpen  {url}   (your browser should open by itself)\nData  {s.data_dir}\nPress Ctrl+C to stop.")
    if not args.no_open:
        import threading
        import webbrowser
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(create_app(s), host=s.host, port=s.port, log_level="warning")
    return 0


def cmd_reset_password(args) -> int:
    """Set a new password for an existing account. Works from the terminal of the computer that holds the data."""
    s = _settings(args)
    engine = make_engine(s.db_path)
    sm = make_sessionmaker(engine)
    try:
        with sm() as db:
            users = db.query(User).order_by(User.id).all()
            if not users:
                print("No accounts yet. Run priorscope serve and create the first one in the browser.", file=sys.stderr)
                return 2
            name = args.username or (users[0].username if len(users) == 1 else input("Username (" + ", ".join(u.username for u in users) + "): ").strip())
            u = next((x for x in users if x.username == name), None)
            if u is None:
                print(f"No account named '{name}'. Accounts here: {', '.join(x.username for x in users)}", file=sys.stderr)
                return 2
            pw = args.password or getpass.getpass(f"New password for {u.username} (min 10 chars): ")
            err = security.check_password_policy(pw)
            if err:
                print(err, file=sys.stderr)
                return 2
            u.password_hash = security.hash_password(pw)
            db.commit()
            security.destroy_user_sessions(db, u.id)
            print(f"Password changed for '{u.username}'. Sign in with it now.")
    finally:
        engine.dispose()
    return 0


def cmd_list_users(args) -> int:
    s = _settings(args)
    engine = make_engine(s.db_path)
    sm = make_sessionmaker(engine)
    try:
        with sm() as db:
            users = db.query(User).order_by(User.id).all()
            print(f"Data folder: {s.data_dir}")
            print("\n".join(f"  {u.username}{'  (administrator)' if u.is_admin else ''}" for u in users) or "  (no accounts yet)")
    finally:
        engine.dispose()
    return 0


def cmd_create_admin(args) -> int:
    s = _settings(args)
    engine = make_engine(s.db_path)
    sm = make_sessionmaker(engine)
    name = args.username or input("Admin username: ").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.\-]{3,64}", name):
        print("Usernames need 3 to 64 letters, digits, dots, dashes or underscores (otherwise the sign-in form rejects them).", file=sys.stderr)
        return 2
    pw = args.password or getpass.getpass("Password (min 10 chars): ")
    err = security.check_password_policy(pw)
    if err:
        print(err, file=sys.stderr)
        return 2
    try:
        with sm() as db:
            if db.query(User).filter_by(username=name).first():
                print("That user already exists.", file=sys.stderr)
                return 2
            db.add(User(username=name, password_hash=security.hash_password(pw), is_admin=True))
            db.commit()
    finally:
        engine.dispose()          # release the file so backup/restore in the same process is safe
    print(f"Created admin '{name}'.")
    return 0


def _port_free(host: str, port: int) -> bool:
    with socket.socket() as sk:
        sk.settimeout(0.5)
        return sk.connect_ex((host, port)) != 0


def cmd_doctor(args) -> int:
    s = _settings(args)
    ok = True

    def line(name, good, detail, fix="", required=True):
        nonlocal ok
        ok &= good or not required
        print(f"[{'ok' if good else ('FAIL' if required else 'warn')}] {name}: {detail}")
        if not good and fix:
            print(f"       fix: {fix}")

    line("Python", sys.version_info >= (3, 11), sys.version.split()[0], "Install Python 3.11 or newer (uv does this for you).")
    try:
        eng = make_engine(s.db_path)
        eng.connect().close()
        eng.dispose()
        line("Database", True, str(s.db_path))
    except Exception as e:  # noqa: BLE001
        line("Database", False, type(e).__name__, "Make sure the data folder is writable and not full.")
    free = hardware.disk_free_gb(s.data_dir)
    line("Disk", free >= 1, f"{free} GB free", "Free at least 1 GB or choose another data folder (--data).")
    ram = hardware.total_ram_gb()
    line("Memory", ram is None or ram >= 6, f"{ram} GB" if ram else "unknown",
         "Under 6 GB: use search-only mode or a remote endpoint.")
    from .api.app import MEDIA_TYPES, STATIC
    idx = STATIC / "index.html"
    line("Web interface", idx.is_file(), "built" if idx.is_file() else "NOT built",
         "Install Node.js 20+, then run the installer again (install.cmd / ./install.sh).")
    if idx.is_file():
        import re
        missing = [a for a in re.findall(r'(?:src|href)="/(assets/[^"]+)"', idx.read_text("utf-8")) if not (STATIC / a).is_file()]
        line("Web interface files", not missing, "complete" if not missing else f"missing {missing[0]}", "Reinstall: run the installer again.")
    import mimetypes
    os_js = (mimetypes.guess_type("x.js")[0] or "unknown")
    print(f"[info] This computer labels .js files as '{os_js}'" + (" (Priorscope ignores this and serves the correct type)" if "javascript" not in os_js else ""))
    line("Port", _port_free(s.host, s.port), f"{s.host}:{s.port}",
         "Something is already listening there. Stop it or set PRIORSCOPE_PORT.")
    line("Bind address", s.host in ("127.0.0.1", "localhost", "::1"), s.host, "Set PRIORSCOPE_HOST=127.0.0.1.")
    # model server (Ollama default)
    try:
        import httpx
        r = httpx.get("http://127.0.0.1:11434/api/tags", timeout=2)
        names = [m["name"] for m in r.json().get("models", [])]
        line("Ollama", True, f"running, {len(names)} model(s)" + (": " + ", ".join(names[:5]) if names else ""),
             "")
        if not names:
            line("Ollama models", False, "none installed", "Run: ollama pull qwen2.5:7b (or a smaller one, see guidance below).",
                 required=False)
    except Exception:  # noqa: BLE001
        line("Ollama", False, "not reachable at 127.0.0.1:11434",
             "Install Ollama from ollama.com and start it, or add a remote provider in the app (Models page).",
             required=False)
    gpu = hardware.gpu_label()
    print(f"[info] Acceleration: {gpu or 'none detected (CPU only)'}")
    g = hardware.guidance(ram, bool(gpu))
    print(f"       model guidance: {g['suggestion']}")
    from .sandbox import run as sandbox
    st = sandbox.detect(s.data_dir)
    print(f"[{'ok' if st.available else 'info'}] Experiment sandbox: {st.reason}")
    for a in st.advice:
        print(f"       {a}")
    print("\nAll required checks passed." if ok else "\nSome checks failed; see the fixes above.")
    return 0 if ok else 1


def cmd_backup(args) -> int:
    s = _settings(args)
    out = Path(args.out or f"priorscope-backup-{datetime.now():%Y%m%d-%H%M%S}.zip").resolve()
    with tempfile.TemporaryDirectory() as d:
        snap = Path(d) / "priorscope.db"
        src, dst = sqlite3.connect(s.db_path), sqlite3.connect(snap)
        with dst:
            src.backup(dst)          # consistent snapshot even while the app is running
        src.close(); dst.close()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("backup.json", json.dumps({"format": BACKUP_FORMAT, "version": __version__,
                                                  "at": datetime.now().isoformat()}))
            z.write(snap, "priorscope.db")
            for name in (".env", "runtime.json"):
                if (s.data_dir / name).exists():
                    z.write(s.data_dir / name, name)
    print(f"Backup written to {out}\nIt contains your secret key (needed to read saved API keys); keep it private.")
    return 0


def cmd_restore(args) -> int:
    s = _settings(args)
    zp = Path(args.file)
    try:
        z = zipfile.ZipFile(zp)
        meta = json.loads(z.read("backup.json"))
        assert meta.get("format") == BACKUP_FORMAT and "priorscope.db" in z.namelist()
    except (OSError, KeyError, ValueError, AssertionError, zipfile.BadZipFile):
        print("That file is not a Priorscope backup.", file=sys.stderr)
        return 2
    if not _port_free(s.host, s.port):
        print("Priorscope appears to be running. Stop it before restoring.", file=sys.stderr)
        return 2
    if s.db_path.exists():
        pre = s.data_dir / f"pre-restore-{datetime.now():%Y%m%d-%H%M%S}.zip"
        args.out = str(pre)
        cmd_backup(args)
        print(f"Your current data was saved to {pre} first.")
    with tempfile.TemporaryDirectory() as d:
        z.extract("priorscope.db", d)
        for name in (".env", "runtime.json"):
            if name in z.namelist():
                z.extract(name, d)
        for ext in ("-wal", "-shm"):
            Path(str(s.db_path) + ext).unlink(missing_ok=True)
        shutil.copy2(Path(d) / "priorscope.db", s.db_path)
        for name in (".env", "runtime.json"):
            if (Path(d) / name).exists():
                shutil.copy2(Path(d) / name, s.data_dir / name)
    print("Restored. Start Priorscope again.")
    return 0


def cmd_sandbox_install(args) -> int:
    from .sandbox import install
    try:
        install.install(_settings(args).data_dir)
    except Exception as e:  # noqa: BLE001
        print(f"Sandbox install failed: {e}", file=sys.stderr)
        return 1
    return 0


def cmd_uninstall(args) -> int:
    s = _settings(args)
    if args.purge:
        if input(f"Delete ALL data in {s.data_dir}? Type 'delete' to confirm: ").strip() != "delete":
            print("Cancelled.")
            return 1
        shutil.rmtree(s.data_dir, ignore_errors=True)
        print("Data deleted.")
    else:
        print(f"Your data is kept in {s.data_dir}. Use --purge to delete it.")
    print("Now remove the program folder and (optionally) the uv tool: 'uv tool uninstall priorscope'.")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="priorscope", description="Local-first research-idea novelty checker.")
    p.add_argument("--data", help="data folder (default: your user application-data folder, or $PRIORSCOPE_DATA)")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("serve", help="start the app")
    sp.add_argument("--host"); sp.add_argument("--port", type=int)
    sp.add_argument("--no-open", action="store_true", help="do not open the browser automatically")
    sp.add_argument("--open-signup", action="store_true", help="let people create their own (non-admin) accounts on the sign-in page")
    sp.add_argument("--open", action="store_true", help=argparse.SUPPRESS)   # old spelling; opening is now the default
    sp.set_defaults(fn=cmd_serve)
    sp = sub.add_parser("create-admin", help="create an administrator account")
    sp.add_argument("--username"); sp.add_argument("--password")
    sp.set_defaults(fn=cmd_create_admin)
    sp = sub.add_parser("reset-password", help="set a new password for an account (forgot it?)")
    sp.add_argument("--username"); sp.add_argument("--password")
    sp.set_defaults(fn=cmd_reset_password)
    sub.add_parser("list-users", help="show which accounts exist in this data folder").set_defaults(fn=cmd_list_users)
    sub.add_parser("doctor", help="diagnose problems and say how to fix them").set_defaults(fn=cmd_doctor)
    sp = sub.add_parser("backup", help="write a backup zip")
    sp.add_argument("--out"); sp.set_defaults(fn=cmd_backup)
    sp = sub.add_parser("restore", help="restore from a backup zip")
    sp.add_argument("file"); sp.set_defaults(fn=cmd_restore)
    sub.add_parser("sandbox-install", help="install the experiment sandbox (needs Node.js and internet)").set_defaults(fn=cmd_sandbox_install)
    sp = sub.add_parser("uninstall", help="show how to uninstall; --purge deletes your data")
    sp.add_argument("--purge", action="store_true"); sp.set_defaults(fn=cmd_uninstall)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
