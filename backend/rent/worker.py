"""Background worker: platform crawlers + event dispatcher + AI + commute + e-mail.

Scales with users because crawling does NOT: each platform is crawled with a few
queries built from the union of everybody's searches ("crawl once, match many"),
then every new listing is matched against each user's searches.

Runs inside the API process (RENT_RUN_WORKER=true, dev / local edition) or as its own
process with `rent worker` (production). Only ONE worker runs at a time (heartbeat).
"""

from __future__ import annotations

import asyncio
import logging
import os
import random
import shutil
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import delete, select

from . import ai
from .app_settings import get_setting, get_user_setting, set_setting, set_user_setting
from .apply import RetryLater, catch_up, expire_stale_claims, handle_matched_event
from .config import get_settings
from .connectors import ConnectorError, ListingData, SearchQuery, all_connectors, connector_for_url, get_connector
from .connectors.base import is_offline
from .db import session_scope, utcnow
from .models import (
    Application, ConnectorRun, Event, EventDelivery, Listing, Match, NotificationChannel, Place, RouteCache, SearchProfile,
    SourceState, UserListing, UserSetting,
)
from .notify import render_event, send
from .pipeline.areas import profile_bbox
from .pipeline.events import emit
from .pipeline.matching import budget_for
from .pipeline.prefs import UserPrefs
from .pipeline.process import UserContext, evaluate_matches, ingest, refresh_scores
from .security import decrypt, decrypt_json

log = logging.getLogger("rent.worker")

UNHEALTHY_AFTER = 3
MAX_BACKOFF = 3600
BLOCKED_RETRY = 600  # first two retries after an anti-bot refusal
OFFLINE_RETRY = 60  # no internet on this computer: try again soon, it says nothing about the platform
QUERY_TIMEOUT = 600  # a query that hangs (a site that trickles, a PC that slept) never blocks its platform's loop
KNOWN_DAYS = 90  # listings stored in the last N days (first crawl of a list only)
# read back to the last complete crawl minus this: a listing can show up in a platform's search later than the
# date it carries (Leboncoin's moderation: a median detection delay near an hour on 21/11)
SINCE_MARGIN = timedelta(hours=3)
MAX_COMMUNES_PER_CRAWL = 40
MAX_OVERRIDES_PER_SOURCE = 25
PARIS_BBOX = {"lat_min": 48.80, "lat_max": 48.91, "lon_min": 2.22, "lon_max": 2.47}
# one crawl covers every kind of search. PAP: rooms, studios, flats and flat-shares are all under "appartement"
SINGLE_CLASS_SOURCES = {"crous", "lokaviz", "lacartedescolocs", "pap"}
COMMUNES_PER_REQUEST = {"leboncoin": 15, "lacartedescolocs": 8, "pap": 10}  # what one platform request can hold
PARIS_ARRONDISSEMENTS = [f"750{n:02d}" for n in range(1, 21)]
# coverage check (regle.md section 3, 22/11): a crawl that brought this many listings normally comes from most of the
# Paris arrondissements it asked for. Two such crawls in a row from under a quarter of them = the platform is answering
# another question than ours (Leboncoin, 12/11 -> 22/11: only the 17th and 18th, for ten days, without one error)
COVERAGE_MIN_FOUND = 30
COVERAGE_MIN_ASKED = 5
COVERAGE_MIN_SHARE = 0.25


def ensure_source_states() -> None:
    with session_scope() as db:
        for c in all_connectors():
            if db.get(SourceState, c.name) is None:
                db.add(SourceState(name=c.name, interval_seconds=c.default_interval, next_run_at=utcnow()))


def _union_bbox(boxes: list[dict]) -> dict | None:
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    return {"lat_min": min(b["lat_min"] for b in boxes), "lat_max": max(b["lat_max"] for b in boxes),
            "lon_min": min(b["lon_min"] for b in boxes), "lon_max": max(b["lon_max"] for b in boxes)}


def build_queries(db, source: str) -> list[SearchQuery]:
    """Crawl plan for one platform: a handful of broad queries, whatever the number of users."""
    profiles = [p for p in db.scalars(select(SearchProfile).where(SearchProfile.active.is_(True)))
                if source in (p.sources or [])]
    groups: dict[str, list[SearchProfile]] = defaultdict(list)
    custom: dict[str, SearchQuery] = {}
    for p in profiles:
        override = (p.source_overrides or {}).get(source) or {}
        if override:  # a user's own search URL: its own query (capped)
            key = str(sorted(override.items()))
            if key in custom:
                custom[key].profile_ids.append(p.id)
            elif len(custom) < MAX_OVERRIDES_PER_SOURCE:
                custom[key] = SearchQuery(profile_ids=[p.id], kind=p.kind, city=p.city or "Paris", override=override)
            continue
        cls = "all" if source in SINGLE_CLASS_SOURCES else ("coloc" if p.kind == "room_in_coloc" else "rent")
        groups[cls].append(p)
    queries = list(custom.values())
    for cls, group in groups.items():
        paris_codes: set[str] = set()
        communes: dict[str, dict] = {}
        commune_votes: dict[str, int] = defaultdict(int)
        zones: list[dict] = []
        boxes: list[dict] = []
        paris_needed = False
        budgets, surfaces = [], []
        for p in group:
            codes = [c for c in (p.postal_codes or []) if c.startswith("75")]
            paris_codes.update(codes)
            if not p.postal_codes and not p.communes and not p.zones:
                paris_needed = True  # no area = Paris (default city)
            for c in p.communes or []:
                communes.setdefault(c.get("code", c.get("name", "")), c)
                commune_votes[c.get("code", c.get("name", ""))] += 1
            zones.extend((p.zones or [])[:5])
            boxes.append(p.bbox or profile_bbox(p))
            budgets.append(budget_for(p, None))
            surfaces.append(p.min_surface)
        if paris_codes or paris_needed:
            boxes.append(PARIS_BBOX)
        top = [communes[k] for k in sorted(communes, key=lambda k: -commune_votes[k])[:MAX_COMMUNES_PER_CRAWL]]
        per = COMMUNES_PER_REQUEST.get(source)
        chunks = [top[i:i + per] for i in range(0, len(top), per)] if per and top else [top]
        for i, chunk in enumerate(chunks):
            queries.append(SearchQuery(
                profile_ids=[p.id for p in group],
                kind="room_in_coloc" if cls == "coloc" else "solo_apartment",
                city="Paris",
                # "75…" = crawl Paris too (only once, with the first chunk)
                postal_codes=(sorted(paris_codes) or (["75000"] if paris_needed else [])) if i == 0 else [],
                communes=chunk, zones=zones[:20], bbox=_union_bbox(boxes),
                # the widest need of the group (each user's own limits are applied in matching)
                max_rent=None if any(b is None for b in budgets) else int(max(budgets) * 1.05),
                min_surface=None if any(s is None for s in surfaces) else min(surfaces),
            ))
    return queries


def _arrondissement(postal_code: str | None) -> str | None:
    pc = (postal_code or "").strip()
    return "75016" if pc == "75116" else pc if pc in PARIS_ARRONDISSEMENTS else None


def coverage_of(queries: list[SearchQuery], postal_codes) -> dict | None:
    """Which of the Paris arrondissements the crawl asked for its answers came from (the postcodes of the listings
    it found, as stored: La Carte des Colocs gives a position only, the postcode comes from ingest)."""
    asked: set[str] = set()
    for q in queries:
        for pc in q.postal_codes:
            if pc == "75000":
                asked.update(PARIS_ARRONDISSEMENTS)
            elif a := _arrondissement(pc):
                asked.add(a)
    if not asked:
        return None
    postal_codes = list(postal_codes)
    seen = {a for pc in postal_codes if (a := _arrondissement(pc))}
    return {"asked": sorted(asked), "seen": sorted(seen & asked), "found": len(postal_codes)}


def coverage_gap(runs) -> dict | None:
    """The platform answers, but from only a few of the arrondissements asked, two big crawls in a row (newest first)."""
    big = [r.coverage for r in runs if r.ok and r.coverage and r.coverage.get("found", 0) >= COVERAGE_MIN_FOUND][:2]
    if len(big) == 2 and all(len(c["asked"]) >= COVERAGE_MIN_ASKED
                             and len(c["seen"]) < COVERAGE_MIN_SHARE * len(c["asked"]) for c in big):
        return big[0]
    return None


async def run_source(name: str, trigger: str = "schedule") -> ConnectorRun:
    """One crawl pass for one platform. Never raises."""
    connector = get_connector(name)
    started = time.monotonic()
    with session_scope() as db:
        state = db.get(SourceState, name)
        queries = build_queries(db, name)
        run = ConnectorRun(source=name, trigger=trigger)
        db.add(run)
        db.flush()
        run_id = run.id
        run_started = state.last_run_at = utcnow()
        state.run_requested_at = None
        # the first successful crawl of a platform = its whole backlog: imported silently
        first_import = state.last_success_at is None
        known = frozenset(db.scalars(select(Listing.source_id).where(
            Listing.source == name, Listing.first_seen_at >= utcnow() - timedelta(days=KNOWN_DAYS))))
        caught_up = state.caught_up_at or state.last_success_at
        since = caught_up - SINCE_MARGIN if caught_up else None
    error: Exception | None = None
    items: dict[str, ListingData] = {}
    try:
        for i, q in enumerate(queries):
            if i:
                await asyncio.sleep(random.uniform(2, 5))
            q.known, q.since = known, since
            try:
                found = await asyncio.wait_for(connector.discover(q), QUERY_TIMEOUT)
            except asyncio.TimeoutError as exc:
                raise ConnectorError(f"{name}: no answer within {QUERY_TIMEOUT // 60} min", "network") from exc
            for item in found:
                items[item.source_id] = item
    except Exception as exc:  # noqa: BLE001 - any failure is recorded, loop continues
        error = exc
    stats = None
    with session_scope() as db:
        if items:
            stats = await ingest(db, list(items.values()), via="poll", silent=first_import)
            if first_import:
                log.info("[%s] first import: %d listings stored silently", name, stats.new)
        run = db.get(ConnectorRun, run_id)
        state = db.get(SourceState, name)
        run.finished_at = utcnow()
        run.duration_ms = int((time.monotonic() - started) * 1000)
        if stats:
            run.found, run.new, run.matched = stats.found, stats.new, stats.matched
        if error is None:
            run.ok = True
            state.consecutive_failures = 0
            state.last_success_at = utcnow()
            if not any(q.incomplete for q in queries):  # every list read down to what we had: caught up
                state.caught_up_at = run_started
            state.last_error = state.last_error_kind = None
            state.unhealthy_notified = False
            delay = state.interval_seconds
            ids = list(items)
            run.coverage = coverage_of(queries, [pc for i in range(0, len(ids), 500) for pc in db.scalars(
                select(Listing.postal_code).where(Listing.source == name, Listing.source_id.in_(ids[i:i + 500])))])
            db.flush()
            recent = db.scalars(select(ConnectorRun).where(ConnectorRun.source == name)
                                .order_by(ConnectorRun.id.desc()).limit(6)).all()
            if gap := coverage_gap(recent):
                log.warning("[%s] answers only from %s of the %d arrondissements asked", name, gap["seen"], len(gap["asked"]))
                emit(db, type="connector.unhealthy", key=f"connector.coverage:{name}:{utcnow():%Y%m%d}",
                     payload={"source": name, "label": connector.label, "kind": "coverage", **gap})
        else:
            kind = "offline" if is_offline(error) else error.kind if isinstance(error, ConnectorError) else "error"
            run.error = f"{type(error).__name__}: {error}"[:2000]
            state.consecutive_failures += 1
            state.last_error, state.last_error_kind = run.error, kind
            log.warning("[%s] failed (%s, %d in a row): %s", name, kind, state.consecutive_failures, error)
            # no internet here is not the platform being down: no alert (it couldn't leave anyway)
            if kind != "offline" and state.consecutive_failures >= UNHEALTHY_AFTER and not state.unhealthy_notified:
                emit(db, type="connector.unhealthy", key=f"connector.unhealthy:{name}:{utcnow():%Y%m%d%H%M}",
                     payload={"source": name, "failures": state.consecutive_failures, "error": run.error, "kind": kind})
                state.unhealthy_notified = True
            delay = min(state.interval_seconds * 2 ** min(state.consecutive_failures, 5), MAX_BACKOFF)
            if kind == "unsupported":
                delay = MAX_BACKOFF
            elif kind == "offline":
                # a failed name lookup never reaches the platform: back within a minute of the internet,
                # and the next run reads as deep as needed to catch up (see connectors.base.mostly_new)
                delay = min(OFFLINE_RETRY, state.interval_seconds)
            elif kind == "blocked" and state.consecutive_failures <= 2:
                delay = min(delay, BLOCKED_RETRY)  # a challenge page comes and goes: don't wait a whole hour
        state.next_run_at = utcnow() + timedelta(seconds=max(30, delay + delay * random.uniform(-0.15, 0.15)))
        if queries and not error:
            log.info("[%s] %d queries, %d found, %s new, %s matched (%d ms)", name, len(queries), run.found, run.new,
                     run.matched, run.duration_ms)
    return run


async def ingest_url(url: str, via: str = "manual") -> tuple[int | None, str]:
    """Import one listing from its URL (manual import or e-mail alert)."""
    connector = connector_for_url(url)
    if connector is None:
        return None, "no connector for this URL"
    with session_scope() as db:
        existing = db.scalar(select(Listing).where(Listing.url == url))
        if existing:
            if via not in (existing.seen_via or []):
                existing.seen_via = [*(existing.seen_via or []), via]
            return existing.id, "already known"
    try:
        data = await connector.fetch_details(url)
    except ConnectorError as exc:
        return None, f"fetch failed: {exc}"
    if data is None:
        return None, "listing not found (removed?)"
    with session_scope() as db:
        await ingest(db, [data], via=via)
        listing = db.scalar(select(Listing).where(Listing.source == data.source, Listing.source_id == data.source_id))
        return (listing.id if listing else None), "imported"


# ---------------------------------------------------------------------------- dispatch


def _in_quiet_hours(db, user_id: int | None, now: datetime) -> datetime | None:
    if user_id is None:
        return None
    qh = get_user_setting(db, user_id, "quiet_hours")
    if not qh or not qh.get("start") or not qh.get("end"):
        return None
    from zoneinfo import ZoneInfo

    local = now.astimezone(ZoneInfo("Europe/Paris"))
    start = datetime.combine(local.date(), datetime.strptime(qh["start"], "%H:%M").time(), local.tzinfo)
    end = datetime.combine(local.date(), datetime.strptime(qh["end"], "%H:%M").time(), local.tzinfo)
    if start <= end:
        return end if start <= local < end else None
    if local >= start:
        return end + timedelta(days=1)
    return end if local < end else None


async def dispatch_once(limit: int = 50) -> int:
    now = utcnow()
    with session_scope() as db:
        q = select(EventDelivery.id).where(EventDelivery.status == "pending", EventDelivery.next_attempt_at <= now) \
            .order_by(EventDelivery.id).limit(limit)
        if db.bind.dialect.name == "postgresql":
            q = q.with_for_update(skip_locked=True)  # safe with several worker replicas
        ids = db.scalars(q).all()
    for delivery_id in ids:
        with session_scope() as db:
            d = db.get(EventDelivery, delivery_id)
            if d is None or d.status != "pending":
                continue
            event = db.get(Event, d.event_id)
            try:
                if d.consumer.startswith("notify:"):
                    channel = db.get(NotificationChannel, int(d.consumer.split(":", 1)[1]))
                    if channel is None or not channel.enabled:
                        d.status = "skipped"
                        continue
                    if channel.kind != "inapp":
                        until = _in_quiet_hours(db, channel.user_id, now)
                        if until:
                            d.next_attempt_at = until.astimezone(timezone.utc)
                            continue
                    await send(db, channel, render_event(db, event))
                    d.status = "done"
                elif d.consumer == "applier":
                    d.last_error = await handle_matched_event(db, event, d.attempts)
                    d.status = "done"
                else:
                    d.status = "skipped"
            except RetryLater as exc:
                d.attempts += 1
                d.last_error = str(exc)
                d.next_attempt_at = utcnow() + timedelta(seconds=30)
            except Exception as exc:  # noqa: BLE001
                d.attempts += 1
                d.last_error = f"{type(exc).__name__}: {exc}"[:1000]
                d.status = "failed" if d.attempts >= 6 else "pending"
                d.next_attempt_at = utcnow() + timedelta(seconds=30 * 2 ** d.attempts)
                log.warning("delivery %s (%s) failed: %s", d.id, d.consumer, exc)
    with session_scope() as db:
        expire_stale_claims(db)
    return len(ids)


# ---------------------------------------------------------------------------- AI (shared)


def _merge_ai(listing: Listing, facts: dict) -> None:
    mapping = {
        "charges": "charges_eur", "deposit": "deposit_eur", "agency_fees": "agency_fees_eur",
        "furnished": "furnished", "surface": "surface_m2", "rooms": "rooms", "bedrooms": "bedrooms",
        "housemates": "housemates", "charges_included": "charges_included",
    }
    for col, key in mapping.items():
        if getattr(listing, col) is None and facts.get(key) is not None:
            setattr(listing, col, facts[key])
    if listing.available_from is None and facts.get("available_from"):
        try:
            listing.available_from = date.fromisoformat(facts["available_from"][:10])
        except ValueError:
            pass
    if not listing.dpe and facts.get("dpe") and len(facts["dpe"]) == 1:
        listing.dpe = facts["dpe"].upper()


async def ai_once(limit: int = 3) -> int:
    """Listing analysis is shared: done once per listing with the app-level providers."""
    with session_scope() as db:
        pending = db.scalars(select(Listing).where(Listing.ai_status == "pending").order_by(Listing.id.desc()).limit(50)).all()
        if not pending:
            return 0
        if not ai.ai_configured(None):
            for listing in pending:
                listing.ai_status = "skipped"
            return 0
        only_matches = get_setting(db, "ai_only_on_matches")
        todo = []
        for listing in pending:
            passed = db.scalar(select(Match.id).where(Match.listing_id == listing.id, Match.passed.is_(True)))
            if only_matches and not passed:
                listing.ai_status = "skipped"
            elif len(todo) < limit:
                todo.append(listing.id)
    for listing_id in todo:
        with session_scope() as db:
            listing = db.get(Listing, listing_id)
            try:
                facts = (await ai.extract_facts(listing)).model_dump()
            except ai.AIUnavailable as exc:
                listing.ai_status = "error"
                listing.ai = {"error": str(exc)}
                continue
            listing.ai, listing.ai_status, listing.ai_provider = facts, "done", ai.last_used.get()
            _merge_ai(listing, facts)
            refresh_scores(listing)
            evaluate_matches(db, listing, UserContext.load(db))
    return len(todo)


# ---------------------------------------------------------------------------- commute (per user)


def prim_key(db, user_id: int) -> str:
    return decrypt(get_user_setting(db, user_id, "prim_api_key") or "") or get_settings().prim_api_key


async def commute_once(per_user: int = 4, max_users: int = 50) -> int:
    """Estimate missing commutes, then refine with real PRIM journeys (user's key, else the app's)."""
    from .pipeline import commute

    done = 0
    since = utcnow() - timedelta(days=14)
    with session_scope() as db:
        user_ids = list(dict.fromkeys(db.scalars(select(Place.user_id).where(Place.user_id.is_not(None)))))[:max_users]
    for uid in user_ids:
        with session_scope() as db:
            places = list(db.scalars(select(Place).where(Place.user_id == uid)))
            key = prim_key(db, uid)
            travel = UserPrefs.load(db, uid).travel
            rows = db.execute(
                select(Listing, UserListing).join(Match, Match.listing_id == Listing.id)
                .outerjoin(UserListing, (UserListing.listing_id == Listing.id) & (UserListing.user_id == uid))
                .where(Match.user_id == uid, Match.passed.is_(True), Listing.first_seen_at >= since).distinct()
                .order_by(Listing.id.desc()).limit(200)
            ).all()
            todo: list[int] = []
            ctx = None
            for listing, state in rows:
                current = (state.commute if state else None) or {}
                if any(str(p.id) not in current for p in places) and commute.listing_point(listing):
                    if state is None:
                        state = UserListing(user_id=uid, listing_id=listing.id)
                        db.add(state)
                    state.commute = commute.estimate(listing, places, travel)
                    ctx = ctx or UserContext.load(db, user_id=uid)
                    evaluate_matches(db, listing, ctx)
                pending = [e for e in ((state.commute if state else None) or {}).values() if e.get("mode") != "transit" and not e.get("prim_tried")]
                if key and pending and len(todo) < per_user:
                    todo.append(listing.id)
        for listing_id in todo:
            with session_scope() as db:
                listing = db.get(Listing, listing_id)
                state = db.scalar(select(UserListing).where(UserListing.user_id == uid, UserListing.listing_id == listing_id))
                places = list(db.scalars(select(Place).where(Place.user_id == uid)))
                proxy = type("L", (), {"lat": listing.lat, "lon": listing.lon, "postal_code": listing.postal_code,
                                       "geo_precision": listing.geo_precision, "commute": state.commute if state else None})()
                fresh = utcnow() - timedelta(days=commute.CACHE_DAYS)

                def cache_get(k: str, db=db, fresh=fresh) -> dict | None:
                    row = db.scalar(select(RouteCache).where(RouteCache.key == k, RouteCache.computed_at >= fresh))
                    return None if row is None else {"minutes": row.minutes, "summary": row.summary, "transfers": row.transfers}

                def cache_put(k: str, result: dict | None, db=db) -> None:
                    row = db.scalar(select(RouteCache).where(RouteCache.key == k)) or RouteCache(key=k)
                    row.minutes = (result or {}).get("minutes")
                    row.summary = ((result or {}).get("summary") or "")[:200]
                    row.transfers = (result or {}).get("transfers")
                    row.computed_at = utcnow()
                    db.add(row)
                    db.flush()

                try:
                    trips = await commute.refine_with_prim(proxy, places, key, travel, cache_get, cache_put)
                except PermissionError as exc:
                    set_user_setting(db, uid, "prim_error", str(exc))
                    break
                except Exception as exc:  # noqa: BLE001 - quota / network: try later
                    log.info("PRIM (user %s): %s", uid, exc)
                    break
                set_user_setting(db, uid, "prim_error", None)
                if state is not None:
                    state.commute = trips
                evaluate_matches(db, listing, UserContext.load(db, user_id=uid))
                done += 1
    return done


# ---------------------------------------------------------------------------- e-mail (per user)


def handle_reply(db, mail: dict, user_id: int) -> str:
    """A landlord/flatmate answered: find this user's application and mark it 'replied'."""
    from .apply.applier import _history

    candidates = db.scalars(
        select(Application).join(Listing, Listing.id == Application.listing_id)
        .where(Application.user_id == user_id, Application.status.in_(("sent", "uncertain", "replied", "viewing")))
    ).all()
    if mail.get("platform"):
        candidates = [a for a in candidates if a.listing.source == mail["platform"]]
    hit = None
    for app in candidates:
        listing = app.listing
        if any(listing.url in u or listing.source_id in u for u in mail.get("urls", [])):
            hit = app
            break
        title = (listing.title or "").lower()
        if any(len(t) >= 6 and (t.lower() in title or title in t.lower()) for t in mail.get("titles", [])):
            hit = app
            break
    if hit:
        if hit.status in ("sent", "uncertain"):
            _history(hit, "replied", f"e-mail: {mail['subject'][:120]}")
        emit(db, type="application.replied", key=f"application.replied:{hit.id}:{mail['subject'][:60]}", user_id=user_id,
             listing_id=hit.listing_id,
             payload={"title": f"💬 Reply: {hit.listing.title[:70]}", "body": mail["snippet"][:300], "url": hit.listing.url, "level": "match"})
        return f"application {hit.id} replied"
    emit(db, type="message.received", key=f"message.received:{user_id}:{mail['subject'][:80]}:{mail['snippet'][:40]}", user_id=user_id,
         payload={"title": f"💬 {mail.get('platform') or 'Platform'}: {mail['subject'][:90]}", "body": mail["snippet"][:300], "level": "match"})
    return "unmatched reply"


def handle_reply_mail(db, mail: dict, user_id: int) -> str:
    """Someone answered: into the conversation (the extension re-reads platform threads)."""
    from .conversations import THREAD_PLATFORMS, from_direct_email, from_notification

    # a person writing to you (or a platform relaying their e-mail, like PAP): the text itself is the message
    if mail["kind"] == "direct" or mail.get("platform") not in THREAD_PLATFORMS:
        conv = from_direct_email(db, user_id, mail)
        if conv is not None:
            return f"conversation {conv.id}: e-mail stored"
        return handle_reply(db, mail, user_id) if mail["kind"] == "reply" else "not about one of your applications: ignored"
    # Leboncoin / La Carte des Colocs: "you have a new message" -> read the thread on the site
    conv = from_notification(db, user_id, mail)
    outcome = handle_reply(db, mail, user_id)
    return f"conversation {conv.id}: thread to re-read ({outcome})" if conv else outcome


async def conversations_once() -> int:
    """Auto-replies, e-mail answers, and replies your browser stopped reporting on."""
    from .conversations import auto_reply, send_email_reply
    from .models import Conversation, ConversationMessage

    now = utcnow()
    done = 0
    with session_scope() as db:
        for m in db.scalars(select(ConversationMessage).where(ConversationMessage.status == "sending",
                                                              ConversationMessage.claimed_at < now - timedelta(minutes=20))):
            m.status, m.error = "failed", "your browser stopped answering while sending: check the platform before retrying"
        mail_ids = list(db.scalars(select(ConversationMessage.id).join(Conversation, Conversation.id == ConversationMessage.conversation_id)
                                   .where(ConversationMessage.status == "queued", Conversation.channel == "email").limit(20)))
        auto_ids = list(db.scalars(select(Conversation.id).where(
            Conversation.auto_reply.is_(True), Conversation.status == "open", Conversation.has_reply.is_(True),
            Conversation.last_incoming_at <= now - timedelta(seconds=75)).limit(50)))
    for mid in mail_ids:
        with session_scope() as db:
            m = db.get(ConversationMessage, mid)
            if m and m.status == "queued" and not get_user_setting(db, m.user_id, "sending_paused"):
                await send_email_reply(db, m)
                done += 1
    for cid in auto_ids:
        try:
            with session_scope() as db:
                conv = db.get(Conversation, cid)
                if conv and not get_user_setting(db, conv.user_id, "sending_paused"):
                    outcome = await auto_reply(db, conv)
                    if outcome not in ("nothing new", "already handled"):
                        log.info("auto-reply conversation %s: %s", cid, outcome)
                        done += 1
        except Exception:  # noqa: BLE001 - one conversation never blocks the others
            log.exception("auto-reply failed for conversation %s", cid)
    return done


EMAIL_EVERY = timedelta(minutes=5)


async def email_once(max_users: int = 40) -> int:
    from .ingest.email_alerts import poll_mailbox

    with session_scope() as db:
        rows = db.execute(select(UserSetting.user_id, UserSetting.value).where(UserSetting.key == "imap")).all()
        due = []
        for uid, value in rows:
            if not value:
                continue
            last = get_user_setting(db, uid, "imap_checked_at")
            if last and utcnow() - datetime.fromisoformat(last) < EMAIL_EVERY:
                continue
            due.append(uid)
    total = 0
    for uid in due[:max_users]:
        with session_scope() as db:
            config = decrypt_json(get_user_setting(db, uid, "imap") or "", None)
            set_user_setting(db, uid, "imap_checked_at", utcnow().isoformat())
        if not config or not config.get("host"):
            continue
        try:
            with session_scope() as db:
                mails = await poll_mailbox(db, uid, config)
                set_user_setting(db, uid, "imap_error", None)
        except Exception as exc:  # noqa: BLE001 - wrong password, server down...
            with session_scope() as db:
                set_user_setting(db, uid, "imap_error", f"{type(exc).__name__}: {exc}"[:300])
            continue
        for mail in mails:
            if mail["kind"] in ("direct", "reply"):
                with session_scope() as db:
                    log.info("reply e-mail (user %s): %s", uid, handle_reply_mail(db, mail, uid))
            else:
                for url in mail["urls"]:
                    _, outcome = await ingest_url(url, via="email")
                    if outcome != "already known":  # it asked the platform: one page at a time, like a person
                        await asyncio.sleep(random.uniform(2, 5))
        total += len(mails)
    return total


async def catch_up_once(max_users: int = 500) -> int:
    """Every minute: for users with a search on Auto, send what couldn't go out yet (see applier.catch_up)."""
    with session_scope() as db:
        user_ids = sorted({p.user_id for p in db.scalars(select(SearchProfile).where(SearchProfile.active.is_(True),
                                                                                     SearchProfile.user_id.is_not(None)))
                           if "auto" in (p.apply_modes or {}).values()})[:max_users]
    total = 0
    for uid in user_ids:
        try:
            with session_scope() as db:
                total += await catch_up(db, uid)
        except Exception:  # noqa: BLE001 - one user's problem never blocks the others
            log.exception("catch-up failed for user %s", uid)
    return total


def housekeeping() -> None:
    s = get_settings()
    cutoff = date.today() - timedelta(days=s.snapshot_days)
    for source_dir in s.snapshots_dir.glob("*"):
        for day_dir in source_dir.glob("*"):
            try:
                if date.fromisoformat(day_dir.name) < cutoff:
                    shutil.rmtree(day_dir, ignore_errors=True)
            except ValueError:
                continue
    with session_scope() as db:
        db.execute(delete(ConnectorRun).where(ConnectorRun.started_at < utcnow() - timedelta(days=14)))
        from .models import AuthSession, PairingCode

        db.execute(delete(AuthSession).where(AuthSession.expires_at < utcnow() - timedelta(days=7)))
        db.execute(delete(PairingCode).where(PairingCode.expires_at < utcnow() - timedelta(days=1)))


class Worker:
    def __init__(self) -> None:
        self._stop = asyncio.Event()
        self._tasks: list[asyncio.Task] = []
        self.pid = os.getpid()

    def _claim(self) -> bool:
        with session_scope() as db:
            hb = get_setting(db, "worker_heartbeat") or {}
            other_alive = hb.get("pid") not in (None, self.pid) and time.time() - hb.get("at", 0) < 30
            if other_alive:
                return False
            set_setting(db, "worker_heartbeat", {"pid": self.pid, "at": time.time()})
            return True

    async def start(self) -> None:
        ensure_source_states()
        if self._claim():
            self._start_loops()
        else:
            # another worker's heartbeat is fresh: a real second worker, or the process we just
            # restarted. Wait for the heartbeat to go stale, then take over.
            log.warning("another worker's heartbeat is fresh; waiting to take over")
            self._tasks = [asyncio.create_task(self._wait_and_claim(), name="claim")]

    async def _wait_and_claim(self) -> None:
        while not self._stop.is_set():
            await asyncio.sleep(10)
            if self._claim():
                log.info("previous worker gone: taking over")
                self._start_loops()
                return

    def _start_loops(self) -> None:
        self._tasks += [asyncio.create_task(self._source_loop(c.name), name=f"source:{c.name}") for c in all_connectors()]
        self._tasks += [
            asyncio.create_task(self._loop(dispatch_once, 3), name="dispatch"),
            asyncio.create_task(self._loop(ai_once, 5), name="ai"),
            asyncio.create_task(self._loop(commute_once, 20), name="commute"),
            asyncio.create_task(self._loop(email_once, 60), name="email"),
            asyncio.create_task(self._loop(catch_up_once, 60), name="catch-up"),
            asyncio.create_task(self._loop(conversations_once, 20), name="conversations"),
            asyncio.create_task(self._loop(self._heartbeat, 10), name="heartbeat"),
            asyncio.create_task(self._loop(asyncio.to_thread, 6 * 3600, housekeeping), name="housekeeping"),
        ]
        log.info("worker started (%d tasks)", len(self._tasks))

    async def stop(self) -> None:
        self._stop.set()
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        with session_scope() as db:
            hb = get_setting(db, "worker_heartbeat") or {}
            if hb.get("pid") == self.pid:
                set_setting(db, "worker_heartbeat", None)

    async def _heartbeat(self) -> None:
        with session_scope() as db:
            set_setting(db, "worker_heartbeat", {"pid": self.pid, "at": time.time()})

    async def _loop(self, fn, every: float, *args) -> None:
        while not self._stop.is_set():
            try:
                await fn(*args)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("loop %s crashed", getattr(fn, "__name__", fn))
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=every)
            except asyncio.TimeoutError:
                pass

    async def _source_loop(self, name: str) -> None:
        await asyncio.sleep(random.uniform(0, 5))  # don't hit every site at the same second
        while not self._stop.is_set():
            try:
                with session_scope() as db:
                    state = db.get(SourceState, name)
                    now = utcnow()
                    manual = state.run_requested_at is not None
                    due = manual or (state.enabled and (state.next_run_at is None or state.next_run_at <= now))
                    has_profiles = bool(build_queries(db, name)) if due else False
                if due and has_profiles:
                    await run_source(name, "manual" if manual else "schedule")
                elif due:
                    with session_scope() as db:
                        st = db.get(SourceState, name)
                        st.run_requested_at = None
                        st.next_run_at = utcnow() + timedelta(seconds=st.interval_seconds)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("source loop %s crashed", name)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=3)
            except asyncio.TimeoutError:
                pass


async def run_forever() -> None:
    worker = Worker()
    await worker.start()
    try:
        await asyncio.Event().wait()
    finally:
        await worker.stop()
