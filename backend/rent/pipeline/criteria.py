"""Every extra thing a search can require, beyond budget / size / area (SearchProfile.criteria).

All of them are HARD requirements (the listing fails) except features marked "nice" (they count in
the comfort score). Unknown values never fail: a "must" feature the listing doesn't mention keeps the
listing, flagged "to verify" (never auto-sent); only a listing that says "pas de balcon" fails.
Exclusions (sublets, short stays...) live in pipeline/signals.py.

criteria = {
  "min_rent": 400, "max_charges": 80, "charges_included": True, "max_deposit": 1500, "no_agency_fees": True,
  "landlord": "private" | "agency" | "any",
  "types": ["studio", "apartment"], "max_surface": 40, "max_rooms": 3,
  "min_floor": 1, "max_floor": 5,
  "max_dpe": "D", "within_rent_cap": True, "max_scam_score": 30, "require_photos": True, "max_age_hours": 48,
  "available_by": "2026-12-01" (hard), "lease": "long" | "short" | "any",
  "max_housemates": 3, "gender": "female" | "male" | "any",
  "features": {"balcony": "must", "elevator": "nice", "ground_floor": "avoid", ...},
}
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from typing import Any

# feature -> (label, regex on the accent-free lower-case text)
FEATURES: dict[str, tuple[str, str]] = {
    "balcony": ("Balcony", r"balcon"),
    "terrace": ("Terrace", r"terrasse"),
    "garden": ("Garden", r"jardin"),
    "elevator": ("Elevator", r"ascenseur"),
    "parking": ("Parking", r"parking|garage|place de stationnement|box"),
    "cellar": ("Cellar / storage", r"\bcave\b|cellier|debarras"),
    "bike_storage": ("Bike storage", r"local (a )?velos?|garage a velo"),
    "washing_machine": ("Washing machine", r"lave[- ]linge|machine a laver|lave linge"),
    "dishwasher": ("Dishwasher", r"lave[- ]vaisselle"),
    "equipped_kitchen": ("Equipped kitchen", r"cuisine (toute )?(equipee|amenagee)"),
    "separate_kitchen": ("Separate kitchen", r"cuisine (separee|independante|fermee)"),
    "bathtub": ("Bathtub", r"baignoire"),
    "private_bathroom": ("Private bathroom", r"salle (de bain|d.eau) (privee|privative|individuelle)|sdb privative"),
    "internet": ("Internet / fibre", r"fibre|wi-?fi|internet"),
    "air_conditioning": ("Air conditioning", r"climatis"),
    "heating_included": ("Heating included", r"chauffage (collectif|compris|inclus)"),
    "renovated": ("Renovated", r"renove|refait a neuf|refait recemment|etat neuf|neuf\b"),
    "bright": ("Bright", r"lumineux|lumineuse|ensoleille|traversant|plein sud"),
    "quiet": ("Quiet", r"\bcalme\b|sur cour|au calme"),
    "view": ("View", r"\bvue (degagee|sur|imprenable)"),
    "concierge": ("Caretaker / digicode", r"gardien|concierge|digicode|interphone"),
    "pets": ("Pets allowed", r"animaux (acceptes|bienvenus|autorises)|animaux de compagnie acceptes"),
    "students": ("Students welcome", r"etudiant"),
    "caf": ("CAF / APL eligible", r"\b(caf|apl|als)\b"),
    "visale": ("Visale accepted", r"visale"),
    "ground_floor": ("Ground floor", r"rez[- ]de[- ]chaussee|\brdc\b"),
    "top_floor": ("Top floor", r"dernier etage"),
    "shared_bathroom": ("Shared bathroom / WC", r"(salle de bain|sdb|toilettes?|wc|douche) (commune|partagee|sur le palier|a partager)"),
    "sublet": ("Sublet", r"sous[- ]location|sous[- ]lou"),
    "short_lease": ("Short-term / bail mobilité", r"bail mobilite|courte duree|location saisonniere|saisonnier|meuble temporaire"),
    "colocation": ("Shared flat", r"colocation|coloc\b|colocataire"),
}
NEGATION = re.compile(r"(pas d[e']|sans|aucun|aucune|non|ni)\s*(\w+\s+){0,2}$")
DPE_ORDER = "ABCDEFG"
FEMALE_ONLY = re.compile(r"(coloc(ation)?s? (feminine|entre filles|100 ?% (filles|feminine)))|((uniquement|exclusivement|reserve(e)?s?( aux)?|que des) "
                         r"(des |aux )?(filles|femmes|etudiantes|colocataires feminines))|(cherche(ns|nt)? (une )?(colocataire|coloc) (fille|femme))")
MALE_ONLY = re.compile(r"(coloc(ation)?s? (masculine|entre garcons|100 ?% garcons))|((uniquement|exclusivement|reserve(e)?s?( aux)?|que des) "
                       r"(des |aux )?(garcons|hommes|etudiants masculins))|(cherche(ns|nt)? (un )?(colocataire|coloc) (garcon|homme))")
FLOOR_RE = re.compile(r"(\d{1,2})\s*(?:e|eme|er|ieme)\s+etage|etage\s*:?\s*(\d{1,2})\b")


def plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", text)


def feature_state(text: str, key: str) -> bool | None:
    """True = mentioned, False = explicitly absent ("pas de balcon", "sans ascenseur"), None = not mentioned."""
    rx = FEATURES[key][1]
    seen = None
    for m in re.finditer(rx, text):
        if NEGATION.search(text[max(0, m.start() - 25):m.start()]):
            seen = False if seen is None else seen
        else:
            return True
    return seen


def listing_floor(text: str) -> int | None:
    if re.search(FEATURES["ground_floor"][1], text):
        return 0
    m = FLOOR_RE.search(text)
    if m:
        n = int(m.group(1) or m.group(2))
        return n if n < 60 else None
    return None


def is_short_term(listing: Any, text: str) -> bool | None:
    ai = getattr(listing, "ai", None) or {}
    if str(ai.get("lease_type", "")).startswith(("mobilite", "bail_mobilite", "saisonnier", "short")):
        return True
    if feature_state(text, "short_lease"):
        return True
    start, end = getattr(listing, "available_from", None), getattr(listing, "available_to", None)
    if start and end:
        return (end - start) < timedelta(days=270)
    return None


def _as_date(value: Any) -> date | None:
    if not value:
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def check(criteria: dict | None, listing: Any, res: Any, now: datetime | None = None, min_lease_months: int | None = None) -> None:
    """Adds reasons to `res` (a MatchResult); fails it when a hard requirement isn't met."""
    c = {k: v for k, v in (criteria or {}).items() if k not in ("exclude", "priorities", "custom")}
    if not c and not min_lease_months:
        return
    now = now or datetime.now(timezone.utc)
    text = plain(f"{getattr(listing, 'title', '')} {getattr(listing, 'description', '')}")

    fail = res.fail

    price = getattr(listing, "price", None)
    # --- money
    if c.get("min_rent") and price is not None and price < c["min_rent"]:
        fail(f"{price:.0f} € is under your {c['min_rent']} € minimum")
    charges = getattr(listing, "charges", None)
    if c.get("max_charges") is not None and charges is not None and charges > c["max_charges"]:
        fail(f"charges {charges:.0f} € > {c['max_charges']} €")
    if c.get("charges_included") and getattr(listing, "charges_included", None) is False:
        fail("charges not included in the price")
    deposit = getattr(listing, "deposit", None)
    if c.get("max_deposit") is not None and deposit is not None and deposit > c["max_deposit"]:
        fail(f"deposit {deposit:.0f} € > {c['max_deposit']} €")
    fees = getattr(listing, "agency_fees", None)
    owner = getattr(listing, "owner_type", None)
    if c.get("no_agency_fees") and ((fees or 0) > 0 or (fees is None and owner == "agency")):
        fail("agency fees")
    if c.get("landlord") == "private" and owner in ("agency", "pro"):
        fail("agency listing (you want private landlords)")
    if c.get("landlord") == "agency" and owner == "private":
        fail("private landlord (you want agencies)")

    # --- size & type
    types = c.get("types") or []
    if types and getattr(listing, "listing_type", None) not in types:
        fail(f"type {getattr(listing, 'listing_type', '?')} not in {', '.join(types)}")
    surface = getattr(listing, "surface", None)
    if c.get("max_surface") and surface is not None and surface > c["max_surface"]:
        fail(f"{surface:.0f} m² > {c['max_surface']:.0f} m² maximum")
    rooms = getattr(listing, "rooms", None)
    if c.get("max_rooms") and rooms is not None and rooms > c["max_rooms"]:
        fail(f"{rooms} rooms > {c['max_rooms']}")

    # --- floor
    if c.get("min_floor") is not None or c.get("max_floor") is not None:
        floor = listing_floor(text)
        if floor is not None:
            if c.get("min_floor") is not None and floor < c["min_floor"]:
                fail("ground floor" if floor == 0 else f"floor {floor} < {c['min_floor']}")
            if c.get("max_floor") is not None and floor > c["max_floor"]:
                fail(f"floor {floor} > {c['max_floor']}")

    # --- energy, legality, trust
    dpe = (getattr(listing, "dpe", None) or "").upper()
    if c.get("max_dpe") and dpe in DPE_ORDER and DPE_ORDER.index(dpe) > DPE_ORDER.index(c["max_dpe"].upper()):
        fail(f"DPE {dpe} (you accept up to {c['max_dpe'].upper()})")
    rc = getattr(listing, "rent_control", None) or {}
    if c.get("within_rent_cap") and rc.get("status") == "over":
        fail(f"~{rc.get('over_by', '?')} € above the legal max rent")
    if c.get("max_scam_score") is not None and getattr(listing, "scam_score", 0) > c["max_scam_score"]:
        fail(f"scam score {listing.scam_score} > {c['max_scam_score']}")
    if c.get("require_photos") and not (getattr(listing, "images", None) or []):
        fail("no photos")
    if c.get("max_age_hours"):
        published = getattr(listing, "published_at", None) or getattr(listing, "first_seen_at", None)
        if published:
            if published.tzinfo is None:
                published = published.replace(tzinfo=timezone.utc)
            if now - published > timedelta(hours=c["max_age_hours"]):
                fail(f"posted more than {c['max_age_hours']} h ago")

    # --- dates & lease
    by = _as_date(c.get("available_by"))
    avail = getattr(listing, "available_from", None)
    if by and avail and avail > by:
        fail(f"available only from {avail:%d/%m/%Y} (you need it by {by:%d/%m/%Y})")
    lease = c.get("lease") or "any"
    short = is_short_term(listing, text) if lease != "any" or min_lease_months else None
    if lease == "long" and short:
        fail("short-term lease (bail mobilité / seasonal)")
    if lease == "short" and short is False:
        fail("long-term lease (you want short-term)")
    end = getattr(listing, "available_to", None)
    if min_lease_months and avail and end and (end - avail).days < min_lease_months * 30:
        fail(f"lease shorter than {min_lease_months} months")

    # --- flat-sharing
    mates = getattr(listing, "housemates", None)
    if c.get("max_housemates") is not None and mates is not None and mates > c["max_housemates"]:
        fail(f"{mates} flatmates > {c['max_housemates']}")
    # "women only" / "men only": see signals.check (who you are is set once, in your preferences)

    # --- features
    for key, want in (c.get("features") or {}).items():
        if key not in FEATURES or want not in ("must", "nice", "avoid"):
            continue
        label = FEATURES[key][0]
        state = feature_state(text, key)
        if want == "must":
            if state is True:
                res.add("+", label)
            elif state is False:
                fail(f"no {label.lower()}")
            else:
                res.flag(f"doesn't mention: {label.lower()}")
        elif want == "avoid" and state is True:
            fail(label.lower())
        elif want == "nice":
            res.nice_total += 1
            if state is True:
                res.nice_found += 1
                res.add("+", label)
