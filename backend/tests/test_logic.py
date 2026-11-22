from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from rent.ai.draft import render_template
from rent.ingest.email_alerts import extract_listing_urls
from rent.pipeline import matching, rent_control, scam
from rent.pipeline.geo import arrondissement


def listing(**kw):
    base = dict(source="leboncoin", listing_type="studio", price=800, surface=20, rooms=1, bedrooms=None,
                furnished=True, postal_code="75011", title="Studio", description="", published_at=None,
                first_seen_at=datetime.now(timezone.utc), owner_type="private", available_from=None, dpe=None,
                rent_control=None, scam_score=0, ai=None, lat=None, lon=None, charges=None, building_year=None)
    base.update(kw)
    return SimpleNamespace(**base)


def profile(**kw):
    base = dict(kind="solo_apartment", sources=["leboncoin", "pap"], max_rent=900, max_rent_per_person=None,
                postal_codes=[], min_surface=15, min_rooms=None, min_bedrooms=None, furnished="any",
                include_keywords=["balcon"], exclude_keywords=["parking"], move_in_by=None, people_count=1)
    base.update(kw)
    return SimpleNamespace(**base)


def test_arrondissement():
    assert arrondissement("75011") == 11
    assert arrondissement("75116") == 16
    assert arrondissement("92100") is None


def test_match_passes_and_scores():
    r = matching.evaluate(profile(), listing(description="joli balcon", published_at=datetime.now(timezone.utc)))
    assert r.passed and r.score > 60
    assert any("balcon" in x["text"] for x in r.reasons)


def test_hard_requirements_fail():
    assert not matching.evaluate(profile(), listing(price=1000)).passed
    assert not matching.evaluate(profile(), listing(surface=10)).passed
    assert not matching.evaluate(profile(), listing(listing_type="room")).passed
    assert not matching.evaluate(profile(postal_codes=["75012"]), listing()).passed
    assert not matching.evaluate(profile(), listing(description="avec parking")).passed
    assert not matching.evaluate(profile(), listing(source="crous")).passed  # not in sources


def test_coloc_uses_per_person_budget():
    p = profile(kind="room_in_coloc", max_rent=None, max_rent_per_person=700, min_surface=None)
    assert matching.evaluate(p, listing(listing_type="coloc", price=650)).passed
    assert not matching.evaluate(p, listing(listing_type="coloc", price=750)).passed


def test_freshness_is_not_in_the_score():
    # "Best match" stays stable: age is a badge and a sort, not points
    old = listing(published_at=datetime.now(timezone.utc) - timedelta(days=10))
    fresh = listing(published_at=datetime.now(timezone.utc))
    assert matching.evaluate(profile(), fresh).score == matching.evaluate(profile(), old).score


def test_rent_control():
    rc = rent_control.evaluate(price=795, charges=80, surface=17, rooms=1, furnished=True, postal_code="75015",
                               lat=48.84663, lon=2.29738, building_year=1920)
    assert rc["quartier"] == "Grenelle"
    assert rc["status"] in ("maybe_over", "over")
    cheap = rent_control.evaluate(price=300, charges=0, surface=30, rooms=1, furnished=True, postal_code="75006",
                                  lat=None, lon=None)
    assert cheap["status"] == "suspiciously_low"
    assert rent_control.evaluate(price=600, charges=None, surface=12, rooms=1, furnished=True,
                                 postal_code="69001", lat=None, lon=None) is None


def test_scam_patterns():
    s, reasons = scam.score(listing(description="Je suis à l'étranger, je vous envoie les clés par la poste après virement"))
    assert s >= 60 and reasons
    s2, _ = scam.score(listing(description="Beau studio lumineux proche métro"))
    assert s2 == 0


def test_template_drops_missing_facts():
    body = "Bonjour,\nJe m'appelle {first_name}.\nMes revenus : {income}.\nDossier : {dossierfacile_url}"
    out = render_template(body, {"first_name": "Sam", "income": "", "dossierfacile_url": "https://df.fr/x"})
    assert "Sam" in out and "revenus" not in out and "https://df.fr/x" in out


def test_email_url_extraction():
    html = '''<a href="https://www.pap.fr/annonces/appartement-paris-11e-75011-r465202016?utm=x">voir</a>
              <a href="https://www.leboncoin.fr/ad/locations/3305985473">lbc</a>'''
    urls = extract_listing_urls(html)
    assert "https://www.pap.fr/annonces/appartement-paris-11e-75011-r465202016" in urls
    assert "https://www.leboncoin.fr/ad/locations/3305985473" in urls
