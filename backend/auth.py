"""Password login, server-side sessions, login throttling and signed media URLs.

The password is read from the STUDIO_PASSWORD environment variable (the notebook copies it
from Kaggle Secrets). It is never written to disk, logged, or sent to the browser.
"""
import hashlib
import hmac
import os
import secrets
import threading
import time

from . import config

MIN_PASSWORD_LENGTH = 8


class AuthError(Exception):
    def __init__(self, status: int, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.retry_after = retry_after


def _digest(value: str) -> bytes:
    return hashlib.sha256(value.encode("utf-8")).digest()


class AuthManager:
    def __init__(self):
        self._lock = threading.Lock()
        self._sessions: dict[str, float] = {}      # sha256(token) -> expiry epoch
        self._failures: dict[str, list[float]] = {}  # client -> failure timestamps
        self._locked_until: dict[str, float] = {}
        self._media_key = secrets.token_bytes(32)    # per-process; restart invalidates URLs

    # ---- configuration -------------------------------------------------
    @staticmethod
    def password() -> str:
        return os.environ.get("STUDIO_PASSWORD", "")

    def configured(self) -> bool:
        return len(self.password()) >= MIN_PASSWORD_LENGTH

    # ---- login / sessions ---------------------------------------------
    def login(self, password: str, client: str) -> tuple[str, int]:
        if not self.configured():
            raise AuthError(503, "The server password is not configured. Add STUDIO_PASSWORD "
                                 "(8+ characters) to Kaggle Secrets and restart the backend cell.")
        now = time.time()
        with self._lock:
            until = self._locked_until.get(client, 0)
            if until > now:
                raise AuthError(429, "Too many failed attempts. Please wait before trying again.",
                                retry_after=int(until - now) + 1)
        ok = hmac.compare_digest(_digest(password or ""), _digest(self.password()))
        with self._lock:
            if not ok:
                recent = [t for t in self._failures.get(client, []) if now - t < config.LOGIN_WINDOW_SECONDS]
                recent.append(now)
                self._failures[client] = recent
                if len(recent) >= config.MAX_FAILED_LOGINS:
                    self._locked_until[client] = now + config.LOGIN_LOCK_SECONDS
                    self._failures[client] = []
                raise AuthError(401, "Incorrect password.")
            self._failures.pop(client, None)
            self._prune(now)
            token = secrets.token_urlsafe(32)
            self._sessions[hashlib.sha256(token.encode()).hexdigest()] = now + config.SESSION_TTL_SECONDS
            return token, config.SESSION_TTL_SECONDS

    def _prune(self, now: float):
        for key in [k for k, exp in self._sessions.items() if exp <= now]:
            self._sessions.pop(key, None)
        if len(self._sessions) > 50:  # hard cap: drop the oldest sessions
            for key in sorted(self._sessions, key=self._sessions.get)[:len(self._sessions) - 50]:
                self._sessions.pop(key, None)

    def check(self, token: str) -> int:
        """Return seconds of session left or raise AuthError(401)."""
        if not self.configured():
            raise AuthError(503, "The server password is not configured.")
        if not token:
            raise AuthError(401, "Sign in first.")
        key = hashlib.sha256(token.encode()).hexdigest()
        now = time.time()
        with self._lock:
            exp = self._sessions.get(key, 0)
            if exp <= now:
                self._sessions.pop(key, None)
                raise AuthError(401, "Session expired. Sign in again.")
            return int(exp - now)

    def logout(self, token: str):
        with self._lock:
            self._sessions.pop(hashlib.sha256((token or "").encode()).hexdigest(), None)

    # ---- signed media URLs (for <video>/<img>/<a download> which cannot send headers) ----
    def sign(self, name: str, ttl: int | None = None) -> tuple[int, str]:
        exp = int(time.time()) + (ttl or config.SIGNED_URL_TTL_SECONDS)
        sig = hmac.new(self._media_key, f"{name}|{exp}".encode(), hashlib.sha256).hexdigest()
        return exp, sig

    def verify_signature(self, name: str, exp: int, sig: str) -> bool:
        if exp < time.time():
            return False
        want = hmac.new(self._media_key, f"{name}|{exp}".encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(want, sig or "")


auth = AuthManager()
