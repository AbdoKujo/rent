"""Authentication.

* Passwords: scrypt (memory-hard, stdlib), per-user random salt.
* Browser sessions: 256-bit random token in an httpOnly, SameSite=Lax cookie (Secure on
  https). Only the SHA-256 of the token is stored, so a database leak can't be replayed.
* Extension / bot: long-lived API tokens (Bearer), also stored hashed, revocable.
* CSRF: cookie-authenticated writes must carry `X-Requested-With: rent` (a custom header
  a foreign site can't send cross-origin without CORS approval) or a trusted Origin.
* Brute force: per-IP rate limit + temporary account lock after repeated failures.
* RENT_MODE=local: no login at all, everything belongs to one automatic local user.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import timedelta

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import or_, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db, is_sqlite_reader, utcnow, write_engine
from .models import ApiToken, AuthSession, User

log = logging.getLogger("rent.auth")

SESSION_COOKIE = "rent_session"
CSRF_HEADER = "x-requested-with"
LOCAL_EMAIL = "local@localhost"
MAX_FAILED_LOGINS = 8
LOCK_MINUTES = 15

# --------------------------------------------------------------------------- passwords

_SCRYPT = {"n": 2**15, "r": 8, "p": 1}
COMMON_PASSWORDS = {"password", "motdepasse", "azertyuiop", "qwertyuiop", "1234567890", "0123456789", "password123", "iloveyou12", "soleil1234"}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=64, maxmem=64 * 1024 * 1024, **_SCRYPT)
    return "scrypt${n}${r}${p}${salt}${hash}".format(
        **_SCRYPT, salt=base64.b64encode(salt).decode(), hash=base64.b64encode(digest).decode())


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt_b64, hash_b64 = stored.split("$")
        if algo != "scrypt":
            return False
        digest = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt_b64), n=int(n), r=int(r), p=int(p),
                                dklen=64, maxmem=64 * 1024 * 1024)
        return hmac.compare_digest(digest, base64.b64decode(hash_b64))
    except (ValueError, TypeError):
        return False


def password_problem(password: str, email: str = "") -> str | None:
    if len(password) < 10:
        return "Use at least 10 characters."
    if len(password) > 200:
        return "Password too long."
    if password.lower() in COMMON_PASSWORDS or (email and email.split("@")[0].lower() in password.lower()):
        return "This password is too easy to guess."
    return None


EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")


def normalize_email(email: str) -> str:
    email = (email or "").strip().lower()
    if not EMAIL_RE.match(email) or len(email) > 254:
        raise HTTPException(400, "Enter a valid e-mail address.")
    return email


# --------------------------------------------------------------------------- tokens


def new_token(prefix: str = "") -> str:
    return prefix + secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: User, request: Request, response: Response) -> str:
    s = get_settings()
    token = new_token()
    db.add(AuthSession(
        user_id=user.id, token_hash=token_hash(token), expires_at=utcnow() + timedelta(days=s.session_days),
        ip=client_ip(request)[:64], user_agent=(request.headers.get("user-agent") or "")[:255],
    ))
    response.set_cookie(
        SESSION_COOKIE, token, max_age=s.session_days * 86400, httponly=True, secure=s.secure_cookies,
        samesite="lax", path="/",
    )
    return token


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")


def create_api_token(db: Session, user: User, kind: str, name: str, meta: dict | None = None) -> tuple[ApiToken, str]:
    raw = new_token("rnt_")
    row = ApiToken(user_id=user.id, kind=kind, name=name[:120], token_hash=token_hash(raw), prefix=raw[:10], meta=meta or {})
    db.add(row)
    db.flush()
    return row, raw


def reset_token(user: User, minutes: int = 60) -> str:
    """Stateless password-reset token; becomes invalid as soon as the password changes."""
    expires = int(time.time()) + minutes * 60
    payload = f"{user.id}.{expires}"
    sig = hmac.new(_hmac_key(), f"{payload}.{user.password_hash[-16:]}".encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def check_reset_token(db: Session, token: str) -> User | None:
    try:
        user_id, expires, sig = token.split(".")
        if int(expires) < time.time():
            return None
    except ValueError:
        return None
    user = db.get(User, int(user_id))
    if not user:
        return None
    expected = hmac.new(_hmac_key(), f"{user_id}.{expires}.{user.password_hash[-16:]}".encode(), hashlib.sha256).hexdigest()
    return user if hmac.compare_digest(sig, expected) else None


def _hmac_key() -> bytes:
    from .security import root_secret

    return hashlib.sha256(b"rent-hmac:" + root_secret()).digest()


# --------------------------------------------------------------------------- rate limiting


class RateLimiter:
    """In-process sliding window. Fine for one API process; use a shared store (Redis)
    if you run several API replicas behind a load balancer."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window_s: float) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window_s:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            if len(self._hits) > 50_000:  # memory guard
                self._hits.clear()
            return True


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    # X-Forwarded-For can be forged by anyone: only believe it when our own proxy sets it
    fwd = request.headers.get("x-forwarded-for") if get_settings().trust_proxy else None
    if fwd:
        return fwd.split(",")[-1].strip() or "?"  # the last hop = the address our proxy saw
    return (request.client.host if request.client else "") or "?"


def rate_limit(request: Request, bucket: str, limit: int, window_s: float = 60) -> None:
    if not limiter.hit(f"{bucket}:{client_ip(request)}", limit, window_s):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Wait a minute and try again.")


# --------------------------------------------------------------------------- current user


def local_user(db: Session) -> User:
    user = db.scalar(select(User).where(User.email == LOCAL_EMAIL))
    if user is None:
        user = User(email=LOCAL_EMAIL, password_hash="!", display_name="Me", is_admin=True)
        db.add(user)
        db.commit()
    return user


SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def check_csrf(request: Request) -> None:
    if request.method in SAFE_METHODS:
        return
    if request.headers.get(CSRF_HEADER, "").lower() == "rent":
        return
    origin = request.headers.get("origin")
    if origin and origin.rstrip("/") in get_settings().cors_origins:
        return
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing CSRF header")


def _mark_used(db: Session, row: AuthSession | ApiToken, column: str, every: timedelta) -> None:
    """Remember when a session / token was last used (at most once per `every`); never fails the request.

    A reading request (GET) on SQLite runs inside a deferred transaction: turning it into a write fails at
    once with "database is locked" as soon as anyone else wrote meanwhile, whatever the timeout. The dashboard
    opens with ~20 requests at once, so after 10 minutes away several of them tried the same update and
    answered 500 (21/11). A reading request therefore writes this in its own short transaction, and only if
    nobody did it first."""
    now = utcnow()
    last = getattr(row, column)
    if last is not None and now - last <= every:
        return
    if not is_sqlite_reader(db):  # a writing request already holds the lock (or PostgreSQL): plain update
        setattr(row, column, now)
        db.commit()
        return
    model, col = type(row), getattr(type(row), column)
    try:
        with write_engine.begin() as conn:
            conn.execute(update(model).where(model.id == row.id, or_(col.is_(None), col < now - every)).values({column: now}))
    except OperationalError as exc:  # bookkeeping only: the request goes on
        log.info("could not record the last use of %s %s: %s", model.__tablename__, row.id, exc)


def _authenticate(request: Request, db: Session) -> tuple[User, ApiToken | None] | None:
    s = get_settings()
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        raw = auth[7:].strip()
        tok = db.scalar(select(ApiToken).where(ApiToken.token_hash == token_hash(raw), ApiToken.revoked_at.is_(None)))
        if tok is None:
            return None
        user = db.get(User, tok.user_id)
        if not user or not user.is_active:
            return None
        _mark_used(db, tok, "last_used_at", timedelta(seconds=60))
        return user, tok
    cookie = request.cookies.get(SESSION_COOKIE)
    if cookie:
        sess = db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash(cookie), AuthSession.revoked.is_(False)))
        if sess is None or sess.expires_at < utcnow():
            return None
        user = db.get(User, sess.user_id)
        if not user or not user.is_active:
            return None
        check_csrf(request)
        _mark_used(db, sess, "last_seen_at", timedelta(minutes=10))
        return user, None
    if s.local:  # local edition: no login, but other websites still can't post to it
        check_csrf(request)
        return local_user(db), None
    return None


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    found = _authenticate(request, db)
    if found is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please log in.")
    request.state.api_token = found[1]
    return found[0]


def current_device(request: Request, db: Session = Depends(get_db)) -> tuple[User, ApiToken]:
    """Endpoints called by the browser extension (Bearer token of kind 'extension')."""
    found = _authenticate(request, db)
    if found is None or found[1] is None or found[1].kind != "extension":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Extension token required (pair the extension again).")
    return found[0], found[1]


def require_admin(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admins only.")
    return user
