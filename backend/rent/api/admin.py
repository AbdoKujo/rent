"""Admin: users, app-level settings, server overview. (Crawler controls live on /sources.)"""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..app_settings import APP_DEFAULTS, all_settings, set_setting
from ..config import get_settings
from ..db import utcnow
from ..models import ApiToken, Application, AuthSession, Listing, SearchProfile, User
from .deps import ADMIN, DB, get_or_404

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/overview")
def overview(admin: User = ADMIN, db: Session = DB):
    week = utcnow() - timedelta(days=7)
    return {
        "users": db.scalar(select(func.count(User.id))) or 0,
        "active_7d": db.scalar(select(func.count(User.id)).where(User.last_login_at >= week)) or 0,
        "searches": db.scalar(select(func.count(SearchProfile.id)).where(SearchProfile.active.is_(True))) or 0,
        "listings": db.scalar(select(func.count(Listing.id))) or 0,
        "applications_sent_7d": db.scalar(select(func.count(Application.id)).where(Application.sent_at >= week)) or 0,
        "extensions": db.scalar(select(func.count(ApiToken.id)).where(ApiToken.kind == "extension", ApiToken.revoked_at.is_(None))) or 0,
        "problems": get_settings().check(),  # unsafe server configuration (admins only)
    }


@router.get("/users")
def users(admin: User = ADMIN, db: Session = DB, q: str = "", limit: int = 100, offset: int = 0):
    stmt = select(User).order_by(User.created_at.desc())
    if q:
        stmt = stmt.where(User.email.ilike(f"%{q.lower()}%"))
    rows = db.scalars(stmt.limit(min(limit, 500)).offset(offset)).all()
    ids = [u.id for u in rows]
    searches = dict(db.execute(select(SearchProfile.user_id, func.count()).where(SearchProfile.user_id.in_(ids)).group_by(SearchProfile.user_id)).all()) if ids else {}
    sent = dict(db.execute(select(Application.user_id, func.count()).where(Application.user_id.in_(ids), Application.sent_at.is_not(None))
                           .group_by(Application.user_id)).all()) if ids else {}
    return {"total": db.scalar(select(func.count(User.id))) or 0, "items": [
        {"id": u.id, "email": u.email, "display_name": u.display_name, "is_admin": u.is_admin, "is_active": u.is_active,
         "created_at": u.created_at, "last_login_at": u.last_login_at, "searches": searches.get(u.id, 0), "sent": sent.get(u.id, 0)}
        for u in rows]}


class UserPatch(BaseModel):
    is_active: bool | None = None
    is_admin: bool | None = None


@router.patch("/users/{user_id}")
def patch_user(user_id: int, body: UserPatch, admin: User = ADMIN, db: Session = DB):
    u = get_or_404(db, User, user_id)
    if u.id == admin.id and (body.is_admin is False or body.is_active is False):
        raise HTTPException(400, "You can't remove your own admin rights or disable yourself.")
    if body.is_active is not None:
        u.is_active = body.is_active
        if not body.is_active:  # log them out everywhere
            db.execute(update(AuthSession).where(AuthSession.user_id == u.id).values(revoked=True))
            db.execute(update(ApiToken).where(ApiToken.user_id == u.id, ApiToken.revoked_at.is_(None)).values(revoked_at=utcnow()))
    if body.is_admin is not None:
        u.is_admin = body.is_admin
    db.commit()
    return {"ok": True}


@router.get("/settings")
def app_settings(admin: User = ADMIN, db: Session = DB):
    return {k: v for k, v in all_settings(db).items() if k in APP_DEFAULTS}


@router.patch("/settings")
def patch_app_settings(values: dict, admin: User = ADMIN, db: Session = DB):
    bad = set(values) - set(APP_DEFAULTS)
    if bad:
        raise HTTPException(400, f"unknown settings: {sorted(bad)}")
    for k, v in values.items():
        set_setting(db, k, v)
    db.commit()
    return app_settings(admin, db)
