"""Lokaviz — the Crous' listings from private landlords (www.lokaviz.fr).

The site sits behind Anubis (a proof-of-work anti-bot page that also rejects
"HeadlessChrome"). Strategy: solve it once with Playwright using a normal UA,
then reuse the auth cookie with plain httpx until it expires.
Contacting a landlord needs your MSE (messervices.etudiant.gouv.fr) login.
"""

from __future__ import annotations

import logging
import re
from urllib.parse import quote

from bs4 import BeautifulSoup

from ..config import get_settings
from ..security import decrypt_json, encrypt_json
from .base import (
    APPLY, DETAILS, DISCOVER, LOGIN, Connector, ConnectorError,
    ListingData, SearchQuery,
)
from .parsing import clean_text, find_postal_code, furnished_from_text, paris_datetime, parse_fr_date, parse_number

log = logging.getLogger(__name__)

BASE = "https://www.lokaviz.fr"
# commune ids come from Lokaviz's own home page links
COMMUNES = {"paris": ("18181", "Paris (75)"), "creteil": ("18992", "Créteil (94)"), "versailles": ("19301", "Versailles (78)")}


def _type(label: str) -> str:
    t = label.lower()
    if "coloc" in t:
        return "coloc"
    if "chambre" in t:
        return "room"
    if "studio" in t or re.search(r"\bt1", t):
        return "studio"
    if "maison" in t:
        return "house"
    return "apartment"


def parse_search(html: str) -> list[ListingData]:
    soup = BeautifulSoup(html, "lxml")
    out: list[ListingData] = []
    seen: set[str] = set()
    for a in soup.select("a[href*='logement_id:']"):
        m = re.search(r"logement_id:(\d+)", a["href"])
        if not m or m.group(1) in seen:
            continue
        li = a.find_parent("li")
        content = li.select_one(".liste_annonces_content") if li is not None else None
        if content is None:  # links in side boxes / carousels, not result cards
            continue
        seen.add(m.group(1))
        type_label = clean_text((content.select_one(".type .surface") or a).get_text(" "))
        surface = parse_number((content.select_one(".superficie") or {}).get_text(" ") if content.select_one(".superficie") else None)
        left = content.select_one(".left")
        paragraphs = left.find_all("p", recursive=False) if left else []
        features = ""
        for p in paragraphs:
            if not p.get("class"):
                features = clean_text(p.get_text(" "))
                break
        addresses = [clean_text(p.get_text("\n")) for p in content.select("p.adresse") if clean_text(p.get_text(" "))]
        address = addresses[0] if addresses else ""
        avail_el = left.select_one("p.date") if left else None
        avail_text = clean_text(avail_el.get_text(" ")) if avail_el else ""
        dates = re.findall(r"\d{2}/\d{2}/\d{4}", avail_text)
        rent_el = content.select_one(".loyer")
        charges_el = content.select_one(".charges")
        indicator = content.select_one("#curseur_prix img[src*='actif']")
        ref_el = li.select_one(".visu_photo .ref")
        pub_el = li.select_one(".visu_photo .date strong")
        img = li.select_one("td.photos img")
        price_ratio = None
        if indicator is not None:
            pr = re.search(r"(\d+\.\d+)", indicator.get("alt", ""))
            price_ratio = float(pr.group(1)) if pr else None
        href = a["href"].split("?")[0]
        out.append(ListingData(
            source="lokaviz",
            source_id=m.group(1),
            url=BASE + href,
            title=f"{type_label} {int(surface) if surface else ''} m² — {address.splitlines()[-1] if address else ''}".replace("  ", " ").strip(" —"),
            description=features,
            listing_type=_type(type_label),
            price=parse_number(rent_el.get_text(" ")) if rent_el else None,
            charges=parse_number(charges_el.get_text(" ")) if charges_el else None,
            charges_included=True,
            surface=surface,
            furnished=furnished_from_text(features),
            city="Paris" if "paris" in address.lower() else None,
            postal_code=find_postal_code(address),
            address=address.replace("\n", ", ") or None,
            available_from=parse_fr_date(dates[0]) if dates else None,
            available_to=parse_fr_date(dates[1]) if len(dates) > 1 else None,
            published_at=paris_datetime(str(parse_fr_date(pub_el.get_text(" "))) if pub_el else None),
            owner_type="private",
            images=[BASE + img["src"].split("?")[0].replace("/169_113/", "/")] if img and img.get("src") else [],
            extra={
                "reference": clean_text(ref_el.get_text(" ")).replace("Ref.", "").strip() if ref_el else None,
                "type_label": type_label,
                # Lokaviz's own price indicator: ratio to the sector's average €/m²
                "price_vs_sector_avg": price_ratio,
                "price_indicator": indicator.get("title") if indicator is not None else None,
            },
            raw={"href": a["href"]},
        ))
    return out


class LokavizConnector(Connector):
    name = "lokaviz"
    label = "Lokaviz (Crous, particuliers)"
    homepage = BASE
    login_url = f"{BASE}/mse/discovery/connect?redirect=/"
    capabilities = frozenset({DISCOVER, DETAILS, APPLY, LOGIN})
    default_interval = 300
    notes = "Behind Anubis: a headless browser solves it once, then plain HTTP reuses the cookie."

    def __init__(self) -> None:
        self._cookie_file = get_settings().data_dir / "lokaviz_cookies.enc"
        self._cookies: dict[str, str] = {}
        if self._cookie_file.exists():
            self._cookies = decrypt_json(self._cookie_file.read_text(), {}) or {}

    def matches_url(self, url: str) -> bool:
        return "lokaviz.fr" in url

    def build_url(self, query: SearchQuery) -> str:
        if query.override.get("url"):
            return query.override["url"]
        commune = COMMUNES.get(query.city.lower())
        if not commune:
            raise ConnectorError(
                f"Lokaviz: unknown commune {query.city!r}; paste a Lokaviz search URL in the override", "unsupported"
            )
        cid, label = commune
        return (
            f"{BASE}/rechercher-un-logement/fiche-logement/affichage:liste/order:parution%20desc"
            f"?bcomm=1&commune_id={cid}&comm={quote(label)}"
        )

    @staticmethod
    def _is_challenge(text: str) -> bool:
        head = text[:4000].lower()
        return "anubis" in head and ("not a bot" in head or "pas un robot" in head or "oh non" in head or "anubis_challenge" in head)

    async def _get(self, url: str) -> str:
        from .browser import pass_anubis

        for attempt in range(2):
            async with self.http_client(cookies=self._cookies) as client:
                r = await client.get(url)
            if r.status_code == 200 and not self._is_challenge(r.text):
                return r.text
            if attempt == 0:
                log.info("lokaviz: solving Anubis challenge with Playwright")
                try:
                    self._cookies = await pass_anubis(BASE + "/")
                except Exception as exc:
                    raise ConnectorError(f"Anubis challenge failed: {exc}", "blocked") from exc
                self._cookie_file.write_text(encrypt_json(self._cookies))
        raise ConnectorError(f"Lokaviz still blocked (HTTP {r.status_code})", "blocked")

    async def discover(self, query: SearchQuery) -> list[ListingData]:
        html = await self._get(self.build_url(query))
        self.snapshot("search", html)
        items = parse_search(html)
        if not items and "liste_annonces" not in html and "aucun" not in html.lower():
            raise ConnectorError("Lokaviz: no listing found in page (layout changed?)", "schema")
        return items

    async def fetch_details(self, url: str) -> ListingData | None:
        m = re.search(r"logement_id:(\d+)", url)
        if not m:
            return None
        html = await self._get(url)
        self.snapshot("detail", html)
        soup = BeautifulSoup(html, "lxml")
        title = clean_text((soup.select_one("h1") or soup.title).get_text(" ")) if (soup.select_one("h1") or soup.title) else "Lokaviz"
        body = clean_text(soup.get_text(" "))
        rent = re.search(r"Loyer\s*:?\s*(\d[\d\s]*)\s*€", body)
        return ListingData(
            source="lokaviz", source_id=m.group(1), url=url.split("?")[0], title=title,
            description=body[:3000], listing_type=_type(title),
            price=parse_number(rent.group(1)) if rent else None,
            postal_code=find_postal_code(title, body), furnished=furnished_from_text(title),
            owner_type="private",
        )
