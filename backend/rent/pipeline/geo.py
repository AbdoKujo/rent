"""Geography helpers: arrondissements, point-in-polygon, free geocoding (Géoplateforme/BAN)."""

from __future__ import annotations

import logging
import re
import unicodedata

import httpx

log = logging.getLogger(__name__)

# Official French address API (IGN Géoplateforme, successor of api-adresse.data.gouv.fr). Free.
GEOCODE_URL = "https://data.geopf.fr/geocodage/search"


PARIS = (48.8566, 2.3522)
IDF_BOX = (48.10, 1.40, 49.25, 3.60)  # lat_min, lon_min, lat_max, lon_max (Île-de-France)


def in_idf(lat: float | None, lon: float | None) -> bool:
    if lat is None or lon is None:
        return False
    return IDF_BOX[0] <= lat <= IDF_BOX[2] and IDF_BOX[1] <= lon <= IDF_BOX[3]


def arrondissement(postal_code: str | None) -> int | None:
    """'75011' -> 11, '75116' -> 16."""
    if not postal_code or not re.fullmatch(r"75\d{3}", postal_code):
        return None
    n = int(postal_code[2:])
    if n == 116:
        return 16
    return n if 1 <= n <= 20 else None


def is_paris(postal_code: str | None) -> bool:
    return arrondissement(postal_code) is not None


def point_in_ring(lon: float, lat: float, ring: list[list[float]]) -> bool:
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def point_in_geometry(lon: float, lat: float, geometry: dict) -> bool:
    gtype = geometry.get("type")
    coords = geometry.get("coordinates") or []
    polygons = [coords] if gtype == "Polygon" else coords if gtype == "MultiPolygon" else []
    for poly in polygons:
        if poly and point_in_ring(lon, lat, poly[0]) and not any(point_in_ring(lon, lat, h) for h in poly[1:]):
            return True
    return False


async def geocode(query: str, postcode: str | None = None) -> dict | None:
    """Return {"lat", "lon", "postcode", "label", "score"} or None."""
    if not query or len(query) < 4:
        return None
    # bias towards Paris: "Montreuil" must be Montreuil (93), not Montreuil (27)
    params: dict = {"q": query, "limit": 5, "lat": PARIS[0], "lon": PARIS[1]}
    if postcode:
        params["postcode"] = postcode
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            r = await client.get(GEOCODE_URL, params=params)
            r.raise_for_status()
            features = r.json().get("features") or []
    except Exception as exc:  # geocoding is best-effort
        log.debug("geocode failed for %r: %s", query, exc)
        return None
    candidates = [f for f in features if in_idf(*(f.get("geometry") or {}).get("coordinates", [0, 0])[::-1])]
    if not candidates:
        return None
    f = candidates[0]
    props = f.get("properties") or {}
    lon, lat = (f.get("geometry") or {}).get("coordinates", [None, None])
    if props.get("score", 0) < 0.4:
        return None
    if props.get("type") in ("street", "housenumber", "locality") and not street_in_query(query, props):
        # "Paris 8E (75008)" came back as "Rue Daru" (18/11): a street the address never named is a guess, not a place
        log.debug("geocode: %r answered a street it doesn't name (%s): ignored", query, props.get("label"))
        return None
    return {"lat": lat, "lon": lon, "postcode": props.get("postcode"), "label": props.get("label"),
            "score": props.get("score"), "type": props.get("type")}


def fold(text: str) -> str:
    """Lower case, no accents, apostrophes as spaces: 'Métro Champs-Élysées' -> 'metro champs elysees'."""
    t = unicodedata.normalize("NFD", (text or "").lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn").replace("’", " ").replace("'", " ")


# words that say what a way is, not which one ("Rue de la Paix" is named by "paix")
GENERIC_WORDS = {
    "rue", "avenue", "boulevard", "place", "quai", "cours", "allee", "impasse", "villa", "passage", "square",
    "chemin", "route", "voie", "cite", "sentier", "rond", "point", "porte", "hameau", "residence", "the", "les", "des",
    "del", "saint", "sainte", "paris", "arrondissement", "eme", "ieme", "cedex", "france",
}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", fold(text)) if w not in GENERIC_WORDS}


def street_in_query(query: str, props: dict) -> bool:
    """The geocoder's street is one the address names (at least one distinctive word in common)."""
    street = props.get("street") or props.get("name") or ""
    return bool(_words(street) & _words(query))


def names_a_street(address: str | None) -> bool:
    """Worth geocoding: the address says more than a town or an arrondissement ("Paris 8E (75008)" doesn't)."""
    return bool(_words(re.sub(r"\(?\b\d{5}\b\)?", " ", address or "")))


# ---------------------------------------------------------------------------- stations named in the text

# "Métro Villiers", "M° Rome", "station Voltaire", "RER B Luxembourg", "métro ligne 2 Villiers", "gare du Nord"
_TRIGGER = re.compile(r"(?:^| )(?:metro|metros|m°|mº|station|stations|rer(?: [a-e])?|tram(?:way)?(?: t\d{1,2}[ab]?)?|gare(?: de| du| d)?)"
                      r"(?: ligne| lignes| l)?(?: \d{1,2}(?: et \d{1,2})?)?(?: a| au| de| du)?(?: \d{1,2} min)? ")


def _norm(text: str) -> str:
    return " " + re.sub(r"[^a-z0-9°º]+", " ", fold(text)).strip() + " "


_STATIONS: dict[tuple[str, float], dict[str, list[tuple[float, float, str]]]] = {}


def station_index() -> dict[str, list[tuple[float, float, str]]]:
    """{normalised name: [(lat, lon, mode)]} from the metro / RER / tram / train stations the map uses.
    Only what is already on disk (data/geo/transit.json): never a download here."""
    from ..config import get_settings

    path = get_settings().data_dir / "geo" / "transit.json"
    if not path.exists():
        return {}
    key = (str(path), path.stat().st_mtime)
    if key not in _STATIONS:
        import json

        index: dict[str, list[tuple[float, float, str]]] = {}
        for f in json.loads(path.read_text(encoding="utf-8")).get("stations", {}).get("features", []):
            p, (lon, lat) = f.get("properties") or {}, (f.get("geometry") or {}).get("coordinates", [None, None])
            name = _norm(p.get("name") or "").strip()
            if name and lat is not None and len(name) >= 3:
                index.setdefault(name, []).append((lat, lon, p.get("mode") or ""))
        _STATIONS.clear()
        _STATIONS[key] = index
    return _STATIONS[key]


def station_in_text(text: str, near: tuple[float, float], max_km: float = 2.5) -> dict | None:
    """The first station the text names after "métro / M° / station / RER…", close to where the listing is said to be
    (its arrondissement or town): {"name", "lat", "lon", "mode"}. A name alone ("proche commerces") never counts."""
    from .commute import haversine_km

    index = station_index()
    if not index or not text:
        return None
    t = _norm(text)
    by_length = sorted(index, key=len, reverse=True)
    for m in _TRIGGER.finditer(t):
        # the name right after the word ("métro Villiers"), or a name that starts with it ("Gare de Lyon")
        rests = (t[m.end():m.end() + 60], t[m.start():m.start() + 60].lstrip())
        name = next((n for rest in rests for n in by_length if rest.startswith(n + " ")), None)
        if not name:
            continue
        lat, lon, mode = min(index[name], key=lambda s: haversine_km(near[0], near[1], s[0], s[1]))
        if haversine_km(near[0], near[1], lat, lon) <= max_km:
            return {"name": name.title(), "lat": lat, "lon": lon, "mode": mode}
    return None
