"""Where a listing is (18/11): no made-up street for "Paris 8E (75008)", the station its text names instead."""

import asyncio
import json

import httpx
import pytest
import respx

from rent.config import get_settings
from rent.connectors.base import ListingData
from rent.db import session_scope
from rent.models import Listing
from rent.pipeline import geo, process

STATIONS = [("Villiers", "metro", 2.31472, 48.88109), ("Rome", "metro", 2.32133, 48.88233), ("Voltaire", "metro", 2.38019, 48.85757),
            ("Gare de Lyon", "rer", 2.37320, 48.84444), ("Commerce", "metro", 2.29357, 48.84467),
            ("Villiers", "train", 2.47000, 48.83000)]  # a homonym far away (another town)


@pytest.fixture
def stations(app):
    """A small transit.json in the test data folder (the real one comes from the map data), removed after."""
    path = get_settings().data_dir / "geo" / "transit.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    feats = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": {"name": n, "mode": m, "lines": []}}
             for n, m, lon, lat in STATIONS]
    path.write_text(json.dumps({"lines": {"features": []}, "stations": {"features": feats}}), encoding="utf-8")
    geo._STATIONS.clear()
    yield
    path.unlink()
    geo._STATIONS.clear()


CENTRE_8E = (48.8727, 2.3125)


def test_streets_the_address_never_named():
    assert not geo.street_in_query("Paris 8E (75008)", {"name": "Rue Daru"})
    assert not geo.street_in_query("Paris 17E (75017)", {"name": "Voie S/17"})
    assert geo.street_in_query("Rue Berthollet, 75005 Paris", {"street": "Rue Berthollet"})
    assert geo.street_in_query("Bd de Port-Royal Paris", {"name": "Boulevard de Port-Royal"})
    assert not geo.names_a_street("Paris 8E (75008)") and not geo.names_a_street("Paris 16e")
    assert geo.names_a_street("Rue de Rome, Paris") and geo.names_a_street("Montreuil (93100)")


def test_geocoder_answer_with_another_street_is_ignored():
    with respx.mock:
        respx.get(geo.GEOCODE_URL).mock(return_value=httpx.Response(200, json={"features": [
            {"geometry": {"coordinates": [2.3020, 48.8781]},
             "properties": {"type": "street", "name": "Rue Daru", "label": "Rue Daru 75008 Paris", "score": 0.6, "postcode": "75008"}}]}))
        assert asyncio.run(geo.geocode("Appartement Paris Villiers 75008", "75008")) is None
        assert asyncio.run(geo.geocode("Rue Daru 75008", "75008"))["label"] == "Rue Daru 75008 Paris"


def test_station_named_in_the_text(stations):
    hit = geo.station_in_text("Métro Villiers. Meublé, 12 m², au calme.", CENTRE_8E)
    assert hit["name"] == "Villiers" and hit["mode"] == "metro" and abs(hit["lat"] - 48.88109) < 1e-6  # not the far homonym
    assert geo.station_in_text("Studio, M° Rome, 3e étage", CENTRE_8E)["name"] == "Rome"
    assert geo.station_in_text("à 2 min du métro ligne 2 Villiers", CENTRE_8E)["name"] == "Villiers"
    assert geo.station_in_text("Proche gare de Lyon", (48.8443, 2.3750))["name"] == "Gare De Lyon"
    assert geo.station_in_text("Proche commerces et Villiers", CENTRE_8E) is None  # a name without "métro" never counts
    assert geo.station_in_text("Métro Voltaire", CENTRE_8E) is None  # 11e: too far from where the listing is said to be


def test_area_only_listing_goes_to_its_station(stations, monkeypatch):
    async def no_call(*a, **k):
        raise AssertionError("nothing to geocode in 'Paris 8E (75008)'")

    monkeypatch.setattr(geo, "geocode", no_call)
    data = ListingData(source="pap", source_id="777001", url="https://www.pap.fr/annonces/appartement-paris-8e-75008-r777001",
                       title="Appartement Paris 8E (75008)", description="Métro Villiers. Meublé, 12 m².", address="Paris 8E (75008)",
                       postal_code="75008", price=950, surface=12)
    asyncio.run(process.pre_enrich(data))
    assert (data.lat, data.lon) == (48.88109, 2.31472) and data.extra["geo_type"] == "station"
    plain = ListingData(source="pap", source_id="777002", url="https://www.pap.fr/annonces/x-r777002", title="Studio Paris 8E (75008)",
                        description="Meublé, lumineux.", address="Paris 8E (75008)", postal_code="75008")
    asyncio.run(process.pre_enrich(plain))
    assert plain.lat is None  # no station named: stays "area" (the arrondissement), never a made-up street


def test_repair_made_up_streets(stations):
    with session_scope() as db:
        made_up = Listing(source="pap", source_id="777101", url="https://www.pap.fr/annonces/a-r777101", title="Appartement Paris 8E (75008)",
                          description="Métro Villiers. Meublé.", address="Paris 8E (75008)", postal_code="75008", lat=48.8781, lon=2.3020,
                          geo_precision="street", extra={"geocoded": "Rue Daru 75008 Paris", "geo_type": "street"})
        no_station = Listing(source="pap", source_id="777102", url="https://www.pap.fr/annonces/a-r777102", title="Studio Paris 16E (75016)",
                             description="Calme.", address="Paris 16E (75016)", postal_code="75016", lat=48.8540, lon=2.2690,
                             geo_precision="street", extra={"geocoded": "Rue Gros 75016 Paris", "geo_type": "street"})
        real = Listing(source="lacartedescolocs", source_id="777103", url="https://www.lacartedescolocs.fr/a/x777103", title="Chambre",
                       description="Métro Rome", address="Rue Berthollet, 75005 Paris", postal_code="75005", lat=48.8400, lon=2.3480,
                       geo_precision="street", extra={"geocoded": "Rue Berthollet 75005 Paris", "geo_type": "street"})
        db.add_all([made_up, no_station, real])
        db.flush()
        process.repair_positions(db, [made_up.id, no_station.id, real.id])
        assert (made_up.lat, made_up.lon, made_up.geo_precision) == (48.88109, 2.31472, "street")
        assert made_up.extra["geo_type"] == "station"
        assert no_station.lat is None and no_station.geo_precision == "area" and "geocoded" not in no_station.extra
        assert (real.lat, real.lon) == (48.8400, 2.3480)  # a real street stays where it is
        for x in (made_up, no_station, real):
            db.delete(x)
