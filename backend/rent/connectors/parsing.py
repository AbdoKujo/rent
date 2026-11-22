"""Shared parsing helpers for French listings."""

from __future__ import annotations

import html
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

PARIS_TZ = ZoneInfo("Europe/Paris")

MONTHS_FR = {
    "janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
    "juillet": 7, "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11,
    "décembre": 12, "decembre": 12,
}


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    value = html.unescape(value).replace("\xa0", " ").replace(" ", " ")
    return re.sub(r"[ \t]+", " ", re.sub(r"\r\n?", "\n", value)).strip()


def strip_tags(value: str | None) -> str:
    if not value:
        return ""
    value = re.sub(r"<br\s*/?>|</p>", "\n", value, flags=re.I)
    return clean_text(re.sub(r"<[^>]+>", " ", value))


def parse_number(value: str | None) -> float | None:
    """'1 200,50 €' -> 1200.5 ; '13 m²' -> 13.0"""
    if value is None:
        return None
    text = clean_text(str(value))
    m = re.search(r"\d[\d\s.]*(?:,\d+)?", text)
    if not m:
        return None
    num = m.group(0).replace(" ", "")
    if "," in num:
        num = num.replace(".", "").replace(",", ".")
    elif num.count(".") > 1 or re.search(r"\.\d{3}$", num):
        num = num.replace(".", "")
    try:
        return float(num)
    except ValueError:
        return None


def parse_int(value: str | None) -> int | None:
    n = parse_number(value)
    return int(n) if n is not None else None


POSTAL_RE = re.compile(r"\b(75\d{3}|77\d{3}|78\d{3}|9[1-5]\d{3}|\d{5})\b")


PARIS_ARR_RE = re.compile(r"paris\s*(\d{1,2})\s*(?:e|er|ème|eme|è)\b", re.I)


def find_postal_code(*texts: str | None) -> str | None:
    for t in texts:
        if not t:
            continue
        m = POSTAL_RE.search(t)
        if m:
            return m.group(1)
    for t in texts:  # "Paris 18E" / "Paris 1er" -> 75018 / 75001
        m = PARIS_ARR_RE.search(t or "")
        if m and 1 <= int(m.group(1)) <= 20:
            return f"750{int(m.group(1)):02d}"
    return None


def parse_fr_date(value: str | None) -> date | None:
    """'09/11/2026', '9 novembre 2026', '2026-11-09', '11/2026' (-> 1st of month)."""
    if not value:
        return None
    text = clean_text(value).lower()
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", text)
    if m:
        return _safe_date(int(m[1]), int(m[2]), int(m[3]))
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)
    if m:
        return _safe_date(int(m[3]), int(m[2]), int(m[1]))
    m = re.search(r"(\d{1,2})(?:er)?\s+([a-zéû]+)\s+(\d{4})", text)
    if m and m[2] in MONTHS_FR:
        return _safe_date(int(m[3]), MONTHS_FR[m[2]], int(m[1]))
    m = re.search(r"\b(\d{1,2})/(\d{4})\b", text)
    if m:
        return _safe_date(int(m[2]), int(m[1]), 1)
    return None


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def paris_datetime(value: str | None) -> datetime | None:
    """Parse '2026-11-09 23:50:36' (Paris local) or ISO with offset into aware datetime."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        d = parse_fr_date(value)
        if not d:
            return None
        dt = datetime(d.year, d.month, d.day, 12, 0)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=PARIS_TZ)
    return dt


def furnished_from_text(text: str | None) -> bool | None:
    if not text:
        return None
    t = text.lower()
    if re.search(r"non[ -]meubl", t) or re.search(r"\bvide\b", t):
        return False
    if "meubl" in t or "furnished" in t:
        return True
    return None
