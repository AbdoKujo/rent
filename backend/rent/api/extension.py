"""Browser extension: pairing, jobs (applications to send), platform login status.

Dashboard side (your logged-in session):   /api/extension/...
Extension side (Bearer token of the device): /api/ext/...
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .. import auth
from ..app_settings import REPLY_CHECK_CHOICES, get_user_setting, set_user_setting
from ..apply import versions
from ..apply.applier import EXTENSION_ONLINE_WINDOW, pick_applicants, record_result
from ..config import get_settings
from ..connectors import all_connectors, get_connector
from ..db import utcnow, writes
from ..models import (
    ApiToken, Application, Conversation, ConversationMessage, Listing, PairingCode, PlatformConnection, SearchProfile, User,
)
from ..pipeline.events import emit
from .deps import DB, USER

router = APIRouter(tags=["browser extension"])



def device_user(request: Request, found=Depends(auth.current_device)) -> User:
    request.state.api_token = found[1]
    return found[0]


DEVICE = Depends(device_user)
PAIRING_MINUTES = 10
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I


# ---------------------------------------------------------------------------- dashboard side


@router.post("/extension/pairing-code")
def pairing_code(user: User = USER, db: Session = DB):
    raw = "".join(secrets.choice(ALPHABET) for _ in range(8))
    db.add(PairingCode(user_id=user.id, code_hash=auth.token_hash(raw), expires_at=utcnow() + timedelta(minutes=PAIRING_MINUTES)))
    db.commit()
    return {"code": f"{raw[:4]}-{raw[4:]}", "expires_in": PAIRING_MINUTES * 60, "app_url": get_settings().app_url}


def device_out(t: ApiToken) -> dict:
    online = bool(t.last_used_at and utcnow() - t.last_used_at < EXTENSION_ONLINE_WINDOW)
    return {"id": t.id, "name": t.name, "prefix": t.prefix, "meta": t.meta, "created_at": t.created_at,
            "last_used_at": t.last_used_at, "online": online}


@router.get("/extension/devices")
def list_devices(user: User = USER, db: Session = DB):
    rows = db.scalars(select(ApiToken).where(ApiToken.user_id == user.id, ApiToken.kind == "extension",
                                             ApiToken.revoked_at.is_(None)).order_by(ApiToken.created_at.desc()))
    return [device_out(t) for t in rows]


@router.delete("/extension/devices/{device_id}")
def revoke_device(device_id: int, user: User = USER, db: Session = DB):
    t = db.get(ApiToken, device_id)
    if not t or t.user_id != user.id:
        raise HTTPException(404, "device not found")
    t.revoked_at = utcnow()
    db.commit()
    return {"ok": True}


def connections_out(db: Session, user_id: int) -> list[dict]:
    rows = {c.platform: c for c in db.scalars(select(PlatformConnection).where(PlatformConnection.user_id == user_id))}
    out = []
    for c in all_connectors():
        row = rows.get(c.name)
        out.append({
            "platform": c.name, "label": c.label, "login_url": c.login_url, "homepage": c.homepage,
            "status": row.status if row else "unknown", "account_label": row.account_label if row else "",
            "has_saved_login": row.has_saved_login if row else False,
            "last_checked_at": row.last_checked_at if row else None, "last_error": row.last_error if row else None,
        })
    return out


@router.get("/extension/connections")
def connections(user: User = USER, db: Session = DB):
    return connections_out(db, user.id)


@router.post("/extension/check")
def request_check(user: User = USER, db: Session = DB):
    """Ask the extension to re-check every platform login (on its next poll, ≤ 30 s)."""
    set_user_setting(db, user.id, "ext_check_requested", utcnow().isoformat())
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------- extension side


class PairIn(BaseModel):
    code: str
    name: str = ""
    browser: str = ""
    version: str = ""


@router.post("/ext/pair")
def pair(body: PairIn, request: Request, db: Session = DB):
    auth.rate_limit(request, "pair", 10, 600)
    raw = body.code.replace("-", "").replace(" ", "").upper()
    row = db.scalar(select(PairingCode).where(PairingCode.code_hash == auth.token_hash(raw)))
    if row is None or row.used_at is not None or row.expires_at < utcnow():
        raise HTTPException(400, "This code is invalid or expired: create a new one in Settings → Browser extension.")
    row.used_at = utcnow()
    user = db.get(User, row.user_id)
    if not user or not user.is_active:
        raise HTTPException(400, "account disabled")
    name = body.name or f"{body.browser or 'Browser'} extension"
    token, raw_token = auth.create_api_token(db, user, "extension", name, {"browser": body.browser[:40], "version": body.version[:20]})
    db.commit()
    return {"token": raw_token, "device_id": token.id, "email": user.email}


def job_out(db: Session, app: Application) -> dict:
    listing = db.get(Listing, app.listing_id)
    profile = db.get(SearchProfile, app.profile_id) if app.profile_id else None
    people = pick_applicants(db, app.user_id, profile)
    me = people[0] if people else None
    # what the browser may put in the box: the message in place first, then the template's other versions
    # (only one entry when it's your own text); it keeps the first that fits the box it finds on the page
    opts = versions.options_for(db, app) if app.channel == "platform_message" else []
    options = [o for o in opts if o["text"] == app.message][:1] + \
        [o for o in versions.eligible(opts, listing.source) if o["text"] != app.message]
    return {
        # some contact forms (PAP...) also ask for a name, an e-mail and a phone number
        "contact": {"first_name": me.first_name, "last_name": me.last_name, "email": me.email, "phone": me.phone} if me else None,
        "id": app.id, "status": app.status, "platform": listing.source, "channel": app.channel,
        "listing": {"id": listing.id, "url": listing.url, "title": listing.title, "price": listing.price},
        "subject": app.subject, "message": app.message, "dry_run": app.dry_run,
        "version": app.version or "", "limit": versions.platform_limit(db, listing.source),
        "options": [{k: o[k] for k in ("version", "name", "platforms", "text")} for o in options],
        "documents": [d for d in app.documents_shared if d.get("url")], "attempt": app.attempts,
    }


@router.get("/ext/poll")
@writes  # hands out tasks and records the version: a read that becomes a write fails on SQLite
def poll(request: Request, user: User = DEVICE, db: Session = DB):
    """Called by the extension every ~30 s: jobs to run + preferences."""
    token = request.state.api_token
    version = (request.headers.get("x-rent-version") or "")[:20]
    if version and (token.meta or {}).get("version") != version:
        token.meta = {**(token.meta or {}), "version": version}  # which extension code is running (Settings shows it)
    # the oldest waiting job of EACH platform: platforms are sent in parallel, one at a time each
    queued = db.execute(select(Application, Listing.source).join(Listing, Listing.id == Application.listing_id)
                        .where(Application.user_id == user.id, Application.status == "queued")
                        .order_by(Application.queued_at).limit(200)).all()
    jobs, seen_platforms = [], set()
    for a, source in queued:
        if source not in seen_platforms:
            seen_platforms.add(source)
            jobs.append(a)
    requested = get_user_setting(db, user.id, "ext_check_requested")
    if requested:
        set_user_setting(db, user.id, "ext_check_requested", None)
    messaging = conversation_work(db, user.id)
    db.commit()
    return {
        "jobs": [job_out(db, a) for a in jobs],
        **messaging,
        "check_connections": bool(requested),
        "settings": {"open_in_background": bool(get_user_setting(db, user.id, "ext_open_in_background")),
                     "confirm_before_send": bool(get_user_setting(db, user.id, "ext_confirm_before_send")),
                     "paused": bool(get_user_setting(db, user.id, "sending_paused"))},
        "platforms": {c.name: {"label": c.label, "login_url": c.login_url, "homepage": c.homepage} for c in all_connectors()},
    }


# ---------------------------------------------------------------------------- conversations

def conversation_work(db: Session, user_id: int) -> dict:
    """What the extension should do about conversations: replies to send, threads to re-read,
    platform inboxes to look at (to find the thread of an application), and which listings are yours
    (so it only ever reports threads about them).

    Re-reading threads and inboxes opens background tabs: it happens every `reply_check_minutes` (Settings),
    never when it's 0. Replies you wrote are always sent, and a thread you open yourself is still read."""
    from ..conversations import COVERAGE_DAYS, INBOX_URLS, THREAD_PLATFORMS, sent_applications

    from ..conversations import for_application

    now = utcnow()
    # applications sent before conversations existed (or marked sent by hand) get one, so their thread is looked for
    have = set(db.scalars(select(Conversation.application_id).where(Conversation.user_id == user_id,
                                                                    Conversation.application_id.is_not(None))))
    for app, _listing in sent_applications(db, user_id, days=COVERAGE_DAYS):
        if app.id not in have:
            for_application(db, app)
    replies = db.execute(
        select(ConversationMessage, Conversation).join(Conversation, Conversation.id == ConversationMessage.conversation_id)
        .where(ConversationMessage.user_id == user_id, ConversationMessage.status == "queued", Conversation.channel == "platform")
        .order_by(ConversationMessage.created_at).limit(3)).all()
    every_min = get_user_setting(db, user_id, "reply_check_minutes")
    checking = every_min in REPLY_CHECK_CHOICES and every_min > 0
    every = timedelta(minutes=every_min if checking else 0)
    # a "new message" e-mail arrived: look now (off = it waits until you open the thread yourself)
    urgent = checking and bool(get_user_setting(db, user_id, "ext_sync_requested"))
    recent = now - timedelta(days=COVERAGE_DAYS)
    convs = db.scalars(select(Conversation).where(
        Conversation.user_id == user_id, Conversation.channel == "platform", Conversation.status.in_(("open", "visit")),
        Conversation.last_message_at >= recent)).all() if checking else []
    sync = [c for c in convs if c.url and (c.needs_sync or urgent or c.last_synced_at is None or now - c.last_synced_at > every)]
    sync.sort(key=lambda c: (not c.needs_sync, c.last_synced_at or recent))
    checked = dict(get_user_setting(db, user_id, "ext_inbox_checked") or {})
    unknown = {c.platform for c in convs if not c.url and c.platform in THREAD_PLATFORMS and now - c.created_at > timedelta(minutes=2)}
    inbox = [p for p in sorted(unknown) if urgent or not checked.get(p) or now - datetime.fromisoformat(checked[p]) > every]
    for p in inbox:
        checked[p] = now.isoformat()
    if inbox:
        set_user_setting(db, user_id, "ext_inbox_checked", checked)
    if urgent or (not checking and get_user_setting(db, user_id, "ext_sync_requested")):
        set_user_setting(db, user_id, "ext_sync_requested", None)  # off: not kept for when it's switched back on
    from ..conversations import listing_facts

    applied = [{"platform": listing.source, "source_id": listing.source_id, "url": listing.url, "title": listing.title,
                **listing_facts(listing)}  # surface / rooms / rent: matched in any language
               for app, listing in sent_applications(db, user_id, days=COVERAGE_DAYS) if listing.source in THREAD_PLATFORMS][:300]
    limits = versions.platform_limits(db)
    return {
        "replies": [{"id": m.id, "conversation_id": c.id, "platform": c.platform, "url": c.url, "body": m.body,
                     "limit": versions.platform_limit(db, c.platform, limits)} for m, c in replies],
        "sync": [{"conversation_id": c.id, "platform": c.platform, "url": c.url} for c in sync[:8]],
        "inbox": [{"platform": p, "url": INBOX_URLS[p]} for p in inbox if p in INBOX_URLS],
        "applied": applied,
    }


class ThreadMessageIn(BaseModel):
    direction: str  # in | out
    body: str
    sent_at: str | None = None


class ThreadIn(BaseModel):
    platform: str
    url: str = ""
    conversation_id: int | None = None
    ad_urls: list[str] = []
    titles: list[str] = []
    listing_title: str = ""  # the listing the page shows (proof when there's no listing link, e.g. La Carte des Colocs)
    counterpart: str = ""
    messages: list[ThreadMessageIn] = []


@router.post("/ext/threads")
def report_thread(body: ThreadIn, user: User = DEVICE, db: Session = DB):
    """A thread your browser read on the platform. Ignored unless it's about one of your applications."""
    from ..conversations import add_messages, find_conversation, same_listing, set_thread_url, thread_key

    titles = ([body.listing_title] if body.listing_title else []) + body.titles[:20]
    conv = find_conversation(db, user.id, body.platform, url=body.url, ad_urls=body.ad_urls[:20], titles=titles,
                             conversation_id=body.conversation_id)
    if conv is None:
        db.rollback()
        return {"ok": True, "matched": False}
    listing = db.get(Listing, conv.listing_id) if conv.listing_id else None
    wrong_link = bool(listing and listing.source_id and body.ad_urls and not any(listing.source_id in u for u in body.ad_urls))
    wrong_title = bool(listing and not body.ad_urls and body.listing_title and not same_listing(listing, body.listing_title))
    if wrong_link or wrong_title:
        # this page is about another listing: the thread was linked by mistake (similar titles)
        if conv.url and thread_key(conv.url) == thread_key(body.url):
            conv.url, conv.needs_sync = "", False
        db.commit()
        return {"ok": True, "matched": False, "reason": "different listing"}
    if body.url and not conv.url:
        set_thread_url(db, conv, body.url)
    if body.counterpart and not conv.counterpart:
        conv.counterpart = body.counterpart[:160]
    new = add_messages(db, conv, [m.model_dump() for m in body.messages[:300]], source="platform")
    conv.last_synced_at, conv.needs_sync = utcnow(), False
    db.commit()
    return {"ok": True, "matched": True, "conversation_id": conv.id, "new": len(new)}


@router.post("/ext/threads/{conversation_id}/unreadable")
def thread_unreadable(conversation_id: int, user: User = DEVICE, db: Session = DB):
    """The page didn't show any message (still loading, blocked...): try again later, don't block the queue."""
    conv = db.get(Conversation, conversation_id)
    if conv and conv.user_id == user.id:
        conv.last_synced_at, conv.needs_sync = utcnow(), False
        db.commit()
    return {"ok": True}


class ThreadLinkIn(BaseModel):
    href: str
    text: str = ""
    ad: str = ""  # the listing link shown in that conversation (exact match)
    source_id: str = ""  # the application the extension matched it to (link, title or numbers)


class ThreadLinksIn(BaseModel):
    platform: str
    links: list[ThreadLinkIn] = []


@router.post("/ext/thread-links")
def report_thread_links(body: ThreadLinksIn, user: User = DEVICE, db: Session = DB):
    """From a platform's inbox page: the threads whose text names one of your applied listings."""
    from ..conversations import find_conversation, set_thread_url

    found = 0
    from ..conversations import for_application, same_listing, sent_applications

    for link in body.links[:80]:
        conv = None
        if link.source_id:  # checked again here: the conversation's text must fit that application's listing
            for app, listing in sent_applications(db, user.id, body.platform):
                if listing.source_id == link.source_id and (
                        (link.ad and listing.source_id in link.ad) or same_listing(listing, link.text)):
                    conv = for_application(db, app)
                    break
        if conv is None:
            conv = find_conversation(db, user.id, body.platform, ad_urls=[link.ad] if link.ad else [], titles=[link.text[:300]])
        if conv and not conv.url:
            set_thread_url(db, conv, link.href)
            conv.needs_sync = True
            found += 1
    db.commit()
    return {"ok": True, "found": found}


def _own_reply(db: Session, user: User, message_id: int) -> ConversationMessage:
    m = db.get(ConversationMessage, message_id)
    if not m or m.user_id != user.id:
        raise HTTPException(404, "message not found")
    return m


@router.post("/ext/replies/{message_id}/claim")
def claim_reply(message_id: int, user: User = DEVICE, db: Session = DB):
    if get_user_setting(db, user.id, "sending_paused"):
        raise HTTPException(409, "sending is paused")
    res = db.execute(update(ConversationMessage).where(ConversationMessage.id == message_id, ConversationMessage.user_id == user.id,
                                                       ConversationMessage.status == "queued")
                     .values(status="sending", claimed_at=utcnow(), attempts=ConversationMessage.attempts + 1))
    if res.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "already taken or cancelled")
    db.commit()
    m = _own_reply(db, user, message_id)
    conv = db.get(Conversation, m.conversation_id)
    return {"id": m.id, "conversation_id": conv.id, "platform": conv.platform, "url": conv.url, "body": m.body,
            "limit": versions.platform_limit(db, conv.platform)}


class ReplyResultIn(BaseModel):
    status: str  # sent | failed | uncertain
    detail: str = ""
    reason: str = ""  # "too_long": the box (or the site) refused its length, nothing was sent
    limit: int | None = None  # the limit read on the page
    limit_source: str = ""


@router.post("/ext/replies/{message_id}/result")
def reply_result(message_id: int, body: ReplyResultIn, user: User = DEVICE, db: Session = DB):
    m = _own_reply(db, user, message_id)
    if m.status not in ("sending", "queued"):
        raise HTTPException(409, f"message is {m.status}")
    conv = db.get(Conversation, m.conversation_id)
    if body.limit is not None and body.limit_source and conv:
        versions.learn_limit(db, conv.platform, body.limit, body.limit_source)
    if body.status == "sent":
        m.status, m.sent_at, m.error = "sent", utcnow(), None
    elif body.status == "uncertain":  # clicked Send, no confirmation: never re-sent automatically
        m.status, m.sent_at, m.error = "sent", utcnow(), (body.detail or "not confirmed: check the conversation")[:500]
    else:
        m.status, m.error = "failed", (body.detail or body.status)[:500]
        title = f"✂ Your reply is too long for {versions.label_of(conv.platform)}" if body.reason == "too_long" and conv \
            else "⚠ Your reply wasn't sent"
        emit(db, type="conversation.send_failed", key=f"conversation.send_failed:{m.id}:{m.attempts}", user_id=user.id,
             payload={"title": title, "body": m.error, "level": "warning",
                      "url": f"{get_settings().app_url.rstrip('/')}/messages?c={m.conversation_id}"})
    db.commit()
    return {"ok": True, "status": m.status}


@router.post("/ext/log")
def ext_log(event: dict, user: User = DEVICE):
    """What the extension did (scan steps, timeouts, errors), without any message text: to see problems, not guess them."""
    import json

    folder = get_settings().data_dir / "debug"
    folder.mkdir(exist_ok=True)
    path = folder / "ext-log.jsonl"
    if path.exists() and path.stat().st_size > 2_000_000:
        path.replace(folder / "ext-log.old.jsonl")
    line = {"at": utcnow().isoformat(timespec="seconds"), "user": user.id,
            **{k: (v if isinstance(v, (int, float, bool)) or v is None else str(v)[:300]) for k, v in list(event.items())[:20]}}
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + chr(10))
    return {"ok": True}


class DebugDomIn(BaseModel):
    platform: str
    page: str  # "thread" | "inbox"
    path: str = ""
    outline: str


@router.post("/ext/debug-dom")
def debug_dom(body: DebugDomIn, user: User = DEVICE):
    """Structure of a page the extension couldn't read (tags, attributes and layout, NO text), to fix its selectors."""
    import json
    import re

    folder = get_settings().data_dir / "debug"
    folder.mkdir(exist_ok=True)
    name = f"{re.sub(r'[^a-z0-9]+', '', body.platform.lower())[:20]}-{re.sub(r'[^a-z]+', '', body.page)[:10]}-{utcnow():%Y%m%d%H%M%S}.json"
    (folder / name).write_text(json.dumps({"user": user.id, "path": body.path[:300], "outline": body.outline[:300_000]}), encoding="utf-8")
    for old in sorted(folder.glob("*.json"))[:-30]:  # keep the last 30
        old.unlink(missing_ok=True)
    return {"ok": True}


def _own_job(db: Session, user: User, job_id: int) -> Application:
    app = db.get(Application, job_id)
    if not app or app.user_id != user.id:
        raise HTTPException(404, "job not found")
    return app


@router.post("/ext/jobs/{job_id}/claim")
def claim(job_id: int, request: Request, user: User = DEVICE, db: Session = DB):
    """Atomic: two browsers polling at the same time can never both send the same application."""
    if get_user_setting(db, user.id, "sending_paused") and not _own_job(db, user, job_id).dry_run:
        raise HTTPException(409, "sending is paused")  # a test run sends nothing: still allowed
    token = request.state.api_token
    res = db.execute(update(Application).where(Application.id == job_id, Application.user_id == user.id,
                                               Application.status == "queued")
                     .values(status="in_progress", claimed_at=utcnow(), device_id=token.id if token else None,
                             attempts=Application.attempts + 1, progress="opening the page"))
    if res.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "already taken or cancelled")
    app = _own_job(db, user, job_id)
    app.history = [*(app.history or []), {"at": utcnow().isoformat(), "status": "in_progress", "note": (token.name if token else "")}]
    db.commit()
    return job_out(db, app)


class ProgressIn(BaseModel):
    status: str  # working | needs_login | captcha
    detail: str = ""


@router.post("/ext/jobs/{job_id}/progress")
def progress(job_id: int, body: ProgressIn, user: User = DEVICE, db: Session = DB):
    app = _own_job(db, user, job_id)
    if app.status not in ("in_progress", "needs_user"):
        raise HTTPException(409, f"job is {app.status}")
    if body.status in ("needs_login", "captcha"):
        record_result(db, app, status=body.status, detail=body.detail)
    else:
        app.progress = body.detail[:500]
        if app.status == "needs_user":
            app.status = "in_progress"
    app.claimed_at = utcnow()  # still alive
    db.commit()
    return {"ok": True}


class ResultIn(BaseModel):
    status: str  # sent | uncertain | failed | dry_run_ok
    detail: str = ""
    logged_in: bool | None = None
    account_label: str = ""
    thread_url: str = ""  # the conversation page the platform opened after sending
    version: str = ""  # which version went in the box ("full", a version id, "edited")
    text: str = ""  # that text, when it isn't the application's message (a shorter version)
    limit: int | None = None  # the box limit read on the page (maxlength, counter, read-back, the site's refusal)
    limit_source: str = ""
    reason: str = ""  # "too_long": nothing was sent, no version fits


@router.post("/ext/jobs/{job_id}/result")
def result(job_id: int, body: ResultIn, request: Request, user: User = DEVICE, db: Session = DB):
    app = _own_job(db, user, job_id)
    # a late answer from the browser that was sending it still settles an "uncertain" job
    late = app.status == "uncertain" and app.device_id == request.state.api_token.id
    if app.status not in ("in_progress", "needs_user") and not late:
        raise HTTPException(409, f"job is {app.status}")
    record_result(db, app, status=body.status, detail=body.detail[:1000], logged_in=body.logged_in, account_label=body.account_label,
                  thread_url=body.thread_url[:1000], version=body.version[:24], text=body.text[:20_000],
                  limit=body.limit, limit_source=body.limit_source[:20], reason=body.reason[:20])
    db.commit()
    return {"ok": True, "status": app.status}


class ConnectionIn(BaseModel):
    platform: str
    status: str  # connected | logged_out | captcha | blocked | error | unknown
    account_label: str = ""
    has_saved_login: bool = False
    error: str | None = None


@router.post("/ext/connections")
def report_connections(items: list[ConnectionIn], user: User = DEVICE, db: Session = DB):
    """The extension tells us whether you're logged in on each platform (no password involved)."""
    for it in items[:20]:
        try:
            label = get_connector(it.platform).label
        except KeyError:
            continue
        row = db.scalar(select(PlatformConnection).where(PlatformConnection.user_id == user.id, PlatformConnection.platform == it.platform))
        if row is None:
            row = PlatformConnection(user_id=user.id, platform=it.platform)
            db.add(row)
        was = row.status
        status = it.status if it.status in ("connected", "logged_out", "captcha", "blocked", "error", "unknown") else "unknown"
        row.status, row.has_saved_login, row.last_error = status, it.has_saved_login, (it.error or None)
        row.account_label = it.account_label[:160] or row.account_label
        row.last_checked_at = utcnow()
        if was == "connected" and status == "logged_out":
            emit(db, type="connection.lost", key=f"connection.lost:{user.id}:{it.platform}:{utcnow():%Y%m%d%H%M}", user_id=user.id,
                 payload={"title": f"🔌 Logged out of {label}", "body": "Log in again in your browser so applications can be sent.",
                          "url": get_connector(it.platform).login_url, "level": "warning"})
    db.commit()
    return connections_out(db, user.id)
