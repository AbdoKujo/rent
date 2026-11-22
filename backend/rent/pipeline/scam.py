"""Scam heuristics. Score 0-100 + human-readable reasons.

Classic Paris rental scams: price far below market, owner "abroad", keys by post,
payment before visit (Western Union, PCS, fake Airbnb deposit), pushing you to
WhatsApp/e-mail, asking for ID scans before any visit.
"""

from __future__ import annotations

import re
from typing import Any

PATTERNS: list[tuple[str, int, str]] = [
    (r"western\s*union|mandat\s*cash|transcash|\bpcs\b|moneygram|ria\s+money", 45, "asks for an untraceable payment method"),
    (r"(airbnb|booking|leboncoin)\b.{0,60}(caution|d[ée]p[ôo]t|paiement|r[ée]servation|s[ée]curis)", 35, "fake 'secure deposit via Airbnb/Booking' pattern"),
    (r"(je suis|nous sommes|actuellement|vit|vis|habite).{0,40}(à l'[ée]tranger|en (angleterre|espagne|belgique|italie|allemagne|afrique|suisse)|abroad|expatri)", 30, "owner says they live abroad"),
    (r"(mut[ée]e?|mutation) (professionnelle )?(à l'[ée]tranger|en province)|missionnaire|pasteur", 20, "typical 'transferred abroad' story"),
    (r"cl[ée]s?.{0,40}(par (la )?poste|par courrier|envoy|exp[ée]di|colis|dhl|chronopost|fedex)", 40, "keys sent by post"),
    (r"(virement|payer|paiement|verser).{0,50}(avant|sans) (la |toute )?visite", 40, "payment before any visit"),
    (r"pas (de|possible de) visite|visite (impossible|pas possible)", 30, "no visit possible"),
    (r"whats?app|telegram|signal\b", 12, "pushes contact to WhatsApp/Telegram"),
    (r"[\w.+-]+@(gmail|hotmail|outlook|yahoo|live|icloud)\.\w+", 10, "personal e-mail in the ad"),
    (r"(copie|scan|photo).{0,30}(pi[èe]ce d'identit[ée]|passeport|carte d'identit[ée]).{0,40}(avant|d'abord|pour (v[ée]rifier|r[ée]server))", 30, "asks for ID before visiting"),
    (r"(carte vitale|relev[ée]s? (de compte|bancaire)|attestation de bonne tenue)", 20, "asks for documents a landlord may not legally request"),
    (r"(urgent|tr[eè]s rapidement).{0,40}(d[ée]part|quitter)", 8, "artificial urgency"),
]


def score(listing: Any, rent_control: dict | None = None, ai: dict | None = None) -> tuple[int, list[str]]:
    text = f"{listing.title or ''}\n{listing.description or ''}".lower()
    total = 0
    reasons: list[str] = []
    for pattern, weight, reason in PATTERNS:
        if re.search(pattern, text, re.I):
            total += weight
            reasons.append(reason)

    # price anomaly vs legal reference
    if rent_control and rent_control.get("status") == "suspiciously_low":
        total += 30
        reasons.append(f"rent {rent_control['rent_m2']} €/m² is far below the legal minimum zone ({rent_control['min_m2']} €/m²)")
    price, surface = listing.price, listing.surface
    if price and surface and listing.postal_code and listing.postal_code.startswith("75") \
            and listing.listing_type not in ("room", "coloc", "residence") and listing.source != "crous":
        if price / surface < 15 and surface >= 15:
            total += 25
            reasons.append(f"{price / surface:.0f} €/m² is unrealistically cheap for Paris")

    # Crous and Lokaviz are vetted by the Crous: lower prior
    if listing.source in ("crous",):
        total = 0
        reasons = []
    elif listing.source == "lokaviz":
        total = int(total * 0.5)

    if ai:
        for signal in ai.get("scam_signals") or []:
            total += 15
            reasons.append(f"AI: {signal}")
    return min(total, 100), reasons
