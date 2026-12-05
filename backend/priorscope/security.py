"""Password hashing, sessions, CSRF, login throttling, key encryption, SSRF guard."""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import ipaddress
import secrets
import socket
from urllib.parse import urlparse

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .db import LoginAttempt, SessionRow, User, now

_ph = PasswordHasher()  # Argon2id by default
SESSION_TTL = dt.timedelta(days=7)
MAX_FAILS = 5
LOCK_WINDOW = dt.timedelta(minutes=15)
MIN_PASSWORD = 10


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(h: str, pw: str) -> bool:
    try:
        return _ph.verify(h, pw)
    except (VerifyMismatchError, InvalidHashError):
        return False


def check_password_policy(pw: str) -> str | None:
    if len(pw) < MIN_PASSWORD:
        return f"Password must be at least {MIN_PASSWORD} characters."
    if len(pw) > 256:
        return "Password too long."
    return None


def _hash_token(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def create_session(db: Session, user_id: int) -> tuple[str, str]:
    """Always issues a fresh token (no session fixation). Returns (token, csrf)."""
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    db.add(SessionRow(token_hash=_hash_token(token), csrf_token=csrf, user_id=user_id,
                      expires_at=now() + SESSION_TTL))
    db.commit()
    return token, csrf


def get_session(db: Session, token: str | None) -> SessionRow | None:
    if not token:
        return None
    row = db.scalar(select(SessionRow).where(SessionRow.token_hash == _hash_token(token)))
    if row is None:
        return None
    if row.expires_at < now():
        db.delete(row)
        db.commit()
        return None
    return row


def destroy_session(db: Session, token: str | None) -> None:
    if token:
        db.execute(delete(SessionRow).where(SessionRow.token_hash == _hash_token(token)))
        db.commit()


def destroy_user_sessions(db: Session, user_id: int) -> None:
    db.execute(delete(SessionRow).where(SessionRow.user_id == user_id))
    db.commit()


def csrf_ok(row: SessionRow, header: str | None) -> bool:
    return bool(header) and secrets.compare_digest(row.csrf_token, header)


# --- login throttling -------------------------------------------------------
def throttle_key(username: str, ip: str) -> str:
    return f"{username.lower()}|{ip}"


def is_locked(db: Session, key: str) -> bool:
    since = now() - LOCK_WINDOW
    n = db.scalar(select(func.count()).select_from(LoginAttempt)
                  .where(LoginAttempt.key == key, LoginAttempt.at >= since))
    return (n or 0) >= MAX_FAILS


def record_failure(db: Session, key: str) -> None:
    db.add(LoginAttempt(key=key))
    db.commit()


def clear_failures(db: Session, key: str) -> None:
    db.execute(delete(LoginAttempt).where(LoginAttempt.key == key))
    db.commit()


# Constant-work decoy so unknown usernames cost the same as wrong passwords.
_DECOY = _ph.hash("decoy-password-for-timing")


def authenticate(db: Session, username: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.username == username))
    if user is None:
        verify_password(_DECOY, password)
        return None
    return user if verify_password(user.password_hash, password) else None


# --- API-key encryption -----------------------------------------------------
def _fernet(secret_key: str) -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(("keys|" + secret_key).encode()).digest()))


def encrypt_secret(secret_key: str, plain: str) -> str:
    return _fernet(secret_key).encrypt(plain.encode()).decode() if plain else ""


def decrypt_secret(secret_key: str, enc: str) -> str:
    if not enc:
        return ""
    try:
        return _fernet(secret_key).decrypt(enc.encode()).decode()
    except InvalidToken:
        return ""


def key_hint(plain: str) -> str:
    return plain[-4:] if len(plain) >= 8 else ("*" * len(plain) if plain else "")


# --- SSRF guard for user-supplied provider URLs -------------------------------
def is_loopback_host(host: str) -> bool:
    if host in ("localhost",):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def validate_provider_url(url: str, allow_private: bool) -> str | None:
    """Return an error message, or None if the URL is acceptable."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return "URL must start with http:// or https:// and contain a host."
    if allow_private:
        return None
    host = p.hostname
    try:
        infos = socket.getaddrinfo(host, p.port or (443 if p.scheme == "https" else 80))
    except socket.gaierror:
        return "Host could not be resolved."
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return "Private or internal addresses are blocked by the administrator."
    return None
