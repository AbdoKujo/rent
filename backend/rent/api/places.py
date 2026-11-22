"""Places you go often (travel time is computed from every matching listing to each)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..models import Place, User, UserListing
from ..pipeline.geo import geocode
from ..pipeline.process import rematch_user
from .deps import DB, USER, get_owned

router = APIRouter(prefix="/places", tags=["commute"])
MAX_PLACES = 6


class PlaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    address: str
    visits_per_week: float = Field(default=5, gt=0, le=21)
    band: Literal["day", "evening", "night"] = "day"  # when you travel: night = after the last metro
    favorite: bool = False
    max_minutes: int | None = Field(default=None, gt=0, le=180)  # a requirement, favourite places only
    weight: int = 1  # legacy


class PlaceOut(PlaceIn):
    id: int
    lat: float | None
    lon: float | None
    resolved: str | None = None


def _changed(db: Session, user: User) -> None:
    """Places changed: every journey is computed again (estimates now, real ones by the worker) and
    every search is re-ranked silently."""
    db.execute(update(UserListing).where(UserListing.user_id == user.id, UserListing.commute.is_not(None)).values(commute=None))
    db.flush()
    rematch_user(db, user.id)


def _out(p: Place, resolved: str | None = None) -> PlaceOut:
    return PlaceOut(id=p.id, name=p.name, address=p.address, max_minutes=p.max_minutes if p.favorite else None, weight=p.weight,
                    visits_per_week=p.visits_per_week or 1, band=p.band or "day", favorite=bool(p.favorite),
                    lat=p.lat, lon=p.lon, resolved=resolved)


def _fields(body: PlaceIn) -> dict:
    data = body.model_dump()
    if not body.favorite:
        data["max_minutes"] = None  # only a favourite place can refuse a listing
    data["weight"] = 2 if body.favorite else 1
    return data


@router.get("", response_model=list[PlaceOut])
def list_places(user: User = USER, db: Session = DB):
    return [_out(p) for p in db.scalars(select(Place).where(Place.user_id == user.id).order_by(Place.id))]


async def _locate(address: str) -> dict:
    g = await geocode(address)
    if not g:
        raise HTTPException(400, f"Address not found in Île-de-France: {address!r}. Try 'street, postcode city'.")
    return g


@router.post("", response_model=PlaceOut)
async def create_place(body: PlaceIn, user: User = USER, db: Session = DB):
    if (db.scalar(select(func.count(Place.id)).where(Place.user_id == user.id)) or 0) >= MAX_PLACES:
        raise HTTPException(400, f"At most {MAX_PLACES} places.")
    g = await _locate(body.address)
    p = Place(**_fields(body), user_id=user.id, lat=g["lat"], lon=g["lon"])
    db.add(p)
    _changed(db, user)
    db.commit()
    return _out(p, g["label"])


@router.put("/{place_id}", response_model=PlaceOut)
async def update_place(place_id: int, body: PlaceIn, user: User = USER, db: Session = DB):
    p = get_owned(db, Place, place_id, user)
    resolved = None
    if body.address != p.address:
        g = await _locate(body.address)
        p.lat, p.lon, resolved = g["lat"], g["lon"], g["label"]
    for k, v in _fields(body).items():
        setattr(p, k, v)
    _changed(db, user)
    db.commit()
    return _out(p, resolved)


@router.delete("/{place_id}")
def delete_place(place_id: int, user: User = USER, db: Session = DB):
    db.delete(get_owned(db, Place, place_id, user))
    _changed(db, user)
    db.commit()
    return {"ok": True}
