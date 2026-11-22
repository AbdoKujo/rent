"""Search areas: arrondissements, Île-de-France communes and zones drawn on the map."""

from __future__ import annotations

import math
from typing import Any

from .geo import arrondissement, point_in_ring

NEAR_METERS = 300  # "Nearly": just outside one of your areas


def listing_point(listing: Any) -> tuple[float, float, bool] | None:
    """(lon, lat, approximate?) — area-only listings use their arrondissement centre."""
    if getattr(listing, "lat", None) is not None and getattr(listing, "lon", None) is not None:
        return listing.lon, listing.lat, getattr(listing, "geo_precision", "street") == "area"
    from .commute import arrondissement_centers

    arr = arrondissement(getattr(listing, "postal_code", None))
    if arr and arr in arrondissement_centers():
        lat, lon = arrondissement_centers()[arr]
        return lon, lat, True
    return None


def area_postal_codes(profile: Any) -> set[str]:
    codes = set(getattr(profile, "postal_codes", None) or [])
    for c in getattr(profile, "communes", None) or []:
        codes.update(c.get("postal_codes") or [])
    return codes


def check(profile: Any, listing: Any) -> tuple[bool | None, str]:
    """True = inside, False = outside, None = can't tell (no location at all)."""
    codes = area_postal_codes(profile)
    zones = getattr(profile, "zones", None) or []
    if not codes and not zones:
        return True, ""
    if listing.postal_code and listing.postal_code in codes:
        return True, ""
    point = listing_point(listing)
    if point:
        lon, lat, approx = point
        for z in zones:
            ring = z.get("ring") or []
            if len(ring) >= 3 and point_in_ring(lon, lat, ring):
                name = z.get("name") or "your zone"
                return True, f"{'≈ ' if approx else ''}inside {name}"
    if not listing.postal_code and not point:
        return None, ""
    return False, f"{listing.postal_code or 'location'} is outside your areas"


def base_budget(profile: Any) -> int | None:
    """The search's own budget, in the unit of its kind (per person for a room, total otherwise)."""
    if profile.kind == "room_in_coloc":
        return profile.max_rent_per_person or profile.max_rent
    if profile.kind == "group_apartment" and profile.max_rent_per_person and not profile.max_rent:
        return profile.max_rent_per_person * max(profile.people_count, 1)
    return profile.max_rent


def _sector_codes(profile: Any, sector: dict) -> set[str]:
    codes = set(sector.get("postal_codes") or [])
    wanted = set(sector.get("communes") or [])
    for c in getattr(profile, "communes", None) or []:
        if c.get("code") in wanted:
            codes.update(c.get("postal_codes") or [])
    return codes


def budget_of(profile: Any, listing: Any) -> tuple[int | None, str | None, bool]:
    """(budget, sector name, uncertain?) for this listing.

    A sector is a named group of areas with its own budget. A listing in several sectors gets the
    highest budget (you said you'd pay it there). `uncertain` = the listing only falls in the sector
    through a drawn zone and its position is approximate."""
    default = base_budget(profile)
    sectors = [s for s in (getattr(profile, "sectors", None) or []) if s.get("budget")]
    if not sectors:
        return default, None, False
    zones = {z.get("name"): z for z in getattr(profile, "zones", None) or []}
    point = listing_point(listing)
    hits: list[tuple[int, str, bool]] = []
    for s in sectors:
        if listing.postal_code and listing.postal_code in _sector_codes(profile, s):
            hits.append((int(s["budget"]), s.get("name") or "sector", False))
            continue
        if point:
            lon, lat, approx = point
            for name in s.get("zones") or []:
                ring = (zones.get(name) or {}).get("ring") or []
                if len(ring) >= 3 and point_in_ring(lon, lat, ring):
                    hits.append((int(s["budget"]), s.get("name") or "sector", approx))
                    break
    if not hits:
        return default, None, False
    budget, name, approx = max(hits, key=lambda h: h[0])
    return budget, name, approx and budget != default


def max_budget(profile: Any) -> int | None:
    """The highest budget of the search (crawl queries must cover every sector)."""
    values = [b for b in [base_budget(profile), *[s.get("budget") for s in getattr(profile, "sectors", None) or []]] if b]
    return max(values) if values else None


def _meters_to_ring(lon: float, lat: float, ring: list) -> float:
    kx, ky = 111_320 * math.cos(math.radians(lat)), 110_540
    best = float("inf")
    pts = [((p[0] - lon) * kx, (p[1] - lat) * ky) for p in ring]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        dx, dy = x2 - x1, y2 - y1
        t = 0.0 if not (dx or dy) else max(0.0, min(1.0, -(x1 * dx + y1 * dy) / (dx * dx + dy * dy)))
        best = min(best, math.hypot(x1 + t * dx, y1 + t * dy))
    return best


def meters_outside(profile: Any, listing: Any) -> float | None:
    """How far outside your areas a listing with a real position is (None = unknown)."""
    point = listing_point(listing)
    if not point or point[2]:
        return None
    lon, lat, _ = point
    rings: list[list] = [z.get("ring") or [] for z in getattr(profile, "zones", None) or []]
    codes = area_postal_codes(profile)
    if any(c.startswith("75") for c in codes):
        try:
            from ..geo_data import arrondissements

            for f in arrondissements()["features"]:
                props = f["properties"]
                if props["code"] in codes or (props.get("n") == 16 and "75116" in codes):
                    geom = f.get("geometry") or {}
                    polys = [geom["coordinates"]] if geom.get("type") == "Polygon" else geom.get("coordinates") or []
                    rings.extend(poly[0] for poly in polys if poly)
        except Exception:  # offline: no arrondissement shapes
            pass
    distances = [_meters_to_ring(lon, lat, r) for r in rings if len(r) >= 3]
    return min(distances) if distances else None


def profile_bbox(profile: Any) -> dict[str, float] | None:
    """Bounding box of everything selected (used by bbox-based platforms like Crous)."""
    boxes: list[list[float]] = []
    codes = [c for c in getattr(profile, "postal_codes", None) or [] if c.startswith("75")]
    if codes:
        try:
            from ..geo_data import arrondissements

            for f in arrondissements()["features"]:
                if f["properties"]["code"] in codes or (f["properties"]["n"] == 16 and "75116" in codes):
                    boxes.append(f["properties"]["bbox"])
        except Exception:  # offline: fall back to Paris
            boxes.append([2.22, 48.80, 2.47, 48.91])
    for c in getattr(profile, "communes", None) or []:
        if c.get("bbox"):
            boxes.append(c["bbox"])
        elif c.get("center"):
            lon, lat = c["center"]
            boxes.append([lon - 0.03, lat - 0.02, lon + 0.03, lat + 0.02])
    for z in getattr(profile, "zones", None) or []:
        ring = z.get("ring") or []
        if ring:
            xs, ys = [p[0] for p in ring], [p[1] for p in ring]
            boxes.append([min(xs), min(ys), max(xs), max(ys)])
    if not boxes:
        return None
    return {"lon_min": min(b[0] for b in boxes), "lat_min": min(b[1] for b in boxes),
            "lon_max": max(b[2] for b in boxes), "lat_max": max(b[3] for b in boxes)}
