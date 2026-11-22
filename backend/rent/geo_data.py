"""Map data: Paris arrondissements, Île-de-France communes, rail network, Vélib'.

All open data, fetched once, compacted (rounded coordinates, only useful
properties) and cached in data/geo/. `rent sync-geo` prefetches everything.

Sources
  arrondissements  opendata.paris.fr  (dataset "arrondissements")
  communes         geo.api.gouv.fr    (contours per département)
  rail lines       data.iledefrance-mobilites.fr  "traces-du-reseau-ferre-idf"
  stations         data.iledefrance-mobilites.fr  "emplacement-des-gares-idf"
  Vélib'           GBFS feed of Vélib' Métropole (station_information + live status)
"""

from __future__ import annotations

import json
import logging
import math
import time
import unicodedata
from pathlib import Path
from typing import Any

import httpx

from .config import get_settings

log = logging.getLogger(__name__)

IDF_DEPS = ["75", "77", "78", "91", "92", "93", "94", "95"]
DEP_NAMES = {"75": "Paris", "77": "Seine-et-Marne", "78": "Yvelines", "91": "Essonne", "92": "Hauts-de-Seine",
             "93": "Seine-Saint-Denis", "94": "Val-de-Marne", "95": "Val-d'Oise"}
URLS = {
    "arrondissements": "https://opendata.paris.fr/api/explore/v2.1/catalog/datasets/arrondissements/exports/geojson",
    "communes": "https://geo.api.gouv.fr/departements/{dep}/communes?format=geojson&geometry=contour&fields=nom,code,codesPostaux,population,centre",
    "lines": "https://data.iledefrance-mobilites.fr/api/explore/v2.1/catalog/datasets/traces-du-reseau-ferre-idf/exports/geojson",
    "stations": "https://data.iledefrance-mobilites.fr/api/explore/v2.1/catalog/datasets/emplacement-des-gares-idf/exports/geojson",
    "velib_info": "https://velib-metropole-opendata.smovengo.cloud/opendata/Velib_Metropole/station_information.json",
    "velib_status": "https://velib-metropole-opendata.smovengo.cloud/opendata/Velib_Metropole/station_status.json",
}
MODES = {"METRO": "metro", "RER": "rer", "TRAMWAY": "tram", "TRAIN": "train", "VAL": "metro", "CABLE": "tram"}
CACHE_TTL = {"velib_status": 60}


def _dir() -> Path:
    d = get_settings().data_dir / "geo"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _round(coords: Any, nd: int = 5) -> Any:
    if isinstance(coords, (int, float)):
        return round(coords, nd)
    return [_round(c, nd) for c in coords]


def _simplify_ring(ring: list[list[float]], tolerance: float = 0.00005) -> list[list[float]]:
    """Douglas-Peucker on a closed ring (keeps shapes, cuts points ~5x)."""
    if len(ring) < 8:
        return ring

    def dp(points: list[list[float]]) -> list[list[float]]:
        if len(points) < 3:
            return points
        (x1, y1), (x2, y2) = points[0], points[-1]
        dx, dy = x2 - x1, y2 - y1
        norm = math.hypot(dx, dy) or 1e-12
        idx, dmax = 0, 0.0
        for i in range(1, len(points) - 1):
            x0, y0 = points[i]
            d = abs(dy * x0 - dx * y0 + x2 * y1 - y2 * x1) / norm
            if d > dmax:
                idx, dmax = i, d
        if dmax > tolerance:
            return dp(points[: idx + 1])[:-1] + dp(points[idx:])
        return [points[0], points[-1]]

    mid = len(ring) // 2
    out = dp(ring[: mid + 1])[:-1] + dp(ring[mid:])
    return out if len(out) >= 4 else ring


def _simplify_geometry(geom: dict, tolerance: float) -> dict:
    t = geom.get("type")
    if t == "Polygon":
        return {"type": t, "coordinates": _round([_simplify_ring(r, tolerance) for r in geom["coordinates"]])}
    if t == "MultiPolygon":
        return {"type": t, "coordinates": _round([[_simplify_ring(r, tolerance) for r in poly] for poly in geom["coordinates"]])}
    return {"type": t, "coordinates": _round(geom.get("coordinates"))}


def _bbox(geom: dict) -> list[float]:
    xs: list[float] = []
    ys: list[float] = []

    def walk(c: Any) -> None:
        if c and isinstance(c[0], (int, float)):
            xs.append(c[0])
            ys.append(c[1])
        else:
            for x in c:
                walk(x)

    walk(geom["coordinates"])
    return [round(min(xs), 5), round(min(ys), 5), round(max(xs), 5), round(max(ys), 5)]


def _fetch_json(url: str) -> Any:
    with httpx.Client(timeout=90, follow_redirects=True) as client:
        r = client.get(url)
        r.raise_for_status()
        return r.json()


def _cached(name: str, build, ttl: float | None = None) -> Any:
    path = _dir() / f"{name}.json"
    if path.exists() and (ttl is None or time.time() - path.stat().st_mtime < ttl):
        return json.loads(path.read_text(encoding="utf-8"))
    data = build()
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return data


def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")


# ------------------------------------------------------------------ builders


def arrondissements() -> dict:
    def build() -> dict:
        raw = _fetch_json(URLS["arrondissements"])
        feats = []
        for f in raw["features"]:
            n = int(f["properties"]["c_ar"])
            geom = _simplify_geometry(f["geometry"], 0.00003)
            feats.append({"type": "Feature", "id": n, "geometry": geom, "properties": {
                "code": f"750{n:02d}", "n": n, "name": f"{n}{'er' if n == 1 else 'e'}",
                "label": f["properties"].get("l_aroff"), "bbox": _bbox(geom),
            }})
        return {"type": "FeatureCollection", "features": sorted(feats, key=lambda x: x["id"])}

    return _cached("arrondissements", build)


def communes(dep: str) -> dict:
    if dep not in IDF_DEPS:
        raise ValueError(f"département {dep} is not in Île-de-France")

    def build() -> dict:
        raw = _fetch_json(URLS["communes"].format(dep=dep))
        feats = []
        for f in raw["features"]:
            p = f["properties"]
            geom = _simplify_geometry(f["geometry"], 0.0001)
            bbox = _bbox(geom)
            centre = (p.get("centre") or {}).get("coordinates") or [(bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2]
            feats.append({"type": "Feature", "id": int(p["code"].replace("A", "0").replace("B", "1")), "geometry": geom,
                          "properties": {"code": p["code"], "name": p["nom"], "dep": dep,
                                         "postal_codes": p.get("codesPostaux") or [], "population": p.get("population"),
                                         "center": _round(centre), "bbox": bbox}})
        return {"type": "FeatureCollection", "features": feats}

    return _cached(f"communes_{dep}", build)


def search_communes(query: str, limit: int = 12) -> list[dict]:
    q = _fold(query.strip())
    if len(q) < 2:
        return []
    results = []
    for dep in IDF_DEPS:
        if dep == "75":
            continue
        try:
            fc = communes(dep)
        except Exception as exc:  # network: skip this département
            log.warning("communes %s: %s", dep, exc)
            continue
        for f in fc["features"]:
            p = f["properties"]
            name = _fold(p["name"])
            if name.startswith(q) or f" {q}" in name or any(pc.startswith(q) for pc in p["postal_codes"]):
                results.append({k: p[k] for k in ("code", "name", "dep", "postal_codes", "population", "center", "bbox")})
    results.sort(key=lambda r: (not _fold(r["name"]).startswith(q), -(r["population"] or 0)))
    return results[:limit]


def transit() -> dict:
    """{"lines": FeatureCollection, "stations": FeatureCollection} for metro/RER/tram/train."""

    def build() -> dict:
        raw_lines = _fetch_json(URLS["lines"])
        lines = []
        for f in raw_lines["features"]:
            p = f["properties"]
            mode = MODES.get(p.get("mode"))
            if not mode or not f.get("geometry"):
                continue
            lines.append({"type": "Feature", "geometry": {"type": f["geometry"]["type"], "coordinates": _round(f["geometry"]["coordinates"])},
                          "properties": {"mode": mode, "line": p.get("indice_lig"), "name": p.get("res_com"),
                                         "color": f"#{p.get('colourweb_hexa') or '888888'}"}})
        raw_st = _fetch_json(URLS["stations"])
        grouped: dict[tuple[str, str], dict] = {}
        line_colors = {(l["properties"]["mode"], l["properties"]["line"]): l["properties"]["color"] for l in lines}
        for f in raw_st["features"]:
            p = f["properties"]
            mode = MODES.get(p.get("mode"))
            if not mode or not f.get("geometry"):
                continue
            key = (p.get("nom_zdc") or p.get("nom_gares") or "?", mode)
            lon, lat = f["geometry"]["coordinates"]
            g = grouped.setdefault(key, {"name": key[0], "mode": mode, "lines": [], "colors": [], "pts": []})
            line = p.get("indice_lig")
            if line and line not in g["lines"]:
                g["lines"].append(line)
                g["colors"].append(line_colors.get((mode, line), "#888888"))
            g["pts"].append((lon, lat))
        stations = []
        for g in grouped.values():
            lon = sum(x for x, _ in g["pts"]) / len(g["pts"])
            lat = sum(y for _, y in g["pts"]) / len(g["pts"])
            stations.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(lon, 5), round(lat, 5)]},
                             "properties": {"name": g["name"], "mode": g["mode"], "lines": g["lines"],
                                            "label": " ".join(g["lines"][:6]), "color": g["colors"][0] if g["colors"] else "#888"}})
        return {"lines": {"type": "FeatureCollection", "features": lines},
                "stations": {"type": "FeatureCollection", "features": stations}}

    return _cached("transit", build)


def velib() -> dict:
    info = _cached("velib_info", lambda: _fetch_json(URLS["velib_info"]), ttl=24 * 3600)
    try:
        status = _cached("velib_status", lambda: _fetch_json(URLS["velib_status"]), ttl=CACHE_TTL["velib_status"])
        by_id = {s["station_id"]: s for s in status["data"]["stations"]}
    except Exception as exc:  # live status is a bonus
        log.info("velib status unavailable: %s", exc)
        by_id = {}
    feats = []
    for s in info["data"]["stations"]:
        st = by_id.get(s["station_id"], {})
        bikes = st.get("num_bikes_available")
        types = {k: v for d in st.get("num_bikes_available_types") or [] for k, v in d.items()}
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(s["lon"], 5), round(s["lat"], 5)]},
                      "properties": {"name": s["name"], "capacity": s.get("capacity"), "bikes": bikes,
                                     "ebikes": types.get("ebike"), "docks": st.get("num_docks_available")}})
    return {"type": "FeatureCollection", "features": feats}


def sync_all() -> dict[str, int]:
    out = {"arrondissements": len(arrondissements()["features"])}
    for dep in IDF_DEPS:
        out[f"communes_{dep}"] = len(communes(dep)["features"])
    t = transit()
    out["lines"], out["stations"] = len(t["lines"]["features"]), len(t["stations"]["features"])
    out["velib"] = len(velib()["features"])
    return out


# ------------------------------------------------------------------ helpers used by matching


def commune_index() -> dict[str, dict]:
    """postal code -> commune properties (only for départements already cached)."""
    index: dict[str, dict] = {}
    for path in _dir().glob("communes_*.json"):
        for f in json.loads(path.read_text(encoding="utf-8"))["features"]:
            for pc in f["properties"]["postal_codes"]:
                index.setdefault(pc, f["properties"])
    return index
