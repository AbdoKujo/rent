from __future__ import annotations

import asyncio
import statistics
import time
from datetime import timedelta

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .. import ai
from ..app_settings import (
    EDITABLE_USER_SETTINGS, REPLY_CHECK_CHOICES, SECRET_USER_SETTINGS, USER_DEFAULTS, all_user_settings, get_setting, get_user_setting,
    set_user_setting,
)
from ..apply.applier import devices, extension_online
from ..config import get_settings
from ..connectors import all_connectors, get_connector
from ..db import utcnow
from ..models import Application, ConnectorRun, Event, Listing, Notification, SourceState, User, UserListing
from ..pipeline.prefs import CLEANERS
from ..pipeline.process import rematch_user
from ..netsafe import check_host
from ..pipeline import rent_control
from ..schemas import SettingsPatch, SourceOut, SourcePatch
from ..security import decrypt_json, encrypt, encrypt_json
from ..worker import coverage_gap, ensure_source_states, run_source
from .deps import ADMIN, DB, USER, get_or_404

router = APIRouter(tags=["system"])
_inline_runs: set[asyncio.Task] = set()


def worker_alive(db: Session) -> bool:
    hb = get_setting(db, "worker_heartbeat") or {}
    return bool(hb) and time.time() - hb.get("at", 0) < 30


def health(state: SourceState) -> str:
    if not state.enabled:
        return "disabled"
    if state.last_run_at is None:
        return "idle"
    if state.consecutive_failures and state.last_error_kind == "offline":
        return "offline"  # no internet on this computer, not the platform
    if state.consecutive_failures >= 3:
        return "down"
    if state.consecutive_failures > 0:
        return "degraded"
    return "ok"


def source_out(db: Session, state: SourceState) -> SourceOut:
    c = get_connector(state.name)
    day = utcnow() - timedelta(days=1)
    week = utcnow() - timedelta(days=7)
    runs = db.scalars(select(ConnectorRun).where(ConnectorRun.source == state.name).order_by(ConnectorRun.id.desc()).limit(12)).all()
    gap = coverage_gap(runs) if state.enabled else None
    status = health(state)
    return SourceOut(
        **{k: v for k, v in c.info().items() if k in ("name", "label", "homepage", "capabilities", "notes", "login_url")},
        enabled=state.enabled, interval_seconds=state.interval_seconds, consecutive_failures=state.consecutive_failures,
        last_run_at=state.last_run_at, last_success_at=state.last_success_at, last_error=state.last_error,
        last_error_kind=state.last_error_kind, next_run_at=state.next_run_at, run_requested=state.run_requested_at is not None,
        health="degraded" if gap and status == "ok" else status,
        coverage=gap,
        listings_total=db.scalar(select(func.count(Listing.id)).where(Listing.source == state.name)) or 0,
        listings_24h=db.scalar(select(func.count(Listing.id)).where(Listing.source == state.name, Listing.first_seen_at >= day)) or 0,
        email_only_7d=db.scalar(select(func.count(Listing.id)).where(
            Listing.source == state.name, Listing.first_seen_via == "email", Listing.first_seen_at >= week)) or 0,
        recent_runs=[{"at": r.started_at.isoformat(), "ok": r.ok, "found": r.found, "new": r.new, "matched": r.matched,
                      "ms": r.duration_ms, "error": r.error, "trigger": r.trigger} for r in runs],
    )


@router.get("/health")
def health_check():
    return {"ok": True}


@router.get("/sources", response_model=list[SourceOut])
def list_sources(user: User = USER, db: Session = DB):
    """Platforms are crawled once for everybody; everyone can see their health."""
    ensure_source_states()
    db.commit()  # end the read snapshot taken during authentication: see the rows just created
    order = [c.name for c in all_connectors()]
    states = sorted(db.scalars(select(SourceState)).all(), key=lambda s: order.index(s.name) if s.name in order else 99)
    return [source_out(db, s) for s in states if s.name in order]


@router.patch("/sources/{name}", response_model=SourceOut)
def patch_source(name: str, body: SourcePatch, admin: User = ADMIN, db: Session = DB):
    state = get_or_404(db, SourceState, name)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(state, k, v)
    if body.enabled:
        state.next_run_at = utcnow()
    db.commit()
    return source_out(db, state)


@router.post("/sources/{name}/run", response_model=SourceOut)
async def run_now(name: str, admin: User = ADMIN, db: Session = DB):
    state = get_or_404(db, SourceState, name)
    if state.last_error_kind == "blocked" and state.consecutive_failures and state.next_run_at and state.next_run_at > utcnow():
        from zoneinfo import ZoneInfo

        at = state.next_run_at.astimezone(ZoneInfo("Europe/Paris")).strftime("%H:%M")
        raise HTTPException(409, f"{get_connector(name).label} refused rent's last check (anti-bot). rent tries again "
                                 f"at {at} by itself: checking sooner makes the block last longer.")
    state.run_requested_at = utcnow()
    db.commit()
    if not worker_alive(db):  # no worker process: run it here
        task = asyncio.create_task(run_source(name, "manual"))
        _inline_runs.add(task)
        task.add_done_callback(_inline_runs.discard)
    return source_out(db, state)


@router.get("/status")
def status(user: User = USER, db: Session = DB):
    s = get_settings()
    day = utcnow() - timedelta(days=1)
    imap = decrypt_json(get_user_setting(db, user.id, "imap") or "", None)
    return {
        "mode": s.mode,
        "worker_alive": worker_alive(db),
        "ai_configured": ai.ai_configured(user.id),
        "ai_chain": [f"{c.name}{' (cooling down)' if c.cooling else ''}" for c in ai.load_chain(user.id, include_cooling=True)],
        "imap_configured": bool(imap and imap.get("host")),
        "imap_error": get_user_setting(db, user.id, "imap_error"),
        "prim_configured": bool(get_user_setting(db, user.id, "prim_api_key") or s.prim_api_key),
        "prim_error": get_user_setting(db, user.id, "prim_error"),
        "rent_control_year": (rent_control.load() or {}).get("year"),
        "sending_paused": bool(get_user_setting(db, user.id, "sending_paused")),
        "extension": {"paired": bool(devices(db, user.id)), "online": extension_online(db, user.id)},
        "counts": {
            "listings": db.scalar(select(func.count(Listing.id))) or 0,
            "listings_24h": db.scalar(select(func.count(Listing.id)).where(Listing.first_seen_at >= day)) or 0,
            "applications": db.scalar(select(func.count(Application.id)).where(Application.user_id == user.id)) or 0,
            "sent": db.scalar(select(func.count(Application.id)).where(Application.user_id == user.id, Application.sent_at.is_not(None))) or 0,
            "unread": db.scalar(select(func.count(Notification.id)).where(Notification.user_id == user.id, Notification.read_at.is_(None))) or 0,
        },
    }


def _settings_out(db: Session, user: User) -> dict:
    values = all_user_settings(db, user.id)
    out = {k: v for k, v in values.items() if k in EDITABLE_USER_SETTINGS}
    for k in CLEANERS:  # settings saved before a field existed still show every field
        out[k] = {**USER_DEFAULTS[k], **(out.get(k) or {})}
    out["prim_api_key"] = "••••••" if values.get("prim_api_key") else ""
    imap = decrypt_json(values.get("imap") or "", None) or {}
    out["imap"] = {**{k: imap.get(k, "") for k in ("host", "port", "user", "folder", "smtp_host", "smtp_port")},
                   "password": "••••••" if imap.get("password") else ""}
    return out


@router.get("/settings")
def get_user_settings(user: User = USER, db: Session = DB):
    return _settings_out(db, user)


@router.patch("/settings")
def patch_settings(body: SettingsPatch, user: User = USER, db: Session = DB):
    bad = set(body.values) - EDITABLE_USER_SETTINGS
    if bad:
        raise HTTPException(400, f"unknown settings: {sorted(bad)}")
    changed_prefs = False
    for k, v in body.values.items():
        if k == "prim_api_key":
            if v == "••••••":
                continue
            set_user_setting(db, user.id, "prim_error", None)
            v = encrypt(v) if v else ""
        elif k == "imap":
            old = decrypt_json(get_user_setting(db, user.id, "imap") or "", {}) or {}
            if v in (None, {}, ""):
                v = ""
            else:
                merged = {**old, **{kk: vv for kk, vv in (v or {}).items() if vv != "••••••"}}
                for h in (merged.get("host"), merged.get("smtp_host")):
                    if h:
                        check_host(h)
                v = encrypt_json(merged)
                set_user_setting(db, user.id, "imap_error", None)
                set_user_setting(db, user.id, "imap_last_uid", 0)
        elif k in SECRET_USER_SETTINGS:
            continue
        elif k == "reply_check_minutes":
            if v not in REPLY_CHECK_CHOICES or isinstance(v, bool):
                raise HTTPException(400, f"reply_check_minutes must be one of {list(REPLY_CHECK_CHOICES)}")
        elif k in CLEANERS:  # who I am, how I move, what matters: re-rank quietly below
            v = CLEANERS[k](v)
            changed_prefs = changed_prefs or v != {**USER_DEFAULTS[k], **(get_user_setting(db, user.id, k) or {})}
        set_user_setting(db, user.id, k, v)
    rearmed: list[str] = []
    if changed_prefs:
        db.flush()
        if "travel" in body.values:  # other modes accepted: every journey is picked again
            db.execute(update(UserListing).where(UserListing.user_id == user.id, UserListing.commute.is_not(None)).values(commute=None))
        rearmed = rematch_user(db, user.id)
    db.commit()
    if rearmed:
        return {**_settings_out(db, user), "rearmed": rearmed}
    return _settings_out(db, user)


@router.get("/stats")
def stats(user: User = USER, db: Session = DB, days: int = 7):
    """Speed metrics: how long between publication on the platform and detection here."""
    since = utcnow() - timedelta(days=days)
    rows = db.execute(select(Listing.source, Listing.published_at, Listing.first_seen_at, Listing.extra)
                      .where(Listing.first_seen_at >= since)).all()
    per: dict[str, dict] = {}
    for source, published, seen, extra in rows:
        p = per.setdefault(source, {"count": 0, "delays": []})
        p["count"] += 1
        if published and seen and source in ("leboncoin", "lacartedescolocs") and not (extra or {}).get("backlog"):
            delay = (seen - published).total_seconds() / 60
            if 0 <= delay < 24 * 60:
                p["delays"].append(delay)
    out = {s: {"listings": p["count"], "median_detection_min": round(statistics.median(p["delays"]), 1) if p["delays"] else None,
               "samples": len(p["delays"])} for s, p in per.items()}
    apps = db.execute(select(Application.status, func.count(Application.id)).where(Application.user_id == user.id)
                      .group_by(Application.status)).all()
    return {"sources": out, "applications": {s: n for s, n in apps}}


@router.get("/events")
def recent_events(user: User = USER, db: Session = DB, limit: int = 50):
    events = db.scalars(select(Event).where(Event.user_id == user.id).order_by(Event.id.desc()).limit(min(limit, 200))).all()
    return [{"id": e.id, "type": e.type, "created_at": e.created_at, "listing_id": e.listing_id, "profile_id": e.profile_id,
             "payload": e.payload, "deliveries": [{"consumer": d.consumer, "status": d.status, "attempts": d.attempts,
                                                   "last_error": d.last_error} for d in e.deliveries]} for e in events]

