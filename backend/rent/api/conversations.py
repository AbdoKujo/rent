"""Messages inbox: conversations where the landlord / flatmates answered, the thread, answering
(by hand, with AI help, or automatically until a visit is agreed)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import ai
from ..app_settings import get_user_setting
from ..conversations import (
    mark_visit, primary_applicant, queue_reply, quick_replies, thread_messages,
)
from ..models import Application, Conversation, ConversationMessage, Listing, User
from .deps import DB, USER, get_owned

router = APIRouter(prefix="/conversations", tags=["messages"])


class MessageOut(BaseModel):
    id: int
    direction: str
    body: str
    source: str
    status: str
    ai_generated: bool
    auto: bool
    error: str | None
    sent_at: datetime | None
    created_at: datetime


class ConversationOut(BaseModel):
    id: int
    platform: str
    channel: str
    url: str
    counterpart: str
    subject: str
    preview: str
    status: str
    auto_reply: bool
    auto_replies: int
    visit: dict
    has_reply: bool
    unread: int
    last_message_at: datetime | None
    last_incoming_at: datetime | None
    application_id: int | None
    application_status: str | None = None
    listing: dict | None = None
    last_message: str = ""
    last_direction: str = ""
    pending: int = 0  # your replies not sent yet


def _listing_brief(listing: Listing | None) -> dict | None:
    if not listing:
        return None
    return {"id": listing.id, "title": listing.title, "url": listing.url, "price": listing.price, "surface": listing.surface,
            "postal_code": listing.postal_code, "city": listing.city, "image": (listing.images or [None])[0], "source": listing.source}


def conv_out(db: Session, c: Conversation, last: ConversationMessage | None = None) -> ConversationOut:
    app = db.get(Application, c.application_id) if c.application_id else None
    pending = db.scalar(select(func.count(ConversationMessage.id)).where(
        ConversationMessage.conversation_id == c.id, ConversationMessage.status.in_(("queued", "sending")))) or 0
    return ConversationOut(
        id=c.id, platform=c.platform, channel=c.channel, url=c.url, counterpart=c.counterpart, subject=c.subject, preview=c.preview,
        status=c.status, auto_reply=c.auto_reply, auto_replies=c.auto_replies, visit=c.visit or {}, has_reply=c.has_reply,
        unread=c.unread, last_message_at=c.last_message_at, last_incoming_at=c.last_incoming_at, application_id=c.application_id,
        application_status=app.status if app else None, listing=_listing_brief(db.get(Listing, c.listing_id) if c.listing_id else None),
        last_message=(last.body[:200] if last else c.preview[:200]), last_direction=last.direction if last else "in", pending=pending,
    )


@router.get("", response_model=list[ConversationOut])
def list_conversations(user: User = USER, db: Session = DB, all: bool = False, limit: int = 100):
    """Only conversations where they answered (unless all=true)."""
    q = select(Conversation).where(Conversation.user_id == user.id)
    if not all:
        q = q.where(Conversation.has_reply.is_(True))
    rows = db.scalars(q.order_by(Conversation.last_message_at.desc().nulls_last()).limit(min(limit, 300))).all()
    out = []
    for c in rows:
        last = db.scalars(select(ConversationMessage).where(ConversationMessage.conversation_id == c.id,
                                                            ConversationMessage.status != "draft")
                          .order_by(ConversationMessage.id.desc()).limit(1)).first()
        out.append(conv_out(db, c, last))
    return out


@router.get("/unread")
def unread(user: User = USER, db: Session = DB):
    n = db.scalar(select(func.coalesce(func.sum(Conversation.unread), 0)).where(Conversation.user_id == user.id,
                                                                                 Conversation.has_reply.is_(True))) or 0
    return {"count": int(n)}


@router.get("/{conv_id}")
def get_conversation(conv_id: int, user: User = USER, db: Session = DB):
    c = get_owned(db, Conversation, conv_id, user)
    msgs = thread_messages(db, c)
    draft = next((m for m in reversed(msgs) if m.status == "draft"), None)
    return {
        "conversation": conv_out(db, c, next((m for m in reversed(msgs) if m.status != "draft"), None)),
        "messages": [MessageOut.model_validate(m, from_attributes=True) for m in msgs if m.status != "draft"],
        "draft": draft.body if draft else "",
        "quick_replies": quick_replies(db, c),
        "ai_available": ai.ai_configured(user.id),
        "availability": get_user_setting(db, user.id, "visit_availability") or "",
    }


@router.post("/{conv_id}/read")
def mark_read(conv_id: int, user: User = USER, db: Session = DB):
    c = get_owned(db, Conversation, conv_id, user)
    c.unread = 0
    db.commit()
    return {"ok": True}


class SendIn(BaseModel):
    body: str
    ai_generated: bool = False


@router.post("/{conv_id}/messages", response_model=MessageOut)
def send_message(conv_id: int, body: SendIn, user: User = USER, db: Session = DB):
    c = get_owned(db, Conversation, conv_id, user)
    if get_user_setting(db, user.id, "sending_paused"):
        raise HTTPException(400, "Sending is paused (switch it back on at the top of the page).")
    for d in db.scalars(select(ConversationMessage).where(ConversationMessage.conversation_id == c.id,
                                                          ConversationMessage.status == "draft")):
        db.delete(d)  # the suggestion you just edited and sent
    try:
        m = queue_reply(db, c, body.body, ai_generated=body.ai_generated)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return MessageOut.model_validate(m, from_attributes=True)


@router.delete("/{conv_id}/messages/{message_id}")
def cancel_message(conv_id: int, message_id: int, user: User = USER, db: Session = DB):
    c = get_owned(db, Conversation, conv_id, user)
    m = db.get(ConversationMessage, message_id)
    if not m or m.conversation_id != c.id:
        raise HTTPException(404, "message not found")
    if m.status not in ("queued", "failed", "draft"):
        raise HTTPException(409, f"can't cancel: {m.status}")
    db.delete(m)
    db.commit()
    return {"ok": True}


@router.post("/{conv_id}/suggest")
async def suggest(conv_id: int, user: User = USER, db: Session = DB):
    """An AI-written answer for you to check and send (nothing is sent)."""
    from ..ai.reply import plan_reply
    from ..apply.versions import platform_limit

    c = get_owned(db, Conversation, conv_id, user)
    me = primary_applicant(db, user.id)
    try:
        plan = await plan_reply(listing=db.get(Listing, c.listing_id) if c.listing_id else None, applicants=[me] if me else [],
                                messages=[m for m in thread_messages(db, c) if m.status != "draft"],
                                availability=get_user_setting(db, user.id, "visit_availability") or "", user_id=user.id,
                                max_chars=platform_limit(db, c.platform) if c.channel == "platform" else None)
    except ai.AIUnavailable as exc:
        raise HTTPException(400, str(exc)) from exc
    return plan.model_dump()


class ConversationPatch(BaseModel):
    auto_reply: bool | None = None
    status: str | None = None  # open | visit | closed
    visit_text: str | None = None
    visit_at: str | None = None


@router.patch("/{conv_id}", response_model=ConversationOut)
def patch_conversation(conv_id: int, body: ConversationPatch, user: User = USER, db: Session = DB):
    c = get_owned(db, Conversation, conv_id, user)
    if body.auto_reply is not None:
        if body.auto_reply and not ai.ai_configured(user.id):
            raise HTTPException(400, "Auto-reply writes with AI: add an AI provider first (Settings → Your AI providers, "
                                     "free keys: Groq, Gemini…).")
        c.auto_reply = body.auto_reply
        if body.auto_reply:
            c.auto_replies, c.auto_checked_at = 0, None
    if body.visit_text:
        mark_visit(db, c, body.visit_text, body.visit_at)
    elif body.status in ("open", "visit", "closed"):
        c.status = body.status
        if body.status != "open":
            c.auto_reply = False
    db.commit()
    return conv_out(db, c)
