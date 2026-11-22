"""What a user set once for every search: who they are, how they move, what matters most.

Three classes of information (regle.md §3):
* facts (identity, places, travel habits): one copy, used by every search;
* preferences (exclusions, features, priorities): inherited by a search unless it lists the block in
  `criteria.custom`, in which case the search's own values are used;
* numbers (budget, surface, zones): owned by the search, only prefilled from the defaults.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from ..app_settings import USER_DEFAULTS, get_user_setting

PILLARS = ("price", "travel", "comfort")
PILLAR_LABEL = {"price": "Price", "travel": "Travel", "comfort": "Space and comfort"}
WEIGHTS = (50, 33, 17)  # first, second, third priority
BLOCKS = ("exclude", "features", "priorities")

# exclusion key -> label (the dashboard shows them in this order)
EXCLUSIONS: dict[str, str] = {
    "sublet": "Sublets",
    "short_stay": "Short stays",
    "other_profile": "Reserved for someone else",
    "host_room": "Room in the owner's home",
    "services": "Housing in exchange for services",
    "coliving": "Coliving, apart-hotels, hostels",
    "wanted_ad": "Ads from people looking for a flat",
}


def clean_priorities(value: Any) -> list[str]:
    order = [p for p in (value or []) if p in PILLARS]
    order = list(dict.fromkeys(order))
    return order + [p for p in USER_DEFAULTS["preferences"]["priorities"] if p not in order]


@dataclass
class UserPrefs:
    identity: dict = field(default_factory=lambda: dict(USER_DEFAULTS["identity"]))
    travel: dict = field(default_factory=lambda: dict(USER_DEFAULTS["travel"]))
    preferences: dict = field(default_factory=lambda: dict(USER_DEFAULTS["preferences"]))

    @classmethod
    def load(cls, db: Session, user_id: int) -> UserPrefs:
        def merged(key: str) -> dict:
            return {**USER_DEFAULTS[key], **(get_user_setting(db, user_id, key) or {})}

        return cls(identity=merged("identity"), travel=merged("travel"), preferences=merged("preferences"))


def clean_identity(value: Any) -> dict:
    v = value if isinstance(value, dict) else {}
    age = v.get("age")
    return {
        "gender": v.get("gender") if v.get("gender") in ("female", "male") else "any",
        "status": v.get("status") if v.get("status") in ("student", "employee") else "any",
        "age": int(age) if isinstance(age, (int, float)) and 15 <= age <= 99 else None,
    }


def clean_travel(value: Any) -> dict:
    v = value if isinstance(value, dict) else {}
    walk = v.get("walk_max")
    return {
        "bike": bool(v.get("bike")),
        "bike_night": bool(v.get("bike_night", True)),
        "walk_max": int(walk) if isinstance(walk, (int, float)) and 0 <= walk <= 90 else 25,
    }


def clean_preferences(value: Any) -> dict:
    from .criteria import FEATURES

    v = value if isinstance(value, dict) else {}
    budget = v.get("default_budget")
    return {
        "priorities": clean_priorities(v.get("priorities")),
        "exclude": {k: True for k, on in (v.get("exclude") or {}).items() if k in EXCLUSIONS and on},
        "features": {k: w for k, w in (v.get("features") or {}).items() if k in FEATURES and w in ("must", "nice", "avoid")},
        "default_budget": int(budget) if isinstance(budget, (int, float)) and 0 < budget < 100_000 else None,
    }


CLEANERS = {"identity": clean_identity, "travel": clean_travel, "preferences": clean_preferences}


def effective(profile: Any, prefs: UserPrefs | None) -> dict:
    """The search's criteria with the inherited blocks filled in. Without prefs (unit tests, scripts)
    the search's own values are used as they are."""
    c = dict(getattr(profile, "criteria", None) or {})
    if prefs is None:
        return c
    custom = set(c.get("custom") or [])
    p = prefs.preferences or {}
    if "exclude" not in custom:
        c["exclude"] = dict(p.get("exclude") or {})
    if "features" not in custom:
        c["features"] = dict(p.get("features") or {})
    if "priorities" not in custom:
        c["priorities"] = p.get("priorities")
    return c


def weights(order: Any, present: list[str]) -> dict[str, float]:
    """50 / 33 / 17 by rank, shared again between the pillars that exist for this listing."""
    ranked = [p for p in clean_priorities(order) if p in present]
    raw = {p: WEIGHTS[clean_priorities(order).index(p)] for p in ranked}
    total = sum(raw.values()) or 1
    return {p: raw[p] / total for p in ranked}
