from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..app_settings import get_user_setting
from ..apply.applier import listing_age_ok, release_queued
from ..db import utcnow
from ..models import Applicant, Application, Listing, Match, Place, SearchProfile, Template, User, UserListing
from ..pipeline import areas, matching
from ..pipeline.prefs import EXCLUSIONS, PILLAR_LABEL, PILLARS, UserPrefs
from ..pipeline.process import auto_eligible, rematch_profile, user_commute
from ..schemas import ProfileOut, ProfileSave
from .deps import DB, USER, get_owned

router = APIRouter(prefix="/profiles", tags=["search profiles"])
MAX_PROFILES = 20
MAX_ZONES = 30
WIDEN_WINDOW = timedelta(days=2)  # "does this edit make Auto cover more listings?" is judged on recent ones
CONFIRM = ("Auto needs your confirmation: review what this search would send, then confirm. "
           "Nothing is sent by a search you haven't armed yourself.")


def to_out(db: Session, p: SearchProfile) -> ProfileOut:
    out = ProfileOut.model_validate(p)
    count = lambda *conds: db.scalar(select(func.count(Match.id)).where(Match.profile_id == p.id, *conds)) or 0  # noqa: E731
    out.stats = {"matches": count(Match.passed.is_(True)), "verify": count(Match.passed.is_(True), Match.verify.is_(True)),
                 "nearly": count(Match.near.is_(True))}
    return out


def _validate(db: Session, body: ProfileSave, user: User) -> None:
    if body.template_id is not None:
        get_owned(db, Template, body.template_id, user)
    for aid in body.applicant_ids:
        get_owned(db, Applicant, aid, user)
    if len(body.zones) > MAX_ZONES or any(len(z.get("ring") or []) > 2000 for z in body.zones):
        raise HTTPException(400, "Too many zones or a zone with too many points.")


def _fields(body: ProfileSave) -> dict:
    data = body.model_dump(exclude={"confirm_auto", "catch_up_ids"})
    data["criteria"] = body.criteria.model_dump(mode="json", exclude_defaults=True)  # only what you set, JSON-safe
    # a sector only refers to areas the search really has
    codes, communes = set(body.postal_codes), {c.get("code") for c in body.communes}
    zones = {z.get("name") for z in body.zones}
    data["sectors"] = [
        {"name": s.name.strip(), "budget": s.budget, "postal_codes": [c for c in s.postal_codes if c in codes],
         "communes": [c for c in s.communes if c in communes], "zones": [z for z in s.zones if z in zones]}
        for s in body.sectors
    ]
    return data


def _auto(modes: dict | None, sources: list | None) -> set[str]:
    return {s for s, mode in (modes or {}).items() if mode == "auto" and s in (sources or [])}


def _item(listing: Listing, score: int) -> dict:
    return {"id": listing.id, "title": listing.title, "price": listing.price, "surface": listing.surface,
            "source": listing.source, "type": listing.listing_type, "postal_code": listing.postal_code,
            "score": score, "first_seen_at": listing.first_seen_at.isoformat(), "url": listing.url}


@router.get("", response_model=list[ProfileOut])
def list_profiles(user: User = USER, db: Session = DB):
    return [to_out(db, p) for p in db.scalars(select(SearchProfile).where(SearchProfile.user_id == user.id).order_by(SearchProfile.id))]


@router.post("", response_model=ProfileOut)
def create_profile(body: ProfileSave, user: User = USER, db: Session = DB):
    if (db.scalar(select(func.count(SearchProfile.id)).where(SearchProfile.user_id == user.id)) or 0) >= MAX_PROFILES:
        raise HTTPException(400, f"At most {MAX_PROFILES} searches per account.")
    _validate(db, body, user)
    arming = bool(_auto(body.apply_modes, body.sources)) and body.active
    if arming and not body.confirm_auto:
        raise HTTPException(409, CONFIRM)
    p = SearchProfile(**_fields(body), user_id=user.id)
    db.add(p)
    db.flush()
    rematch_profile(db, p)  # show already-known listings that fit, without notifying
    if arming:  # Auto starts now: older matches only go out if the user ticked them
        p.auto_armed_at = utcnow()
        eligible = auto_eligible(db, p, utcnow() - WIDEN_WINDOW)
        p.auto_catchup_ids = [i for i in body.catch_up_ids if i in eligible]
    db.commit()
    return to_out(db, p)


@router.get("/features")
def features(user: User = USER):
    """What a search can ask for in the listing text (must have / nice to have / avoid)."""
    from ..pipeline.criteria import FEATURES

    return [{"key": k, "label": label} for k, (label, _rx) in FEATURES.items()]


@router.get("/options")
def options(user: User = USER):
    """The exclusions ("I don't want") and the three parts of the score, in display order."""
    return {"exclusions": [{"key": k, "label": label} for k, label in EXCLUSIONS.items()],
            "pillars": [{"key": k, "label": PILLAR_LABEL[k]} for k in PILLARS]}


@router.post("/preview")
def preview(body: ProfileSave, profile_id: int | None = None, user: User = USER, db: Session = DB):
    """What this search (not saved yet) matches on the listings of the last 14 days, and what its Auto
    would send. Nothing is written. The dashboard shows it before saving and before arming Auto."""
    _validate(db, body, user)
    saved = get_owned(db, SearchProfile, profile_id, user) if profile_id else None
    draft = SearchProfile(**_fields(body), user_id=user.id)  # never added to the session
    now = utcnow()
    prefs = UserPrefs.load(db, user.id)
    places = list(db.scalars(select(Place).where(Place.user_id == user.id)))
    states = {s.listing_id: s for s in db.scalars(select(UserListing).where(UserListing.user_id == user.id))}
    contacted = set(db.scalars(select(Application.listing_id).where(Application.user_id == user.id, Application.status != "draft")))
    hours = float(get_user_setting(db, user.id, "auto_apply_catchup_hours") or 0)
    auto = _auto(body.apply_modes, body.sources) if body.active else set()
    accepted = matching.ACCEPTED_TYPES.get(body.kind, set())
    counts = {"matches": 0, "verify": 0, "nearly": 0}
    would_send, catch_up, eligible_recent = [], [], set()
    sector_stats: dict[str | None, list[int]] = {}
    # duplicates (the same flat on another platform) are not shown, but they count for "does Auto cover more?",
    # exactly as saving judges it (auto_eligible): otherwise the save asks for a confirmation the check didn't announce
    listings = db.scalars(select(Listing).where(Listing.first_seen_at >= now - timedelta(days=14),
                                                Listing.source.in_(body.sources or [""])).order_by(Listing.first_seen_at.desc())).all()
    for listing in listings:
        dup = listing.duplicate_of_id is not None
        if dup and listing.first_seen_at < now - WIDEN_WINDOW:
            continue
        r = matching.evaluate(draft, listing, now, commute=user_commute(listing, places, states.get(listing.id), prefs.travel), prefs=prefs)
        if not dup:
            counts["matches"] += int(r.passed)
            counts["verify"] += int(r.passed and r.verify)
            counts["nearly"] += int(r.near)
        if not dup and listing.price is not None and listing.listing_type in accepted and areas.check(draft, listing)[0]:
            budget, name, _ = areas.budget_of(draft, listing)
            if budget:
                stat = sector_stats.setdefault(name, [0, 0])
                stat[0] += 1
                stat[1] += int(listing.price <= budget)
        if not (r.passed and not r.verify and r.score >= body.auto_min_score and listing.source in auto):
            continue
        if listing.first_seen_at >= now - WIDEN_WINDOW:
            eligible_recent.add(listing.id)
        if dup or listing.id in contacted:
            continue
        if listing.first_seen_at >= now - timedelta(days=7) and len(would_send) < 60:
            would_send.append(_item(listing, r.score))
        if hours > 0 and listing_age_ok(listing, now - timedelta(hours=hours)) and len(catch_up) < 60:
            catch_up.append(_item(listing, r.score))
    if saved is None:
        added = len(eligible_recent)
        needs_confirm = bool(auto)
    else:
        before = auto_eligible(db, saved, now - WIDEN_WINDOW)
        added = len(eligible_recent - before)
        newly = auto - (_auto(saved.apply_modes, saved.sources) if saved.active else set())
        needs_confirm = bool(newly) or bool(auto and added)
    return {
        **counts, "auto": sorted(auto), "needs_confirm": needs_confirm, "added": added,
        "would_send": would_send, "catch_up": catch_up, "catch_up_hours": hours,
        "sectors": [{"name": name, "total": total, "under": under} for name, (total, under) in sector_stats.items()],
    }


@router.get("/{profile_id}", response_model=ProfileOut)
def get_profile(profile_id: int, user: User = USER, db: Session = DB):
    return to_out(db, get_owned(db, SearchProfile, profile_id, user))


@router.put("/{profile_id}", response_model=ProfileOut)
def update_profile(profile_id: int, body: ProfileSave, user: User = USER, db: Session = DB):
    p = get_owned(db, SearchProfile, profile_id, user)
    _validate(db, body, user)
    window = utcnow() - WIDEN_WINDOW
    was_active = p.active
    auto_before = _auto(p.apply_modes, p.sources) if was_active else set()
    eligible_before = auto_eligible(db, p, window)
    for k, v in _fields(body).items():
        setattr(p, k, v)
    db.flush()
    rematch_profile(db, p)
    auto_now = _auto(p.apply_modes, p.sources) if p.active else set()
    eligible_now = auto_eligible(db, p, window)
    # Auto switched on (or the search resumed), or the edit makes Auto cover more listings: the user confirms,
    # and Auto starts from now. Older matches only go out if they were ticked in the preview.
    if auto_now and (auto_now - auto_before or eligible_now - eligible_before):
        if not body.confirm_auto:
            db.rollback()
            raise HTTPException(409, CONFIRM)
        p.auto_armed_at = utcnow()
        p.auto_catchup_ids = [i for i in body.catch_up_ids if i in eligible_now]
    if not auto_now:
        p.auto_armed_at, p.auto_catchup_ids = None, []
    if was_active and not p.active:
        release_queued(db, p, "search paused: back to a draft")
    db.commit()
    return to_out(db, p)


@router.post("/{profile_id}/duplicate", response_model=ProfileOut)
def duplicate_profile(profile_id: int, user: User = USER, db: Session = DB):
    """A copy of the search that sends nothing: every platform is back on Alert until you choose."""
    src = get_owned(db, SearchProfile, profile_id, user)
    if (db.scalar(select(func.count(SearchProfile.id)).where(SearchProfile.user_id == user.id)) or 0) >= MAX_PROFILES:
        raise HTTPException(400, f"At most {MAX_PROFILES} searches per account.")
    skip = {"id", "created_at", "updated_at", "auto_armed_at", "auto_catchup_ids", "name", "apply_modes"}
    data = {c.key: getattr(src, c.key) for c in SearchProfile.__table__.columns if c.key not in skip}
    p = SearchProfile(**data, name=f"{src.name[:112]} (copy)", apply_modes={s: "off" for s in (src.sources or [])})
    db.add(p)
    db.flush()
    rematch_profile(db, p)
    db.commit()
    return to_out(db, p)


@router.delete("/{profile_id}")
def delete_profile(profile_id: int, user: User = USER, db: Session = DB):
    p = get_owned(db, SearchProfile, profile_id, user)
    release_queued(db, p, "search deleted: back to a draft")
    # applications keep the name of the search that made them
    db.execute(update(Application).where(Application.user_id == user.id, Application.profile_id == p.id,
                                         Application.profile_name == "").values(profile_name=p.name))
    db.query(Match).filter(Match.profile_id == p.id).delete()
    db.delete(p)
    db.commit()
    return {"ok": True}
