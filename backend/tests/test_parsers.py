"""Parser tests on real pages captured from each platform (tests/fixtures).
When a site changes its layout: save a new snapshot from backend/data/snapshots/,
replace the fixture, fix the parser until these pass."""

from lbc.model.ad import Ad

from rent.connectors.crous import parse_item
from rent.connectors.lacartedescolocs import parse_result
from rent.connectors.leboncoin import parse_ad
from rent.connectors.lokaviz import parse_search as lokaviz_search
from rent.connectors.pap import parse_detail, parse_search as pap_search
from rent.connectors.parsing import find_postal_code, parse_fr_date, parse_number


def test_number_and_date_helpers():
    assert parse_number("1 200,50 €") == 1200.5
    assert parse_number("13\xa0m²") == 13
    assert parse_number("Loyer : 800 €") == 800
    assert str(parse_fr_date("Publié le 09 novembre 2026")) == "2026-11-09"
    assert str(parse_fr_date("09/11/2026")) == "2026-11-09"
    assert str(parse_fr_date("12/2029")) == "2029-12-01"
    assert find_postal_code("Paris 17E (75017)") == "75017"


def test_crous(fixture_json):
    items = fixture_json("crous_search.json")["results"]["items"]
    data = parse_item(items[0], 48)
    assert data.source == "crous" and data.source_id == "106"
    assert data.price == 439.32  # cents -> euros
    assert data.surface == 27.75
    assert data.postal_code == "76800"
    assert data.url.endswith("/tools/48/accommodations/106")
    assert data.images[0].startswith("https://trouverunlogement.lescrous.fr/medias/")
    assert data.listing_type == "residence"


def test_pap_search(fixture_text):
    items = pap_search(fixture_text("pap_search.html"))
    assert len(items) >= 10
    first = items[0]
    assert first.source_id.isdigit() and first.url.startswith("https://www.pap.fr/annonces/")
    assert first.price and first.postal_code and first.postal_code.startswith("75")
    assert all(not i.url.split("/")[-1].startswith(("garage", "bureau")) for i in items)


def test_pap_detail(fixture_text):
    d = parse_detail(fixture_text("pap_detail.html"), "https://www.pap.fr/annonces/appartement-paris-17e-75017-r465202016")
    assert d.source_id == "465202016"
    assert d.price == 830 and d.surface == 11 and d.postal_code == "75017"
    assert d.furnished is True
    assert d.published_at is not None and d.published_at.day == 9
    assert len(d.description) > 50 and d.images


def test_lokaviz(fixture_text):
    items = lokaviz_search(fixture_text("lokaviz_search.html"))
    assert len(items) >= 5
    for it in items:
        assert it.price and it.surface and it.postal_code.startswith("750")
        assert "logement_id:" in it.url
    assert any(i.extra.get("price_vs_sector_avg") for i in items)


def test_lacartedescolocs(fixture_json):
    import json

    body = fixture_json("lcdc_list_results.json")
    results = json.loads(body["results"])
    d = parse_result(results[0])
    assert d.source == "lacartedescolocs" and d.url.startswith("https://www.lacartedescolocs.fr/")
    assert d.price and d.published_at is not None


def test_leboncoin(fixture_json):
    raw = fixture_json("lbc_apartment.json")
    d = parse_ad(Ad._build(raw, None))
    assert d.source == "leboncoin" and d.source_id == str(raw["list_id"])
    assert d.surface == 17 and d.furnished is True and d.postal_code == "75015"
    assert d.charges == 80 and d.price == 795 and d.dpe == "E"
    assert d.extra["is_public_rent_control"] is True
    coloc = parse_ad(Ad._build(fixture_json("lbc_coloc.json"), None))
    assert coloc.listing_type == "coloc"


def test_lacartedescolocs_featured(fixture_json):
    import json

    featured = json.loads(fixture_json("lcdc_list_results.json")["featured"])
    d = parse_result(featured[0])
    assert d.price == 745 and d.surface == 112
    assert d.title.startswith("Appartement 5 pièces") and "Courbevoie" in d.title
    assert d.extra["featured"] is True
