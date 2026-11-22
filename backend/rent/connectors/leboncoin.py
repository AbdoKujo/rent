"""Leboncoin — via the `lbc` library (github.com/etienne-hd/lbc, MIT).

lbc talks to Leboncoin's internal API with curl_cffi (browser TLS fingerprint).
Leboncoin is protected by DataDome: a 403 means "blocked", so we poll slowly and
back off. Use a Leboncoin search URL in the profile override for full control.
rent builds the search's places itself (`places`): Paris and the towns by postcode in one
request, circles in another (a circle makes Leboncoin drop everything else).
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import uuid
from typing import Any

import lbc
from curl_cffi import requests as curl_requests
from lbc.exceptions import DatadomeError
from lbc.utils import build_search_payload_with_args

from ..config import get_settings
from ..pipeline.geo import point_in_geometry, point_in_ring
from .base import (
    APPLY, DETAILS, DISCOVER, LOGIN, Connector, ConnectorError,
    ListingData, SearchQuery, is_offline, mostly_new, older_than,
)
from .parsing import clean_text, paris_datetime, parse_fr_date, parse_int, parse_number

log = logging.getLogger(__name__)

AD_ID_RE = re.compile(r"leboncoin\.fr/(?:ad/)?[a-z_]+/(\d{6,})|leboncoin\.fr/.*?(\d{9,})")
PAGE_SIZE = 35
# 35 ads = about a day of Paris rentals, two of flat-shares (measured 21/11): page 1 is enough while rent runs.
# Further pages only after a gap (PC asleep, no internet, a block), while they are still mostly new.
MAX_PAGES = 4
# The Leboncoin app on an iPhone: Safari iOS's TLS fingerprint with the iOS app's user-agent.
IPHONE_TLS = "safari270_ios"
APP_VERSION = "101.44.0"
IOS_VERSION = "26.1"
FINDER = "https://api.leboncoin.fr/finder/search"


class PhoneClient(lbc.Client):
    """lbc, presented as ONE iPhone running the Leboncoin app.

    Measured 21/11 (DataDome answer kept): lbc's own session pairs a desktop browser's TLS fingerprint (Firefox,
    Tor...) with the app's user-agent and first loads the website. DataDome now answers that with an interstitial
    ("t=it", a JavaScript device check only a real browser can pass), every time, for hours. The same search as
    the iPhone app (iOS TLS + iOS app user-agent, no website visit: the app never opens it) answered 200 at once,
    from the same connection. The device id stays the same from run to run, like a real phone.

    And no cookie: each answer sets a `datadome` cookie, and the next request that carries it gets the same
    interstitial (measured twice, 5 s apart: one session = 200 then 403 "t=it"; a fresh jar each time = 200, 200)."""

    def __init__(self, user_agent: str, timeout: float):
        self._user_agent = user_agent
        super().__init__(impersonate=IPHONE_TLS, timeout=timeout, max_retries=0)

    def _fetch(self, method: str, url: str, payload: dict | None = None, max_retries: int = -1) -> dict:
        self.session.cookies.clear()  # never hand DataDome's cookie back (see above)
        return super()._fetch(method, url, payload, max_retries)

    def find(self, payload: dict) -> list[Any]:
        """One search with a payload rent built itself: lbc can only name a town as a circle (see `places`)."""
        return lbc.Search._build(raw=self._fetch("POST", FINDER, payload), client=self).ads

    def _init_session(self, proxy=None, impersonate=None, request_verify=True, timeout=30):  # noqa: ANN001
        session = curl_requests.Session(impersonate=impersonate or IPHONE_TLS, timeout=timeout)
        session.headers.update({"User-Agent": self._user_agent, "Accept": "application/json",
                                "Accept-Language": "fr-FR,fr;q=0.9"})
        if proxy:
            session.proxies = {"http": proxy.url, "https": proxy.url}
        return session  # no visit to www.leboncoin.fr


def new_device_agent() -> str:
    return f"LBC;iOS;{IOS_VERSION};iPhone;phone;{str(uuid.uuid4()).upper()};wifi;{APP_VERSION}"


def _department(dep: str) -> dict:
    region = next((d.value[0] for d in lbc.Department if d.value[2] == dep), None)
    return {"locationType": "department", "department_id": dep, **({"region_id": region} if region else {})}


def town(commune: dict) -> list[dict]:
    """A commune the way the website names it, "Clichy (92110)": one place per postcode (none = no postcode known)."""
    name, dep = commune.get("name") or "", commune.get("dep") or str(commune.get("code") or "")[:2]
    dept = _department(dep)
    return [{"locationType": "city", "city": name, "zipcode": pc, "label": f"{name} ({pc})",
             **{k: v for k, v in dept.items() if k != "locationType"}}
            for pc in commune.get("postal_codes") or [] if name and dep]


def circle(lat: float, lng: float, radius_m: int, label: str = "") -> dict:
    return {"locationType": "city", "area": {"lat": lat, "lng": lng, "radius": int(radius_m)}, "city": label,
            "label": label or None}


def _zone_circle(zone: dict) -> dict | None:
    ring = zone.get("ring") or []
    if len(ring) < 3:
        return None
    lons, lats = [p[0] for p in ring], [p[1] for p in ring]
    half_km = max((max(lats) - min(lats)) * 111, (max(lons) - min(lons)) * 73) / 2
    return circle((min(lats) + max(lats)) / 2, (min(lons) + max(lons)) / 2, min(max(half_km, 1), 30) * 1000,
                  zone.get("name") or "")


_SHAPES: dict[str, Any] = {}


def _shapes() -> tuple[list[dict], list[dict]]:
    """(arrondissements, communes outside Paris) from the shapes rent keeps in data/geo, re-read when a file changes.
    Never downloaded from here: nothing on disk = nothing known (a zone then gets a circle)."""
    geo = get_settings().data_dir / "geo"
    files = [f for f in [geo / "arrondissements.json", *sorted(geo.glob("communes_*.json"))] if f.exists()]
    key = tuple((str(f), f.stat().st_mtime) for f in files)
    if _SHAPES.get("key") != key:
        arrondissements: list[dict] = []
        communes: list[dict] = []
        for f in files:
            try:
                features = json.loads(f.read_text(encoding="utf-8"))["features"]
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if f.name == "arrondissements.json":
                arrondissements = features
            else:  # Paris itself is the department
                communes += [x for x in features if (x.get("properties") or {}).get("dep") != "75"]
        _SHAPES.update(key=key, value=(arrondissements, communes))
    return _SHAPES["value"]


def _inside(feature: dict, lon: float, lat: float) -> bool:
    box = (feature.get("properties") or {}).get("bbox")
    if box and not (box[0] <= lon <= box[2] and box[1] <= lat <= box[3]):
        return False
    return point_in_geometry(lon, lat, feature.get("geometry") or {})


def _middle(feature: dict) -> tuple[float, float] | None:
    props = feature.get("properties") or {}
    if props.get("center"):
        return props["center"][0], props["center"][1]
    box = props.get("bbox")
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2) if box else None


def zone_places(zone: dict) -> tuple[bool, list[dict]] | None:
    """What a drawn zone covers, as places Leboncoin can name: (Paris?, communes). A corner in an arrondissement =
    Paris; in a commune = that commune; a commune or arrondissement whose middle is inside the zone counts too (a
    big zone around a small town). None = a corner lies where rent has no shape: the zone needs its own circle."""
    ring = zone.get("ring") or []
    arrondissements, communes = _shapes()
    if len(ring) < 3 or not arrondissements:
        return None
    paris, touched = False, {}
    for lon, lat in ring:
        if any(_inside(a, lon, lat) for a in arrondissements):
            paris = True
            continue
        hit = next((c for c in communes if _inside(c, lon, lat)), None)
        if hit is None:
            return None
        touched[hit["properties"]["code"]] = hit["properties"]
    for c in communes:
        mid = _middle(c)
        if mid and point_in_ring(mid[0], mid[1], ring):
            touched.setdefault(c["properties"]["code"], c["properties"])
    paris = paris or any((mid := _middle(a)) and point_in_ring(mid[0], mid[1], ring) for a in arrondissements)
    return paris, list(touched.values())


def places(query: SearchQuery) -> list[list[dict]]:
    """Where to search, as the requests Leboncoin really answers in full.

    Measured 22/11: one search can hold departments and towns named by postcode (Paris + "Saint-Ouen-sur-Seine
    (93400)" + "Clichy (92110)" = 368 + 26 listings under 1 050 EUR). But as soon as it also holds a circle
    (lat / lng / radius, the only kind of town lbc builds), Leboncoin answers for the circles only and drops the
    rest: Paris + two 3 km circles gave exactly the same 105 listings as the two circles alone. From 12/11 to 22/11
    that hid every Paris listing outside the 17th and 18th. So places are named (Paris, towns by postcode, and for a
    drawn zone the arrondissements and towns it covers), and a circle (a zone where rent has no map, a town without a
    postcode, the box of a search without areas) goes in a request of its own: never in the same one as a name."""
    named: list[dict] = []
    circles: list[dict] = []

    def add(place: dict, to: list[dict]) -> None:
        if place not in to:
            to.append(place)

    if any(pc.startswith("75") for pc in query.postal_codes) or (
            not query.communes and not query.zones and query.city.lower() == "paris"):
        add(_department("75"), named)
    for c in query.communes[:15]:
        found = town(c)
        for place in found:
            add(place, named)
        if not found and c.get("center"):
            lon, lat = c["center"]
            add(circle(lat, lon, 3000, c.get("name", "")), circles)
    for z in query.zones[:10]:
        covered = zone_places(z)
        if covered is None:
            if zc := _zone_circle(z):
                add(zc, circles)
            continue
        in_paris, towns = covered
        if in_paris and _department("75") not in named:
            named.insert(0, _department("75"))
        for t in towns:
            for place in town(t):
                add(place, named)
    if not named and not circles:
        if query.bbox:
            b = query.bbox
            half_km = max(abs(b["lat_max"] - b["lat_min"]) * 111, abs(b["lon_max"] - b["lon_min"]) * 73) / 2
            circles.append(circle((b["lat_min"] + b["lat_max"]) / 2, (b["lon_min"] + b["lon_max"]) / 2,
                                  min(max(half_km, 2), 30) * 1000, query.city))
        else:
            named.append(_department("75"))
    return [group for group in (named, circles) if group]


def _attr(ad: Any, key: str) -> str | None:
    a = ad.attributes.get(key)
    return a.value if a is not None else None


def _attr_label(ad: Any, key: str) -> str | None:
    a = ad.attributes.get(key)
    return a.value_label if a is not None else None


def parse_ad(ad: Any) -> ListingData:
    raw = ad.raw or {}
    category = str(raw.get("category_id") or ad.category_id or "")
    ret = _attr(ad, "real_estate_type")
    if category == "11":
        listing_type = "coloc"
    elif ret == "1":
        listing_type = "house"
    elif ret == "2":
        rooms = parse_int(_attr(ad, "rooms"))
        listing_type = "studio" if rooms == 1 else "apartment"
    else:
        listing_type = "other"

    furnished_v = _attr(ad, "furnished")
    furnished = True if furnished_v == "1" else False if furnished_v == "2" else None
    charges_inc = _attr(ad, "charges_included")
    owner = raw.get("owner") or {}
    energy = (_attr(ad, "energy_rate") or "").upper() or None
    loc = ad.location
    price = ad.price
    charges = parse_number(_attr(ad, "monthly_charges"))
    if charges_inc == "2" and price is not None and charges:
        price = price + charges  # store the total monthly cost

    return ListingData(
        source="leboncoin",
        source_id=str(ad.id),
        url=ad.url,
        title=clean_text(ad.subject),
        description=clean_text(ad.body),
        listing_type=listing_type,
        price=price,
        charges=charges,
        charges_included=True if charges_inc == "1" else False if charges_inc == "2" else None,
        deposit=parse_number(_attr(ad, "security_deposit")),
        surface=parse_number(_attr(ad, "square")),
        rooms=parse_int(_attr(ad, "rooms")),
        bedrooms=parse_int(_attr(ad, "bedrooms")),
        furnished=furnished,
        city=loc.city if loc else None,
        postal_code=loc.zipcode if loc else None,
        address=loc.city_label if loc else None,
        lat=loc.lat if loc else None,
        lon=loc.lng if loc else None,
        available_from=parse_fr_date(_attr(ad, "available_date")),
        published_at=paris_datetime(ad.first_publication_date),
        owner_type="pro" if owner.get("type") == "pro" else "private" if owner.get("type") else None,
        owner_name=owner.get("name"),
        images=list(ad.images or [])[:10],
        dpe=energy if energy and len(energy) == 1 else None,
        building_year=parse_int(_attr(ad, "building_year")),
        extra={
            "has_phone": ad.has_phone,
            "rent_excluding_charges": parse_number(_attr(ad, "rent_excluding_charges")),
            "is_public_rent_control": _attr(ad, "is_public_rent_control") == "true",
            "rent_supplement": parse_number(_attr(ad, "rent_supplement")),
            "ges": (_attr(ad, "ges") or "").upper() or None,
            "floor": _attr_label(ad, "floor_display"),
            "elevator": _attr(ad, "elevator") == "1",
            "specificities": _attr_label(ad, "specificities"),
            "lease_type": _attr(ad, "lease_type"),
            # streetNumber / street / district / city (+ is_shape = area drawn by the seller)
            "geo_type": "area" if (raw.get("location") or {}).get("is_shape") else (raw.get("location") or {}).get("type"),
        },
        raw=raw,
    )


class LeboncoinConnector(Connector):
    name = "leboncoin"
    label = "Leboncoin"
    homepage = "https://www.leboncoin.fr"
    login_url = "https://www.leboncoin.fr/compte/part/mes-annonces"
    capabilities = frozenset({DISCOVER, DETAILS, APPLY, LOGIN})
    default_interval = 300
    notes = "Uses the lbc library, presented as the iPhone app. DataDome may answer 403: rent waits and tries again by itself."

    def __init__(self) -> None:
        self._client: lbc.Client | None = None

    @property
    def client(self) -> lbc.Client:
        if self._client is None:
            # max_retries=0: on a refusal (403) lbc opens a new session (a visit to the home page) and asks again,
            # five times in a row without a pause. One refusal became ~12 requests in 3 s (21/11, 20:11), which is
            # what makes DataDome's block last. The worker waits instead (10 min, then longer).
            self._client = PhoneClient(self._device_agent(), get_settings().http_timeout)
        return self._client

    # ------------------------------------------------------------------ the phone rent is (kept on disk)
    def _device_file(self):
        return get_settings().data_dir / "leboncoin_device.json"

    def _device_agent(self) -> str:
        try:
            agent = json.loads(self._device_file().read_text(encoding="utf-8")).get("user_agent")
            if agent and agent.startswith("LBC;iOS;"):
                return agent
        except (OSError, ValueError, AttributeError):
            pass
        agent = new_device_agent()
        try:
            self._device_file().write_text(json.dumps({"user_agent": agent}), encoding="utf-8")
        except OSError as exc:
            log.warning("leboncoin: could not keep the device id: %s", exc)
        return agent

    def _forget_device(self) -> None:
        """After a refusal: a new session AND a new device next time (like reinstalling the app)."""
        self._client = None
        try:
            self._device_file().unlink(missing_ok=True)
        except OSError:
            pass

    def _failure(self, exc: Exception, what: str) -> ConnectorError:
        """Say what happened. Only a refusal throws the session (and the device) away."""
        msg = str(exc)
        if is_offline(exc):
            kind = "offline"
        elif isinstance(exc, DatadomeError) or "403" in msg or "datadome" in msg.lower():
            kind = "blocked"
            self._forget_device()
        else:
            kind = "network"
        return ConnectorError(f"leboncoin{what}: {type(exc).__name__}: {msg[:200]}", kind)

    def matches_url(self, url: str) -> bool:
        return "leboncoin.fr" in url

    @staticmethod
    def payload(query: SearchQuery, locations: list[dict], page: int = 1) -> dict:
        category = (
            lbc.Category.IMMOBILIER_COLOCATIONS if query.kind == "room_in_coloc"
            else lbc.Category.IMMOBILIER_LOCATIONS
        )
        kwargs: dict[str, Any] = dict(category=category, sort=lbc.Sort.NEWEST, ad_type=lbc.AdType.OFFER,
                                      limit=PAGE_SIZE, page=page)
        if query.max_rent:
            kwargs["price"] = [0, int(query.max_rent)]
        if query.min_surface and query.kind != "room_in_coloc":
            kwargs["square"] = [int(query.min_surface), 1000]
        if category == lbc.Category.IMMOBILIER_LOCATIONS:
            kwargs["real_estate_type"] = ["1", "2"]  # house, apartment (no parking/garage)
        payload = build_search_payload_with_args(**kwargs)
        payload["filters"]["location"] = {"locations": locations}
        return payload

    def _search_sync(self, query: SearchQuery, page: int = 1, locations: list[dict] | None = None) -> list[Any]:
        url = query.override.get("url")
        if url:
            return self.client.search(url=url, page=page, limit=PAGE_SIZE).ads
        return self.client.find(self.payload(query, locations if locations is not None else places(query)[0], page))

    async def discover(self, query: SearchQuery) -> list[ListingData]:
        out: list[ListingData] = []
        seen, returned = set(query.known), set()
        groups = [None] if query.override.get("url") else places(query)
        for g, locations in enumerate(groups):
            if g:
                await asyncio.sleep(random.uniform(3, 6))
            for page in range(1, MAX_PAGES + 1):
                if page > 1:
                    await asyncio.sleep(random.uniform(3, 6))  # one page at a time, like a person scrolling
                try:
                    ads = await asyncio.to_thread(self._search_sync, query, page, locations)
                except asyncio.CancelledError:
                    self._client = None  # the worker gave up on a hung request: its thread may still use this session
                    raise
                except Exception as exc:  # lbc raises its own exceptions
                    error = self._failure(exc, "")
                    if out:  # the newest ads are already in hand: keep them, but this crawl is not caught up
                        log.warning("leboncoin: page %d failed (%s), keeping %d ads", page, error.kind, len(out))
                        query.incomplete = True
                        return out
                    raise error from exc
                if page == 1:
                    self.snapshot("search", [a.raw for a in ads])
                items = [parse_ad(a) for a in ads]
                # sorted by the bump date (index_date): read back to the last complete crawl
                done = older_than([paris_datetime((a.raw or {}).get("index_date")) for a in ads], query.since) \
                    if query.since else not mostly_new(items, seen)
                out.extend(i for i in items if i.source_id not in returned)  # known ones too: their price may have changed
                returned.update(i.source_id for i in items)
                seen.update(returned)
                if len(ads) < PAGE_SIZE or done:
                    break
                log.info("leboncoin: page %d is newer than the last crawl, reading page %d", page, page + 1)
        return out

    async def fetch_details(self, url: str) -> ListingData | None:
        m = AD_ID_RE.search(url)
        if not m:
            return None
        ad_id = m.group(1) or m.group(2)
        try:
            ad = await asyncio.to_thread(self.client.get_ad, ad_id)
        except Exception as exc:
            raise self._failure(exc, " get_ad") from exc
        return parse_ad(ad)
