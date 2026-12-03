"""Application workflow (multi-user). Sending happens in the user's OWN browser, through
the rent extension: real browser, real sessions, captchas solved by a human.

    listing.matched --(apply mode)--> draft --(auto + policy OK, or "Send")--> queued
        queued --(extension claims it)--> in_progress --> sent | uncertain | failed
                                                      \\-> needs_user (captcha / login: waits for you)

Safety rails for auto mode (all must pass): your pause switch off · platform supported ·
not logged out on that platform · scam score below your threshold · AI analysis done ·
daily limit · never twice for the same flat (also across platforms).

Catch-up: what couldn't go out when it was found (sending paused, search not on Auto yet,
browser not connected, logged out...) is sent as soon as it can, if it's younger than your
catch-up window (default 6 h). See catch_up().
"""

from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import ai
from ..app_settings import get_user_setting
from ..connectors import get_connector
from ..connectors.base import APPLY
from ..db import utcnow
from ..models import (
    ApiToken, Applicant, Application, Document, Event, Listing, Match, PlatformConnection, SearchProfile, Template, User,
    UserListing,
)
from ..pipeline.events import emit
from . import versions

log = logging.getLogger(__name__)

EXTENSION_ONLINE_WINDOW = timedelta(minutes=3)
CLAIM_TIMEOUT = timedelta(minutes=20)  # a claimed job without result -> "uncertain"


class RetryLater(Exception):
    """The delivery should be retried later (e.g. waiting for AI analysis)."""


def idempotency_key(listing: Listing, user_id: int) -> str:
    # one application per flat per user, whichever search found it (and across duplicate platforms).
    # The user id is part of the key itself so databases created by the single-user version
    # (UNIQUE on this column alone) accept the same flat for several users.
    return f"u{user_id}:flat:{listing.duplicate_of_id or listing.id}"


def pick_template(db: Session, user_id: int, profile: SearchProfile | None) -> Template | None:
    if profile and profile.template_id:
        t = db.get(Template, profile.template_id)
        if t and t.user_id == user_id:
            return t
    kind = profile.kind if profile else "solo_apartment"
    q = select(Template).where(Template.user_id == user_id)
    return db.scalars(q.where(Template.kind == kind)).first() or db.scalars(q.where(Template.kind == "any")).first()


def pick_applicants(db: Session, user_id: int, profile: SearchProfile | None) -> list[Applicant]:
    if profile and profile.applicant_ids:
        people = [db.get(Applicant, i) for i in profile.applicant_ids]
        people = [p for p in people if p and p.user_id == user_id]
        if people:
            return people
    primary = db.scalars(select(Applicant).where(Applicant.user_id == user_id)
                         .order_by(Applicant.is_primary.desc(), Applicant.id)).first()
    return [primary] if primary else []


def shareable_documents(db: Session, user_id: int, applicants: list[Applicant]) -> list[dict]:
    """Only non-sensitive docs (DossierFacile link etc.) are ever attached automatically."""
    ids = [a.id for a in applicants]
    docs = db.scalars(select(Document).where(Document.user_id == user_id, Document.sensitive.is_(False))).all()
    shared = [{"id": d.id, "name": d.name, "kind": d.kind, "url": d.url, "sha256": d.sha256}
              for d in docs if d.applicant_id is None or d.applicant_id in ids]
    for a in applicants:
        if a.dossierfacile_url:
            shared.append({"id": None, "name": f"DossierFacile {a.first_name}", "kind": "link", "url": a.dossierfacile_url, "sha256": None})
    return shared


def _history(app: Application, status: str, note: str = "") -> None:
    app.status = status
    app.history = [*(app.history or []), {"at": utcnow().isoformat(), "status": status, "note": note}]


async def create_draft(db: Session, listing: Listing, profile: SearchProfile | None, user_id: int, mode: str = "assisted") -> Application:
    key = idempotency_key(listing, user_id)
    existing = db.scalar(select(Application).where(Application.user_id == user_id, Application.idempotency_key == key))
    if existing:
        return existing
    template = pick_template(db, user_id, profile)
    applicants = pick_applicants(db, user_id, profile)
    is_crous = listing.source == "crous"
    app = Application(
        user_id=user_id, listing_id=listing.id, profile_id=profile.id if profile else None,
        template_id=template.id if template else None, idempotency_key=key, mode=mode,
        profile_name=profile.name if profile else "",
        channel="crous_booking" if is_crous else "platform_message",
        documents_shared=shareable_documents(db, user_id, applicants),
    )
    _history(app, "draft", f"created ({mode})")
    if not is_crous and template:
        values = ai.template_vars(listing, applicants, profile)
        app.subject = ai.render_template(template.subject or "", values)
        app.message, app.version = ai.render_template(template.body, values), versions.FULL
        await personalise(db, app, listing, template, applicants, profile)
        versions.apply_best(db, app, listing.source, keep_current=False)  # the version that fits the platform's box
    db.add(app)
    db.flush()
    return app


async def personalise(db: Session, app: Application, listing: Listing, template: Template, applicants: list[Applicant],
                      profile: SearchProfile | None, *, raise_errors: bool = False) -> None:
    """The AI adapts the full template to the listing, told the platform's limit; a text still too long is not
    used (your shorter version is, without AI)."""
    if not (template.ai_personalize or raise_errors) or not ai.ai_configured(app.user_id):
        if raise_errors:
            raise ai.AIUnavailable("No AI provider configured: add a key in Settings.")
        return
    limit = versions.platform_limit(db, listing.source)
    try:
        d = await ai.draft_message(listing=listing, applicants=applicants, template_body=template.body, profile=profile,
                                   language=template.language, user_id=app.user_id, max_chars=limit)
    except ai.AIUnavailable as exc:
        if raise_errors:
            raise
        app.ai_warnings = [f"AI draft unavailable: {exc}"]
        return
    w = versions.weight(d.message)
    if limit and w > limit:
        app.ai_warnings = d.missing_facts
        app.result = {**(app.result or {}), "note": f"The AI text was too long for {versions.label_of(listing.source)} "
                                                    f"({w:,} / {limit:,} characters): your template is used without AI."}
        return
    app.subject, app.message, app.ai_warnings, app.ai_generated, app.version = d.subject, d.message, d.missing_facts, True, versions.FULL


# ---------------------------------------------------------------------------- extension


def devices(db: Session, user_id: int) -> list[ApiToken]:
    return list(db.scalars(select(ApiToken).where(ApiToken.user_id == user_id, ApiToken.kind == "extension",
                                                  ApiToken.revoked_at.is_(None))))


def extension_online(db: Session, user_id: int) -> bool:
    return any(d.last_used_at and utcnow() - d.last_used_at < EXTENSION_ONLINE_WINDOW for d in devices(db, user_id))


def connection(db: Session, user_id: int, platform: str) -> PlatformConnection | None:
    if platform == "lokaviz":  # same MSE login as Crous
        return db.scalar(select(PlatformConnection).where(PlatformConnection.user_id == user_id,
                                                          PlatformConnection.platform.in_(("lokaviz", "crous")))
                         .order_by(PlatformConnection.updated_at.desc()))
    return db.scalar(select(PlatformConnection).where(PlatformConnection.user_id == user_id, PlatformConnection.platform == platform))


def policy_check(db: Session, app: Application, listing: Listing, profile: SearchProfile | None) -> str | None:
    """Return a reason if auto-sending must NOT happen."""
    uid = app.user_id
    if get_user_setting(db, uid, "sending_paused"):
        return "sending is paused (your global switch)"
    connector = get_connector(listing.source)
    if APPLY not in connector.capabilities:
        return f"{connector.label} doesn't support sending"
    if not devices(db, uid):
        return "no browser extension connected (Settings → Browser extension)"
    conn = connection(db, uid, listing.source)
    if conn and conn.status == "logged_out" and not conn.has_saved_login:
        return f"you're logged out of {connector.label}: log in in your browser"
    if get_user_setting(db, uid, "auto_apply_scam_check") and             listing.scam_score >= int(get_user_setting(db, uid, "auto_apply_max_scam_score")):
        return f"scam score {listing.scam_score} too high for auto mode (Settings → Sending safety)"
    if profile:
        since = utcnow() - timedelta(days=1)
        # sent in the last 24 h + already on their way (a catch-up can queue several at once)
        sent_today = db.scalar(select(func.count(Application.id)).where(
            Application.user_id == uid, Application.profile_id == profile.id, Application.id != app.id,
            or_(Application.sent_at >= since, Application.status.in_(("queued", "in_progress", "needs_user"))))) or 0
        if sent_today >= profile.daily_apply_limit:
            return f"daily limit reached ({profile.daily_apply_limit})"
    if app.status not in ("draft", "approved", "failed"):
        return f"application already {app.status}"
    from ..models import Conversation

    other = db.scalar(select(Conversation.id).where(
        Conversation.user_id == uid, Conversation.listing_id == listing.id,
        (Conversation.application_id.is_(None)) | (Conversation.application_id != app.id)))
    if other:
        return "you're already in a conversation with them (Messages)"
    if listing.source != "crous" and not app.message.strip():
        return "empty message"
    return versions.fit_reason(db, app, listing.source)  # too long for the platform's box and no version fits


def queue_application(db: Session, app: Application, *, dry_run: bool = False) -> Application:
    """Hand the job to the user's browser extension (it polls every ~30 s)."""
    if app.channel == "platform_message":  # the text in place, or the version that fits the box (never over yours)
        versions.apply_best(db, app, db.get(Listing, app.listing_id).source)
    app.dry_run = dry_run
    app.queued_at = utcnow()
    app.claimed_at = None
    app.device_id = None
    app.progress = "waiting for your browser"
    app.error = None
    _history(app, "queued", "dry run" if dry_run else "")
    listing = db.get(Listing, app.listing_id)
    if not extension_online(db, app.user_id):
        emit(db, type="application.waiting_browser", key=f"application.waiting_browser:{app.id}:{app.queued_at:%Y%m%d%H}",
             user_id=app.user_id, listing_id=app.listing_id,
             payload={"title": "🧩 Open your browser to send", "body": f"“{listing.title[:70]}” is ready: your rent extension is offline.",
                      "url": listing.url, "level": "warning"})
    db.flush()
    return app


def record_result(db: Session, app: Application, *, status: str, detail: str = "", logged_in: bool | None = None,
                  account_label: str = "", thread_url: str = "", version: str = "", text: str = "",
                  limit: int | None = None, limit_source: str = "", reason: str = "") -> Application:
    """Called when the extension reports back.

    version / text: what the browser put in the box (a shorter version when the full one didn't fit); the
    application then shows exactly what went out, and the thread reader recognises it as ours.
    limit / limit_source: the box limit it read on the page (learned for everyone). reason "too_long": nothing
    was sent because no version fits."""
    listing = db.get(Listing, app.listing_id)
    connector = get_connector(listing.source)
    status = status if status in ("sent", "uncertain", "failed", "needs_user", "needs_login", "captcha", "dry_run_ok",
                                  "already_contacted") else "uncertain"
    if limit is not None and limit_source:
        versions.learn_limit(db, listing.source, limit, limit_source)
    if text and status in ("sent", "uncertain") and not app.dry_run and text != app.message:
        known = {o["version"] for o in versions.template_options(db, app)}
        app.message = text
        app.version = version if version in known else versions.EDITED
    elif version and status in ("sent", "uncertain") and not app.dry_run and not app.version:
        app.version = version[:24]
    conn = connection(db, app.user_id, listing.source) or PlatformConnection(user_id=app.user_id, platform=listing.source)
    db.add(conn)
    if status in ("needs_login", "captcha", "needs_user"):
        # the extension keeps the tab open and waits for the human; tell them
        conn.status = "logged_out" if status == "needs_login" else "captcha" if status == "captcha" else conn.status
        conn.last_checked_at = utcnow()
        app.progress = detail or ("log in to continue" if status == "needs_login" else "solve the captcha to continue")
        _history(app, "needs_user", app.progress)
        emit(db, type="application.needs_user", key=f"application.needs_user:{app.id}:{app.attempts}:{status}",
             user_id=app.user_id, listing_id=app.listing_id,
             payload={"title": f"👋 {connector.label} needs you", "body": app.progress, "url": listing.url, "level": "warning"})
        db.flush()
        return app
    if logged_in is not None:
        conn.status = "connected" if logged_in else "logged_out"
        conn.last_checked_at = utcnow()
        if account_label:
            conn.account_label = account_label[:160]
    app.result = {**(app.result or {}), "detail": detail, "dry_run": app.dry_run,
                  "too_long": reason == "too_long" and not app.dry_run}
    if status == "already_contacted" and not app.dry_run:
        # you had written to them yourself, outside rent: count it as contacted, never send twice
        from ..conversations import for_application

        app.error, app.progress = None, ""
        app.sent_at = app.sent_at or utcnow()
        app.result["already_contacted"] = True
        _history(app, "sent", f"already in contact with them (outside rent): not sent again. {detail}".strip())
        for_application(db, app, thread_url or None)
        emit(db, type="application.already_contacted", key=f"application.already_contacted:{app.id}", user_id=app.user_id,
             listing_id=listing.id, payload={"title": f"ℹ Already in contact: {listing.title[:70]}",
                                             "body": "You had already written to them yourself, so rent didn't send it again.",
                                             "url": listing.url, "level": "info"})
        db.flush()
        return app
    if status == "dry_run_ok" or app.dry_run:
        app.error = None if status in ("dry_run_ok", "sent", "uncertain") else detail
        _history(app, "draft", f"dry run: {detail}")
        app.progress = ""
        db.flush()
        return app
    app.error = None if status == "sent" else detail
    if status == "sent":
        app.sent_at = utcnow()
        if conn.status != "connected":
            conn.status, conn.last_checked_at = "connected", utcnow()
        from ..conversations import for_application

        for_application(db, app, thread_url or None)  # where their answer will show up
    app.progress = ""
    _history(app, status, detail)
    if status == "failed" and reason == "too_long":
        from ..config import get_settings

        emit(db, type="application.failed", key=f"application.failed:{app.id}:{app.attempts}", user_id=app.user_id,
             listing_id=listing.id,
             payload={"title": f"✂ Too long for {connector.label}: {listing.title[:60]}",
                      "body": f"{detail} Add a shorter version to your template: rent offers to send it again.",
                      "url": f"{get_settings().app_url.rstrip('/')}/templates", "level": "warning"})
        db.flush()
        return app
    emit(db, type=f"application.{status}", key=f"application.{status}:{app.id}:{app.attempts}", user_id=app.user_id,
         listing_id=listing.id,
         payload={"title": f"{'✅' if status == 'sent' else '⚠'} Application {status}: {listing.title[:70]}",
                  "body": detail, "url": listing.url, "level": "info" if status == "sent" else "warning"})
    db.flush()
    return app


def expire_stale_claims(db: Session) -> int:
    """A tab that crashed or a laptop that went to sleep mid-send: never retry blindly."""
    cutoff = utcnow() - CLAIM_TIMEOUT
    n = 0
    for app in db.scalars(select(Application).where(Application.status == "in_progress", Application.claimed_at < cutoff)):
        _history(app, "uncertain", "the browser stopped answering while sending: check the platform before retrying")
        app.error = "browser stopped answering mid-send"
        n += 1
    return n


async def handle_matched_event(db: Session, event: Event, attempts: int) -> str:
    """Consumer for the 'applier' delivery. Returns a short outcome string."""
    listing = db.get(Listing, event.listing_id)
    profile = db.get(SearchProfile, event.profile_id) if event.profile_id else None
    if not listing or not profile or not profile.user_id:
        return "skipped: listing or profile gone"
    mode = (profile.apply_modes or {}).get(listing.source, "off")
    if mode == "off" or not profile.active:
        return "skipped: apply mode off" if mode == "off" else "skipped: search paused"
    uid = profile.user_id
    why_draft = auto_block(db, listing, profile) if mode == "auto" else None
    if mode == "auto" and not why_draft and not armed_for(profile, listing):
        why_draft = "found before this search was set to Auto, or imported silently: yours to send"
    if why_draft:
        mode = "assisted"  # kept as a draft for you: Auto never sends what it isn't sure about
    if mode == "auto" and ai.ai_configured(uid) and get_user_setting(db, uid, "auto_apply_requires_ai") \
            and listing.ai_status == "pending" and attempts < 10:
        raise RetryLater("waiting for AI analysis")
    app = await create_draft(db, listing, profile, uid, mode)
    db.commit()
    if mode == "assisted":
        emit(db, type="application.draft_ready", key=f"application.draft_ready:{app.id}", user_id=uid,
             listing_id=listing.id, profile=profile,
             payload={"title": f"✍ Draft ready: {listing.title[:70]}",
                      "body": f"Not sent by itself: {why_draft}. Review it and press Send." if why_draft else "Review it and press Send.",
                      "url": listing.url})
        db.commit()
        return f"draft {app.id} ready"
    reason = policy_check(db, app, listing, profile)
    if reason:
        emit(db, type="application.held", key=f"application.held:{app.id}", user_id=uid, listing_id=listing.id, profile=profile,
             payload={"title": f"✋ Not auto-sent: {listing.title[:70]}", "body": reason, "url": listing.url, "level": "warning"})
        db.commit()
        return f"held: {reason}"
    queue_application(db, app)
    db.commit()
    return f"queued for the extension: {app.id}"


def user_of(db: Session, user_id: int) -> User | None:
    return db.get(User, user_id)


NOT_CONTACTED = ("draft", "approved", "failed")  # nothing reached the landlord (failed = before or without Send)


def contacted_twin(db: Session, listing: Listing, user_id: int) -> Listing | None:
    """A listing that may be this same flat (`extra.maybe_same`: same area, rent and size, a text that can't tell)
    which you already applied to, or are talking with."""
    from ..models import Conversation

    ids = [i for i in (listing.extra or {}).get("maybe_same") or [] if isinstance(i, int)]
    for twin in db.scalars(select(Listing).where(Listing.id.in_(ids))) if ids else []:
        app = db.scalar(select(Application).where(Application.user_id == user_id,
                                                  Application.idempotency_key == idempotency_key(twin, user_id)))
        if app is not None and app.status not in NOT_CONTACTED:
            return twin
        if db.scalar(select(Conversation.id).where(Conversation.user_id == user_id, Conversation.listing_id == twin.id)):
            return twin
    return None


def auto_block(db: Session, listing: Listing, profile: SearchProfile, match: Match | None = None) -> str | None:
    """Why this search's Auto must not send this listing by itself (it becomes a draft instead)."""
    twin = contacted_twin(db, listing, profile.user_id)
    if twin is not None:
        return (f"maybe the same flat as the {get_connector(twin.source).label} listing you already applied to "
                "(same area, rent and size): check before sending")
    match = match or db.scalar(select(Match).where(Match.listing_id == listing.id, Match.profile_id == profile.id))
    if match is None:
        return None
    if match.verify:
        flags = [r["text"] for r in (match.reasons or []) if r.get("kind") == "?"]
        return "to verify: " + "; ".join(flags[:2]) if flags else "something to verify"
    if match.score < profile.auto_min_score:
        return f"score {match.score} is under this search's Auto minimum ({profile.auto_min_score})"
    return None


def armed_for(profile: SearchProfile, listing: Listing) -> bool:
    """Auto only covers what arrived after it was armed, plus the listings the user ticked then.

    A listing imported silently (a platform's first crawl, a catch-up of listings rent had missed: `extra.backlog`)
    never "arrived": it was found late, whatever its publication date, and sending it is the user's decision.
    22/11: the Leboncoin catch-up's listings published in the last 24 h (the catch-up window) were queued by
    `catch_up` because only an undated backlog listing counted as old (regle.md section 3)."""
    if listing.id in (profile.auto_catchup_ids or []):
        return True
    if (listing.extra or {}).get("backlog"):
        return False
    if profile.auto_armed_at is None:  # armed before this rule existed
        return True
    return listing.first_seen_at >= profile.auto_armed_at


def release_queued(db: Session, profile: SearchProfile, note: str) -> int:
    """The search is paused or deleted: what it queued and no browser took yet goes back to a draft."""
    apps = db.scalars(select(Application).where(Application.user_id == profile.user_id, Application.profile_id == profile.id,
                                                Application.status == "queued", Application.claimed_at.is_(None))).all()
    for app in apps:
        app.queued_at = None
        app.progress = ""
        _history(app, "draft", note)
    return len(apps)


# ---------------------------------------------------------------------------- catch-up

CATCHUP_SKIP_NEWER = timedelta(minutes=3)  # brand-new listings are handled by their own "matched" event


def listing_age_ok(listing: Listing, cutoff) -> bool:
    """Young enough to still be worth a message? Publication date when the platform gives one,
    otherwise when we first saw it, except a platform's first-import backlog (age unknown = old)."""
    if listing.published_at:
        return listing.published_at >= cutoff
    if (listing.extra or {}).get("backlog"):
        return False
    return listing.first_seen_at >= cutoff


async def catch_up(db: Session, user_id: int) -> int:
    """Contact the matching listings of the last N hours nobody contacted yet, on searches set to Auto.

    Typical cases: sending was paused when they arrived, the search was switched to Auto later,
    the browser extension wasn't connected, you were logged out of the platform.
    Returns how many applications were queued.
    """
    hours = float(get_user_setting(db, user_id, "auto_apply_catchup_hours") or 0)
    if hours <= 0 or get_user_setting(db, user_id, "sending_paused") or not devices(db, user_id):
        return 0
    profiles = {p.id: p for p in db.scalars(select(SearchProfile).where(SearchProfile.user_id == user_id, SearchProfile.active.is_(True)))
                if "auto" in (p.apply_modes or {}).values()}
    if not profiles:
        return 0
    now = utcnow()
    cutoff = now - timedelta(hours=hours)
    rows = db.execute(
        select(Match, Listing).join(Listing, Listing.id == Match.listing_id)
        .where(Match.profile_id.in_(list(profiles)), Match.passed.is_(True),
               or_(Listing.published_at >= cutoff, Listing.first_seen_at >= cutoff))
        .order_by(Match.score.desc())
    ).all()
    hidden = set(db.scalars(select(UserListing.listing_id).where(UserListing.user_id == user_id, UserListing.status == "hidden")))
    wait_ai = ai.ai_configured(user_id) and get_user_setting(db, user_id, "auto_apply_requires_ai")
    queued, seen = 0, set()
    for match, listing in rows:
        profile = profiles[match.profile_id]
        if (profile.apply_modes or {}).get(listing.source) != "auto" or not armed_for(profile, listing):
            continue
        if auto_block(db, listing, profile, match):
            continue  # under the Auto score or something to verify: stays an alert / a draft
        if listing.id in hidden or not listing_age_ok(listing, cutoff) or now - listing.first_seen_at < CATCHUP_SKIP_NEWER:
            continue
        key = idempotency_key(listing, user_id)
        if key in seen:
            continue  # one application per flat, even if several searches / platforms match
        seen.add(key)
        if wait_ai and listing.ai_status == "pending":
            continue  # next round
        app = db.scalar(select(Application).where(Application.user_id == user_id, Application.idempotency_key == key))
        # already contacted, on its way, failed/uncertain (never retried blindly), or a draft YOU made.
        # One exception: refused as too long before anything left (nothing reached them), and a version fits now
        retry_short = app is not None and app.mode == "auto" and too_long_failure(app) and app.attempts < 3
        if app is not None and (app.status not in ("draft", "approved") or app.mode == "manual") and not retry_short:
            continue
        try:
            if app is None:
                app = await create_draft(db, listing, profile, user_id, "auto")
            app.mode = "auto"
            reason = policy_check(db, app, listing, profile)
            if reason:
                emit(db, type="application.held", key=f"application.held:{app.id}", user_id=user_id, listing_id=listing.id,
                     profile=profile, payload={"title": f"✋ Not auto-sent: {listing.title[:70]}", "body": reason,
                                               "url": listing.url, "level": "warning"})
                db.commit()
                continue
            queue_application(db, app)
            app.history = [*app.history[:-1], {**app.history[-1], "note": f"catch-up: posted {_ago(listing, now)}, not contacted yet"}]
            db.commit()
            queued += 1
        except IntegrityError:  # the regular "matched" path created it at the same moment
            db.rollback()
    if queued:
        emit(db, type="application.catch_up", key=f"application.catch_up:{user_id}:{now:%Y%m%d%H%M}", user_id=user_id,
             payload={"title": f"↻ Catching up: {queued} listing{'s' if queued > 1 else ''} sent to your browser",
                      "body": f"Matches of the last {hours:g} h that hadn't been contacted yet (sending was paused, Auto was off, "
                              "or your browser wasn't connected).", "level": "match"})
        db.commit()
    return queued


def too_long_failure(app: Application) -> bool:
    """Failed because no version fit the platform's box: nothing was sent (safe to send again once one fits)."""
    return app.status == "failed" and bool((app.result or {}).get("too_long"))


def _ago(listing: Listing, now) -> str:
    ref = listing.published_at or listing.first_seen_at
    minutes = int((now - ref).total_seconds() // 60)
    return f"{minutes} min ago" if minutes < 120 else f"{minutes // 60} h ago"
