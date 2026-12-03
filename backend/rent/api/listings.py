from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, aliased

from .. import ai
from ..apply.applier import idempotency_key
from ..auth import rate_limit
from ..db import utcnow
from ..models import Application, Listing, Match, User, UserListing
from ..pipeline.areas import listing_point
from ..pipeline.commute import week_minutes
from ..pipeline.process import UserContext, evaluate_matches, refresh_scores
from ..schemas import ImportUrlIn, ListingOut, ListingPage, ListingPatch
from ..worker import _merge_ai, ingest_url
from .deps import DB, USER, get_or_404

router = APIRouter(prefix="/listings", tags=["listings"])

DPE_ORDER = "ABCDEFG"


def _csv(value: str | None) -> list[str]:
    return [v.strip() for v in (value or "").split(",") if v.strip()]


@dataclass
class Filters:
    """Every filter of the dashboard (and the future Telegram bot). Comma-separated lists."""

    profile_id: int | None = None
    sources: list[str] | None = None
    status: str | None = None
    matched: str = "passed"
    min_score: int = 0
    q: str | None = None
    since: datetime | None = None
    include_duplicates: bool = False
    min_price: float | None = None
    max_price: float | None = None
    min_surface: float | None = None
    max_surface: float | None = None
    min_rooms: int | None = None
    min_bedrooms: int | None = None
    types: list[str] | None = None
    furnished: str | None = None
    owners: list[str] | None = None
    dpe_max: str | None = None
    published_hours: int | None = None
    available_by: date | None = None
    max_scam: int | None = None
    rent_cap: str | None = None
    max_commute: int | None = None
    has_photos: bool = False
    has_phone: bool = False
    postal_codes: list[str] | None = None
    precision: list[str] | None = None
    bbox: list[float] | None = None  # west,south,east,north
    with_application: str | None = None  # yes | no

    @property
    def needs_python(self) -> bool:
        return bool(self.max_commute or self.rent_cap or self.bbox)


def get_filters(
    profile_id: int | None = None,
    source: str | None = Query(None, description="comma-separated platforms"),
    status: str | None = Query(None, description="new|seen|favorite|hidden (default: all but hidden)"),
    matched: str = Query("passed", pattern="^(passed|all|nearly)$", description="nearly = misses one requirement by a hair"),
    min_score: int = 0,
    q: str | None = None,
    since: datetime | None = None,
    include_duplicates: bool = False,
    min_price: float | None = None,
    max_price: float | None = None,
    min_surface: float | None = None,
    max_surface: float | None = None,
    min_rooms: int | None = None,
    min_bedrooms: int | None = None,
    types: str | None = Query(None, description="apartment,studio,house,room,coloc,sublet,residence"),
    furnished: str | None = Query(None, pattern="^(yes|no)$"),
    owner: str | None = Query(None, description="private,pro,crous"),
    dpe_max: str | None = Query(None, pattern="^[A-Ga-g]$"),
    published_hours: int | None = None,
    available_by: date | None = None,
    max_scam: int | None = None,
    rent_cap: str | None = Query(None, pattern="^(ok|not_over)$"),
    max_commute: int | None = Query(None, description="minutes to your most frequent place"),
    has_photos: bool = False,
    has_phone: bool = False,
    postal_codes: str | None = None,
    precision: str | None = Query(None, description="exact,street,area"),
    bbox: str | None = Query(None, description="west,south,east,north"),
    with_application: str | None = Query(None, pattern="^(yes|no)$"),
) -> Filters:
    box = [float(x) for x in _csv(bbox)] if bbox else None
    if box is not None and len(box) != 4:
        raise HTTPException(400, "bbox must be west,south,east,north")
    return Filters(
        profile_id=profile_id, sources=_csv(source) or None, status=status, matched=matched, min_score=min_score,
        q=q, since=since, include_duplicates=include_duplicates, min_price=min_price, max_price=max_price,
        min_surface=min_surface, max_surface=max_surface, min_rooms=min_rooms, min_bedrooms=min_bedrooms,
        types=_csv(types) or None, furnished=furnished, owners=_csv(owner) or None,
        dpe_max=dpe_max.upper() if dpe_max else None, published_hours=published_hours, available_by=available_by,
        max_scam=max_scam, rent_cap=rent_cap, max_commute=max_commute, has_photos=has_photos, has_phone=has_phone,
        postal_codes=_csv(postal_codes) or None, precision=_csv(precision) or None, bbox=box,
        with_application=with_application,
    )


def listing_ref(q: str) -> list:
    """A pasted link or a platform's own number finds its listing (24/11: the PAP link and "r466300211" found nothing:
    only title, description, address and postcode were searched). Every platform: the link without its query or
    fragment, the link as given, and the last number of 6 digits or more (PAP "r466300211", Leboncoin "/3306601650")."""
    q = q.strip()
    conds = []
    if q.lower().startswith(("http://", "https://", "www.")):
        link = q.split("#")[0]
        conds += [Listing.url.ilike(f"%{link.split('?')[0].rstrip('/')}%"), Listing.url == link]
    numbers = re.findall(r"\d{6,}", q)
    if numbers:
        conds.append(Listing.source_id == numbers[-1])
    return conds


def build_stmt(f: Filters, user: User):
    ul = aliased(UserListing)
    stmt = select(Listing).outerjoin(ul, and_(ul.listing_id == Listing.id, ul.user_id == user.id))
    best = None
    if f.matched == "nearly":  # no search matches, one misses by a hair (never alerted, never sent)
        near = [Match.user_id == user.id, Match.near.is_(True), Match.listing_id == Listing.id]
        passed = [Match.user_id == user.id, Match.passed.is_(True), Match.listing_id == Listing.id]
        if f.profile_id:
            near.append(Match.profile_id == f.profile_id)
            passed.append(Match.profile_id == f.profile_id)
        stmt = stmt.where(select(Match.id).where(*near).exists(), ~select(Match.id).where(*passed).exists())
    elif f.matched == "passed" or f.profile_id or f.min_score:
        conds = [Match.user_id == user.id, Match.passed.is_(True), Match.score >= f.min_score]
        if f.profile_id:
            conds.append(Match.profile_id == f.profile_id)
        best = (select(Match.listing_id, func.max(Match.score).label("best")).where(*conds)
                .group_by(Match.listing_id).subquery())
        stmt = stmt.join(best, best.c.listing_id == Listing.id)
    status = func.coalesce(ul.status, "new")
    stmt = stmt.where(status == f.status) if f.status else stmt.where(status != "hidden")
    if f.sources:
        stmt = stmt.where(Listing.source.in_(f.sources))
    if not f.include_duplicates:
        stmt = stmt.where(Listing.duplicate_of_id.is_(None))
    if f.since:
        stmt = stmt.where(Listing.first_seen_at >= f.since)
    if f.q:
        like = f"%{f.q}%"
        stmt = stmt.where(or_(Listing.title.ilike(like), Listing.description.ilike(like),
                              Listing.address.ilike(like), Listing.postal_code.ilike(like), *listing_ref(f.q)))
    if f.min_price is not None:
        stmt = stmt.where(Listing.price >= f.min_price)
    if f.max_price is not None:
        stmt = stmt.where(Listing.price <= f.max_price)
    if f.min_surface is not None:
        stmt = stmt.where(Listing.surface >= f.min_surface)
    if f.max_surface is not None:
        stmt = stmt.where(Listing.surface <= f.max_surface)
    if f.min_rooms:
        stmt = stmt.where(Listing.rooms >= f.min_rooms)
    if f.min_bedrooms:
        stmt = stmt.where(Listing.bedrooms >= f.min_bedrooms)
    if f.types:
        stmt = stmt.where(Listing.listing_type.in_(f.types))
    if f.furnished:
        stmt = stmt.where(Listing.furnished.is_(f.furnished == "yes"))
    if f.owners:
        stmt = stmt.where(Listing.owner_type.in_(f.owners))
    if f.dpe_max:
        ok = list(DPE_ORDER[: DPE_ORDER.index(f.dpe_max) + 1])
        stmt = stmt.where(or_(Listing.dpe.is_(None), Listing.dpe.in_(ok)))
    if f.published_hours:
        since = utcnow() - timedelta(hours=f.published_hours)
        stmt = stmt.where(func.coalesce(Listing.published_at, Listing.first_seen_at) >= since)
    if f.available_by:
        stmt = stmt.where(or_(Listing.available_from.is_(None), Listing.available_from <= f.available_by))
    if f.max_scam is not None:
        stmt = stmt.where(Listing.scam_score <= f.max_scam)
    if f.has_photos:
        stmt = stmt.where(func.json_array_length(Listing.images) > 0)
    if f.has_phone:
        stmt = stmt.where(Listing.phone.is_not(None))
    if f.postal_codes:
        stmt = stmt.where(Listing.postal_code.in_(f.postal_codes))
    if f.precision:
        stmt = stmt.where(Listing.geo_precision.in_(f.precision))
    if f.with_application:
        has_app = select(Application.id).where(Application.listing_id == Listing.id, Application.user_id == user.id).exists()
        stmt = stmt.where(has_app if f.with_application == "yes" else ~has_app)
    return stmt, best


def states_for(db: Session, user: User, ids: list[int]) -> dict[int, UserListing]:
    out: dict[int, UserListing] = {}
    for i in range(0, len(ids), 900):
        for st in db.scalars(select(UserListing).where(UserListing.user_id == user.id, UserListing.listing_id.in_(ids[i:i + 900]))):
            out[st.listing_id] = st
    return out


def python_filter(f: Filters, listing: Listing, state: UserListing | None) -> bool:
    if f.rent_cap:
        status = (listing.rent_control or {}).get("status")
        if f.rent_cap == "ok" and status != "ok":
            return False
        if f.rent_cap == "not_over" and status == "over":
            return False
    if f.max_commute:
        entries = [e for e in ((state.commute if state else None) or {}).values() if e.get("minutes") is not None]
        if not entries:
            return False
        main = sorted(entries, key=lambda e: (-(e.get("weight") or 1), e["minutes"]))[0]
        if main["minutes"] > f.max_commute:
            return False
    if f.bbox:
        point = listing_point(listing)
        if not point:
            return False
        lon, lat, _ = point
        w, s_, e, n = f.bbox
        if not (w <= lon <= e and s_ <= lat <= n):
            return False
    return True


def run_query(db: Session, f: Filters, user: User, sort: str, limit: int, offset: int):
    stmt, best = build_stmt(f, user)
    if sort == "score" and best is not None:
        stmt = stmt.order_by(best.c.best.desc(), Listing.first_seen_at.desc())
    elif sort == "price":
        stmt = stmt.order_by(Listing.price.is_(None), Listing.price.asc())
    elif sort == "price_m2":
        stmt = stmt.order_by(Listing.surface.is_(None), (Listing.price / func.nullif(Listing.surface, 0)).asc())
    elif sort == "surface":
        stmt = stmt.order_by(Listing.surface.is_(None), Listing.surface.desc())
    elif sort == "published":
        stmt = stmt.order_by(func.coalesce(Listing.published_at, Listing.first_seen_at).desc())
    else:
        stmt = stmt.order_by(Listing.first_seen_at.desc())
    if f.needs_python:
        rows = list(db.scalars(stmt).all())
        states = states_for(db, user, [r.id for r in rows])
        rows = [r for r in rows if python_filter(f, r, states.get(r.id))]
        return rows[offset: offset + limit], len(rows), states
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = list(db.scalars(stmt.limit(limit).offset(offset)).all())
    return rows, total, states_for(db, user, [r.id for r in rows])


LISTING_COLUMNS = [c.key for c in Listing.__table__.columns]


def outs(db: Session, user: User, rows: list[Listing], states: dict[int, UserListing], profile_id: int | None = None) -> list[ListingOut]:
    """Listing + this user's state, matches and application (batched: no N+1, never other users' data)."""
    ids = [r.id for r in rows]
    matches: dict[int, list[Match]] = {}
    apps: dict[int, Application] = {}
    for i in range(0, len(ids), 900):
        chunk = ids[i:i + 900]
        for m in db.scalars(select(Match).where(Match.listing_id.in_(chunk), Match.user_id == user.id)):
            matches.setdefault(m.listing_id, []).append(m)
        for a in db.scalars(select(Application).where(Application.listing_id.in_(chunk), Application.user_id == user.id).order_by(Application.id)):
            apps[a.listing_id] = a
    twin_ids = {i for r in rows for i in ((r.extra or {}).get("maybe_same") or []) if isinstance(i, int)}
    twins = {t.id: t for t in db.scalars(select(Listing).where(Listing.id.in_(twin_ids)))} if twin_ids else {}
    twin_apps = {a.idempotency_key: a.status for a in db.scalars(select(Application).where(
        Application.user_id == user.id, Application.idempotency_key.in_([idempotency_key(t, user.id) for t in twins.values()])))} \
        if twins else {}
    out = []
    for r in rows:
        data = {k: getattr(r, k) for k in LISTING_COLUMNS}
        st = states.get(r.id)
        data.update(status=st.status if st else "new", notes=st.notes if st else "", commute=st.commute if st else None)
        mine = matches.get(r.id, [])
        data["matches"] = [{"profile_id": m.profile_id, "score": m.score, "passed": m.passed, "reasons": m.reasons,
                            "verify": bool(m.verify), "near": bool(m.near), "breakdown": m.breakdown} for m in mine]
        passed = [m for m in mine if m.passed and (profile_id is None or m.profile_id == profile_id)]
        best = max(passed, key=lambda m: m.score, default=None)
        data["best_score"] = best.score if best else None
        data["verify"] = bool(best and best.verify)
        data["nearly"] = not passed and any(m.near for m in mine)
        data["travel_week_minutes"] = week_minutes(st.commute if st else None)
        if r.id in apps:
            data["application_id"], data["application_status"] = apps[r.id].id, apps[r.id].status
        data["maybe_same"] = [{"id": t.id, "source": t.source, "url": t.url, "title": t.title,
                               "application_status": twin_apps.get(idempotency_key(t, user.id))}
                              for i in ((r.extra or {}).get("maybe_same") or []) if (t := twins.get(i)) is not None]
        out.append(ListingOut.model_validate(data))
    return out


def one(db: Session, user: User, listing: Listing) -> ListingOut:
    return outs(db, user, [listing], states_for(db, user, [listing.id]))[0]


SORT = "^(newest|score|price|price_m2|surface|published)$"


@router.get("", response_model=ListingPage)
def list_listings(
    user: User = USER, db: Session = DB, f: Filters = Depends(get_filters),
    sort: str = Query("newest", pattern=SORT), limit: int = Query(50, le=1000), offset: int = 0,  # the feed asks 150 more at a time
):
    rows, total, states = run_query(db, f, user, sort, limit, offset)
    return ListingPage(items=outs(db, user, rows, states, f.profile_id), total=total)


@router.get("/map")
def map_listings(user: User = USER, db: Session = DB, f: Filters = Depends(get_filters), limit: int = Query(1500, le=3000)):
    """Light payload for the map: every match with a position (exact, street or area centre)."""
    from ..geo_data import commune_index

    rows, total, states = run_query(db, f, user, "newest", limit, 0)
    scores: dict[int, int] = {}
    for i in range(0, len(rows), 900):
        q = select(Match.listing_id, func.max(Match.score)).where(
            Match.user_id == user.id, Match.passed.is_(True), Match.listing_id.in_([r.id for r in rows[i:i + 900]]))
        if f.profile_id:
            q = q.where(Match.profile_id == f.profile_id)
        scores.update(dict(db.execute(q.group_by(Match.listing_id)).all()))
    communes = None
    items = []
    for r in rows:
        point = listing_point(r)
        precision = r.geo_precision or "unknown"
        if point is None and r.postal_code:  # outside Paris, area only: commune centre
            communes = communes if communes is not None else commune_index()
            c = communes.get(r.postal_code)
            if c and c.get("center"):
                point = (c["center"][0], c["center"][1], True)
        if point is None:
            continue
        lon, lat, approx = point
        if approx:
            precision = "area"
        st = states.get(r.id)
        trips = sorted([e for e in ((st.commute if st else None) or {}).values() if e.get("minutes") is not None],
                       key=lambda e: (-(e.get("weight") or 1), e["minutes"]))
        items.append({
            "id": r.id, "lon": round(lon, 6), "lat": round(lat, 6), "precision": precision,
            "area": r.postal_code if precision == "area" else None, "price": r.price, "surface": r.surface,
            "score": scores.get(r.id), "source": r.source, "title": r.title, "image": (r.images or [None])[0],
            "postal_code": r.postal_code, "city": r.city, "type": r.listing_type, "status": st.status if st else "new",
            "scam": r.scam_score, "first_seen_at": r.first_seen_at.isoformat(),
            "commute": {"minutes": trips[0]["minutes"], "name": trips[0]["name"], "mode": trips[0]["mode"]} if trips else None,
        })
    return {"items": items, "total": total, "without_position": len(rows) - len(items)}


@router.get("/{listing_id}", response_model=ListingOut)
def get_listing(listing_id: int, user: User = USER, db: Session = DB):
    return one(db, user, get_or_404(db, Listing, listing_id))


@router.patch("/{listing_id}", response_model=ListingOut)
def patch_listing(listing_id: int, body: ListingPatch, user: User = USER, db: Session = DB):
    listing = get_or_404(db, Listing, listing_id)
    state = db.scalar(select(UserListing).where(UserListing.user_id == user.id, UserListing.listing_id == listing.id))
    if state is None:
        state = UserListing(user_id=user.id, listing_id=listing.id)
        db.add(state)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(state, k, v)
    db.commit()
    return one(db, user, listing)


@router.post("/import", response_model=ListingOut)
async def import_url(body: ImportUrlIn, request: Request, user: User = USER, db: Session = DB):
    rate_limit(request, "import", 30, 3600)  # each import hits a platform: keep it modest
    listing_id, msg = await ingest_url(body.url.strip(), via="manual")
    if listing_id is None:
        raise HTTPException(400, msg)
    db.expire_all()
    return one(db, user, get_or_404(db, Listing, listing_id))


@router.post("/{listing_id}/analyze", response_model=ListingOut)
async def analyze(listing_id: int, user: User = USER, db: Session = DB):
    """Run the AI extraction now (shared by every user looking at this listing)."""
    listing = get_or_404(db, Listing, listing_id)
    try:
        facts = (await ai.extract_facts(listing, user_id=user.id)).model_dump()
    except ai.AIUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    listing.ai, listing.ai_status, listing.ai_provider = facts, "done", ai.last_used.get()
    _merge_ai(listing, facts)
    refresh_scores(listing)
    evaluate_matches(db, listing, UserContext.load(db))
    db.commit()
    return one(db, user, listing)


@router.get("/{listing_id}/duplicates", response_model=list[ListingOut])
def duplicates(listing_id: int, user: User = USER, db: Session = DB):
    listing = get_or_404(db, Listing, listing_id)
    root = listing.duplicate_of_id or listing.id
    rows = list(db.scalars(select(Listing).where(or_(Listing.id == root, Listing.duplicate_of_id == root), Listing.id != listing.id)))
    return outs(db, user, rows, states_for(db, user, [r.id for r in rows]))
