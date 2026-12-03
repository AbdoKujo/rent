"""PAP (particulier à particulier) — server-rendered HTML, parsed with BeautifulSoup.

Search URL pattern (verified 21/11, built by PAP's own search form):
  https://www.pap.fr/annonce/locations-appartement-paris-75-g439g43269g43335-jusqu-a-1050-euros
  (Paris g439, Clichy g43269, Saint-Ouen-sur-Seine g43335; page 2 = the same URL + "-2")
One type per URL. "appartement" holds studios, flats and flat-shares ("colocation-..." cards). Without a type,
PAP mixes in parkings and offices: 26 of the first 30 cards under 945 € (21/11), so rooms were never seen.
Paste any PAP search URL in the profile override to use your own filters.
PAP also sends e-mail alerts: the IMAP ingester feeds those URLs to fetch_details().
"""

from __future__ import annotations

import asyncio
import html as html_lib
import json
import logging
import random
import re
import unicodedata
from pathlib import Path
from urllib.parse import quote

from bs4 import BeautifulSoup

from ..config import get_settings
from .base import (
    APPLY, BROWSERS, DETAILS, DISCOVER, LOGIN, Connector, ConnectorError,
    ListingData, SearchQuery, is_challenge,
)
from .parsing import clean_text, find_postal_code, furnished_from_text, parse_fr_date, parse_int, parse_number, paris_datetime

log = logging.getLogger(__name__)

BASE = "https://www.pap.fr"
ID_RE = re.compile(r"-r(\d{6,})")
NOT_HOUSING = ("garage", "parking", "bureau", "local", "terrain", "boutique", "commerce", "cave", "entrepot")
PARIS = (439, "paris-75")
# PAP's order, measured on 23/11 over the whole list (399 listings): by (re)publication DAY only. Most listings are
# re-dated every day ("Publié le 23 novembre" from page 1 to page 9, listings first seen weeks ago included), and
# inside a day the order is not by time: that day's new listings sat on pages 8-11 while page 1 kept the same
# re-dated ones. The cards show no date and the search has no date filter, so no page tells where "new" ends:
# rent reads the WHOLE list every time (22/11 → 23/11 it stopped at page 1 when page 1 looked like last time, and
# missed 47 listings). PAP also shows 25 pages at most (page 26 = page 1 again) and repeats promoted cards on every
# page: 25 pages held 303 different listings of 399. So a list longer than BAND_MAX is cut in price bands, each read
# whole ("…-jusqu-a-1000-euros" + "…-entre-1001-et-2835-euros" = PAP's 399 exactly, measured).
MAX_PAGES = 25  # PAP's own limit
BAND_MAX = 200  # listings per list: 25 pages hold ~300 different ones, keep a margin
MIN_BAND = 100  # euros: a band is never cut narrower than this
PAGE_PAUSE = (2.0, 4.0)  # seconds between two pages, like a person paging through


def listing_type_from_slug(href: str, rooms: int | None) -> str:
    slug = href.rsplit("/", 1)[-1]
    if slug.startswith("colocation"):
        return "coloc"
    if slug.startswith("chambre"):
        return "room"
    if slug.startswith("maison"):
        return "house"
    if slug.startswith("divers"):  # "Propositions diverses": mostly cellars and storage boxes
        return "other"
    if slug.startswith("studio") or rooms == 1:
        return "studio"
    return "apartment"


def _tags(values: list[str]) -> dict:
    out: dict = {}
    for v in values:
        t = clean_text(v).lower()
        if "pièce" in t or "piece" in t:
            out["rooms"] = parse_int(t)
        elif "chambre" in t:
            out["bedrooms"] = parse_int(t)
        elif "m²" in t or "m2" in t:
            out["surface"] = parse_number(t)
    return out


def parse_search(html: str) -> list[ListingData]:
    soup = BeautifulSoup(html, "lxml")
    out: list[ListingData] = []
    seen: set[str] = set()
    for card in soup.select(".search-list-item-alt"):
        link = card.select_one("a.item-title") or card.select_one("a[href^='/annonces/']")
        if not link or not link.get("href"):
            continue
        href = link["href"]
        m = ID_RE.search(href)
        if not m or m.group(1) in seen:
            continue
        slug = href.rsplit("/", 1)[-1]
        if any(slug.startswith(x) for x in NOT_HOUSING):
            continue
        seen.add(m.group(1))
        price_el = card.select_one(".item-price")
        loc_el = link.select_one(".h1")
        tags = _tags([li.get_text(" ") for li in card.select(".item-tags li")])
        desc_el = card.select_one(".item-description")
        img = card.select_one("img")
        location = clean_text(loc_el.get_text(" ")) if loc_el else ""
        description = clean_text(desc_el.get_text(" ")) if desc_el else ""
        out.append(ListingData(
            source="pap",
            source_id=m.group(1),
            url=BASE + href,
            title=f"{slug.split('-')[0].capitalize()} {location}".strip(),
            description=description,
            listing_type=listing_type_from_slug(href, tags.get("rooms")),
            price=parse_number(price_el.get_text(" ")) if price_el else None,
            surface=tags.get("surface"),
            rooms=tags.get("rooms"),
            bedrooms=tags.get("bedrooms"),
            furnished=furnished_from_text(description),
            city=re.sub(r"\s*\(.*", "", location) or None,
            postal_code=find_postal_code(location, href),
            address=location or None,
            owner_type="private",
            images=[img["src"]] if img and img.get("src", "").startswith("http") else [],
            raw={"href": href, "location": location},
        ))
    return out


def parse_detail(html: str, url: str) -> ListingData | None:
    soup = BeautifulSoup(html, "lxml")
    m = ID_RE.search(url)
    h1 = soup.select_one("h1.item-title")
    if not m or not h1:
        return None
    price_el = h1.select_one(".item-price")
    price = parse_number(price_el.get_text(" ")) if price_el else None
    if price_el:
        price_el.extract()
    title = clean_text(h1.get_text(" "))
    product: dict = {}
    for script in soup.select("script[type='application/ld+json']"):
        try:
            data = json.loads(script.string or "")
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and data.get("@type") == "Product":
            product = data
    desc_block = soup.select_one(".item-description")
    loc_el = desc_block.select_one("h2") if desc_block else None
    location = clean_text(loc_el.get_text(" ")) if loc_el else ""
    tags = _tags([li.get_text(" ") for li in (desc_block.select(".item-tags li") if desc_block else [])])
    description = clean_text(product.get("description") or "")
    if not description and desc_block:
        p = desc_block.select_one(".margin-bottom-30 p")
        description = clean_text(p.get_text("\n")) if p else ""
    date_el = soup.select_one(".item-date")
    published = None
    if date_el:
        dm = re.search(r"Publi[ée] le (.+)$", clean_text(date_el.get_text(" ")))
        if dm:
            published = paris_datetime(str(parse_fr_date(dm.group(1)) or ""))
    images = product.get("image") or []
    if isinstance(images, str):
        images = [images]
    href = url.replace(BASE, "")
    return ListingData(
        source="pap",
        source_id=m.group(1),
        url=url,
        title=clean_text(product.get("name")) or title,
        description=description,
        listing_type=listing_type_from_slug(href, tags.get("rooms")),
        price=price,
        surface=tags.get("surface"),
        rooms=tags.get("rooms"),
        bedrooms=tags.get("bedrooms"),
        furnished=furnished_from_text(title) if furnished_from_text(title) is not None else furnished_from_text(description),
        city=re.sub(r"\s*\(.*", "", location) or None,
        postal_code=find_postal_code(location, title, url),
        address=location or None,
        published_at=published,
        owner_type="private",
        images=images[:10],
        raw={"title": title, "product": product},
    )


def total_of(text: str) -> int | None:
    """How many listings the search holds (the page says "200 annonces" at most; its data says the truth)."""
    m = re.search(r'data-infinite-scroll="([^"]+)"', text)
    if not m:
        return None
    try:
        return int(json.loads(html_lib.unescape(m.group(1)))["piano"]["annonces_total"])
    except (ValueError, KeyError, TypeError):
        return None


def _name_key(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", plain)


def pick_place(found: list[dict], commune: dict) -> dict | None:
    """PAP's place for a commune: same name, and one of its postcodes ("Clichy (92110)", not "Clichy-sous-Bois")."""
    want = _name_key(commune.get("name", ""))
    codes = set(commune.get("postal_codes") or [])
    for f in found:
        m = re.match(r"^(.*?)\s*\((\d{5})\)\s*$", f.get("name") or "")
        if m and _name_key(m.group(1)) == want and (not codes or m.group(2) in codes):
            return f
    return None


def _slug(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")


def _blocked(status: int, text: str) -> ConnectorError:
    """Say what really happened: a challenge page that no fingerprint passed, or a plain refusal."""
    if is_challenge(status, text):
        return ConnectorError(f"PAP: Cloudflare challenge page (HTTP {status}) for all {len(BROWSERS)} browser fingerprints", "blocked")
    return ConnectorError(f"PAP HTTP {status}", "blocked")


class PapConnector(Connector):
    name = "pap"
    label = "PAP"
    homepage = BASE
    login_url = f"{BASE}/connexion"
    capabilities = frozenset({DISCOVER, DETAILS, APPLY, LOGIN})
    default_interval = 180
    notes = "HTML scraping of search pages + e-mail alerts. Private landlords only (no agency fees)."

    def __init__(self) -> None:
        self._places: dict[str, dict | None] | None = None  # commune code -> PAP place, or None when PAP has none

    def matches_url(self, url: str) -> bool:
        return "pap.fr" in url

    @staticmethod
    def build_url(query: SearchQuery, places: list[tuple[int, str]] | None = None,
                  band: tuple[int, int] | None = None) -> str:
        """`places`: PAP (id, slug) pairs, the first one names the URL: paris-75-g439g43269g43335. `band`: a price
        range (lo, hi) in euros, both included; lo = 0 is "up to hi"."""
        if query.override.get("url"):
            return query.override["url"]
        places = places or [PARIS]
        geo = f"{places[0][1]}-" + "".join(f"g{pid}" for pid, _ in places)
        url = f"{BASE}/annonce/locations-appartement-{geo}"
        lo, hi = band or (0, int(query.max_rent) if query.max_rent else 0)
        if lo and hi:
            url += f"-entre-{lo}-et-{hi}-euros"
        elif hi:
            url += f"-jusqu-a-{hi}-euros"
        return url

    @staticmethod
    def split_band(band: tuple[int, int]) -> list[tuple[int, int]] | None:
        """Two halves of a price band (cut on a round 50 €), or None when it is already too narrow to cut."""
        lo, hi = band
        if hi - lo < 2 * MIN_BAND:
            return None
        mid = int(round((lo + hi) / 2 / 50.0) * 50)
        return [(lo, mid), (mid + 1, hi)]

    # ------------------------------------------------------------------ places (Paris + the communes of the searches)
    def _cache_file(self) -> Path:
        return get_settings().data_dir / "geo" / "pap_places.json"

    def _load_places(self) -> dict[str, dict | None]:
        if self._places is None:
            try:
                self._places = json.loads(self._cache_file().read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self._places = {}
        return self._places

    def _save_places(self) -> None:
        try:
            path = self._cache_file()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(self._places, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError as exc:
            log.warning("PAP: could not save the place ids: %s", exc)

    async def place_of(self, commune: dict) -> dict | None:
        """PAP's own id for a commune, from its search box (/json/ac-geo), asked once and kept on disk."""
        cache = self._load_places()
        code = commune.get("code") or commune.get("name") or ""
        if code in cache:
            return cache[code]
        status, text, _ = await self.browser_get(f"{BASE}/json/ac-geo?q={quote(commune.get('name', ''))}")
        if status != 200:  # not cached: asked again next time
            raise ConnectorError(f"PAP place lookup HTTP {status}", "blocked" if status in (403, 429, 503) else "network")
        try:
            found = json.loads(text)
        except ValueError as exc:
            raise ConnectorError("PAP place lookup: not JSON (challenge page?)", "blocked") from exc
        hit = pick_place(found if isinstance(found, list) else [], commune)
        name = (hit or {}).get("name") or ""
        cache[code] = {"id": int(hit["id"]), "slug": _slug(name)} if hit else None
        if not hit:
            log.warning("PAP has no place named like %s %s", commune.get("name"), commune.get("postal_codes"))
        self._save_places()
        return cache[code]

    async def places_for(self, query: SearchQuery) -> list[tuple[int, str]]:
        paris = any(pc.startswith("75") for pc in query.postal_codes) or (not query.communes and query.city.lower() == "paris")
        places = [PARIS] if paris else []
        failed: ConnectorError | None = None
        for commune in query.communes:
            asked = (commune.get("code") or commune.get("name") or "") not in self._load_places()
            try:
                place = await self.place_of(commune)
            except ConnectorError as exc:  # this run without that commune; asked again next run
                log.warning("PAP: no place id for %s yet (%s)", commune.get("name"), exc)
                failed = exc
                continue
            finally:
                if asked:
                    await asyncio.sleep(random.uniform(1.0, 2.0))
            if place and place["id"] not in {p for p, _ in places}:
                places.append((place["id"], place["slug"]))
        if not places:
            raise failed or ConnectorError(
                f"PAP: no place for {query.city!r}; paste a PAP search URL in the profile override", "unsupported"
            )
        return sorted(places)  # PAP's own order (smallest id first): no redirect on every page

    async def discover(self, query: SearchQuery) -> list[ListingData]:
        """Every listing of the search: each list read to its last page, a list too long for PAP's 25 pages cut in
        price bands (see MAX_PAGES). Known listings are returned too: their price may have changed."""
        own = bool(query.override.get("url"))
        places = None if own else await self.places_for(query)
        bands: list[tuple[int, int] | None] = [(0, int(query.max_rent))] if query.max_rent and not own else [None]
        out: dict[str, ListingData] = {}
        first = True
        while bands:
            band = bands.pop(0)
            if not first:
                await asyncio.sleep(random.uniform(*PAGE_PAUSE))
            first = False
            halves = self.split_band(band) if band else None
            items, total = await self._read_list(self.build_url(query, places, band), query, may_split=halves is not None)
            if halves and total is not None and total > BAND_MAX:  # only page 1 was read: read each half whole instead
                log.info("PAP: %s € holds %d listings, more than 25 pages show: reading %s", band, total, halves)
                bands[:0] = halves
                continue
            for item in items:
                out.setdefault(item.source_id, item)
            if query.incomplete:
                break
        return list(out.values())

    async def _read_list(self, url: str, query: SearchQuery, may_split: bool) -> tuple[list[ListingData], int | None]:
        """One PAP list down to its last page. Returns (listings, PAP's total). With `may_split`, a list longer than
        BAND_MAX stops after page 1: the caller cuts it in two."""
        out: list[ListingData] = []
        returned: set[str] = set()
        total: int | None = None
        # PAP's Cloudflare refuses Python TLS fingerprints -> curl_cffi (browser fingerprints, see browser_get)
        for page in range(1, MAX_PAGES + 1):
            page_url = url if page == 1 else f"{url}-{page}"
            if page > 1:
                await asyncio.sleep(random.uniform(*PAGE_PAUSE))
            try:
                status, text, final = await self.browser_get(page_url)
            except Exception:
                if not out:
                    raise
                status, text, final = 0, "", page_url
            if status in (0, 403, 429, 503):
                if out:  # keep what was read, but this crawl is not complete: the next one reads it all again
                    log.warning("PAP: page %d failed (HTTP %s), keeping the %d listings already read", page, status, len(out))
                    query.incomplete = True
                    break
                raise _blocked(status, text)
            if status == 404 and page > 1:
                break
            if status != 200:
                raise ConnectorError(f"PAP HTTP {status}", "network")
            if page > 1 and not re.search(rf"-{page}/?(?:[?#].*)?$", final):
                break  # past the last page PAP sends back to page 1
            if page == 1:
                self.snapshot("search", text)
            items = parse_search(text)
            if page == 1 and not items and "search-list-item" not in text:
                raise ConnectorError("PAP: no listing cards found (layout changed or challenge page)", "schema")
            if page == 1:
                total = total_of(text)
                if may_split and total is not None and total > BAND_MAX:
                    return items, total
            fresh = [i for i in items if i.source_id not in returned]
            if not fresh:
                break  # nothing this crawl has not read already: the end of the list
            out.extend(fresh)
            returned.update(i.source_id for i in fresh)
            if total is not None and len(returned) >= total:
                break
        else:
            if total is not None and len(returned) < total:
                log.warning("PAP: %d of %d listings within %d pages, the rest is out of reach: %s", len(returned), total, MAX_PAGES, url)
        return out, total

    async def fetch_details(self, url: str) -> ListingData | None:
        status, text, final_url = await self.browser_get(url)
        if status in (403, 429, 503):
            raise _blocked(status, text)
        if status == 404:
            return None
        if status != 200:
            raise ConnectorError(f"PAP HTTP {status}", "network")
        self.snapshot("detail", text)
        return parse_detail(text, final_url)
