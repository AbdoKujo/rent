from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..db import utcnow
from ..models import Notification, NotificationChannel, User
from ..netsafe import check_host, check_url
from ..notify import CHANNEL_KINDS, Message, send
from ..schemas import ChannelIn, ChannelOut, NotificationOut
from ..security import decrypt_json, encrypt_json, mask_config, merge_config
from .deps import DB, USER, get_owned

router = APIRouter(tags=["notifications"])
MAX_CHANNELS = 10


def channel_out(ch: NotificationChannel) -> ChannelOut:
    out = ChannelOut.model_validate(ch)
    out.config = mask_config(decrypt_json(ch.config_enc, {}) or {})
    return out


def _validate_config(kind: str, config: dict) -> None:
    """No internal addresses from a shared server (SSRF)."""
    if kind == "webhook" and config.get("url"):
        check_url(config["url"])
    if kind == "ntfy" and config.get("server"):
        check_url(config["server"])
    if kind == "email" and config.get("host"):
        check_host(config["host"])


@router.get("/channels/kinds")
def channel_kinds(user: User = USER):
    return CHANNEL_KINDS


@router.get("/channels", response_model=list[ChannelOut])
def list_channels(user: User = USER, db: Session = DB):
    return [channel_out(c) for c in db.scalars(select(NotificationChannel).where(NotificationChannel.user_id == user.id).order_by(NotificationChannel.id))]


@router.post("/channels", response_model=ChannelOut)
def create_channel(body: ChannelIn, user: User = USER, db: Session = DB):
    if (db.scalar(select(func.count(NotificationChannel.id)).where(NotificationChannel.user_id == user.id)) or 0) >= MAX_CHANNELS:
        raise HTTPException(400, f"At most {MAX_CHANNELS} channels.")
    _validate_config(body.kind, body.config)
    data = body.model_dump()
    ch = NotificationChannel(**{k: v for k, v in data.items() if k != "config"}, user_id=user.id, config_enc=encrypt_json(body.config))
    db.add(ch)
    db.commit()
    return channel_out(ch)


@router.put("/channels/{channel_id}", response_model=ChannelOut)
def update_channel(channel_id: int, body: ChannelIn, user: User = USER, db: Session = DB):
    ch = get_owned(db, NotificationChannel, channel_id, user)
    for k, v in body.model_dump().items():
        if k == "config":
            merged = merge_config(decrypt_json(ch.config_enc, {}) or {}, v)
            _validate_config(ch.kind, merged)
            ch.config_enc = encrypt_json(merged)
        elif k != "kind":
            setattr(ch, k, v)
    db.commit()
    return channel_out(ch)


@router.delete("/channels/{channel_id}")
def delete_channel(channel_id: int, user: User = USER, db: Session = DB):
    db.delete(get_owned(db, NotificationChannel, channel_id, user))
    db.commit()
    return {"ok": True}


@router.post("/channels/{channel_id}/test")
async def test_channel(channel_id: int, user: User = USER, db: Session = DB):
    ch = get_owned(db, NotificationChannel, channel_id, user)
    try:
        await send(db, ch, Message(title="🏠 Test from rent", body="If you see this, notifications work.", level="match"))
        db.commit()
    except Exception as exc:
        raise HTTPException(400, f"{type(exc).__name__}: {exc}") from exc
    return {"ok": True}


@router.get("/notifications", response_model=list[NotificationOut])
def list_notifications(user: User = USER, db: Session = DB, unread_only: bool = False, after_id: int = 0, limit: int = 50):
    stmt = select(Notification).where(Notification.user_id == user.id, Notification.id > after_id) \
        .order_by(Notification.id.desc()).limit(min(limit, 200))
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    return db.scalars(stmt).all()


@router.get("/notifications/unread-count")
def unread_count(user: User = USER, db: Session = DB):
    return {"count": db.scalar(select(func.count(Notification.id)).where(Notification.user_id == user.id, Notification.read_at.is_(None))) or 0}


@router.post("/notifications/{notification_id}/read")
def mark_read(notification_id: int, user: User = USER, db: Session = DB):
    n = get_owned(db, Notification, notification_id, user)
    n.read_at = n.read_at or utcnow()
    db.commit()
    return {"ok": True}


@router.post("/notifications/read-all")
def mark_all_read(user: User = USER, db: Session = DB):
    db.execute(update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None)).values(read_at=utcnow()))
    db.commit()
    return {"ok": True}
