"""Ingest pipeline: connector output -> shared Listing -> enrichment -> per-user matches -> events.

Listings are global (crawled once for everybody). Everything personal is per user:
matches (through the user's search profiles), commute (their places), hidden/favorite
state (UserListing) and alerts (one per flat per user).
"""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from dataclasses import dataclass, field, fields
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..connectors.base import ListingData
from ..db import utcnow
from ..models import Listing, Match, Place, SearchProfile, UserListing, UserSetting
from . import commute, dedup, geo, matching, rent_control, scam
from .prefs import UserPrefs
from .events import emit

log = logging.getLogger(__name__)

# ListingData fields copied onto the Listing row
COPY_FIELDS = [f.name for f in fields(ListingData) if f.name not in ("source", "source_id", "extra", "raw")]


@dataclass
class IngestStats:
    found: int = 0
    new: int = 0
    updated: int = 0
    matched: int = 0
    events: int = 0
    new_ids: list[int] = field(default_factory=list)


def _apply_fields(listing: Listing, data: ListingData, *, overwrite: bool) -> list[str]:
    changed = []
    for name in COPY_FIELDS:
        value = getattr(data, name)
        if value in (None, "", []):
            continue
        current = getattr(listing, name)
        # never replace a full description / gallery with a truncated list-page one
        if name in ("description", "images", "title") and current and len(value) <= len(current):
            continue
        if current in (None, "", []) or (overwrite and current != value):
            if name == "price" and current is not None and current != value:
                listing.price_history = [*(listing.price_history or []), {"at": utcnow().isoformat(), "price": current}]
            setattr(listing, name, value)
            changed.append(name)
    if data.extra:
        listing.extra = {**(listing.extra or {}), **data.extra}
    if data.raw is not None:
        listing.raw = data.raw
    return changed


def upsert_listing(db: Session, data: ListingData, via: str) -> tuple[Listing, bool, list[str]]:
    listing = db.scalar(select(Listing).where(Listing.source == data.source, Listing.source_id == data.source_id))
    if listing is None:
        listing = Listing(source=data.source, source_id=data.source_id, url=data.url, first_seen_via=via, seen_via=[via])
        _apply_fields(listing, data, overwrite=True)
        db.add(listing)
        db.flush()
        return listing, True, []
    listing.last_seen_at = utcnow()
    listing.removed_at = None
    if via not in (listing.seen_via or []):
        listing.seen_via = [*(listing.seen_via or []), via]
    return listing, False, _apply_fields(listing, data, overwrite=True)


_geocode_cache: dict[str, dict | None] = {}


async def pre_enrich(data: ListingData) -> None:
    """Network enrichment done BEFORE any DB write (never hold a write lock on the network)."""
    if data.lat is None and data.address and data.source in ("lacartedescolocs", "lokaviz", "pap") \
            and geo.names_a_street(data.address):  # "Paris 8E (75008)" names no street: nothing to geocode
        q = data.address if "paris" in data.address.lower() or not data.city else f"{data.address} {data.city}"
        if q not in _geocode_cache:
            if len(_geocode_cache) > 5000:
                _geocode_cache.clear()
            _geocode_cache[q] = await geo.geocode(q, data.postal_code)
        g = _geocode_cache[q]
        if g and g.get("type") == "municipality":  # only the town: stays "area", but now we know its postcode
            data.postal_code = data.postal_code or g.get("postcode")
        if g and g.get("type") in ("housenumber", "street", "locality"):
            data.lat, data.lon = g["lat"], g["lon"]
            data.postal_code = data.postal_code or g.get("postcode")
            data.extra = {**data.extra, "geocoded": g["label"], "geo_type": g["type"]}
    place_at_station(data)


def area_point(lat: float | None, lon: float | None, geo_type: str | None, postal_code: str | None) -> tuple[float, float] | None:
    """Where a listing known only by its area is said to be: the platform's area centre, or its arrondissement's."""
    if lat is not None and lon is not None:
        return (lat, lon) if PRECISION.get(geo_type or "", "street") == "area" else None
    arr = geo.arrondissement(postal_code)
    centers = commute.arrondissement_centers() if arr else {}
    return centers.get(arr) if arr else None


def place_at_station(item: Any) -> bool:
    """Known only by its area (PAP: "Paris 8E (75008)", Leboncoin: a district): the station its text names
    ("Métro Villiers") is a far better place than the arrondissement's centre (±400 m instead of ±1.5 km).
    Works on a ListingData or a Listing. Returns True when it moved the listing."""
    extra = dict(item.extra or {})
    near = area_point(item.lat, item.lon, extra.get("geo_type"), item.postal_code)
    if near is None:
        return False
    hit = geo.station_in_text(f"{item.title or ''} {item.description or ''}", near)
    if hit is None:
        return False
    item.lat, item.lon = hit["lat"], hit["lon"]
    item.extra = {**extra, "geocoded": f"near {hit['name']} ({hit['mode']}), named in the listing", "geo_type": "station"}
    return True


PRECISION = {"exact": "exact", "housenumber": "exact", "streetNumber": "exact", "address": "exact",
             "street": "street", "locality": "street", "station": "street",
             "district": "area", "city": "area", "area": "area"}


def repair_positions(db: Session, listing_ids: list[int] | None = None) -> set[int]:
    """One-time repair (18/11): positions the geocoder made up for addresses that name no street ("Paris 8E (75008)"
    became "Rue Daru", the same street for every listing of the 8e) are dropped; listings known only by their area
    go to the station their text names. Returns the users whose journeys must be computed again."""
    moved: list[int] = []
    q = select(Listing).where(Listing.removed_at.is_(None))
    for listing in db.scalars(q.where(Listing.id.in_(listing_ids)) if listing_ids is not None else q):
        extra = dict(listing.extra or {})
        label = extra.get("geocoded")
        if label and extra.get("geo_type") in ("street", "housenumber", "locality") and listing.address \
                and not geo.street_in_query(listing.address, {"name": re.split(r"\s\d{5}\b", label)[0]}):  # "Rue Daru 75008 Paris"
            listing.lat = listing.lon = None
            listing.extra = {k: v for k, v in extra.items() if k not in ("geocoded", "geo_type")}
            moved.append(listing.id)
        if place_at_station(listing) and listing.id not in moved:
            moved.append(listing.id)
        if listing.id in moved:
            listing.geo_precision = geo_precision(listing)
    if not moved:
        return set()
    users = set(db.scalars(select(UserListing.user_id).where(UserListing.listing_id.in_(moved))))
    users |= set(db.scalars(select(Match.user_id).where(Match.listing_id.in_(moved))))
    for chunk in range(0, len(moved), 500):
        ids = moved[chunk:chunk + 500]
        for state in db.scalars(select(UserListing).where(UserListing.listing_id.in_(ids))):
            state.commute = None  # computed again from the new position
    log.info("positions repaired: %d listing(s), %d user(s)", len(moved), len(users))
    return {u for u in users if u is not None}


def geo_precision(listing: Listing) -> str:
    """exact (address) | street (±200 m) | area (arrondissement / city only) | unknown."""
    if listing.lat is not None and listing.lon is not None:
        return PRECISION.get((listing.extra or {}).get("geo_type") or "", "street")
    return "area" if (listing.postal_code or listing.city) else "unknown"


def enrich(db: Session, listing: Listing) -> None:
    """Shared enrichment: precision, rent control, scam heuristics, cross-platform dedup."""
    listing.geo_precision = geo_precision(listing)
    refresh_scores(listing)
    listing.duplicate_of_id, maybe = find_duplicate(db, listing)
    link_maybe_same(listing, maybe)


def refresh_scores(listing: Listing) -> None:
    ai = listing.ai or {}
    listing.rent_control = rent_control.evaluate(
        price=listing.price, charges=listing.charges if listing.charges is not None else ai.get("charges_eur"),
        surface=listing.surface, rooms=listing.rooms, furnished=listing.furnished,
        postal_code=listing.postal_code, lat=listing.lat, lon=listing.lon,
        building_year=listing.building_year, era=ai.get("building_era"), listing_type=listing.listing_type,
    )
    listing.scam_score, listing.scam_reasons = scam.score(listing, listing.rent_control, listing.ai)


def find_duplicate(db: Session, listing: Listing) -> tuple[int | None, list[Listing]]:
    """The same flat on another platform (folded into it), and the ones it may be (`dedup`, regle.md section 3).

    Same postcode, price within 3 % and surface within 1 m² only make a candidate: the text decides (24/11: 152 of the
    236 listings folded on those numbers alone were other flats, hidden and never applied to)."""
    if not (listing.postal_code and listing.price and listing.surface):
        return None, []
    since = utcnow() - timedelta(days=30)
    candidates = db.scalars(
        select(Listing).where(
            Listing.postal_code == listing.postal_code, Listing.source != listing.source, Listing.id != listing.id,
            Listing.first_seen_at >= since, Listing.duplicate_of_id.is_(None),
            Listing.surface.between(listing.surface - 1, listing.surface + 1),
            Listing.price.between(listing.price * 0.97, listing.price * 1.03),
        ).order_by(Listing.first_seen_at)
    ).all()
    verdicts = [(c, dedup.verdict(listing, c)) for c in candidates]
    same = next((c.id for c, v in verdicts if v == dedup.SAME), None)
    return same, [] if same else [c for c, v in verdicts if v == dedup.MAYBE]


MAYBE_SAME_MAX = 5


def link_maybe_same(listing: Listing, others: list[Listing]) -> None:
    """Remember, on both sides, that two listings may be the same flat: Auto then never sends one when you already
    applied to the other (`applier.contacted_twin`), whichever of the two came first."""
    for other in others[:MAYBE_SAME_MAX]:
        for a, b in ((listing, other), (other, listing)):
            ids = [i for i in (a.extra or {}).get("maybe_same") or [] if i != b.id]
            a.extra = {**(a.extra or {}), "maybe_same": [*ids, b.id][-MAYBE_SAME_MAX:]}


def repair_duplicates(db: Session) -> dict[str, int]:
    """One-time repair (24/11): listings folded on the numbers alone that the text says are another flat are shown
    again. Silently (`extra.backlog`): no alert, and Auto never sends them (`armed_for`): found late, yours to send.
    Their applications move to their own flat's key, so the flat they were folded into can't take them for its own
    and nothing is ever applied twice. Returns how many stayed folded, were unfolded, and are "maybe" the same."""
    from ..models import Application

    counts = {"same": 0, "different": 0, "maybe": 0, "applications": 0}
    for listing in db.scalars(select(Listing).where(Listing.duplicate_of_id.is_not(None))).all():
        canonical = db.get(Listing, listing.duplicate_of_id)
        if canonical is None:
            continue
        verdict = dedup.verdict(listing, canonical)
        counts[verdict] += 1
        if verdict == dedup.SAME:
            continue
        listing.duplicate_of_id = None
        listing.extra = {**(listing.extra or {}), "backlog": True, "unfolded_from": canonical.id}
        if verdict == dedup.MAYBE:
            link_maybe_same(listing, [canonical])
        for app in db.scalars(select(Application).where(Application.listing_id == listing.id)):
            old, new = f"u{app.user_id}:flat:{canonical.id}", f"u{app.user_id}:flat:{listing.id}"
            if app.idempotency_key == old:
                app.idempotency_key = new
                counts["applications"] += 1
    db.flush()
    log.info("duplicates repaired: %s", counts)
    return counts


def apply_mode_for(profile: SearchProfile, source: str) -> str:
    return (profile.apply_modes or {}).get(source, "off")


# ---------------------------------------------------------------------------- per-user context


@dataclass
class UserContext:
    """Loaded once per ingest batch: everyone's active searches, places and preferences."""

    profiles_by_user: dict[int, list[SearchProfile]]
    places_by_user: dict[int, list[Place]]
    prefs_by_user: dict[int, UserPrefs] = field(default_factory=dict)

    @classmethod
    def load(cls, db: Session, user_id: int | None = None) -> UserContext:
        q = select(SearchProfile).where(SearchProfile.active.is_(True), SearchProfile.user_id.is_not(None))
        pq = select(Place).where(Place.user_id.is_not(None))
        sq = select(UserSetting).where(UserSetting.key.in_(("identity", "travel", "preferences")))
        if user_id is not None:
            q, pq, sq = q.where(SearchProfile.user_id == user_id), pq.where(Place.user_id == user_id), sq.where(UserSetting.user_id == user_id)
        profiles: dict[int, list[SearchProfile]] = defaultdict(list)
        for p in db.scalars(q):
            profiles[p.user_id].append(p)
        places: dict[int, list[Place]] = defaultdict(list)
        for pl in db.scalars(pq):
            places[pl.user_id].append(pl)
        prefs: dict[int, UserPrefs] = {}
        for row in db.scalars(sq):  # one query for everybody (never one per user)
            if row.user_id in profiles and isinstance(row.value, dict):
                current = prefs.setdefault(row.user_id, UserPrefs())
                setattr(current, row.key, {**getattr(current, row.key), **row.value})
        return cls(profiles, places, prefs)

    def prefs(self, user_id: int) -> UserPrefs:
        return self.prefs_by_user.get(user_id) or UserPrefs()


def user_commute(listing: Listing, places: list[Place], state: UserListing | None, travel: dict | None = None) -> dict | None:
    """Keep real (PRIM) journeys already computed, estimate the rest instantly.
    None = the user has no place; {} = places, but the listing has no position."""
    if not places:
        return None
    current = (state.commute if state else None) or {}
    fresh = commute.estimate(listing, places, travel) or {}
    for pid, entry in fresh.items():
        old = current.get(pid) or {}
        if old.get("mode") == "transit" and old.get("band", "day") == entry["band"]:
            minutes = old.get("transit_minutes", old.get("minutes"))
            fresh[pid] = commute.pick({**entry, "mode": "transit", "transit_minutes": minutes,
                                       "summary": old.get("summary"), "transfers": old.get("transfers")}, travel)
        elif old.get("prim_tried") and old.get("band", "day") == entry["band"]:
            entry["prim_tried"] = True
    return fresh


def store_match(match: Match, result: matching.MatchResult, user_id: int | None) -> None:
    match.score, match.passed, match.reasons = result.score, result.passed, result.reasons
    match.verify, match.near, match.breakdown = result.verify, result.near, result.breakdown
    match.user_id = user_id


def evaluate_matches(db: Session, listing: Listing, ctx: UserContext, emit_events: bool = True) -> tuple[int, int]:
    """(Re)compute every user's matches for one listing; emit one alert per flat per user."""
    matched = events = 0
    now = datetime.now(timezone.utc)
    existing = {m.profile_id: m for m in db.scalars(select(Match).where(Match.listing_id == listing.id))}
    states = {s.user_id: s for s in db.scalars(select(UserListing).where(UserListing.listing_id == listing.id))}
    canonical_id = listing.duplicate_of_id or listing.id
    backlog = bool((listing.extra or {}).get("backlog"))
    for user_id, profiles in ctx.profiles_by_user.items():
        relevant = [p for p in profiles if listing.source in (p.sources or [])]
        if not relevant:
            continue
        state = states.get(user_id)
        prefs = ctx.prefs(user_id)
        trip = user_commute(listing, ctx.places_by_user.get(user_id, []), state, prefs.travel)
        qualifying: list[tuple[int, SearchProfile]] = []
        any_passed = False
        for profile in relevant:
            result = matching.evaluate(profile, listing, now, commute=trip, prefs=prefs)
            match = existing.get(profile.id)
            if match is None:
                match = Match(listing_id=listing.id, profile_id=profile.id, user_id=user_id)
                db.add(match)
            store_match(match, result, user_id)
            if not result.passed:
                continue
            matched += 1
            any_passed = True
            hidden = state is not None and state.status == "hidden"
            if result.score >= profile.notify_min_score and not hidden:
                qualifying.append((result.score, profile))
        if any_passed and trip:
            if state is None:
                state = UserListing(user_id=user_id, listing_id=listing.id)
                db.add(state)
                states[user_id] = state
            state.commute = trip
        # the silently imported backlog never alerts, even when a later re-score makes it qualify
        if qualifying and emit_events and not backlog:
            # several of your searches match: the one allowed to apply decides (Auto > Draft > Alert), then the best score
            rank = {"auto": 2, "assisted": 1}
            score, profile = max(qualifying, key=lambda x: (rank.get(apply_mode_for(x[1], listing.source), 0), x[0]))
            mode = apply_mode_for(profile, listing.source)
            ev = emit(
                db, type="listing.matched", key=f"listing.matched:{user_id}:{canonical_id}",
                user_id=user_id, listing_id=listing.id, profile=profile, score=score,
                payload={"score": score, "profile": profile.name, "apply_mode": mode,
                         "duplicate_of": listing.duplicate_of_id,
                         "also_matches": [p.name for _, p in qualifying if p.id != profile.id]},
                extra_consumers=["applier"] if mode != "off" else [],
            )
            events += int(ev is not None)
    db.flush()
    return matched, events


def rematch_profile(db: Session, profile: SearchProfile, days: int = 14) -> int:
    """Recompute this profile's matches on recent listings WITHOUT alerts
    (creating/editing a search must not spam you with old listings)."""
    since = utcnow() - timedelta(days=days)
    listings = db.scalars(select(Listing).where(Listing.first_seen_at >= since)).all()
    existing = {m.listing_id: m for m in db.scalars(select(Match).where(Match.profile_id == profile.id))}
    places = list(db.scalars(select(Place).where(Place.user_id == profile.user_id)))
    states = {s.listing_id: s for s in db.scalars(select(UserListing).where(UserListing.user_id == profile.user_id))}
    prefs = UserPrefs.load(db, profile.user_id)
    count = 0
    for listing in listings:
        if not profile.active or listing.source not in (profile.sources or []):
            if listing.id in existing:
                db.delete(existing[listing.id])
            continue
        r = matching.evaluate(profile, listing, commute=user_commute(listing, places, states.get(listing.id), prefs.travel), prefs=prefs)
        m = existing.get(listing.id) or Match(listing_id=listing.id, profile_id=profile.id, user_id=profile.user_id)
        store_match(m, r, profile.user_id)
        db.add(m)
        count += int(r.passed)
    db.flush()
    return count


def auto_eligible(db: Session, profile: SearchProfile, since: datetime) -> set[int]:
    """Listings this search would send by itself today (Auto platform, score, nothing to verify)."""
    auto = {s for s, mode in (profile.apply_modes or {}).items() if mode == "auto"}
    if not auto or not profile.active:
        return set()
    rows = db.execute(
        select(Match.listing_id, Listing.source).join(Listing, Listing.id == Match.listing_id)
        .where(Match.profile_id == profile.id, Match.passed.is_(True), Match.verify.is_(False),
               Match.score >= profile.auto_min_score, Listing.first_seen_at >= since)).all()
    return {lid for lid, source in rows if source in auto}


def rematch_user(db: Session, user_id: int) -> list[str]:
    """The user's preferences changed: re-rank every search silently (no alert, nothing sent).
    A search on Auto that now covers more listings is re-armed from now, so nothing already seen
    goes out by itself. Returns the names of those searches."""
    rearmed = []
    window = utcnow() - timedelta(days=2)
    for profile in db.scalars(select(SearchProfile).where(SearchProfile.user_id == user_id)):
        before = auto_eligible(db, profile, window)
        rematch_profile(db, profile)
        if auto_eligible(db, profile, window) - before:
            profile.auto_armed_at = utcnow()
            profile.auto_catchup_ids = []
            rearmed.append(profile.name)
    db.flush()
    return rearmed


def active_profiles(db: Session, user_id: int | None = None) -> list[SearchProfile]:
    q = select(SearchProfile).where(SearchProfile.active.is_(True))
    if user_id is not None:
        q = q.where(SearchProfile.user_id == user_id)
    return list(db.scalars(q))


async def ingest(db: Session, items: list[ListingData], via: str = "poll", silent: bool = False) -> IngestStats:
    """silent=True: store + match but don't alert/apply (first import of a platform's backlog)."""
    stats = IngestStats(found=len(items))
    known: set[tuple[str, str]] = set()
    for source in {d.source for d in items}:
        ids = [d.source_id for d in items if d.source == source]
        for i in range(0, len(ids), 500):
            known.update((source, sid) for sid in db.scalars(
                select(Listing.source_id).where(Listing.source == source, Listing.source_id.in_(ids[i:i + 500]))))
    db.commit()  # end the read transaction before network calls
    for data in items:
        if (data.source, data.source_id) not in known:
            await pre_enrich(data)
    ctx = UserContext.load(db)
    for data in items:
        try:
            with db.begin_nested():
                listing, is_new, changed = upsert_listing(db, data, via)
                if is_new:
                    stats.new += 1
                    stats.new_ids.append(listing.id)
                    enrich(db, listing)
                    if silent:  # backlog: no alerts, AI analysis on demand only
                        listing.ai_status = "skipped"
                        listing.extra = {**(listing.extra or {}), "backlog": True}
                elif changed:
                    stats.updated += 1
                    listing.geo_precision = geo_precision(listing)
                    refresh_scores(listing)
                if is_new or changed:
                    m, e = evaluate_matches(db, listing, ctx, emit_events=not silent)
                    stats.matched += m
                    stats.events += e
        except Exception:
            log.exception("ingest failed for %s/%s", data.source, data.source_id)
    db.commit()
    return stats
