"""Crous — trouverunlogement.lescrous.fr

Discovery uses the site's internal JSON API (same as its frontend):
  GET  /api/fr/tools                -> active campaigns ("Fil de l'eau", "Phase complémentaire"...)
  POST /api/fr/search/{tool_id}     -> accommodations inside a bounding box

Lessons borrowed from github.com/Zvki1/crousScript (docs/adr/0001, 0003):
  * never hard-code the tool id: expired tools answer 200 with an empty list,
    which looks exactly like "no rooms" -> discover active tools every cycle;
  * an unexpected schema is an ERROR, never "zero listings".
Login flow borrowed from github.com/SuperMuel/crous-accommodation-notifier.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone

from .base import (
    APPLY, DETAILS, DISCOVER, LOGIN, Connector, ConnectorError,
    ListingData, SearchQuery,
)
from .parsing import clean_text, find_postal_code, strip_tags

log = logging.getLogger(__name__)

BASE = "https://trouverunlogement.lescrous.fr"
MSE_LOGIN = "https://www.messervices.etudiant.gouv.fr/envole/oauth2/login"
# Paris intra-muros (+ a little margin). Profiles can override with their own bbox.
PARIS_BBOX = {"lat_min": 48.80, "lat_max": 48.91, "lon_min": 2.22, "lon_max": 2.47}


def _rent(item: dict, kind: str) -> tuple[float | None, dict]:
    """Rent lives in occupationModes[].rent = {min, max} in CENTS, one per mode."""
    modes: dict[str, float] = {}
    for mode in item.get("occupationModes") or []:
        rent = (mode or {}).get("rent") or {}
        value = rent.get("min") if rent.get("min") is not None else rent.get("max")
        if value is not None:
            modes[mode.get("type", "?")] = value / 100
    if not modes:
        return None, modes
    preferred = "house_sharing" if kind == "room_in_coloc" else "alone"
    return modes.get(preferred, min(modes.values())), modes


def parse_item(item: dict, tool_id: int, kind: str = "solo_apartment") -> ListingData:
    acc_id = item["id"]  # KeyError on purpose: schema change = failure
    residence = item.get("residence") or {}
    loc = residence.get("location") or {}
    address = clean_text(residence.get("address"))
    price, modes = _rent(item, kind)
    area = item.get("area") or {}
    medias = [m.get("src") for m in (item.get("medias") or []) + (residence.get("medias") or []) if m.get("src")]
    title = clean_text(item.get("label")) or "Logement Crous"
    res_label = clean_text(residence.get("label"))
    transports = [
        clean_text(f"{(t.get('publicTransport') or {}).get('name', '')} {t.get('description', '')}")
        for t in residence.get("publicTransports") or []
    ]
    return ListingData(
        source="crous",
        source_id=str(acc_id),
        url=f"{BASE}/tools/{tool_id}/accommodations/{acc_id}",
        title=f"{title} — {res_label}" if res_label else title,
        description=strip_tags(item.get("description") or residence.get("description") or ""),
        listing_type="residence",
        price=price,
        charges_included=True,
        surface=area.get("min") or area.get("max"),
        rooms=item.get("roomCount"),
        bedrooms=item.get("bedroomCount"),
        furnished=True,
        city=None,
        postal_code=find_postal_code(address),
        address=address,
        lat=loc.get("lat"),
        lon=loc.get("lon"),
        owner_type="crous",
        owner_name=res_label or None,
        images=[f"{BASE}/medias/{src}" for src in medias[:8]],
        extra={
            "tool_id": tool_id,
            "geo_type": "exact",
            "occupation_modes": modes,
            "booking_fee": ((item.get("bookingData") or {}).get("amount") or 0) / 100 or None,
            "high_demand": item.get("highDemand"),
            "low_stock": item.get("lowStock"),
            "available": item.get("available"),
            "pmr": item.get("adaptedPmr"),
            "equipments": [e.get("label") for e in item.get("equipments") or []],
            "transports": transports,
            "region": (residence.get("entity") or {}).get("name"),
            "special_conditions": item.get("specialConditions"),
        },
        raw=item,
    )


class CrousConnector(Connector):
    name = "crous"
    label = "Crous (trouverunlogement)"
    homepage = BASE
    login_url = f"{BASE}/mse/discovery/connect"
    capabilities = frozenset({DISCOVER, DETAILS, APPLY, LOGIN})
    default_interval = 60
    notes = (
        "JSON API. Rooms come back after cancellations, so the poller checks every minute. "
        "Booking automation stops at the payment step and alerts you to finish it."
    )

    def matches_url(self, url: str) -> bool:
        return "lescrous.fr" in url

    async def active_tools(self, client) -> list[dict]:
        r = await client.get(f"{BASE}/api/fr/tools")
        if r.status_code != 200:
            raise ConnectorError(f"tools endpoint HTTP {r.status_code}", "blocked" if r.status_code in (403, 429) else "network")
        now = datetime.now(timezone.utc)
        tools = []
        for tool in r.json():
            if not tool.get("enabled"):
                continue
            end = tool.get("endDate")
            if end and datetime.fromisoformat(end) < now:
                continue
            tools.append(tool)
        if not tools:
            raise ConnectorError("no active Crous search tool (campaign closed?)", "schema")
        return tools

    async def _search(self, client, tool: dict, bbox: dict, page_size: int = 200) -> list[dict]:
        items: list[dict] = []
        page = 1
        while True:
            payload = {
                "idTool": tool["id"], "need_aggregation": False, "page": page, "pageSize": page_size,
                "sector": None, "occupationModes": [],
                "location": [
                    {"lon": bbox["lon_min"], "lat": bbox["lat_max"]},  # north-west
                    {"lon": bbox["lon_max"], "lat": bbox["lat_min"]},  # south-east
                ],
                "residence": None, "precision": 6, "equipment": [], "price": {"max": 10_000_000},
                "toolMechanism": tool.get("mechanism") or "residual",
            }
            r = await client.post(f"{BASE}/api/fr/search/{tool['id']}", json=payload)
            if r.status_code != 200:
                raise ConnectorError(f"search HTTP {r.status_code}", "blocked" if r.status_code in (403, 429) else "network")
            body = r.json()
            try:
                results = body["results"]
                batch = results["items"]
                total = results["total"]["value"] if isinstance(results.get("total"), dict) else results.get("total", 0)
            except (KeyError, TypeError) as exc:
                self.snapshot(f"tool{tool['id']}_bad_schema", body)
                raise ConnectorError(f"unexpected Crous schema: {exc}", "schema") from exc
            items.extend(batch)
            if page * page_size >= (total or 0) or not batch or page >= 5:
                return items
            page += 1

    async def discover(self, query: SearchQuery) -> list[ListingData]:
        bbox = query.override.get("bbox") or query.bbox or PARIS_BBOX
        out: list[ListingData] = []
        async with self.http_client(headers={"Accept": "application/json"}) as client:
            for tool in await self.active_tools(client):
                items = await self._search(client, tool, bbox)
                self.snapshot(f"tool{tool['id']}", {"tool": tool, "items": items})
                for item in items:
                    if item.get("available") is False or item.get("inUnavailabilityPeriod"):
                        continue
                    data = parse_item(item, tool["id"], query.kind)
                    data.extra["tool_name"] = tool.get("name")
                    out.append(data)
        return out

    async def fetch_details(self, url: str) -> ListingData | None:
        m = re.search(r"/tools/(\d+)/accommodations/(\d+)", url)
        if not m:
            return None
        tool_id, acc_id = int(m[1]), m[2]
        france = {"lat_min": 41.0, "lat_max": 51.5, "lon_min": -5.5, "lon_max": 10.0}
        async with self.http_client(headers={"Accept": "application/json"}) as client:
            tools = {t["id"]: t for t in await self.active_tools(client)}
            tool = tools.get(tool_id) or next(iter(tools.values()))
            for item in await self._search(client, tool, france, page_size=500):
                if str(item.get("id")) == acc_id:
                    return parse_item(item, tool["id"])
        return None

    # ------------------------------------------------------------------ apply
