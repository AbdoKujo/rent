"""Exclusions ("I don't want"): what a listing shows about each of them.

Every check answers with one of three levels (regle.md §3):
* "yes"   confirmed by the platform's own data or by an explicit sentence: the listing is hidden;
* "maybe" a hint only (a date range, "pendant mon stage", a sublet without dates): the listing is kept,
          flagged "to verify" and never sent automatically;
* nothing no signal: a missing piece of information never hides a listing.

Descriptions are short outside Leboncoin, so the platform's structured data comes first.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from .criteria import FEMALE_ONLY, MALE_ONLY, NEGATION

Signal = tuple[str, str, str]  # (exclusion key, "yes" | "maybe", text shown to the user)

MONTHS = {"janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7, "aout": 8,
          "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12}
_M = "|".join(MONTHS)
_DAY = r"(?:lundi |mardi |mercredi |jeudi |vendredi |samedi |dimanche )?"
RANGE_WORDS = re.compile(rf"du {_DAY}(\d{{1,2}})(?:er)? ?({_M})? ?(?:\d{{4}} )?(?:au|jusqu.au) {_DAY}(\d{{1,2}})(?:er)? ?({_M})")
RANGE_NUM = re.compile(r"du (\d{1,2})/(\d{1,2})(?:/\d{2,4})? au (\d{1,2})/(\d{1,2})")
NUMBER_WORDS = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8,
                "neuf": 9, "dix": 10, "onze": 11, "douze": 12}
_N = r"(\d{1,2}|" + "|".join(NUMBER_WORDS) + ")"
FOR_N = re.compile(rf"(?:pour|pendant|durant|duree(?: de)?|disponible) (?:une duree de |une periode de |environ )?{_N} (mois|semaines?)(?! min)")

SUBLET = re.compile(r"sous[- ]?location|sous[- ]?lou")
FORBIDDEN_AFTER = re.compile(r"^\W{0,3}(?:est |sont )?(?:strictement )?(?:interdit|non autoris|pas autoris|impossible|refus|exclu)")
TEMPORARY = re.compile(r"pendant mon (?:absence|stage|voyage|erasmus|echange)|durant mon (?:absence|stage|voyage)|je m.absente|"
                       r"je pars (?:en|a|pour)|temporairement|location temporaire|pour l.ete\b|pendant les vacances")
SEASONAL = re.compile(r"courte duree|location saisonniere|saisonnier|a la semaine|a la nuit|\bnuitee")
MOBILITY = re.compile(r"bail mobilite")

NO_STUDENTS = re.compile(r"pas d.etudiant|etudiant\w* s.abstenir|non etudiant|"
                         r"(?:uniquement|seulement|exclusivement|reserve\w* aux?) (?:des |les |pour )?(?:jeunes? acti|salarie|personnes? acti)|"
                         r"(?:jeunes? actifs?|jeunes? actives?|salarie\w*) (?:uniquement|seulement|exclusivement)")
STUDENTS_ONLY = re.compile(r"(?:uniquement|seulement|exclusivement|reserve\w* aux?) (?:des |aux |pour )?(?:les )?etudiant|"
                           r"etudiant\w* (?:uniquement|seulement|exclusivement)")
AGE_RANGE = re.compile(r"(?:entre|de) (\d{2}) (?:et|a) (\d{2}) ans|\b(\d{2}) ?- ?(\d{2}) ans")

HOST_ROOM = re.compile(r"chez l.habitant|intergenerationnel|proprietaire (?:occupant|sur place|habite|vit)|"
                       r"chambre chez (?:une?|des) (?:particulier|personne|dame|monsieur|retraite|famille)")
SERVICES = re.compile(r"contre services?|en echange de (?:services?|garde|menage|presence|quelques heures|baby)|"
                      r"loyer (?:gratuit|reduit) (?:contre|en echange)|logement contre|\bau pair\b")
COLIVING = re.compile(r"coliving|co-living|appart[- ]?hotel|auberge de jeunesse|residence hoteliere|\bhostel\b")
WANTED_TITLE = re.compile(r"^(?:urgent\W*)?(?:je |nous |couple |etudiant\w* |jeune \w+ |famille )?(?:re)?cherch\w+ (?!.*colocataire)"
                          r".*?\b(?:appartement|studio|logement|chambre|location|colocation|maison|t[1-5]|f[1-5])\b")


def _found(rx: re.Pattern, text: str) -> bool:
    """True when the pattern appears and isn't negated just before ("pas de...") or forbidden just after."""
    for m in rx.finditer(text):
        if NEGATION.search(text[max(0, m.start() - 25):m.start()]):
            continue
        if FORBIDDEN_AFTER.search(text[m.end():m.end() + 40]):
            continue
        return True
    return False


def _number(token: str) -> int:
    return NUMBER_WORDS.get(token) or int(token)


def stay_days(text: str) -> int | None:
    """Length of the stay when the text gives it ("du 30 novembre au 8 janvier", "pour 2 mois")."""
    m = RANGE_WORDS.search(text)
    if m:
        d1, m1, d2, m2 = int(m.group(1)), MONTHS.get(m.group(2) or m.group(4)), int(m.group(3)), MONTHS[m.group(4)]
        return _span(d1, m1, d2, m2)
    m = RANGE_NUM.search(text)
    if m:
        return _span(int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)))
    m = FOR_N.search(text)
    if m:
        return _number(m.group(1)) * (7 if m.group(2).startswith("semaine") else 30)
    return None


def _span(d1: int, m1: int | None, d2: int, m2: int) -> int | None:
    try:
        start, end = date(2001, m1 or m2, d1), date(2001, m2, d2)
    except (ValueError, TypeError):
        return None
    if end < start:
        end = date(2002, m2, d2)
    return (end - start).days


def _months(days: int) -> str:
    return f"{days} days" if days < 45 else f"about {round(days / 30)} months"


def known_stay_days(listing: Any, text: str) -> int | None:
    start, end = getattr(listing, "available_from", None), getattr(listing, "available_to", None)
    if start and end and end > start:
        return (end - start).days
    return stay_days(text)


def check(exclude: dict | None, listing: Any, text: str, title: str, identity: dict | None, min_months: int | None,
          kind: str = "") -> list[Signal]:
    """`text` and `title` are accent-free lower-case (criteria.plain)."""
    ex = exclude or {}
    who = identity or {}
    out: list[Signal] = []
    ltype = getattr(listing, "listing_type", None)
    url = (getattr(listing, "url", "") or "").lower()
    ai = getattr(listing, "ai", None) or {}
    is_sublet = ltype == "sublet" or "/sous-location" in url or _found(SUBLET, text)
    days = known_stay_days(listing, text)

    if ex.get("sublet"):
        if is_sublet:
            out.append(("sublet", "yes", "sublet"))
        elif days is not None and days < 300:
            out.append(("sublet", "maybe", f"dates for {_months(days)}: may be a sublet"))
        elif TEMPORARY.search(text):
            out.append(("sublet", "maybe", "looks temporary: may be a sublet"))

    if ex.get("short_stay"):
        limit = (min_months or 6) * 30
        lease = str(ai.get("lease_type", ""))
        if days is not None:
            if days < limit:
                out.append(("short_stay", "yes", f"short stay ({_months(days)}, you want {min_months or 6} months or more)"))
        elif _found(SEASONAL, text) or lease.startswith(("saisonnier", "short")):
            out.append(("short_stay", "yes", "short-term or seasonal rental"))
        elif _found(MOBILITY, text) or lease.startswith(("mobilite", "bail_mobilite")):
            level = "yes" if (min_months or 6) >= 10 else "maybe"
            out.append(("short_stay", level, "bail mobilité (1 to 10 months)"))
        elif is_sublet:
            out.append(("short_stay", "maybe", "sublet: length not given"))
        elif TEMPORARY.search(text):
            out.append(("short_stay", "maybe", "looks temporary: length not given"))

    legacy_gender = who.get("legacy_gender")
    if ex.get("other_profile") or legacy_gender:
        gender = who.get("gender") if who.get("gender") not in (None, "any") else legacy_gender
        for rx, only, label in ((FEMALE_ONLY, "female", "women only"), (MALE_ONLY, "male", "men only")):
            if rx.search(text):
                if gender in ("female", "male"):
                    if gender != only:
                        out.append(("other_profile", "yes", label))
                elif ex.get("other_profile"):
                    out.append(("other_profile", "maybe", f"{label}: say who you are in your preferences"))
    if ex.get("other_profile"):
        status = who.get("status") or "any"
        no_students = NO_STUDENTS.search(text) or (ai.get("students_accepted") is False and kind != "group_apartment")
        students_only = STUDENTS_ONLY.search(text) or ltype == "residence" and "etudiant" in text
        if no_students:
            if status == "student":
                out.append(("other_profile", "yes", "students not accepted"))
            elif status == "any":
                out.append(("other_profile", "maybe", "students not accepted: say who you are in your preferences"))
        if students_only and kind != "student_residence":
            if status == "employee":
                out.append(("other_profile", "yes", "students only"))
            elif status == "any":
                out.append(("other_profile", "maybe", "students only: say who you are in your preferences"))
        age = who.get("age")
        m = AGE_RANGE.search(text)
        if age and m:
            lo, hi = sorted(int(x) for x in (m.group(1) or m.group(3), m.group(2) or m.group(4)))
            if 16 <= lo and hi <= 80 and not lo <= int(age) <= hi:
                out.append(("other_profile", "maybe", f"mentions ages {lo} to {hi}"))

    if ex.get("host_room") and _found(HOST_ROOM, text):
        out.append(("host_room", "yes", "room in the owner's home"))
    if ex.get("services") and _found(SERVICES, text):
        out.append(("services", "yes", "housing in exchange for services"))
    if ex.get("coliving") and _found(COLIVING, text):
        out.append(("coliving", "yes", "coliving, apart-hotel or hostel"))
    if ex.get("wanted_ad") and WANTED_TITLE.search(title):
        out.append(("wanted_ad", "yes", "someone looking for a flat, not an offer"))
    return out
