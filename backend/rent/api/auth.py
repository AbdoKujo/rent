"""Accounts: register, login, logout, password, sessions, account deletion."""

from __future__ import annotations

import asyncio
import logging
import smtplib
from datetime import timedelta
from email.message import EmailMessage

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import auth
from ..config import get_settings
from ..db import utcnow
from ..models import AuthSession, User
from ..seed import claim_orphans, seed_user
from .deps import DB, USER

log = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterIn(BaseModel):
    email: str
    password: str
    display_name: str = ""


class LoginIn(BaseModel):
    email: str
    password: str


class PasswordIn(BaseModel):
    current_password: str
    new_password: str


class ResetIn(BaseModel):
    token: str
    password: str


class EmailIn(BaseModel):
    email: str


def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "display_name": u.display_name, "is_admin": u.is_admin,
            "created_at": u.created_at, "local": get_settings().local}


@router.get("/config")
def config():
    """Public: what the login screen should offer."""
    s = get_settings()
    return {"mode": s.mode, "allow_registration": s.allow_registration and not s.local, "password_reset": bool(s.smtp_host)}


@router.post("/register")
def register(body: RegisterIn, request: Request, response: Response, db: Session = DB):
    auth.check_csrf(request)
    s = get_settings()
    if s.local:
        raise HTTPException(400, "Local mode has no accounts.")
    auth.rate_limit(request, "register", 5, 3600)
    email = auth.normalize_email(body.email)
    first_user = (db.scalar(select(func.count(User.id))) or 0) == 0
    if not s.allow_registration and not first_user:
        raise HTTPException(403, "Registration is closed on this server.")
    problem = auth.password_problem(body.password, email)
    if problem:
        raise HTTPException(400, problem)
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, "An account already exists with this e-mail.")
    user = User(email=email, password_hash=auth.hash_password(body.password),
                display_name=body.display_name.strip()[:120], is_admin=first_user)
    db.add(user)
    db.flush()
    if first_user:  # the operator: adopt whatever the single-user version created
        moved = claim_orphans(db, user)
        log.info("first user %s is admin; adopted %d existing rows", email, moved)
    seed_user(db, user)
    user.last_login_at = utcnow()
    auth.create_session(db, user, request, response)
    db.commit()
    return user_out(user)


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = DB):
    auth.check_csrf(request)
    if get_settings().local:
        raise HTTPException(400, "Local mode has no login.")
    auth.rate_limit(request, "login", 10, 60)
    email = (body.email or "").strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    # same message and similar timing whether the e-mail exists or not
    if user is None:
        auth.verify_password(body.password, auth.hash_password("timing-equaliser"))
        raise HTTPException(401, "Wrong e-mail or password.")
    if user.locked_until and user.locked_until > utcnow():
        raise HTTPException(429, "Too many failed attempts. Try again in a few minutes.")
    if not auth.verify_password(body.password, user.password_hash) or not user.is_active:
        user.failed_logins += 1
        if user.failed_logins >= auth.MAX_FAILED_LOGINS:
            user.locked_until = utcnow() + timedelta(minutes=auth.LOCK_MINUTES)
            user.failed_logins = 0
        db.commit()
        raise HTTPException(401, "Wrong e-mail or password.")
    user.failed_logins, user.locked_until, user.last_login_at = 0, None, utcnow()
    auth.create_session(db, user, request, response)
    db.commit()
    return user_out(user)


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = DB):
    auth.check_csrf(request)
    cookie = request.cookies.get(auth.SESSION_COOKIE)
    if cookie:
        sess = db.scalar(select(AuthSession).where(AuthSession.token_hash == auth.token_hash(cookie)))
        if sess:
            sess.revoked = True
            db.commit()
    auth.clear_session_cookie(response)
    return {"ok": True}


@router.get("/me")
def me(user: User = USER):
    return user_out(user)


@router.post("/password")
def change_password(body: PasswordIn, request: Request, user: User = USER, db: Session = DB):
    auth.rate_limit(request, "password", 10, 600)
    if not auth.verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Current password is wrong.")
    problem = auth.password_problem(body.new_password, user.email)
    if problem:
        raise HTTPException(400, problem)
    user.password_hash = auth.hash_password(body.new_password)
    # log out every other browser
    current = request.cookies.get(auth.SESSION_COOKIE)
    for sess in db.scalars(select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked.is_(False))):
        if not current or sess.token_hash != auth.token_hash(current):
            sess.revoked = True
    db.commit()
    return {"ok": True}


def _send_reset_mail(to: str, link: str) -> None:
    s = get_settings()
    msg = EmailMessage()
    msg["Subject"] = "rent: reset your password"
    msg["From"] = s.smtp_from or s.smtp_user
    msg["To"] = to
    msg.set_content(f"Someone asked to reset the password of your rent account.\n\n{link}\n\n"
                    "This link works for one hour. If it wasn't you, ignore this e-mail.")
    server = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=20) if s.smtp_port == 465 else smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20)
    with server:
        if s.smtp_port != 465:
            server.starttls()
        if s.smtp_user:
            server.login(s.smtp_user, s.smtp_password)
        server.send_message(msg)


@router.post("/forgot")
async def forgot(body: EmailIn, request: Request, db: Session = DB):
    auth.check_csrf(request)
    s = get_settings()
    auth.rate_limit(request, "forgot", 5, 3600)
    if not s.smtp_host:
        raise HTTPException(400, "Password reset by e-mail isn't configured on this server: ask the admin.")
    user = db.scalar(select(User).where(User.email == (body.email or "").strip().lower(), User.is_active.is_(True)))
    if user:
        link = f"{s.app_url.rstrip('/')}/reset?token={auth.reset_token(user)}"
        try:
            await asyncio.to_thread(_send_reset_mail, user.email, link)
        except Exception:
            log.exception("reset mail failed")
    return {"ok": True}  # same answer whether the account exists or not


@router.post("/reset")
def reset(body: ResetIn, request: Request, response: Response, db: Session = DB):
    auth.check_csrf(request)
    auth.rate_limit(request, "reset", 10, 3600)
    user = auth.check_reset_token(db, body.token)
    if user is None:
        raise HTTPException(400, "This reset link is invalid or expired.")
    problem = auth.password_problem(body.password, user.email)
    if problem:
        raise HTTPException(400, problem)
    user.password_hash = auth.hash_password(body.password)
    user.failed_logins, user.locked_until = 0, None
    for sess in db.scalars(select(AuthSession).where(AuthSession.user_id == user.id)):
        sess.revoked = True
    auth.create_session(db, user, request, response)
    db.commit()
    return user_out(user)


@router.get("/sessions")
def sessions(request: Request, user: User = USER, db: Session = DB):
    current = request.cookies.get(auth.SESSION_COOKIE)
    rows = db.scalars(select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked.is_(False),
                                                AuthSession.expires_at > utcnow()).order_by(AuthSession.last_seen_at.desc()))
    return [{"id": s.id, "created_at": s.created_at, "last_seen_at": s.last_seen_at, "ip": s.ip,
             "user_agent": s.user_agent, "current": bool(current) and s.token_hash == auth.token_hash(current)} for s in rows]


@router.delete("/sessions/{session_id}")
def revoke_session(session_id: int, user: User = USER, db: Session = DB):
    sess = db.get(AuthSession, session_id)
    if not sess or sess.user_id != user.id:
        raise HTTPException(404, "session not found")
    sess.revoked = True
    db.commit()
    return {"ok": True}


@router.delete("/account")
def delete_account(body: LoginIn, response: Response, user: User = USER, db: Session = DB):
    """Delete the account and every personal row (GDPR). Asks for the password again."""
    if get_settings().local:
        raise HTTPException(400, "Local mode has no account to delete.")
    if body.email.strip().lower() != user.email or not auth.verify_password(body.password, user.password_hash):
        raise HTTPException(400, "E-mail or password doesn't match.")
    import shutil

    from .. import models as m

    shutil.rmtree(get_settings().documents_dir / str(user.id), ignore_errors=True)
    # explicit deletes: databases migrated from the single-user version have no cascading FKs
    for model in (m.Application, m.Match, m.Notification, m.Event, m.UserListing, m.PlatformConnection, m.UserSetting,
                  m.AuthSession, m.ApiToken, m.PairingCode, m.NotificationChannel, m.Document, m.Applicant, m.Template,
                  m.Place, m.SearchProfile, m.AIProvider):
        db.execute(delete(model).where(model.user_id == user.id))
    db.delete(user)
    db.commit()
    auth.clear_session_cookie(response)
    return {"ok": True}
