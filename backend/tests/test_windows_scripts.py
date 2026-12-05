"""Static guards for the Windows scripts, which cannot be run in Linux CI. Each rule comes from a real failure
reported on Windows PowerShell 5.1."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PS1 = (ROOT / "tasks.ps1").read_text("utf-8")


def test_ps1_is_ascii_only():              # 5.1 reads BOM-less UTF-8 as ANSI and garbles other characters
    PS1.encode("ascii")


def test_ps1_does_not_turn_native_stderr_into_errors():
    assert '$ErrorActionPreference = "Stop"' not in PS1      # uv/npm print progress on stderr; 5.1 treats that as fatal
    assert "2>$null" not in PS1 and "2>&1" not in PS1


def test_ps1_options_reach_the_program():
    assert "[Parameter(" not in PS1 and "CmdletBinding" not in PS1   # otherwise --out is read as -OutVariable
    assert "@($args)" in PS1


def test_ps1_uses_npm_cmd_and_checks_exit_codes():
    assert "npm.cmd" in PS1 and "$LASTEXITCODE" in PS1


def test_cmd_wrappers_are_crlf_ascii_and_bypass_signing():
    for name in ("install.cmd", "tasks.cmd", "start.cmd"):
        raw = (ROOT / name).read_bytes()
        raw.decode("ascii")
        assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b""), f"{name} must use CRLF line endings"
    for name in ("install.cmd", "tasks.cmd"):
        assert b"-ExecutionPolicy Bypass" in (ROOT / name).read_bytes()
    assert b"priorscope serve" in (ROOT / "start.cmd").read_bytes()
