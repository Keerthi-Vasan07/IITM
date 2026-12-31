"""Authentication, session management, RBAC, CSRF protection, and CLI admin provisioning.

Security properties:
  - Passwords hashed with werkzeug.security (scrypt / pbkdf2:sha256 fallback) with random per-user salt.
  - No plain-text passwords, no hardcoded default admin password, no public registration.
  - Server-side sessions stored in SQLite by SHA-256 hash of a 256-bit random token.
  - Per-session CSRF token validated with hmac.compare_digest on state-changing requests.
  - Sliding-window rate limiting on login attempts to deter brute-force attacks.
  - All operations logged via centralized backend.logging_config (never logging secrets).
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

from werkzeug.security import check_password_hash, generate_password_hash

from .logging_config import get_logger

_log = get_logger("AUTH")

ROLES = ("ADMIN", "EDITOR", "VIEWER")
SESSION_COOKIE = "iitm_session"
CSRF_HEADER = "X-CSRF-Token"
USERNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{2,63}$")
MIN_PASSWORD_LEN = 8
MAX_LOGIN_ATTEMPTS = 5
RATE_WINDOW_SEC = 300.0
DEFAULT_SESSION_HOURS = 12

_AUTH_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id            TEXT PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('ADMIN', 'EDITOR', 'VIEWER')),
    is_active     INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    last_login    TEXT
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL,
    csrf_token TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at);
"""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def _parse_iso(val: str | None) -> datetime | None:
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(val)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _hash_password(password: str) -> str:
    try:
        return generate_password_hash(password, method="scrypt")
    except (ValueError, NotImplementedError):
        return generate_password_hash(password, method="pbkdf2:sha256:600000")


def load_dotenv_file(env_path: str | Path | None = None) -> None:
    """Minimal .env loader (never overwrites already-set environment variables)."""
    path = Path(env_path) if env_path else Path(__file__).resolve().parent.parent / ".env"
    if not path.is_file():
        return
    try:
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            key = k.strip()
            val = v.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
    except OSError:
        _log.warning("Could not read .env file at %s", path)


def session_ttl_hours() -> int:
    try:
        return max(1, min(168, int(os.environ.get("IITM_SESSION_HOURS", DEFAULT_SESSION_HOURS))))
    except (TypeError, ValueError):
        return DEFAULT_SESSION_HOURS


def cookie_secure_flag(is_https: bool = False) -> bool:
    env = os.environ.get("IITM_COOKIE_SECURE", "").strip().lower()
    if env in ("1", "true", "yes"):
        return True
    if env in ("0", "false", "no"):
        return False
    return bool(is_https)


def validate_username(username: str) -> str:
    u = (username or "").strip()
    if not USERNAME_RE.match(u):
        raise ValueError("Username must be 3-64 characters and start with a letter or digit (letters, digits, ., _, @, -).")
    return u


def validate_password(password: str) -> str:
    p = password or ""
    if len(p) < MIN_PASSWORD_LEN:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LEN} characters long.")
    if p.lower() == p.upper():
        raise ValueError("Password must include at least one letter.")
    if not any(ch.isdigit() for ch in p):
        raise ValueError("Password must include at least one digit.")
    return p


class RateLimiter:
    """Thread-safe sliding-window failed-login rate limiter."""

    def __init__(self, max_attempts: int = MAX_LOGIN_ATTEMPTS, window_sec: float = RATE_WINDOW_SEC):
        self.max_attempts = max_attempts
        self.window_sec = window_sec
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, dq: deque[float], now: float) -> None:
        cutoff = now - self.window_sec
        while dq and dq[0] < cutoff:
            dq.popleft()

    def check(self, key: str) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        with self._lock:
            dq = self._hits[key]
            self._prune(dq, now)
            if len(dq) >= self.max_attempts:
                retry = max(1, int(self.window_sec - (now - dq[0])))
                return False, retry
            return True, 0

    def record_failure(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            dq = self._hits[key]
            self._prune(dq, now)
            dq.append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)


class AuthService:
    """User and session persistence layered safely onto the existing SQLite database."""

    def __init__(self, db):
        self.db = db
        self.limiter = RateLimiter()
        self._init_schema()

    def _init_schema(self) -> None:
        with self.db.tx() as conn:
            conn.executescript(_AUTH_SCHEMA_SQL)

    @staticmethod
    def _public_user(row) -> dict:
        return dict(
            id=row["id"],
            username=row["username"],
            role=row["role"],
            is_active=bool(row["is_active"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            last_login=row["last_login"],
        )

    def has_admin(self) -> bool:
        with self.db.tx() as conn:
            row = conn.execute("SELECT 1 FROM users WHERE role='ADMIN' LIMIT 1").fetchone()
            return row is not None

    def active_admin_count(self) -> int:
        with self.db.tx() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM users WHERE role='ADMIN' AND is_active=1").fetchone()
            return int(row["n"]) if row else 0

    def provision_admin_from_env(self) -> dict | None:
        """Create the single initial ADMIN account from ADMIN_USERNAME / ADMIN_PASSWORD if none exists."""
        load_dotenv_file()
        if self.has_admin():
            return None
        username = (os.environ.get("ADMIN_USERNAME") or "").strip()
        password = os.environ.get("ADMIN_PASSWORD") or ""
        if not username or not password:
            _log.warning("No ADMIN account exists yet. Configure ADMIN_USERNAME and ADMIN_PASSWORD or run: python -m backend.auth create-admin")
            return None
        user = self.create_user(username, password, role="ADMIN", actor="system-env")
        _log.info("Initial ADMIN account provisioned for username='%s' (id=%s)", user["username"], user["id"])
        return user

    # ------------------------------------------------------------------ users
    def list_users(self) -> list[dict]:
        with self.db.tx() as conn:
            rows = conn.execute(
                "SELECT id, username, role, is_active, created_at, updated_at, last_login "
                "FROM users ORDER BY CASE role WHEN 'ADMIN' THEN 0 WHEN 'EDITOR' THEN 1 ELSE 2 END, username COLLATE NOCASE"
            ).fetchall()
            return [self._public_user(r) for r in rows]

    def get_user(self, user_id: str) -> dict | None:
        with self.db.tx() as conn:
            row = conn.execute(
                "SELECT id, username, role, is_active, created_at, updated_at, last_login FROM users WHERE id=?",
                (user_id,),
            ).fetchone()
            return self._public_user(row) if row else None

    def create_user(self, username: str, password: str, role: str = "VIEWER", *, actor: str = "admin") -> dict:
        u = validate_username(username)
        p = validate_password(password)
        r = (role or "").strip().upper()
        if r not in ROLES:
            raise ValueError(f"Role must be one of: {', '.join(ROLES)}.")
        uid = f"USR-{uuid.uuid4().hex[:10]}"
        now = _iso(_now())
        pw_hash = _hash_password(p)
        try:
            with self.db.tx() as conn:
                conn.execute(
                    "INSERT INTO users(id, username, password_hash, role, is_active, created_at, updated_at) "
                    "VALUES(?, ?, ?, ?, 1, ?, ?)",
                    (uid, u, pw_hash, r, now, now),
                )
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"Username '{u}' already exists.") from exc
        _log.info("User created | actor=%s | target_id=%s | username=%s | role=%s", actor, uid, u, r)
        return self.get_user(uid)  # type: ignore[return-value]

    def update_user(self, user_id: str, *, role: str | None = None, is_active: bool | None = None, actor: str = "admin") -> dict:
        cur = self.get_user(user_id)
        if not cur:
            raise KeyError(f"User '{user_id}' not found.")
        new_role = cur["role"] if role is None else str(role).strip().upper()
        if new_role not in ROLES:
            raise ValueError(f"Role must be one of: {', '.join(ROLES)}.")
        new_active = cur["is_active"] if is_active is None else bool(is_active)

        # Protect the last active ADMIN account.
        if cur["role"] == "ADMIN" and cur["is_active"] and (new_role != "ADMIN" or not new_active):
            if self.active_admin_count() <= 1:
                raise ValueError("Cannot remove or deactivate the only active administrator account.")

        now = _iso(_now())
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE users SET role=?, is_active=?, updated_at=? WHERE id=?",
                (new_role, int(new_active), now, user_id),
            )
            if not new_active:
                conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        _log.info(
            "User updated | actor=%s | target_id=%s | role=%s->%s | active=%s->%s",
            actor, user_id, cur["role"], new_role, cur["is_active"], new_active,
        )
        return self.get_user(user_id)  # type: ignore[return-value]

    def reset_password(self, user_id: str, new_password: str, *, actor: str = "admin") -> dict:
        cur = self.get_user(user_id)
        if not cur:
            raise KeyError(f"User '{user_id}' not found.")
        p = validate_password(new_password)
        pw_hash = _hash_password(p)
        now = _iso(_now())
        with self.db.tx() as conn:
            conn.execute("UPDATE users SET password_hash=?, updated_at=? WHERE id=?", (pw_hash, now, user_id))
            # Invalidate existing sessions so the user must re-authenticate with the new password.
            conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        _log.info("Password reset | actor=%s | target_id=%s | username=%s", actor, user_id, cur["username"])
        return self.get_user(user_id)  # type: ignore[return-value]

    def delete_user(self, user_id: str, *, actor: str = "admin") -> dict:
        cur = self.get_user(user_id)
        if not cur:
            raise KeyError(f"User '{user_id}' not found.")
        if cur["role"] == "ADMIN" and cur["is_active"] and self.active_admin_count() <= 1:
            raise ValueError("Cannot delete the only active administrator account.")
        with self.db.tx() as conn:
            conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
            conn.execute("DELETE FROM users WHERE id=?", (user_id,))
        _log.info("User deleted | actor=%s | target_id=%s | username=%s", actor, user_id, cur["username"])
        return cur

    # ------------------------------------------------------------------ login / sessions
    def authenticate(self, username: str, password: str, client_ip: str = "-") -> tuple[dict | None, str | None, int]:
        """Verify credentials with rate limiting. Returns (user, error_msg, http_status)."""
        u = (username or "").strip()
        p = password or ""
        rate_key = f"{client_ip}:{u.casefold()}"
        ok, retry = self.limiter.check(rate_key)
        if not ok:
            _log.warning("Login throttled | ip=%s | username=%s | retry_after=%ds", client_ip, u, retry)
            return None, f"Too many failed login attempts. Try again in {retry} seconds.", 429

        with self.db.tx() as conn:
            row = conn.execute(
                "SELECT id, username, password_hash, role, is_active, created_at, updated_at, last_login "
                "FROM users WHERE username=? COLLATE NOCASE",
                (u,),
            ).fetchone()

        # Constant-ish check: always run verify against a hash even if user does not exist.
        dummy = "scrypt:32768:8:1$0000000000000000$0000000000000000000000000000000000000000000000000000000000000000"
        pw_ok = check_password_hash(row["password_hash"] if row else dummy, p)

        if not row or not pw_ok or not row["is_active"]:
            self.limiter.record_failure(rate_key)
            reason = "deactivated" if (row and pw_ok and not row["is_active"]) else "invalid_credentials"
            _log.warning("Login failed | ip=%s | username=%s | reason=%s", client_ip, u, reason)
            return None, "Invalid username or password.", 401

        self.limiter.reset(rate_key)
        now_s = _iso(_now())
        with self.db.tx() as conn:
            conn.execute("UPDATE users SET last_login=?, updated_at=? WHERE id=?", (now_s, now_s, row["id"]))
        user = self.get_user(row["id"])
        _log.info("Login succeeded | ip=%s | user_id=%s | username=%s | role=%s", client_ip, user["id"], user["username"], user["role"])
        return user, None, 200

    def create_session(self, user_id: str) -> tuple[str, str, datetime]:
        raw_token = secrets.token_urlsafe(32)
        csrf_token = secrets.token_urlsafe(24)
        token_hash = _hash_token(raw_token)
        now = _now()
        expires = now + timedelta(hours=session_ttl_hours())
        with self.db.tx() as conn:
            conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (_iso(now),))
            conn.execute(
                "INSERT INTO sessions(token_hash, user_id, csrf_token, created_at, expires_at) VALUES(?, ?, ?, ?, ?)",
                (token_hash, user_id, csrf_token, _iso(now), _iso(expires)),
            )
        return raw_token, csrf_token, expires

    def get_session_user(self, raw_token: str | None) -> tuple[dict | None, str | None]:
        """Return (user, csrf_token) if session token is valid, non-expired, and user is active."""
        if not raw_token:
            return None, None
        token_hash = _hash_token(raw_token)
        now = _now()
        with self.db.tx() as conn:
            row = conn.execute(
                "SELECT s.token_hash, s.csrf_token, s.expires_at, "
                "u.id, u.username, u.role, u.is_active, u.created_at, u.updated_at, u.last_login "
                "FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash=?",
                (token_hash,),
            ).fetchone()
            if not row:
                return None, None
            exp = _parse_iso(row["expires_at"])
            if not exp or exp <= now or not row["is_active"]:
                conn.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,))
                _log.info("Session invalidated (expired or inactive) | user_id=%s", row["id"])
                return None, None
            return self._public_user(row), row["csrf_token"]

    def verify_csrf(self, expected: str | None, supplied: str | None) -> bool:
        if not expected or not supplied:
            return False
        return hmac.compare_digest(expected.encode("utf-8"), supplied.encode("utf-8"))

    def destroy_session(self, raw_token: str | None) -> None:
        if not raw_token:
            return
        with self.db.tx() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash=?", (_hash_token(raw_token),))


def _cli() -> int:
    from .db import DEFAULT_DB_NAME, Database
    from .logging_config import setup_logging

    setup_logging()
    parser = argparse.ArgumentParser(description="IITM Infrastructure Intelligence admin account CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_create = sub.add_parser("create-admin", help="Provision the initial ADMIN account")
    p_create.add_argument("--username", required=True, help="Administrator username")
    p_create.add_argument("--db", default=str(Path(__file__).resolve().parent.parent / "storage" / DEFAULT_DB_NAME))
    args = parser.parse_args()

    if args.cmd == "create-admin":
        db = Database(args.db)
        auth = AuthService(db)
        if auth.has_admin():
            print("An ADMIN account already exists in the database.")
            return 1
        pw1 = getpass.getpass("Enter ADMIN password (min 8 chars, letters + digits): ")
        pw2 = getpass.getpass("Confirm ADMIN password: ")
        if pw1 != pw2:
            print("Passwords do not match.")
            return 1
        try:
            u = auth.create_user(args.username, pw1, role="ADMIN", actor="cli")
            print(f"Created ADMIN account '{u['username']}' (id={u['id']}).")
            return 0
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(_cli())
