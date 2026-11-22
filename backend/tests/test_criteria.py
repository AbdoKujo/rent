from datetime import date, datetime, timedelta, timezone

from rent.pipeline import matching
from rent.pipeline.criteria import feature_state, listing_floor, plain
from tests.test_logic import listing, profile


def ok(crit, **kw):
    return matching.evaluate(profile(criteria=crit, include_keywords=[], exclude_keywords=[]), listing(**kw)).passed


def test_features_and_negations():
    t = plain("Joli studio au 3e étage avec ascenseur, pas de balcon, cuisine équipée. Sans parking.")
    assert feature_state(t, "elevator") is True
    assert feature_state(t, "balcony") is False
    assert feature_state(t, "parking") is False
    assert feature_state(t, "garden") is None
    assert listing_floor(t) == 3
    assert listing_floor(plain("Appartement en rez-de-chaussée sur cour")) == 0


def test_must_nice_avoid():
    base = dict(description="Studio lumineux au 2e étage avec ascenseur et lave-linge.")
    assert ok({"features": {"elevator": "must"}}, **base)
    # not mentioned: kept, flagged "to verify" (never auto-sent); "pas de balcon" fails
    r = matching.evaluate(profile(criteria={"features": {"balcony": "must"}}, include_keywords=[], exclude_keywords=[]), listing(**base))
    assert r.passed and r.verify and any(x["kind"] == "?" and "balcony" in x["text"] for x in r.reasons)
    assert not ok({"features": {"balcony": "must"}}, description="Studio au 2e étage, pas de balcon.")
    assert not ok({"features": {"washing_machine": "avoid"}}, **base)
    r = matching.evaluate(profile(criteria={"features": {"bright": "nice"}}, include_keywords=[], exclude_keywords=[]), listing(**base))
    assert r.passed and any(x["text"] == "Bright" for x in r.reasons)
    assert not ok({"min_floor": 1}, description="Studio en rez-de-chaussée")
    assert ok({"min_floor": 1}, description="Studio sans précision d'étage")  # unknown never fails


def test_money_type_quality_dates():
    assert not ok({"max_charges": 50}, charges=90)
    assert not ok({"charges_included": True}, charges_included=False)
    assert not ok({"no_agency_fees": True}, agency_fees=400)
    assert not ok({"landlord": "private"}, owner_type="agency")
    assert not ok({"types": ["studio"]}, listing_type="apartment")
    assert not ok({"max_surface": 25}, surface=30)
    assert not ok({"max_dpe": "D"}, dpe="F")
    assert ok({"max_dpe": "D"}, dpe="C")
    assert not ok({"within_rent_cap": True}, rent_control={"status": "over", "over_by": 120})
    assert not ok({"require_photos": True}, images=[])
    old = datetime.now(timezone.utc) - timedelta(hours=30)
    assert not ok({"max_age_hours": 24}, published_at=old)
    assert not ok({"available_by": "2026-12-01"}, available_from=date(2027, 1, 15))
    assert not ok({"lease": "long"}, description="Location en bail mobilité 6 mois")
    assert not ok({"gender": "male"}, description="Colocation 100% filles, ambiance sympa")
    assert not ok({"max_housemates": 2}, housemates=4)


def test_criteria_saved_through_the_api(make_client):
    from tests.test_multiuser import SEARCH

    c = make_client()
    feats = c.get("/api/profiles/features").json()
    assert {"key": "balcony", "label": "Balcony"} in feats
    body = {**SEARCH, "criteria": {"available_by": "2026-12-01", "max_dpe": "D", "features": {"elevator": "must", "ground_floor": "avoid"}}}
    p = c.post("/api/profiles", json=body).json()
    assert p["criteria"]["available_by"] == "2026-12-01" and p["criteria"]["features"]["elevator"] == "must"
    assert p["criteria"]["lease"] == "any"  # defaults filled when read back
    assert c.post("/api/profiles", json={**SEARCH, "criteria": {"features": {"balcony": "maybe"}}}).status_code == 422
