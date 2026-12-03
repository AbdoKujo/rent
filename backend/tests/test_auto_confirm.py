"""Lowering a search's Auto minimum widens Auto: the check before saving must announce the confirmation the save
asks for (18/11: it skipped duplicates, the save counted them, and the change was refused without a word)."""

from sqlalchemy import select

from rent.db import session_scope
from rent.models import Listing
from tests.test_multiuser import SEARCH, _flat, _ingest


def test_lowering_the_auto_minimum_asks_and_saves(make_client):
    c = make_client()
    search = {**SEARCH, "name": "widen", "postal_codes": ["75017"], "sources": ["pap", "leboncoin"],
              "apply_modes": {"pap": "assisted", "leboncoin": "auto"}, "auto_min_score": 100, "confirm_auto": True}
    prof = c.post("/api/profiles", json=search).json()
    # the same flat on PAP (Draft here) and on Leboncoin (Auto): the Leboncoin one is the duplicate (the same text:
    # the numbers alone never make two listings one flat, regle.md section 3, 24/11)
    text = ("Studio meublé de 23 m² aux Batignolles, au 3e étage avec ascenseur, pièce de vie lumineuse sur rue calme, "
            "cuisine équipée, salle d'eau avec WC, à deux pas du métro Brochant et du square des Batignolles.")
    _ingest(_flat("991101", title="Studio Batignolles", postal_code="75017", price=777, surface=23, description=text,
                  url="https://www.pap.fr/annonces/appartement-paris-17e-75017-r991101"))
    _ingest(_flat("991102", source="leboncoin", title="Studio Batignolles meublé", postal_code="75017", price=777, surface=23,
                  description="Appartement de 23m2 " + text, url="https://www.leboncoin.fr/ad/locations/991102"))
    with session_scope() as db:  # lists fold duplicates away: read it directly
        lbc = db.scalar(select(Listing).where(Listing.source == "leboncoin", Listing.source_id == "991102"))
        lbc = {"id": lbc.id, "duplicate_of_id": lbc.duplicate_of_id}
    assert lbc["duplicate_of_id"] is not None

    body = {**search, "auto_min_score": 0}
    body.pop("confirm_auto")
    pv = c.post(f"/api/profiles/preview?profile_id={prof['id']}", json=body).json()
    assert pv["needs_confirm"] and pv["added"] >= 1  # the duplicate counts, as it does when saving
    assert all(i["id"] != lbc["id"] for i in pv["would_send"])  # but it isn't listed twice
    assert c.put(f"/api/profiles/{prof['id']}", json=body).status_code == 409  # never widened without you
    r = c.put(f"/api/profiles/{prof['id']}", json={**body, "confirm_auto": True})
    assert r.status_code == 200 and r.json()["auto_min_score"] == 0
    # raising it back narrows Auto: saved at once
    up = c.put(f"/api/profiles/{prof['id']}", json={**body, "auto_min_score": 90})
    assert up.status_code == 200 and up.json()["auto_min_score"] == 90
