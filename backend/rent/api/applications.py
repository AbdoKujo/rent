from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from pydantic import BaseModel

from .. import ai
from ..app_settings import get_user_setting
from ..apply import create_draft, extension_online, policy_check, queue_application, versions
from ..apply.applier import _history, devices, personalise, pick_applicants, pick_template, too_long_failure
from ..models import Application, Listing, Match, SearchProfile, User
from ..schemas import ApplicationCreate, ApplicationOut, ApplicationPatch, ApplicationSendIn
from .deps import DB, USER, get_or_404, get_owned
from .listings import one as listing_out

router = APIRouter(prefix="/applications", tags=["applications"])


def to_out(db: Session, user: User, app: Application, limits: dict | None = None) -> ApplicationOut:
    out = ApplicationOut.model_validate(app)
    listing = db.get(Listing, app.listing_id)
    out.listing = listing_out(db, user, listing) if listing else None
    if listing and app.channel == "platform_message":
        limits = limits if limits is not None else versions.platform_limits(db)
        out.length = versions.length_info(app, listing.source, limits)
        if (probably_refused(app, out.length) or too_long_failure(app)):
            pick = versions.best_fit(versions.options_for(db, app), listing.source, out.length["limit"])
            out.fitting_version = pick["name"] if pick else None  # may be the text in place (you switched to it)
    return out


def probably_refused(app: Application, length: dict | None) -> bool:
    """Uncertain and longer than the platform's box: the platform refused it (PAP: "Ce message est trop long.")."""
    return app.status == "uncertain" and bool(length and length["over"])


@router.get("", response_model=list[ApplicationOut])
def list_applications(user: User = USER, db: Session = DB, status: str | None = None, limit: int = 200):
    stmt = select(Application).where(Application.user_id == user.id).order_by(Application.updated_at.desc()).limit(min(limit, 500))
    if status:
        stmt = stmt.where(Application.status.in_(status.split(",")))
    limits = versions.platform_limits(db)
    return [to_out(db, user, a, limits) for a in db.scalars(stmt)]


@router.get("/too-long")
def too_long(user: User = USER, db: Session = DB):
    """Applications that failed because no version fit the platform's box (nothing was sent), and that fit now."""
    limits = versions.platform_limits(db)
    out = []
    for app in db.scalars(select(Application).where(Application.user_id == user.id, Application.status == "failed")):
        if not too_long_failure(app):
            continue
        listing = db.get(Listing, app.listing_id)
        pick = versions.best_fit(versions.options_for(db, app), listing.source, versions.platform_limit(db, listing.source, limits))
        if pick:
            out.append({"id": app.id, "title": listing.title, "platform": listing.source,
                        "platform_label": versions.label_of(listing.source), "version": pick["name"], "weight": pick["weight"]})
    return out


class ResendIn(BaseModel):
    ids: list[int]


@router.post("/resend-fitting")
def resend_fitting(body: ResendIn, user: User = USER, db: Session = DB):
    """You clicked "Send them": the applications refused as too long go out again with the version that fits."""
    _can_send(db, user)
    sent = 0
    for app_id in body.ids[:100]:
        app = get_owned(db, Application, app_id, user)
        if not too_long_failure(app):
            continue
        listing = db.get(Listing, app.listing_id)
        if versions.apply_best(db, app, listing.source, keep_current=False):
            continue  # still nothing fits
        queue_application(db, app)
        app.history = [*app.history[:-1], {**app.history[-1], "note": "sent again with a version that fits (your click)"}]
        sent += 1
    db.commit()
    return {"queued": sent}


def _can_send(db: Session, user: User) -> None:
    if get_user_setting(db, user.id, "sending_paused"):
        raise HTTPException(400, "Sending is paused (switch it back on at the top of the page).")
    if not devices(db, user.id):
        raise HTTPException(400, "Connect the rent browser extension first (Settings → Browser extension).")


@router.get("/{app_id}", response_model=ApplicationOut)
def get_application(app_id: int, user: User = USER, db: Session = DB):
    return to_out(db, user, get_owned(db, Application, app_id, user))


@router.post("", response_model=ApplicationOut)
async def create(body: ApplicationCreate, user: User = USER, db: Session = DB):
    """Create (or return the existing) draft for a listing — AI-personalised when available."""
    listing = get_or_404(db, Listing, body.listing_id)
    profile = get_owned(db, SearchProfile, body.profile_id, user) if body.profile_id else None
    if profile is None:  # the user's best matching search
        best = db.scalars(select(Match).where(Match.listing_id == listing.id, Match.user_id == user.id, Match.passed.is_(True))
                          .order_by(Match.score.desc())).first()
        profile = db.get(SearchProfile, best.profile_id) if best else None
    app = await create_draft(db, listing, profile, user.id, mode="manual")
    db.commit()
    return to_out(db, user, app)


@router.patch("/{app_id}", response_model=ApplicationOut)
def patch(app_id: int, body: ApplicationPatch, user: User = USER, db: Session = DB):
    app = get_owned(db, Application, app_id, user)
    data = body.model_dump(exclude_none=True)
    status = data.pop("status", None)
    message = data.pop("message", None)
    if message is not None and message.replace("\r\n", "\n") != app.message:
        # one of the template's versions, or your own text from now on (never replaced by a version)
        message = message.replace("\r\n", "\n")
        match = next((o for o in versions.template_options(db, app) if o["text"] == message), None)
        app.message, app.version = message, match["version"] if match else versions.EDITED
    for k, v in data.items():
        setattr(app, k, v)
    if status and status != app.status:
        _history(app, status, "set manually")
        app.progress = ""  # e.g. a job your browser never reported back on
        if status == "sent" and not app.sent_at:
            from ..db import utcnow

            app.sent_at = utcnow()
    db.commit()
    return to_out(db, user, app)


@router.post("/{app_id}/regenerate", response_model=ApplicationOut)
async def regenerate(app_id: int, user: User = USER, db: Session = DB):
    app = get_owned(db, Application, app_id, user)
    if app.status not in ("draft", "approved", "failed"):
        raise HTTPException(400, f"can't regenerate a {app.status} application")
    listing = db.get(Listing, app.listing_id)
    profile = db.get(SearchProfile, app.profile_id) if app.profile_id else None
    template = pick_template(db, user.id, profile)
    if not template:
        raise HTTPException(400, "no template")
    app.template_id = template.id
    try:  # told the platform's limit; a text still too long is not used (the note says so)
        await personalise(db, app, listing, template, pick_applicants(db, user.id, profile), profile, raise_errors=True)
    except ai.AIUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    versions.apply_best(db, app, listing.source)
    db.commit()
    return to_out(db, user, app)


@router.get("/{app_id}/versions")
def application_versions(app_id: int, user: User = USER, db: Session = DB):
    """The template's versions filled for this listing, with what fits the platform's box (the drawer's switch)."""
    app = get_owned(db, Application, app_id, user)
    listing = db.get(Listing, app.listing_id)
    limit = versions.platform_limit(db, listing.source)
    opts = versions.options_for(db, app) if app.channel == "platform_message" else []
    best = versions.best_fit(opts, listing.source, limit)
    return {"limit": limit, "platform_label": versions.label_of(listing.source), "current": app.version,
            "best": best["version"] if best else None,
            "options": [{"version": o["version"], "name": o["name"], "platforms": o["platforms"], "weight": o["weight"],
                         "fits": limit is None or o["weight"] <= limit, "current": o["text"] == app.message,
                         "reserved_elsewhere": bool(o["platforms"]) and listing.source not in o["platforms"]} for o in opts]}


class VersionIn(BaseModel):
    version: str


@router.post("/{app_id}/version", response_model=ApplicationOut)
def use_version(app_id: int, body: VersionIn, user: User = USER, db: Session = DB):
    """Put another version of the template in this draft (it stays while it fits the platform's box)."""
    app = get_owned(db, Application, app_id, user)
    if app.status not in ("draft", "approved", "failed"):
        raise HTTPException(409, f"can't change the message of a {app.status} application")
    pick = next((o for o in versions.template_options(db, app) if o["version"] == body.version), None)
    if pick is None:
        raise HTTPException(404, "this version doesn't exist (any more) in the template")
    app.message, app.version = pick["text"], pick["version"]
    if pick["version"] != versions.FULL:
        app.ai_generated = False
    db.commit()
    return to_out(db, user, app)


@router.post("/{app_id}/resend-short", response_model=ApplicationOut)
def resend_short(app_id: int, user: User = USER, db: Session = DB):
    """You clicked "Send the short version": an uncertain application longer than the platform's box (it refused
    it: nothing reached them) goes out again with the version that fits. Never done without your click; the
    "already contacted" check runs before sending."""
    app = get_owned(db, Application, app_id, user)
    listing = db.get(Listing, app.listing_id)
    limits = versions.platform_limits(db)
    if not (probably_refused(app, versions.length_info(app, listing.source, limits)) or too_long_failure(app)):
        raise HTTPException(409, "only for an application the platform refused as too long")
    _can_send(db, user)
    old = versions.length_info(app, listing.source, limits)
    if versions.apply_best(db, app, listing.source, limits, keep_current=False):
        raise HTTPException(400, f"No version of the template fits {versions.label_of(listing.source)} "
                                 f"({old['limit']:,} characters): add a shorter one in Templates.")
    name = next((o["name"] for o in versions.options_for(db, app) if o["text"] == app.message), "short")
    _history(app, "failed", f"{versions.label_of(listing.source)} refused the {old['weight']:,}-character message as too long")
    queue_application(db, app)
    app.history = [*app.history[:-1], {**app.history[-1], "note": f"sent again with the “{name}” version (your click)"}]
    db.commit()
    return to_out(db, user, app)


@router.get("/{app_id}/check")
def check(app_id: int, user: User = USER, db: Session = DB):
    """Would auto-send be allowed right now? (dry policy check)"""
    app = get_owned(db, Application, app_id, user)
    listing = db.get(Listing, app.listing_id)
    profile = db.get(SearchProfile, app.profile_id) if app.profile_id else None
    reason = policy_check(db, app, listing, profile)
    return {"allowed": reason is None, "reason": reason, "extension_online": extension_online(db, user.id),
            "extension_paired": bool(devices(db, user.id))}


@router.post("/{app_id}/send", response_model=ApplicationOut)
def send(app_id: int, body: ApplicationSendIn, user: User = USER, db: Session = DB):
    """You clicked Send: the job goes to YOUR browser extension, which opens the page in your
    browser (your session), fills the form and sends it, or waits for you on a captcha."""
    app = get_owned(db, Application, app_id, user)
    if app.status in ("sent", "in_progress", "queued") and not body.dry_run:
        raise HTTPException(409, f"already {app.status}")
    if app.status == "uncertain" and not body.dry_run:
        raise HTTPException(409, "last attempt is UNCERTAIN: check the platform first, then mark it sent or failed")
    if get_user_setting(db, user.id, "sending_paused") and not body.dry_run:
        raise HTTPException(400, "Sending is paused (switch it back on at the top of the page).")
    if not devices(db, user.id):
        raise HTTPException(400, "Connect the rent browser extension first (Settings → Browser extension).")
    listing = db.get(Listing, app.listing_id)
    too_long_why = versions.fit_reason(db, app, listing.source)
    if too_long_why and not body.dry_run:  # a test run still goes: it shows what the page itself accepts
        raise HTTPException(400, too_long_why[0].upper() + too_long_why[1:] + ".")
    queue_application(db, app, dry_run=body.dry_run)
    db.commit()
    return to_out(db, user, app)


@router.post("/{app_id}/cancel", response_model=ApplicationOut)
def cancel(app_id: int, user: User = USER, db: Session = DB):
    app = get_owned(db, Application, app_id, user)
    if app.status != "queued":
        raise HTTPException(409, f"can't cancel: {app.status}")
    _history(app, "draft", "cancelled before the browser picked it up")
    app.progress = ""
    db.commit()
    return to_out(db, user, app)


@router.delete("/{app_id}")
def delete(app_id: int, user: User = USER, db: Session = DB):
    db.delete(get_owned(db, Application, app_id, user))
    db.commit()
    return {"ok": True}
