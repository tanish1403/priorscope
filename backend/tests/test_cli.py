import sqlite3
import zipfile

from priorscope import cli
from priorscope.db import User


def run(data, *argv):
    return cli.main(["--data", str(data), *argv])


def users(data):
    return sorted(r[0] for r in sqlite3.connect(data / "priorscope.db").execute("select username from users"))


def test_create_admin_and_policy(tmp_path, capsys):
    assert run(tmp_path, "create-admin", "--username", "root1", "--password", "short") == 2
    assert run(tmp_path, "create-admin", "--username", "root1", "--password", "long-enough-pass") == 0
    assert run(tmp_path, "create-admin", "--username", "root1", "--password", "long-enough-pass") == 2
    assert users(tmp_path) == ["root1"]
    con = sqlite3.connect(tmp_path / "priorscope.db")
    h, adm = con.execute("select password_hash, is_admin from users").fetchone()
    assert h.startswith("$argon2id$") and adm == 1


def test_secret_generated_not_default(tmp_path):
    run(tmp_path, "create-admin", "--username", "root1", "--password", "long-enough-pass")
    env = (tmp_path / ".env").read_text()
    key = env.split("PRIORSCOPE_SECRET_KEY=")[1].strip()
    assert len(key) >= 48
    assert (tmp_path / ".env").stat().st_mode & 0o077 == 0     # owner-only on POSIX


def test_backup_restore_roundtrip(tmp_path):
    data = tmp_path / "d"
    run(data, "create-admin", "--username", "root1", "--password", "long-enough-pass")
    zp = tmp_path / "b.zip"
    assert run(data, "backup", "--out", str(zp)) == 0
    names = zipfile.ZipFile(zp).namelist()
    assert {"backup.json", "priorscope.db", ".env"} <= set(names)
    # damage the live data, then restore
    con = sqlite3.connect(data / "priorscope.db")
    con.execute("delete from users"); con.commit(); con.close()
    assert users(data) == []
    assert run(data, "restore", str(zp)) == 0
    assert users(data) == ["root1"]
    assert list(data.glob("pre-restore-*.zip"))          # the pre-restore safety copy exists


def test_restore_rejects_garbage(tmp_path):
    bad = tmp_path / "x.zip"
    bad.write_bytes(b"nope")
    assert run(tmp_path / "d", "restore", str(bad)) == 2
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("other.txt", "x")
    assert run(tmp_path / "d", "restore", str(bad)) == 2


def test_doctor_runs(tmp_path, capsys):
    run(tmp_path, "doctor")
    out = capsys.readouterr().out
    assert "Database" in out and "Ollama" in out and "fix:" in out or "All required" in out


def test_uninstall_keeps_data_by_default(tmp_path, capsys):
    run(tmp_path, "create-admin", "--username", "root1", "--password", "long-enough-pass")
    assert run(tmp_path, "uninstall") == 0
    assert (tmp_path / "priorscope.db").exists()


def test_serve_refuses_busy_port_with_advice(tmp_path, capsys):
    import socket
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0)); sk.listen()
        port = sk.getsockname()[1]
        assert cli.main(["--data", str(tmp_path), "serve", "--port", str(port)]) == 1
    assert "already in use" in capsys.readouterr().err


def test_hardware_snapshot_has_gpu_label(tmp_path):
    from priorscope import hardware
    snap = hardware.snapshot(tmp_path)
    assert isinstance(snap["gpu"], str) and "guidance" in snap


def test_reset_password_and_list_users(tmp_path, capsys):
    assert run(tmp_path, "create-admin", "--username", "me", "--password", "correct-horse-1") == 2     # too short to sign in with
    assert run(tmp_path, "create-admin", "--username", "mary", "--password", "correct-horse-1") == 0
    assert run(tmp_path, "list-users") == 0 and "mary  (administrator)" in capsys.readouterr().out
    assert run(tmp_path, "reset-password", "--username", "mary", "--password", "short") == 2          # policy applies
    assert run(tmp_path, "reset-password", "--username", "nobody", "--password", "a-new-long-pass") == 2
    assert "Accounts here: mary" in capsys.readouterr().err
    assert run(tmp_path, "reset-password", "--password", "a-new-long-pass") == 0                    # one account: no need to name it
    from priorscope.api.app import create_app
    from priorscope.config import Settings
    from fastapi.testclient import TestClient
    c = TestClient(create_app(Settings(data_dir=tmp_path, secret_key="k")), base_url="http://127.0.0.1")
    assert c.post("/api/auth/login", json={"username": "mary", "password": "correct-horse-1"}).status_code == 401
    assert c.post("/api/auth/login", json={"username": "mary", "password": "a-new-long-pass"}).status_code == 200
