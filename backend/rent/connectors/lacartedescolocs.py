"""La Carte des Colocs — Rails app with a JSON endpoint behind a CSRF token.

Found by reading the site's JS bundle (searching_page-desktop-*.js):
  1. GET  /colocations/fr/<region>/<city>   -> HTML with <meta name=csrf-token> and data-viewport-json
  2. POST /listing_search/list_results      -> {"results": "<json string>", "featured": "...", "results_count": 660,
                                                "batch_size": 30}
     body: {"listing_search": {"viewport": <viewport>, "filters": {"offset": 0, "sortBy": "published_at DESC"}}}
Results come back newest first, 30 per batch; the site's infinite scroll asks the next one with offset += 30
(getTrimmedFilters in the 2274-*.js chunk, read 22/11). Paris holds ~660: the first batch alone is ~10 hours,
so a night with the PC asleep was lost. rent reads further batches while they are mostly new.
"""

from __future__ import annotations

import asyncio
import html as html_lib
import json
import logging
import random
import re
from typing import Any

from ..config import get_settings
from .base import (
    APPLY,
    DETAILS,
    DISCOVER,
    LOGIN,
    Connector,
    ConnectorError,
    ListingData,
    SearchQuery,
    mostly_new,
    older_than,
)
from .parsing import (
    clean_text,
    find_postal_code,
    paris_datetime,
    parse_fr_date,
    parse_number,
)

log = logging.getLogger(__name__)

BASE = "https://www.lacartedescolocs.fr"
CITY_PATHS = {"paris": "/colocations/fr/ile-de-france/paris"}
SORT = "published_at DESC"
MAX_BATCHES = 10  # 300 listings a city: ~4 days of Paris

def slugify(name: str) -> str:
    import unicodedata

    text = "".join(c for c in unicodedata.normalize("NFD", name.lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


LODGING_TYPES = {"flat": "apartment", "house": "house", "room": "room", "studio": "studio"}


def parse_result(item: dict) -> ListingData:
    lt = item.get("listing_type") or ""
    lodging = item.get("lodging_type") or ""
    if lt == "sublet":
        listing_type = "sublet"
    elif lt in ("flatshare", "flatsharing", "room", "colocation") or (item.get("housemates") or 0) > 0:
        listing_type = "coloc"
    else:
        listing_type = LODGING_TYPES.get(lodging, "coloc")
    street = clean_text(item.get("address_street"))
    city = clean_text(item.get("address_city"))
    description = clean_text(item.get("description_truncated") or item.get("description"))
    # "featured" (promoted) items use a compact schema: rent_html, main_title_short, *_string
    price = item.get("cost_total_rent")
    if price is None and item.get("rent_html"):
        price = parse_number(re.sub(r"<[^>]+>", " ", item["rent_html"]))
    surface = item.get("lodging_surface") or parse_number(item.get("lodging_surface_string"))
    title = clean_text(item.get("main_title") or item.get("main_title_short"))
    if title and city and city.lower() not in title.lower():
        title = f"{title} · {city}"
    return ListingData(
        source="lacartedescolocs",
        source_id=str(item["id"]),
        url=BASE + item["relative_url"],
        title=title or "Colocation",
        description=description,
        listing_type=listing_type,
        price=price,
        charges_included=True if price else None,
        surface=surface,
        furnished=item.get("furnished"),
        housemates=item.get("housemates"),
        city=city or None,
        postal_code=find_postal_code(street, description),
        address=", ".join(x for x in (street, city) if x) or None,
        available_from=parse_fr_date((item.get("lodging_availability") or "")[:10]),
        published_at=paris_datetime(item.get("published_at")),
        owner_type="pro" if item.get("company_name") else "private",
        owner_name=item.get("company_name"),
        images=[item["thumb_url"].replace("/small.", "/large.")] if item.get("thumb_url") else [],
        extra={
            "listing_kind": lt or item.get("listing_type_string"), "lodging_type": lodging,
            "featured": "rent_html" in item and "cost_total_rent" not in item,
            "lodging_size": item.get("lodging_size_string"),
            "washing_machine": item.get("washing_machine"),
            "url_token": item.get("url_token"),
        },
        raw=item,
    )


class LaCarteDesColocsConnector(Connector):
    name = "lacartedescolocs"
    label = "La Carte des Colocs"
    homepage = BASE
    login_url = f"{BASE}/users/sign_in"
    capabilities = frozenset({DISCOVER, DETAILS, APPLY, LOGIN})
    default_interval = 120
    notes = "Internal JSON endpoint (CSRF). Their own alerts are slow; polling is much faster."

    def matches_url(self, url: str) -> bool:
        return "lacartedescolocs" in url

    def city_path(self, query: SearchQuery) -> str:
        if query.override.get("path"):
            return query.override["path"]
        if query.override.get("url"):
            return re.sub(r"^https?://[^/]+", "", query.override["url"])
        path = CITY_PATHS.get(query.city.lower())
        if not path:
            raise ConnectorError(
                f"La Carte des Colocs: unknown city {query.city!r}; paste the city page URL in the override",
                "unsupported",
            )
        return path

    def city_paths(self, query: SearchQuery) -> list[str]:
        if query.override.get("path") or query.override.get("url") or not query.communes:
            return [self.city_path(query)]
        paths = []
        if any(pc.startswith("75") for pc in query.postal_codes) or query.city.lower() == "paris" and not query.communes:
            paths.append(CITY_PATHS["paris"])
        for c in query.communes[:8]:
            paths.append(f"/colocations/fr/ile-de-france/{slugify(c.get('name', ''))}")
        return paths

    async def discover(self, query: SearchQuery) -> list[ListingData]:
        out: dict[str, ListingData] = {}
        for path in self.city_paths(query):
            try:
                for item in await self._discover_path(path, query):
                    out[item.source_id] = item
            except ConnectorError as exc:
                if exc.kind != "notfound":
                    raise
                log.info("La Carte des Colocs has no page %s", path)
        return list(out.values())

    async def _discover_path(self, path: str, query: SearchQuery) -> list[ListingData]:
        try:
            async with self.http_client() as client:
                return await self._read_path(client, path, query)
        except ConnectorError as exc:
            if exc.kind != "blocked":
                raise
            # Cloudflare blocks some TLS stacks (e.g. Python on Linux servers): retry as real Chrome
            from curl_cffi.requests import AsyncSession

            async with AsyncSession(impersonate="chrome", timeout=get_settings().http_timeout,
                                    headers={"Accept-Language": "fr-FR,fr;q=0.9"}) as client:
                return await self._read_path(client, path, query)

    async def _read_path(self, client: Any, path: str, query: SearchQuery) -> list[ListingData]:
        """One city: its page once, then batches of 30, newest first, while they are mostly new."""
        csrf, viewport = await self._open_city(client, path)
        out: list[ListingData] = []
        seen, returned = set(query.known), set()
        offset = 0
        for batch in range(MAX_BATCHES):
            if batch:
                await asyncio.sleep(random.uniform(1.5, 3.0))
            try:
                body = await self._list_results(client, path, csrf, viewport, query, offset)
            except Exception as exc:  # noqa: BLE001
                if not out:
                    raise
                log.warning("La Carte des Colocs %s: batch %d failed (%s), keeping %d", path, batch + 1, exc, len(out))
                query.incomplete = True  # not caught up: the next crawl reads back further
                break
            try:
                results = json.loads(body["results"])
                featured = json.loads(body.get("featured") or "[]") if batch == 0 else []
            except (KeyError, TypeError, json.JSONDecodeError) as exc:
                self.snapshot("list_results_bad", body)
                raise ConnectorError(f"unexpected schema: {exc}", "schema") from exc
            if batch == 0:
                self.snapshot("list_results", body)
            items = [parse_result(i) for i in results + featured if i.get("relative_url") and i.get("id") is not None]
            listed = [parse_result(i) for i in results if i.get("relative_url") and i.get("id") is not None]
            # newest first by publication: read back to the last complete crawl
            done = older_than([i.published_at for i in listed], query.since) if query.since \
                else not mostly_new(listed, seen)
            out.extend(i for i in items if i.source_id not in returned)
            returned.update(i.source_id for i in items)
            seen.update(returned)
            offset += len(results)
            total = body.get("results_count")
            if not results or done or (isinstance(total, int) and offset >= total):
                break
            log.info("La Carte des Colocs %s: batch %d is newer than the last crawl, reading from %d", path, batch + 1, offset)
        return out

    async def _open_city(self, client: Any, path: str) -> tuple[str, dict]:
        """The city page: its CSRF token and the map viewport the search runs on."""
        r = await client.get(BASE + path)
        if r.status_code in (403, 429):
            raise ConnectorError(f"HTTP {r.status_code}", "blocked")
        if r.status_code == 404:
            raise ConnectorError(f"no page {path}", "notfound")
        r.raise_for_status()
        page = r.text
        csrf = re.search(r'name="csrf-token" content="([^"]+)"', page)
        vp = re.search(r'data-viewport-json="([^"]+)"', page)
        if not csrf or not vp:
            self.snapshot("city_page", page)
            raise ConnectorError("csrf token or viewport not found (layout changed)", "schema")
        return csrf.group(1), json.loads(html_lib.unescape(vp.group(1)))

    async def _list_results(self, client: Any, path: str, csrf: str, viewport: dict, query: SearchQuery,
                            offset: int) -> dict:
        """One batch of the JSON search. `client`: httpx or curl_cffi session."""
        filters = {"sortBy": SORT, **(query.override.get("filters") or {}), "offset": offset}
        r = await client.post(
            f"{BASE}/listing_search/list_results",
            json={"listing_search": {"viewport": viewport, "filters": filters}},
            headers={
                "Accept": "application/json", "X-Requested-With": "XMLHttpRequest",
                "X-CSRF-Token": csrf, "Referer": BASE + path,
            },
        )
        if r.status_code in (403, 422, 429):
            raise ConnectorError(f"list_results HTTP {r.status_code}", "blocked")
        r.raise_for_status()
        return r.json()

    async def fetch_details(self, url: str) -> ListingData | None:
        """Minimal parse of a listing page (used for e-mail alerts / manual imports)."""
        m = re.search(r"/a/([a-z0-9]+)", url)
        if not m:
            return None
        async with self.http_client() as client:
            r = await client.get(url)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            page = r.text
        self.snapshot("detail", page)

        def meta(prop: str) -> str:
            mm = re.search(rf'<meta[^>]+(?:property|name)="{prop}"[^>]+content="([^"]*)"', page)
            return clean_text(mm.group(1)) if mm else ""

        title = meta("og:title") or "Colocation"
        desc = meta("og:description") or meta("description")
        price = re.search(r"(\d[\d\s]{1,5})\s*€\s*(?:/|par)\s*mois", html_lib.unescape(page))
        return ListingData(
            source="lacartedescolocs", source_id=f"t:{m.group(1)}", url=url, title=title,
            description=desc, listing_type="coloc",
            price=float(price.group(1).replace(" ", "")) if price else None,
            postal_code=find_postal_code(title, desc),
            images=[meta("og:image")] if meta("og:image") else [],
        )
