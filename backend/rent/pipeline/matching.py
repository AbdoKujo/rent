"""Search matching: requirements (pass / fail / to verify) and a 0-100 score a user can read.

Requirements are never traded for "nice" features: a perfect flat above budget fails.
A missing piece of information never fails a listing; a hint that it may be something you excluded
keeps it, flagged "to verify" (`verify`), and Auto never sends a flagged listing.
A listing that fails exactly one requirement by a hair is `near` ("Nearly"): shown apart, never alerted.

The score is three sub-scores, each 0-100, weighted by the order of the user's priorities
(50 / 33 / 17, shared again between the ones that exist for this listing):
* price:   50 at the budget, 100 at 30 % under it (the budget of the listing's sector);
* comfort: surface (50 at your minimum, 100 at 1.5 times), share of nice-to-haves found, energy class;
* travel:  each place scores 100 at 15 min and 0 at 60 min, weighted by visits per week.
Then a few small adjustments, and risks (scam, energy class G, over the rent cap) cap the result
instead of trading against it. Freshness is not in the score: "Best match" stays stable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from . import areas, criteria, prefs as prefs_mod, signals
from .commute import BAND_LABEL, is_exact, week_minutes
from .geo import arrondissement

ACCEPTED_TYPES = {
    "room_in_coloc": {"room", "coloc", "sublet"},
    "solo_apartment": {"apartment", "studio", "house", "residence", "sublet"},
    "group_apartment": {"apartment", "house", "coloc"},
    "student_residence": {"residence", "studio", "room"},
}
DPE_SCORE = {"A": 100, "B": 100, "C": 85, "D": 70, "E": 50, "F": 25, "G": 0}
UNKNOWN = 45  # a sub-score we can't compute: slightly below average, never a reward
VIA = {"transit": "public transport", "bike": "by bike", "walk": "on foot"}


@dataclass
class MatchResult:
    passed: bool
    score: int
    reasons: list[dict[str, str]] = field(default_factory=list)
    verify: bool = False
    near: bool = False
    breakdown: dict | None = None
    fails: list[bool] = field(default_factory=list)  # one entry per failed requirement: was it a near miss?
    nice_total: int = 0
    nice_found: int = 0

    def add(self, kind: str, text: str) -> None:
        if not any(r["kind"] == kind and r["text"] == text for r in self.reasons):
            self.reasons.append({"kind": kind, "text": text})

    def fail(self, text: str, near: bool = False) -> None:
        self.add("x", text)
        self.passed = False
        self.fails.append(near)

    def flag(self, text: str) -> None:
        self.add("?", text)
        self.verify = True


def budget_for(profile: Any, listing: Any) -> int | None:
    """The budget that applies to this listing (its sector's, else the search's). listing=None: the highest."""
    if listing is None:
        return areas.max_budget(profile)
    return areas.budget_of(profile, listing)[0]


def clamp(value: float, lo: float = 0, hi: float = 100) -> float:
    return max(lo, min(hi, value))


def minutes_score(minutes: float) -> float:
    return clamp((60 - minutes) / 45 * 100)


def evaluate(profile: Any, listing: Any, now: datetime | None = None, commute: dict | None = None,
             prefs: prefs_mod.UserPrefs | None = None) -> MatchResult:
    """commute: this user's travel times for the listing (computed from their places).
    prefs: what the user set once for every search (None = the search's own values only)."""
    now = now or datetime.now(timezone.utc)
    res = MatchResult(passed=True, score=0)
    c = prefs_mod.effective(profile, prefs)
    fail = res.fail

    # --- requirements ---------------------------------------------------------
    if profile.sources and listing.source not in profile.sources:
        fail(f"source {listing.source} not in this search")
    accepted = ACCEPTED_TYPES.get(profile.kind, set())
    if accepted and listing.listing_type not in accepted:
        fail(f"{listing.listing_type} doesn't fit a {profile.kind.replace('_', ' ')} search")

    budget, sector, sector_unsure = areas.budget_of(profile, listing)
    if budget and listing.price is not None:
        where = f" for {sector}" if sector else ""
        if listing.price > budget:
            fail(f"{listing.price:.0f} € is over the {budget} € budget{where}", near=listing.price <= budget * 1.05)
        else:
            res.add("+", f"{listing.price:.0f} € ({budget - listing.price:.0f} € under the {budget} € budget{where})")
            if listing.price < budget * 0.4:  # a parking space, a price per week, a scam: never by itself
                res.flag(f"{listing.price:.0f} € is far below your budget: check what is really offered")
            if sector_unsure:
                res.flag(f"position approximate: the {budget} € budget of {sector} may not apply")
    elif listing.price is None:
        res.add("-", "price unknown")

    inside, why = areas.check(profile, listing)
    if inside is False:
        meters = areas.meters_outside(profile, listing)
        near = meters is not None and meters <= areas.NEAR_METERS
        fail(f"{why} ({meters:.0f} m away)" if near else why, near=near)
    elif inside is None:
        res.add("-", "location unknown")
    elif why:
        res.add("+", why)
        if why.startswith("≈"):
            res.flag("position approximate: may be outside your zone")

    if profile.min_surface and listing.surface is not None and listing.surface < profile.min_surface:
        fail(f"{listing.surface:.0f} m² < {profile.min_surface:.0f} m² minimum",
             near=listing.surface >= min(profile.min_surface - 1, profile.min_surface * 0.95))
    if profile.min_rooms and listing.rooms is not None and listing.rooms < profile.min_rooms:
        fail(f"{listing.rooms} rooms < {profile.min_rooms}")
    if profile.min_bedrooms and listing.bedrooms is not None and listing.bedrooms < profile.min_bedrooms:
        fail(f"{listing.bedrooms} bedrooms < {profile.min_bedrooms}")
    if profile.furnished == "yes" and listing.furnished is False:
        fail("unfurnished")
    if profile.furnished == "no" and listing.furnished is True:
        fail("furnished")

    raw_text = f"{listing.title} {listing.description}".lower()
    for kw in profile.exclude_keywords or []:
        if kw and kw.lower() in raw_text:
            fail(f"contains excluded word '{kw}'")
    min_lease = getattr(profile, "min_lease_months", None)
    # everything else you asked for (price details, type, floor, DPE, lease, features...)
    criteria.check(c, listing, res, now, min_lease)

    # --- what you don't want --------------------------------------------------
    identity = dict(prefs.identity) if prefs else {}
    if (c.get("gender") or "any") != "any":
        identity["legacy_gender"] = c["gender"]  # searches saved before "who I am" existed
    text, title = criteria.plain(raw_text), criteria.plain(getattr(listing, "title", "") or "")
    for _key, level, message in signals.check(c.get("exclude"), listing, text, title, identity, min_lease, profile.kind):
        if level == "yes":
            fail(message)
        else:
            res.flag(message)

    # --- travel requirement (favourite places with a maximum) ----------------
    trips = commute if commute is not None else getattr(listing, "commute", None)
    travel_parts: list[tuple[float, float]] = []  # (score, weight)
    travel_details: list[str] = []
    for entry in (trips or {}).values():
        minutes, limit = entry.get("minutes"), entry.get("max_minutes")
        if minutes is None:
            continue
        exact = is_exact(entry) or entry.get("mode") == "transit" and "via" not in entry and not entry.get("approx")
        label = f"{'' if exact else '≈'}{minutes} min to {entry.get('name')}"
        if entry.get("via") in ("bike", "walk"):
            label += f" {VIA[entry['via']]}"
        if entry.get("band") in ("evening", "night"):
            label += f" ({BAND_LABEL[entry['band']]})"
        if limit and minutes > limit:
            if entry.get("approx"):
                res.flag(f"{label} (max {limit}): the address is approximate")
            elif exact or minutes > limit * (1.3 if entry.get("via", "transit") == "transit" else 1.15):
                fail(f"{label} (max {limit})", near=minutes <= limit * 1.1)
            else:
                res.flag(f"{label} (max {limit}): an estimate, to check")
        else:
            res.add("+" if minutes <= 25 else "-" if minutes > 45 else "·", label)
        weight = float(entry.get("visits") or entry.get("weight") or 1) * (1.5 if entry.get("favorite") else 1)
        travel_parts.append((minutes_score(minutes), weight))
        travel_details.append(label)

    # --- score ---------------------------------------------------------------
    pillars: dict[str, dict] = {}
    if budget:
        if listing.price is None:
            pillars["price"] = {"score": UNKNOWN, "detail": "price unknown", "unknown": True}
        else:
            ratio = listing.price / budget
            pillars["price"] = {"score": round(clamp(50 + (1 - ratio) / 0.3 * 50)),
                                "detail": f"{listing.price:.0f} € for a {budget} € budget ({round((1 - ratio) * 100)} % under)"}

    comfort: list[tuple[float, str]] = []
    if profile.min_surface and listing.surface:
        s = clamp(50 + (listing.surface / profile.min_surface - 1) / 0.5 * 50, 50)
        comfort.append((s, f"{listing.surface:.0f} m² for a {profile.min_surface:.0f} m² minimum"))
    wanted = [kw for kw in profile.include_keywords or [] if kw]
    hits = [kw for kw in wanted if kw.lower() in raw_text]
    if hits:
        res.add("+", "mentions " + ", ".join(hits))
    nice_total, nice_found = res.nice_total + len(wanted), res.nice_found + len(hits)
    if nice_total:
        comfort.append((nice_found / nice_total * 100, f"{nice_found} of {nice_total} nice-to-haves found"))
    dpe = (getattr(listing, "dpe", None) or "").upper()
    if dpe in DPE_SCORE:
        comfort.append((DPE_SCORE[dpe], f"energy class {dpe}"))
    if comfort:
        pillars["comfort"] = {"score": round(sum(x for x, _ in comfort) / len(comfort)), "detail": ", ".join(d for _, d in comfort)}

    if travel_parts:
        total = sum(w for _, w in travel_parts)
        week = week_minutes(trips)
        detail = ", ".join(travel_details[:4])
        if week:
            detail = f"{week // 60} h {week % 60:02d} of travel a week: {detail}"
        pillars["travel"] = {"score": round(sum(s * w for s, w in travel_parts) / total), "detail": detail}
    elif trips is not None and not trips:  # the user has places, the listing has no position
        pillars["travel"] = {"score": UNKNOWN, "detail": "no position: travel time unknown", "unknown": True}

    weights = prefs_mod.weights(c.get("priorities"), list(pillars))
    base = sum(pillars[k]["score"] * w for k, w in weights.items()) if pillars else 60.0
    breakdown: dict = {"pillars": [{"key": k, "label": prefs_mod.PILLAR_LABEL[k], "score": pillars[k]["score"],
                                    "weight": round(weights[k] * 100), "detail": pillars[k]["detail"],
                                    "unknown": bool(pillars[k].get("unknown"))} for k in weights],
                       "adjust": [], "caps": [], "base": round(base)}

    score = base

    def adjust(points: int, text: str, kind: str | None = None) -> None:
        nonlocal score
        score += points
        breakdown["adjust"].append({"points": points, "text": text})
        if kind:
            res.add(kind, text)

    if listing.surface and listing.price and listing.listing_type not in ("room", "coloc"):
        res.add("·", f"{listing.price / listing.surface:.1f} €/m²")
    if inside is None:
        adjust(-5, "location unknown")
    if profile.move_in_by and listing.available_from:
        if listing.available_from > profile.move_in_by + timedelta(days=15):
            adjust(-10, f"available only from {listing.available_from:%d/%m}", "-")
        else:
            adjust(3, f"available {listing.available_from:%d/%m}", "+")
    if listing.owner_type == "private":
        adjust(2, "private landlord (no agency fees)", "+")
    if listing.owner_type == "crous":
        adjust(5, "Crous residence (cheap, CAF-eligible)", "+")
    ai = listing.ai or {}
    if ai.get("visale_accepted"):
        adjust(3, "AI: Visale accepted", "+")
    if ai.get("students_accepted") is False and profile.kind != "group_apartment":
        adjust(-10, "AI: students not accepted", "-")
    if ai.get("lease_type") == "colocation_bail_solidaire":
        res.add("-", "AI: solidarity clause (you'd be liable for roommates' rent)")
    flags = sum(1 for r in res.reasons if r["kind"] == "?")
    if flags:
        adjust(-3 * min(flags, 3), f"{flags} thing{'s' if flags > 1 else ''} to verify")

    def cap(limit: int, text: str) -> None:
        nonlocal score
        res.add("-", text)
        if score > limit:
            breakdown["caps"].append({"cap": limit, "text": text})
            score = limit

    rc = listing.rent_control or {}
    if rc.get("status") == "over":
        cap(75, f"~{rc['over_by']} € above the legal max rent (rent control)")
    elif rc.get("status") == "ok":
        res.add("+", "within rent control")
    if dpe == "G":
        cap(50, "DPE G: can't legally be rented on a new lease since 2025")
    elif dpe == "F":
        res.add("-", "DPE F (expensive to heat)")
    if listing.scam_score >= 60:
        cap(30, f"high scam risk ({listing.scam_score})")
    elif listing.scam_score >= 30:
        cap(60, f"some scam signals ({listing.scam_score})")

    published = listing.published_at or listing.first_seen_at
    if published:
        if published.tzinfo is None:
            published = published.replace(tzinfo=timezone.utc)
        if now - published < timedelta(hours=1):
            res.add("·", "fresh: published less than 1 hour ago")
        elif now - published > timedelta(days=7):
            res.add("·", "older than a week (probably many applicants)")

    arr = arrondissement(listing.postal_code)
    if arr:
        res.add("·", f"Paris {arr}e")

    res.near = not res.passed and len(res.fails) == 1 and res.fails[0]
    res.score = round(clamp(score)) if res.passed else 0
    breakdown["final"] = res.score
    res.breakdown = breakdown if res.passed else None
    return res
