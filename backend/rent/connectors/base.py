"""Connector interface. One subclass per platform.

A connector declares what it can do (`capabilities`) so the dashboard can show it
and the applier can refuse to auto-apply on platforms that can't.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
from abc import ABC
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, ClassVar

import httpx

from ..config import get_settings

# capability names
DISCOVER = "discover"  # list new listings for a search
DETAILS = "details"  # fetch one listing from its URL (manual import / email alerts)
APPLY = "apply"  # the browser extension can send an application / message / booking here
LOGIN = "login"  # supports connecting an account


log = logging.getLogger(__name__)

# fingerprints for `browser_get`, in the order they are tried (the least challenged first)
BROWSERS = ("firefox", "safari", "chrome")


def is_challenge(status: int, text: str) -> bool:
    """An anti-bot challenge page (Cloudflare "Just a moment..."), not the page that was asked and not a real rate limit."""
    return status in (403, 429, 503) and ("Just a moment" in text[:3000] or "challenge-platform" in text)


class ConnectorError(Exception):
    """kind: network | offline | blocked | schema | auth | unsupported"""

    def __init__(self, message: str, kind: str = "network"):
        super().__init__(message)
        self.kind = kind


# what a failed name lookup / missing route says, in curl, httpx and Windows / Linux words
OFFLINE_HINTS = (
    "could not resolve host", "resolving timed out", "getaddrinfo failed", "errno 11001", "errno 11004",
    "name or service not known", "temporary failure in name resolution", "nodename nor servname",
    "network is unreachable", "no route to host",
)


def is_offline(exc: BaseException | None) -> bool:
    """This computer has no internet (the site's name can't even be looked up): it says nothing about the
    platform. Measured 19-21/11: every red source after the PC woke up or the Wi-Fi dropped was this."""
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if isinstance(exc, ConnectorError) and exc.kind == "offline":
            return True
        if any(h in str(exc).lower() for h in OFFLINE_HINTS):
            return True
        exc = exc.__cause__ or exc.__context__
    return False


def mostly_new(items: list[ListingData], known: set[str] | frozenset[str]) -> bool:
    """Half the page or more is listings rent has never stored. Only a fallback for the very first crawl of a
    list: republished old listings ("remontées") are known but fill the top pages, so on its own this rule
    stopped at page 1 while new listings sat on page 4 (PAP, 22/11). See `older_than` and `reached_previous`."""
    if not items:
        return False
    return 2 * sum(1 for i in items if i.source_id not in known) >= len(items)


def older_than(dates: list[datetime | None], since: datetime | None) -> bool:
    """A list sorted newest first by the platform's own date (Leboncoin's bump date, La Carte des Colocs'
    publication): this page already goes back before `since`, so the rest was there at the last crawl."""
    known = [d for d in dates if d is not None]
    return bool(since is not None and known and min(known) < since)


def reached_previous(ids: list[str], previous: list[str], run: int = 3) -> bool:
    """A list sorted by (re)publication whose cards show no date (PAP): True once this page holds `run` listings
    that were also next to each other, in the same order, in the previous crawl's list. New and republished
    listings only ever arrive at the top, so everything below that point was there, and read, last time.
    Cards that repeat on every page (promoted) and gaps of a listing or two (rented meanwhile) are tolerated."""
    counts: dict[str, int] = {}
    for sid in previous:
        counts[sid] = counts.get(sid, 0) + 1
    pos = {sid: i for i, sid in enumerate(previous) if counts[sid] == 1}
    chain, last = 0, None
    for sid in ids:
        p = pos.get(sid)
        if p is None:
            continue  # new, or promoted: says nothing about where we are
        chain = chain + 1 if last is not None and 0 < p - last <= 3 else 1
        last = p
        if chain >= run:
            return True
    return False


@dataclass
class ListingData:
    """Normalised listing as produced by connectors (before it hits the DB)."""

    source: str
    source_id: str
    url: str
    title: str = ""
    description: str = ""
    listing_type: str = "apartment"  # apartment|studio|house|room|coloc|sublet|residence
    price: float | None = None  # monthly total incl. charges when known
    charges: float | None = None
    charges_included: bool | None = None
    deposit: float | None = None
    agency_fees: float | None = None
    surface: float | None = None
    rooms: int | None = None
    bedrooms: int | None = None
    furnished: bool | None = None
    housemates: int | None = None
    city: str | None = None
    postal_code: str | None = None
    address: str | None = None
    lat: float | None = None
    lon: float | None = None
    available_from: date | None = None
    available_to: date | None = None
    published_at: datetime | None = None
    owner_type: str | None = None
    owner_name: str | None = None
    phone: str | None = None
    images: list[str] = field(default_factory=list)
    dpe: str | None = None
    building_year: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)
    raw: Any = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SearchQuery:
    """What a connector should search for, derived from a SearchProfile."""

    profile_ids: list[int]
    kind: str = "solo_apartment"
    city: str = "Paris"
    postal_codes: list[str] = field(default_factory=list)
    communes: list[dict[str, Any]] = field(default_factory=list)  # [{"code","name","postal_codes","center"}]
    zones: list[dict[str, Any]] = field(default_factory=list)  # [{"name","ring"}]
    bbox: dict[str, float] | None = None
    max_rent: int | None = None
    min_surface: float | None = None
    override: dict[str, Any] = field(default_factory=dict)  # per-source custom params / URL
    # ids of this platform's listings rent already stored (first crawl of a list only, see `mostly_new`)
    known: frozenset[str] = field(default_factory=frozenset)
    # read back to here: the start of the last crawl that was complete, minus a margin (None = never)
    since: datetime | None = None
    # set by a connector that kept what it had read when a deeper page failed: the crawl is not caught up
    incomplete: bool = False

    def key(self) -> str:
        """Profiles with an identical query share one HTTP call."""
        data = {
            "kind": self.kind, "city": self.city, "postal_codes": sorted(self.postal_codes),
            "communes": sorted(c.get("code", "") for c in self.communes), "zones": len(self.zones),
            "bbox": self.bbox, "max_rent": self.max_rent, "min_surface": self.min_surface,
            "override": self.override,
        }
        return hashlib.sha1(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()[:16]


class Connector(ABC):
    name: ClassVar[str]
    label: ClassVar[str]
    homepage: ClassVar[str]
    login_url: ClassVar[str | None] = None
    capabilities: ClassVar[frozenset[str]] = frozenset({DISCOVER})
    default_interval: ClassVar[int] = 300  # seconds
    notes: ClassVar[str] = ""

    # --- to implement -------------------------------------------------------
    async def discover(self, query: SearchQuery) -> list[ListingData]:
        raise ConnectorError(f"{self.name}: discover not supported", "unsupported")

    async def fetch_details(self, url: str) -> ListingData | None:
        raise ConnectorError(f"{self.name}: details not supported", "unsupported")

    def matches_url(self, url: str) -> bool:
        return False

    # --- helpers --------------------------------------------------------------
    def info(self) -> dict[str, Any]:
        return {
            "name": self.name, "label": self.label, "homepage": self.homepage,
            "capabilities": sorted(self.capabilities), "default_interval": self.default_interval,
            "login_url": self.login_url, "notes": self.notes,
        }

    @staticmethod
    def http_client(**kwargs: Any) -> httpx.AsyncClient:
        s = get_settings()
        headers = {
            "User-Agent": s.user_agent,
            "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
        }
        headers.update(kwargs.pop("headers", {}))
        return httpx.AsyncClient(
            headers=headers, timeout=s.http_timeout, follow_redirects=True, **kwargs
        )

    @staticmethod
    async def _browser_fetch(url: str, browser: str) -> tuple[int, str, str]:
        from curl_cffi.requests import AsyncSession

        s = get_settings()
        async with AsyncSession(impersonate=browser, timeout=s.http_timeout) as session:
            r = await session.get(url, headers={"Accept-Language": "fr-FR,fr;q=0.9"}, allow_redirects=True)
            return r.status_code, r.text, str(r.url)

    @classmethod
    async def browser_get(cls, url: str) -> tuple[int, str, str]:
        """GET with a real browser TLS fingerprint (curl_cffi): Python's own TLS stack is refused by Cloudflare.

        Cloudflare also answers a challenge page ("Just a moment...", sent as HTTP 429) to about one request in
        five, mostly to the Chrome fingerprint, whatever the pace. Measured on PAP: the same request with another
        browser's fingerprint passes at once. So a challenged request is tried again as another browser before
        it counts as blocked. Returns (status, text, final_url) of the last try."""
        out = (0, "", url)
        for i, browser in enumerate(BROWSERS):
            if i:
                await asyncio.sleep(random.uniform(1.5, 4.0))
            out = await cls._browser_fetch(url, browser)
            if not is_challenge(out[0], out[1]):
                return out
            log.info("%s: challenge page as %s (HTTP %s)", cls.name, browser, out[0])
        return out

    def snapshot(self, label: str, content: str | bytes | dict | list, ext: str | None = None) -> Path:
        """Save the raw response. These files are your parser test fixtures."""
        s = get_settings()
        now = datetime.now(timezone.utc)
        folder = s.snapshots_dir / self.name / now.strftime("%Y-%m-%d")
        folder.mkdir(parents=True, exist_ok=True)
        if isinstance(content, (dict, list)):
            content = json.dumps(content, ensure_ascii=False, indent=1)
            ext = ext or "json"
        path = folder / f"{now.strftime('%H%M%S_%f')}_{label}.{ext or 'html'}"
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        return path
