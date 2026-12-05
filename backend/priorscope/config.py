"""Settings loaded from environment / .env. Secrets are generated on first run."""
from __future__ import annotations

import os
import secrets
import sys
from dataclasses import dataclass, field
from pathlib import Path


def _read_dotenv(path: Path) -> dict[str, str]:
    """Parse KEY=VALUE lines. Never writes to os.environ, so two data folders cannot leak into each other."""
    out: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


@dataclass
class Settings:
    data_dir: Path
    host: str = "127.0.0.1"
    port: int = 8765
    secret_key: str = ""
    offline: bool = False
    contact_email: str = ""  # polite-pool identification for paper APIs (optional)
    allow_private_provider_urls: bool = True  # single-user default
    multi_user: bool = False
    open_signup: bool = False   # let anyone who can reach the app create a (non-admin) account
    db_path: Path = field(init=False)

    def __post_init__(self) -> None:
        self.data_dir = Path(self.data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "priorscope.db"


def default_data_dir() -> Path:
    """Where data lives when nothing says otherwise, so `priorscope serve` works from any folder.

    1. $PRIORSCOPE_DATA, 2. an existing ./data folder from an older install, 3. a per-user application folder."""
    if os.environ.get("PRIORSCOPE_DATA"):
        return Path(os.environ["PRIORSCOPE_DATA"])
    if (Path("data") / "priorscope.db").exists():
        return Path("data")
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Priorscope"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Priorscope"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "priorscope"


def load_settings(data_dir: str | os.PathLike | None = None) -> Settings:
    data = Path(data_dir or default_data_dir()).resolve()
    data.mkdir(parents=True, exist_ok=True)
    env_file = data / ".env"
    # precedence: real environment variables, then the data folder's .env
    env = {**_read_dotenv(env_file), **{k: v for k, v in os.environ.items() if k.startswith("PRIORSCOPE_")}}
    key = env.get("PRIORSCOPE_SECRET_KEY", "")
    if not key:
        key = secrets.token_urlsafe(48)
        with env_file.open("a", encoding="utf-8", newline="\n") as f:
            f.write(f"PRIORSCOPE_SECRET_KEY={key}\n")
        try:
            os.chmod(env_file, 0o600)
        except OSError:
            pass
    multi = env.get("PRIORSCOPE_MULTI_USER", "0") == "1"
    return Settings(
        data_dir=data,
        host=env.get("PRIORSCOPE_HOST", "127.0.0.1"),
        port=int(env.get("PRIORSCOPE_PORT", "8765")),
        secret_key=key,
        offline=env.get("PRIORSCOPE_OFFLINE", "0") == "1",
        contact_email=env.get("PRIORSCOPE_CONTACT_EMAIL", ""),
        multi_user=multi,
        open_signup=env.get("PRIORSCOPE_OPEN_SIGNUP", "0") == "1",
        allow_private_provider_urls=env.get("PRIORSCOPE_ALLOW_PRIVATE_URLS", "0" if multi else "1") == "1",
    )
