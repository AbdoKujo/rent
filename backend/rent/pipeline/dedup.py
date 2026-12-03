"""Is a listing on another platform the same flat? (regle.md section 3, 24/11)

Same postcode, rent within 3 % and surface within 1 m² is not enough: in Paris many flats share those three numbers
(a furnished 14 m² studio around 740 € in the 11e). On 24/11, 152 of the 236 listings rent had folded that way shared
no text with the flat they were folded into: different flats, hidden from every view, never alerted, never applied to
(PAP r466300211, rue de la Fontaine au Roi, folded into a Leboncoin studio of boulevard Voltaire seen two weeks before).

A landlord who posts the same flat on two platforms copies the same text. So:
- the same numbers AND the same text (no conflicting floor) = the same flat (folded);
- the same numbers and a clearly different text = a different flat;
- the same numbers and a text that can't tell (too short, another language, half the same, the same text on another
  floor) = "maybe": the listing is shown like any other, and Auto keeps it as a draft when you already applied to the
  other one.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

SAME, DIFFERENT, MAYBE = "same", "different", "maybe"

SHINGLE = 4  # word sequences compared: a platform's prefix or a cut card text change only a few of them
MIN_SHINGLES = 8  # a shorter text says too little to compare ("Meublé, indépendant, dans un immeuble")
SAME_AT = 0.3  # share of the shorter text found word for word in the other: copied (24/11: copies 0.36 to 1.0)
DIFFERENT_UNDER = 0.1  # 24/11: different flats 0.0 to 0.07; a rewritten text of the same flat can sit in between

_FR = {"le", "la", "les", "de", "des", "du", "et", "un", "une", "est", "dans", "avec", "pour", "au", "sur", "vous"}
_EN = {"the", "and", "with", "of", "to", "is", "for", "in", "this", "you", "your"}  # never "a" / "on": French too
_FLOOR_TEXT = re.compile(r"\b(\d{1,2})\s*(?:er|ere|e|eme|em|ieme)?\s+etage\b|\b(\d{1,2})(?:st|nd|rd|th)\s+floor\b")
_FLOOR_FIELD = re.compile(r"\betage\s+(\d{1,2})\b")  # Leboncoin's own field: "Étage 6/6"
_GROUND = re.compile(r"\brez\s+de\s+chaussee\b|\brdc\b|\bground\s+floor\b")
_CUT = re.compile(r"(\.\.\.|…)\s*$")


def plain(text: str | None) -> str:
    """Lower case, no accents, words and digits only."""
    t = unicodedata.normalize("NFKD", (text or "").lower())
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    return " ".join(re.findall(r"[a-z0-9°]+", t))


def words(text: str | None) -> list[str]:
    w = plain(_CUT.sub("", (text or "").strip())).split()
    if _CUT.search((text or "").strip()) and w:
        w = w[:-1]  # a card text cut by the platform ends on half a word
    return w


def shingles(text: str | None) -> set[tuple[str, ...]]:
    w = words(text)
    return {tuple(w[i:i + SHINGLE]) for i in range(len(w) - SHINGLE + 1)}


def shared(a: str | None, b: str | None) -> float | None:
    """Share of the shorter text found word for word in the other; None when one of them says too little."""
    sa, sb = shingles(a), shingles(b)
    if min(len(sa), len(sb)) < MIN_SHINGLES:
        return None
    return len(sa & sb) / min(len(sa), len(sb))


def language(text: str | None) -> str | None:
    w = words(text)
    fr, en = sum(x in _FR for x in w), sum(x in _EN for x in w)
    if fr + en < 3:
        return None
    return "fr" if fr >= en else "en"


def floors(text: str | None, extra: dict[str, Any] | None = None) -> set[int]:
    """Floors the listing states ("au 6ème étage", "Étage 6/6", "RDC", "3rd floor")."""
    t, field = plain(text), plain(str((extra or {}).get("floor") or ""))
    found = {int(next(g for g in m.groups() if g)) for m in _FLOOR_TEXT.finditer(t)}
    if m := _FLOOR_FIELD.search(field):
        found.add(int(m.group(1)))
    if _GROUND.search(t) or _GROUND.search(field):
        found.add(0)
    return found


def verdict(a: Any, b: Any) -> str:
    """same | different | maybe, for two listings whose postcode, rent and surface already agree."""
    la, lb = language(a.description), language(b.description)
    if la and lb and la != lb:
        return MAYBE  # a translation shares no words
    share = shared(a.description, b.description)
    if share is None:
        return MAYBE
    if share >= SAME_AT:
        fa, fb = floors(a.description, a.extra), floors(b.description, b.extra)
        # the same text on two floors (13th, 1st): an operator's template for two flats, or a floor misread
        return MAYBE if fa and fb and not fa & fb else SAME
    return DIFFERENT if share < DIFFERENT_UNDER else MAYBE
