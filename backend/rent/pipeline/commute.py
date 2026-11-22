"""Travel time from a listing to the places you go (school, work, a bar job you leave at 2 am...).

For each place, one best realistic journey among the ways you accept to move:
* walk and bike: computed here from the distance (detour factor 1.3), no network;
* public transport: an instant estimate first, then a real journey from Île-de-France Mobilités
  (PRIM / Navitia) at the time you actually travel: a weekday morning, a weekday evening, or after
  the last metro (night buses). Night journeys run from the place back to the flat.

Real journeys are cached per ~200 m cell and time band (models.RouteCache) and refreshed weekly.
"""

from __future__ import annotations

import logging
import math
from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import Any, Callable

import httpx

from . import rent_control
from .geo import arrondissement

log = logging.getLogger(__name__)

PRIM_BASE = "https://prim.iledefrance-mobilites.fr/marketplace/v2/navitia"
BANDS = ("day", "evening", "night")
BAND_LABEL = {"day": "by day", "evening": "in the evening", "night": "after the last metro"}
DETOUR = 1.3  # streets are not straight lines
CACHE_DAYS = 7
DEFAULT_TRAVEL = {"bike": False, "bike_night": True, "walk_max": 25}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def walk_minutes(km: float) -> int:
    return max(2, round(km * DETOUR / 4.8 * 60))


def bike_minutes(km: float) -> int:
    return round(km * DETOUR / 14 * 60 + 3)  # 14 km/h in town + locking the bike


def estimate_minutes(km: float, band: str = "day") -> int:
    """Rough Paris public transport door-to-door: ~8 min walking/waiting + ~14 km/h by day,
    longer waits in the evening, night buses after the last metro."""
    if km < 1.2:
        return max(5, round(km / 4.8 * 60))  # just walk
    if band == "night":
        return round(15 + km / 11 * 60)
    return round((12 if band == "evening" else 8) + km / 14 * 60)


def pick(entry: dict, travel: dict | None) -> dict:
    """Choose the best journey among the modes the user accepts; sets minutes and via."""
    t = {**DEFAULT_TRAVEL, **(travel or {})}
    options: list[tuple[int, str]] = []
    if entry.get("transit_minutes") is not None:
        options.append((entry["transit_minutes"], "transit"))
    walk = entry.get("walk_minutes")
    if walk is not None and walk <= int(t.get("walk_max") or 0):
        options.append((walk, "walk"))
    if t.get("bike") and entry.get("bike_minutes") is not None and (entry.get("band") != "night" or t.get("bike_night")):
        options.append((entry["bike_minutes"], "bike"))
    if options:
        entry["minutes"], entry["via"] = min(options)
    else:
        entry["minutes"], entry["via"] = None, None
    return entry


def is_exact(entry: dict) -> bool:
    """A real journey from a real address (an estimate or an area centre is only indicative)."""
    return not entry.get("approx") and entry.get("via") == "transit" and entry.get("mode") == "transit"


def week_minutes(trips: dict | None) -> int | None:
    """Minutes of travel per week: every visit is a return trip."""
    entries = [e for e in (trips or {}).values() if e.get("minutes") is not None]
    if not entries:
        return None
    return round(sum(float(e.get("visits") or 1) * 2 * e["minutes"] for e in entries))


@lru_cache
def arrondissement_centers() -> dict[int, tuple[float, float]]:
    """Centre of each arrondissement from the rent-control quartier polygons."""
    data = rent_control.load() or {}
    acc: dict[int, list[tuple[float, float]]] = {}
    for q in data.get("quartiers", []):
        geom = q.get("geometry") or {}
        coords = geom.get("coordinates") or []
        ring = coords[0] if geom.get("type") == "Polygon" else coords[0][0] if coords else []
        if not ring:
            continue
        lon = sum(p[0] for p in ring) / len(ring)
        lat = sum(p[1] for p in ring) / len(ring)
        acc.setdefault((q["id"] - 1) // 4 + 1, []).append((lat, lon))
    return {a: (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)) for a, pts in acc.items()}


def listing_point(listing: Any) -> tuple[float, float, bool] | None:
    """(lat, lon, approximate?)"""
    if listing.lat is not None and listing.lon is not None:
        return listing.lat, listing.lon, getattr(listing, "geo_precision", "street") == "area"
    arr = arrondissement(listing.postal_code)
    if arr and arr in arrondissement_centers():
        lat, lon = arrondissement_centers()[arr]
        return lat, lon, True
    return None


def _visits(place: Any) -> float:
    value = getattr(place, "visits_per_week", None)
    if value is None:  # places saved before visits existed: daily or weekly
        return 5.0 if (getattr(place, "weight", 1) or 1) > 1 else 1.0
    return float(value)


def place_fields(place: Any) -> dict:
    favorite = bool(getattr(place, "favorite", False))
    band = getattr(place, "band", None) or "day"
    return {"name": place.name, "band": band if band in BANDS else "day", "visits": _visits(place), "favorite": favorite,
            "max_minutes": place.max_minutes if favorite else None, "weight": 2 if favorite else 1}


def estimate(listing: Any, places: list[Any], travel: dict | None = None) -> dict[str, Any] | None:
    point = listing_point(listing)
    if not point or not places:
        return None
    lat, lon, approx = point
    out: dict[str, Any] = {}
    for place in places:
        if place.lat is None or place.lon is None:
            continue
        km = haversine_km(lat, lon, place.lat, place.lon)
        fields = place_fields(place)
        out[str(place.id)] = pick({
            **fields, "km": round(km, 1), "mode": "estimate", "approx": approx, "summary": None,
            "transit_minutes": estimate_minutes(km, fields["band"]), "walk_minutes": walk_minutes(km),
            "bike_minutes": bike_minutes(km),
        }, travel)
    return out or None


def band_datetime(band: str, today: date | None = None) -> str:
    """A representative moment inside the timetables PRIM publishes (the coming week)."""
    d = (today or date.today()) + timedelta(days=1)
    if band == "night":  # the night from Tuesday to Wednesday, 01:30: the metro is closed
        while d.weekday() != 2:
            d += timedelta(days=1)
        return datetime(d.year, d.month, d.day, 1, 30).strftime("%Y%m%dT%H%M%S")
    while d.weekday() >= 5:
        d += timedelta(days=1)
    hour, minute = (22, 30) if band == "evening" else (8, 30)
    return datetime(d.year, d.month, d.day, hour, minute).strftime("%Y%m%dT%H%M%S")


def cache_key(lat1: float, lon1: float, lat2: float, lon2: float, band: str) -> str:
    """~200 m cells: two flats in the same block share a journey. Coordinates only, no user."""
    cell = lambda lat, lon: f"{round(lat / 0.002)}.{round(lon / 0.003)}"  # noqa: E731
    return f"{band}:{cell(lat1, lon1)}:{cell(lat2, lon2)}"


async def prim_journey(lat1: float, lon1: float, lat2: float, lon2: float, api_key: str, band: str = "day") -> dict[str, Any] | None:
    """Journey from point 1 (the flat) to point 2 (the place); evening and night run the other way."""
    start, end = (f"{lon1};{lat1}", f"{lon2};{lat2}")
    if band != "day":
        start, end = end, start
    params = {"from": start, "to": end, "datetime": band_datetime(band), "count": 1}
    headers = {"apikey": api_key, "Accept": "application/json"}
    async with httpx.AsyncClient(timeout=20) as client:
        for path in ("journeys", "coverage/fr-idf/journeys"):
            r = await client.get(f"{PRIM_BASE}/{path}", params=params, headers=headers)
            if r.status_code == 404:
                continue
            if r.status_code in (401, 403):
                raise PermissionError("PRIM API key rejected")
            if r.status_code == 429:
                raise RuntimeError("PRIM quota reached")
            r.raise_for_status()
            journeys = r.json().get("journeys") or []
            if not journeys:
                return None
            j = journeys[0]
            legs = []
            for s in j.get("sections") or []:
                if s.get("type") == "public_transport":
                    di = s.get("display_informations") or {}
                    legs.append(f"{di.get('commercial_mode', '')} {di.get('code', '')}".strip())
            return {"minutes": round(j.get("duration", 0) / 60), "summary": " → ".join(legs) or "walk",
                    "transfers": j.get("nb_transfers")}
    return None


async def refine_with_prim(listing: Any, places: list[Any], api_key: str, travel: dict | None = None,
                           cache_get: Callable[[str], dict | None] | None = None,
                           cache_put: Callable[[str, dict | None], None] | None = None) -> dict[str, Any] | None:
    """Replace the public-transport estimates by real journeys (cached per cell and time band).

    cache_get returns {"minutes", "summary", "transfers"}, {"minutes": None} for "no journey", or None (miss)."""
    current = dict(listing.commute or estimate(listing, places, travel) or {})
    point = listing_point(listing)
    if not point:
        return current or None
    lat, lon, approx = point
    for place in places:
        if place.lat is None or place.lon is None:
            continue
        entry = current.get(str(place.id)) or {}
        if entry.get("mode") == "transit" or entry.get("prim_tried"):
            continue
        band = entry.get("band") or place_fields(place)["band"]
        key = cache_key(lat, lon, place.lat, place.lon, band)
        result = cache_get(key) if cache_get else None
        if result is None:
            result = await prim_journey(lat, lon, place.lat, place.lon, api_key, band)
            if cache_put:
                cache_put(key, result)
        if not result or result.get("minutes") is None:
            current[str(place.id)] = {**entry, "prim_tried": True}  # no journey found: keep the estimate
            continue
        km = entry.get("km") or round(haversine_km(lat, lon, place.lat, place.lon), 1)
        current[str(place.id)] = pick({
            "walk_minutes": walk_minutes(km), "bike_minutes": bike_minutes(km),
            **entry, **place_fields(place), "km": km, "approx": approx, "mode": "transit",
            "transit_minutes": result["minutes"], "summary": result.get("summary"), "transfers": result.get("transfers"),
        }, travel)
    return current or None
