"""Paris rent control (encadrement des loyers).

Data: opendata.paris.fr dataset `logement-encadrement-des-loyers` — reference rent
per m² (excl. charges) by quartier (80), rooms (1..4+), construction era and
furnished/unfurnished. The legal maximum is `max` (= reference + 20%); a
"complément de loyer" above it is legal only for exceptional features.

`rent sync-rent-control` downloads the latest year into rent/data/.
"""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx

from .geo import arrondissement, point_in_geometry

log = logging.getLogger(__name__)

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "paris_rent_control.json"
API = "https://opendata.paris.fr/api/explore/v2.1/catalog/datasets/logement-encadrement-des-loyers"
EPOCHS = ("Avant 1946", "1946-1970", "1971-1990", "Apres 1990")


def epoch_for_year(year: int | None) -> str | None:
    if not year:
        return None
    if year < 1946:
        return "Avant 1946"
    if year <= 1970:
        return "1946-1970"
    if year <= 1990:
        return "1971-1990"
    return "Apres 1990"


AI_ERA = {"avant_1946": "Avant 1946", "1946_1970": "1946-1970", "1971_1990": "1971-1990", "apres_1990": "Apres 1990"}


def download(year: int | None = None) -> Path:
    """Fetch the dataset (one year) and store a compact version."""
    with httpx.Client(timeout=60) as client:
        if year is None:
            r = client.get(f"{API}/records", params={"select": "annee", "group_by": "annee", "order_by": "annee desc", "limit": 1})
            r.raise_for_status()
            year = int(r.json()["results"][0]["annee"])
        r = client.get(f"{API}/exports/json", params={"where": f'annee="{year}"'})
        r.raise_for_status()
        rows = r.json()
    quartiers: dict[int, dict] = {}
    refs: dict[str, list[float]] = {}
    for row in rows:
        qid = int(row["id_quartier"])
        if qid not in quartiers:
            shape = row.get("geo_shape") or {}
            geometry = shape.get("geometry") if shape.get("type") == "Feature" else shape
            quartiers[qid] = {"id": qid, "name": row["nom_quartier"], "geometry": geometry}
        key = f"{qid}|{int(row['piece'])}|{row['epoque']}|{row['meuble_txt']}"
        refs[key] = [row["ref"], row["max"], row["min"]]
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(json.dumps({"year": year, "quartiers": list(quartiers.values()), "refs": refs}), encoding="utf-8")
    load.cache_clear()
    log.info("rent control %s: %d quartiers, %d refs", year, len(quartiers), len(refs))
    return DATA_FILE


@lru_cache
def load() -> dict[str, Any] | None:
    if not DATA_FILE.exists():
        return None
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


def find_quartier(lat: float, lon: float) -> dict | None:
    data = load()
    if not data:
        return None
    for q in data["quartiers"]:
        if q.get("geometry") and point_in_geometry(lon, lat, q["geometry"]):
            return q
    return None


def evaluate(
    *, price: float | None, charges: float | None, surface: float | None, rooms: int | None,
    furnished: bool | None, postal_code: str | None, lat: float | None, lon: float | None,
    building_year: int | None = None, era: str | None = None, listing_type: str = "apartment",
) -> dict[str, Any] | None:
    """Compare a listing to the legal maximum. Returns None outside Paris / without data."""
    data = load()
    arr = arrondissement(postal_code)
    if not data or (arr is None and lat is None):
        return None
    if listing_type in ("room", "coloc", "residence") or not price or not surface:
        return None  # per-room prices and Crous residences aren't comparable
    assumptions: list[str] = []

    quartier = find_quartier(lat, lon) if lat is not None and lon is not None else None
    if quartier:
        qids = [quartier["id"]]
    elif arr is not None:
        qids = list(range(4 * arr - 3, 4 * arr + 1))  # 4 quartiers per arrondissement
        assumptions.append(f"exact quartier unknown, using the range of the {arr}e arrondissement")
    else:
        return None

    pieces = min(max(rooms or (1 if surface < 30 else 2), 1), 4)
    if not rooms:
        assumptions.append(f"rooms unknown, assumed {pieces}")
    epoch = epoch_for_year(building_year) or AI_ERA.get(era or "")
    epochs = [epoch] if epoch else list(EPOCHS)
    if not epoch:
        assumptions.append("construction era unknown, using the range of all eras")
    meubles = ["meublé"] if furnished else ["non meublé"] if furnished is False else ["meublé", "non meublé"]
    if furnished is None:
        assumptions.append("furnished status unknown")

    values = [data["refs"].get(f"{q}|{pieces}|{e}|{m}") for q in qids for e in epochs for m in meubles]
    values = [v for v in values if v]
    if not values:
        return None
    ref = sum(v[0] for v in values) / len(values)
    max_lo, max_hi = min(v[1] for v in values), max(v[1] for v in values)
    min_lo = min(v[2] for v in values)

    if charges is not None:
        rent_hc = price - charges
    else:
        rent_hc = price * 0.92
        assumptions.append("charges unknown, assumed 8% of the total")
    per_m2 = rent_hc / surface
    legal_max = max_hi * surface

    if per_m2 > max_hi * 1.02:
        status = "over"
    elif per_m2 < min_lo * 0.8:
        status = "suspiciously_low"
    elif per_m2 > max_lo:
        status = "maybe_over"
    else:
        status = "ok"
    return {
        "year": data["year"],
        "quartier": quartier["name"] if quartier else None,
        "arrondissement": arr,
        "rooms_used": pieces,
        "epoch": epoch,
        "ref_m2": round(ref, 2),
        "max_m2": [round(max_lo, 2), round(max_hi, 2)],
        "min_m2": round(min_lo, 2),
        "rent_excl_charges": round(rent_hc),
        "rent_m2": round(per_m2, 2),
        "legal_max_rent_excl_charges": round(legal_max),
        "over_by": round(rent_hc - legal_max) if status == "over" else 0,
        "status": status,
        "assumptions": assumptions,
    }
